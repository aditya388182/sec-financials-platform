# The daily pipeline: an ECS task definition for the Airflow image (1 vCPU / 2 GB) that runs run_once.sh (one DAG run,
# then exit), and an EventBridge Scheduler schedule that starts it at 06:00 UTC. Costs minutes per day instead of a 24/7
# Airflow cluster (SPEC 3).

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
  description = "Region"
  type        = string
}

variable "cluster_arn" {
  description = "ECS cluster ARN"
  type        = string
}

variable "subnet_ids" {
  description = "Subnets for the task"
  type        = list(string)
}

variable "security_group_id" {
  description = "Pipeline task security group (egress only)"
  type        = string
}

variable "pipeline_image" {
  description = "Pipeline (Airflow) image (ECR URL:tag)"
  type        = string
}

variable "data_bucket" {
  description = "Data bucket name"
  type        = string
}

variable "db_address" {
  description = "RDS host"
  type        = string
}

variable "db_secret_arn" {
  description = "RDS-managed master secret"
  type        = string
}

variable "sec_user_agent_secret_arn" {
  description = "Secret holding SEC_USER_AGENT"
  type        = string
}

variable "execution_role_arn" {
  description = "Task execution role"
  type        = string
}

variable "schedule_expression" {
  description = "When the pipeline runs (UTC)"
  type        = string
  default     = "cron(0 6 * * ? *)"
}

variable "log_retention_days" {
  description = "CloudWatch log retention"
  type        = number
  default     = 14
}

#trivy:ignore:AVD-AWS-0017 CloudWatch's default encryption is used; a customer-managed KMS key adds cost without a control benefit here.
resource "aws_cloudwatch_log_group" "pipeline" {
  name              = "/${var.name}/pipeline"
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

resource "aws_iam_role" "task" {
  name               = "${var.name}-pipeline-task"
  assume_role_policy = data.aws_iam_policy_document.task_trust.json
}

# S3 read/write on the data bucket prefixes the pipeline owns, nothing else.
data "aws_iam_policy_document" "task" {
  statement {
    sid       = "ListOwnPrefixes"
    actions   = ["s3:ListBucket"]
    resources = ["arn:aws:s3:::${var.data_bucket}"]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["raw/*", "parquet/*", "manifests/*"]
    }
  }
  statement {
    sid       = "ReadWriteOwnPrefixes"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = ["arn:aws:s3:::${var.data_bucket}/raw/*", "arn:aws:s3:::${var.data_bucket}/parquet/*", "arn:aws:s3:::${var.data_bucket}/manifests/*"]
  }
}

resource "aws_iam_role_policy" "task" {
  name   = "data-bucket"
  role   = aws_iam_role.task.id
  policy = data.aws_iam_policy_document.task.json
}

resource "aws_ecs_task_definition" "pipeline" {
  family                   = "${var.name}-pipeline"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 1024
  memory                   = 2048
  execution_role_arn       = var.execution_role_arn
  task_role_arn            = aws_iam_role.task.arn
  ephemeral_storage {
    size_in_gib = 30
  }
  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }
  container_definitions = jsonencode([{
    name      = "pipeline"
    image     = var.pipeline_image
    essential = true
    command   = ["bash", "/opt/secfin/run_once.sh"]
    environment = [
      { name = "WAREHOUSE", value = "duckdb" },
      { name = "LOAD_MODE", value = "rebuild" }, # the DuckDB file is rebuilt from all Parquet in S3 each run
      { name = "DATA_BUCKET", value = var.data_bucket },
      { name = "AWS_REGION", value = var.aws_region },
      { name = "PGHOST", value = var.db_address },
      { name = "PGSSLMODE", value = "require" },
      { name = "SECFIN_DAG_SCHEDULE", value = "none" },
    ]
    secrets = [
      { name = "PGUSER", valueFrom = "${var.db_secret_arn}:username::" },
      { name = "PGPASSWORD", valueFrom = "${var.db_secret_arn}:password::" },
      { name = "SEC_USER_AGENT", valueFrom = var.sec_user_agent_secret_arn },
    ]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.pipeline.name
        awslogs-region        = var.aws_region
        awslogs-stream-prefix = "pipeline"
      }
    }
  }])
}

# ---------------------------------------------------------------- EventBridge Scheduler
data "aws_iam_policy_document" "scheduler_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "scheduler" {
  name               = "${var.name}-pipeline-scheduler"
  assume_role_policy = data.aws_iam_policy_document.scheduler_trust.json
}

data "aws_iam_policy_document" "scheduler" {
  statement {
    actions   = ["ecs:RunTask"]
    resources = ["arn:aws:ecs:${var.aws_region}:*:task-definition/${aws_ecs_task_definition.pipeline.family}:*"]
    condition {
      test     = "ArnLike"
      variable = "ecs:cluster"
      values   = [var.cluster_arn]
    }
  }
  statement {
    actions   = ["iam:PassRole"]
    resources = [var.execution_role_arn, aws_iam_role.task.arn]
    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role_policy" "scheduler" {
  name   = "run-pipeline"
  role   = aws_iam_role.scheduler.id
  policy = data.aws_iam_policy_document.scheduler.json
}

resource "aws_scheduler_schedule" "daily" {
  name                         = "${var.name}-pipeline-daily"
  schedule_expression          = var.schedule_expression
  schedule_expression_timezone = "UTC"
  flexible_time_window {
    mode = "OFF"
  }
  target {
    arn      = var.cluster_arn
    role_arn = aws_iam_role.scheduler.arn
    ecs_parameters {
      task_definition_arn = trimsuffix(aws_ecs_task_definition.pipeline.arn, ":${aws_ecs_task_definition.pipeline.revision}")
      launch_type         = "FARGATE"
      task_count          = 1
      network_configuration {
        subnets          = var.subnet_ids
        security_groups  = [var.security_group_id]
        assign_public_ip = true
      }
    }
    retry_policy {
      maximum_retry_attempts = 0 # retries happen inside the DAG; a failed run is retried by the next day's run
    }
  }
}

output "task_definition_family" {
  description = "Pipeline task definition family (deploy workflow, run once)"
  value       = aws_ecs_task_definition.pipeline.family
}

output "task_role_arn" {
  description = "Pipeline task role"
  value       = aws_iam_role.task.arn
}
