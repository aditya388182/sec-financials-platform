variable "aws_region" {
  description = "AWS region (same as the bootstrap stack)"
  type        = string
  default     = "us-east-1"
}

variable "project" {
  description = "Name prefix (same as the bootstrap stack)"
  type        = string
  default     = "secfin"
}

variable "app_host" {
  description = "Public host name of the app, e.g. sec.example.com"
  type        = string
}

variable "data_bucket" {
  description = "Data bucket from the bootstrap stack output data_bucket"
  type        = string
}

variable "image_tag" {
  description = "Image tag (git commit SHA) already pushed to the three ECR repositories"
  type        = string
}

output "alb_dns_name" {
  description = "Point a CNAME (or alias) for app_host at this name"
  value       = module.alb.dns_name
}

output "acm_validation_records" {
  description = "Add these CNAME records at your DNS provider so the certificate can be issued"
  value       = module.alb.acm_validation_records
}

output "ecs_cluster" {
  description = "ECS cluster (GitHub variable for the deploy workflow)"
  value       = module.ecs_web.cluster_name
}

output "ecs_web_service" {
  description = "Web service name"
  value       = module.ecs_web.service_name
}

output "web_task_family" {
  description = "Web task definition family"
  value       = module.ecs_web.task_definition_family
}

output "pipeline_task_family" {
  description = "Pipeline task definition family"
  value       = module.pipeline.task_definition_family
}

output "pipeline_network" {
  description = "Subnets and security group for `aws ecs run-task` of the pipeline (deploy workflow, run once)"
  value = {
    subnets         = module.network.public_subnet_ids
    security_groups = [aws_security_group.pipeline_task.id]
  }
}

output "secrets_to_fill" {
  description = "Secrets Manager entries whose values you set (never in Terraform)"
  value = {
    sec_user_agent = aws_secretsmanager_secret.sec_user_agent.name
    cursor_secret  = aws_secretsmanager_secret.cursor.name
    snowflake_key  = aws_secretsmanager_secret.snowflake_key.name
  }
}
