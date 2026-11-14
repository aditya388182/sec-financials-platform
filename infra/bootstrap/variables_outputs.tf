variable "aws_region" {
  description = "AWS region for every resource"
  type        = string
  default     = "us-east-1"
}

variable "project" {
  description = "Name prefix for resources"
  type        = string
  default     = "secfin"
}

variable "github_owner" {
  description = "GitHub user or organization that owns the repository (the OIDC trust is limited to it)"
  type        = string
}

variable "github_repo" {
  description = "Repository name"
  type        = string
  default     = "sec-financials-platform"
}

variable "budget_email" {
  description = "Where AWS Budgets sends the 80% actual and 100% forecast alerts"
  type        = string
}

variable "monthly_budget_usd" {
  description = "Monthly cost budget in USD"
  type        = number
  default     = 75
}

output "state_bucket" {
  description = "Terraform state bucket (use it in infra/app/backend.hcl)"
  value       = aws_s3_bucket.b["state"].id
}

output "data_bucket" {
  description = "Data bucket (raw/, parquet/, manifests/)"
  value       = aws_s3_bucket.b["data"].id
}

output "ecr_repositories" {
  description = "ECR repository URLs by image"
  value       = { for k, r in aws_ecr_repository.repo : k => r.repository_url }
}

output "deploy_role_arn" {
  description = "Role the GitHub deploy workflow assumes with OIDC (repository variable AWS_DEPLOY_ROLE_ARN)"
  value       = aws_iam_role.deploy.arn
}
