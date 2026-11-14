# ECS cluster and the web service: one Fargate task (0.5 vCPU / 1 GB) with two containers, nginx (serves the Angular
# build, proxies /api) and the Spring Boot API. Desired count 1 (rate limits are in memory; see README).

terraform {
  required_version = "= 1.17.1"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.71.0"
    }
  }
}

variable "name" {
  description = "Name prefix"
  type        = string
}

variable "aws_region" {
  description = "Region (for log configuration)"
  type        = string
}

variable "subnet_ids" {
  description = "Public subnets for the task"
  type        = list(string)
}

variable "security_group_id" {
  description = "Web task security group (ingress only from the ALB)"
  type        = string
}

variable "target_group_arn" {
  description = "ALB target group"
  type        = string
}

variable "api_image" {
  description = "API image (ECR URL:tag)"
  type        = string
}

variable "web_image" {
  description = "nginx + Angular image (ECR URL:tag)"
  type        = string
}

variable "db_address" {
  description = "RDS host name"
  type        = string
}

variable "db_secret_arn" {
  description = "RDS-managed master secret (JSON with username and password)"
  type        = string
}

variable "cursor_secret_arn" {
  description = "Secrets Manager secret with the keyset cursor HMAC key"
  type        = string
}

variable "execution_role_arn" {
  description = "Task execution role (ECR pull, logs, secrets)"
  type        = string
}

variable "log_retention_days" {
  description = "CloudWatch log retention"
  type        = number
  default     = 14
}

#trivy:ignore:AVD-AWS-0034 Container Insights is off to keep the monthly cost low; service and task metrics still go to CloudWatch.
resource "aws_ecs_cluster" "this" {
  name = var.name
  setting {
    name  = "containerInsights"
    value = "disabled"
  }
}

#trivy:ignore:AVD-AWS-0017 CloudWatch's default encryption is used; a customer-managed KMS key adds cost without a control benefit here.
resource "aws_cloudwatch_log_group" "web" {
  name              = "/${var.name}/web"
  retention_in_days = var.log_retention_days
}

data "aws_iam_policy_document" "task_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

# The API needs no AWS permissions at runtime: an empty task role.
resource "aws_iam_role" "task" {
  name               = "${var.name}-web-task"
  assume_role_policy = data.aws_iam_policy_document.task_trust.json
}

locals {
  log = {
    logDriver = "awslogs"
    options = {
      awslogs-group         = aws_cloudwatch_log_group.web.name
      awslogs-region        = var.aws_region
      awslogs-stream-prefix = "web"
    }
  }
}

resource "aws_ecs_task_definition" "web" {
  family                   = "${var.name}-web"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 512
  memory                   = 1024
  execution_role_arn       = var.execution_role_arn
  task_role_arn            = aws_iam_role.task.arn
  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }
  volume { name = "api-tmp" }
  volume { name = "nginx-tmp" }
  volume { name = "nginx-conf" }

  container_definitions = jsonencode([
    {
      name                   = "api"
      image                  = var.api_image
      essential              = true
      readonlyRootFilesystem = true
      portMappings           = [{ containerPort = 8080, protocol = "tcp" }]
      mountPoints            = [{ sourceVolume = "api-tmp", containerPath = "/tmp" }]
      environment = [
        { name = "SPRING_DATASOURCE_URL", value = "jdbc:postgresql://${var.db_address}:5432/secfin?sslmode=require" },
        { name = "SECFIN_TRUSTED_PROXIES", value = "127.0.0.1/32,10.0.0.0/8" },
      ]
      secrets = [
        { name = "SPRING_DATASOURCE_USERNAME", valueFrom = "${var.db_secret_arn}:username::" },
        { name = "SPRING_DATASOURCE_PASSWORD", valueFrom = "${var.db_secret_arn}:password::" },
        { name = "SECFIN_CURSOR_SECRET", valueFrom = var.cursor_secret_arn },
      ]
      healthCheck = {
        command     = ["CMD-SHELL", "bash -c 'exec 3<>/dev/tcp/127.0.0.1/8080 && printf \"GET /actuator/health/readiness HTTP/1.0\\r\\n\\r\\n\" >&3 && grep -q UP <&3'"]
        interval    = 15
        timeout     = 5
        retries     = 5
        startPeriod = 90
      }
      logConfiguration = local.log
    },
    {
      name                   = "nginx"
      image                  = var.web_image
      essential              = true
      readonlyRootFilesystem = true
      portMappings           = [{ containerPort = 8081, protocol = "tcp" }]
      mountPoints = [
        { sourceVolume = "nginx-tmp", containerPath = "/tmp" },
        { sourceVolume = "nginx-conf", containerPath = "/etc/nginx/conf.d" },
      ]
      environment = [
        { name = "NGINX_PORT", value = "8081" },
        { name = "API_UPSTREAM", value = "127.0.0.1:8080" },
        { name = "HSTS_HEADER", value = "max-age=31536000; includeSubDomains" },
      ]
      dependsOn        = [{ containerName = "api", condition = "HEALTHY" }]
      logConfiguration = local.log
    },
  ])
}

resource "aws_ecs_service" "web" {
  name                               = "${var.name}-web"
  cluster                            = aws_ecs_cluster.this.id
  task_definition                    = aws_ecs_task_definition.web.arn
  desired_count                      = 1
  launch_type                        = "FARGATE"
  deployment_minimum_healthy_percent = 100
  deployment_maximum_percent         = 200
  health_check_grace_period_seconds  = 120
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }
  network_configuration {
    subnets          = var.subnet_ids
    security_groups  = [var.security_group_id]
    assign_public_ip = true # no NAT gateway: the public IP is for ECR/Secrets Manager egress only; ingress is ALB-only
  }
  load_balancer {
    target_group_arn = var.target_group_arn
    container_name   = "nginx"
    container_port   = 8081
  }
  lifecycle {
    ignore_changes = [task_definition] # the deploy workflow registers new revisions
  }
}

output "cluster_name" {
  description = "ECS cluster"
  value       = aws_ecs_cluster.this.name
}

output "cluster_arn" {
  description = "ECS cluster ARN"
  value       = aws_ecs_cluster.this.arn
}

output "service_name" {
  description = "Web service"
  value       = aws_ecs_service.web.name
}

output "task_definition_family" {
  description = "Web task definition family"
  value       = aws_ecs_task_definition.web.family
}

output "task_role_arn" {
  description = "Web task role"
  value       = aws_iam_role.task.arn
}
