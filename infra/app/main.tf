# App stack (SPEC 12.4): network, ALB + ACM, ECS web service (nginx + API), RDS PostgreSQL, the daily pipeline schedule,
# Secrets Manager entries (values set by you, never here) and CloudWatch logs. State lives in the bootstrap bucket.
# `make infra-up` / `make infra-down` apply or destroy only this stack.

terraform {
  required_version = "= 1.17.1"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.71.0"
    }
  }
  # Partial configuration: `terraform init -backend-config=backend.hcl` (see backend.hcl.example).
  backend "s3" {}
}

provider "aws" {
  region = var.aws_region
  default_tags {
    tags = { Project = var.project, Stack = "app", ManagedBy = "terraform" }
  }
}

locals {
  name     = var.project
  registry = "${data.aws_caller_identity.current.account_id}.dkr.ecr.${var.aws_region}.amazonaws.com"
}

data "aws_caller_identity" "current" {}

module "network" {
  source = "../modules/network"
  name   = local.name
}

# ---------------------------------------------------------------- task security groups (shared by ECS and RDS)
resource "aws_security_group" "web_task" {
  name        = "${local.name}-web-task"
  description = "Web task: nginx only from the ALB"
  vpc_id      = module.network.vpc_id
}

resource "aws_vpc_security_group_ingress_rule" "web_from_alb" {
  security_group_id            = aws_security_group.web_task.id
  description                  = "nginx from the ALB only"
  referenced_security_group_id = module.alb.security_group_id
  ip_protocol                  = "tcp"
  from_port                    = 8081
  to_port                      = 8081
}

#trivy:ignore:AVD-AWS-0104 No NAT gateway: the task reaches ECR, Secrets Manager and CloudWatch over its public IP (HTTPS).
resource "aws_vpc_security_group_egress_rule" "web_https_out" {
  security_group_id = aws_security_group.web_task.id
  description       = "HTTPS to AWS APIs (ECR, Secrets Manager, CloudWatch)"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

resource "aws_vpc_security_group_egress_rule" "web_to_db" {
  security_group_id = aws_security_group.web_task.id
  description       = "Postgres inside the VPC"
  cidr_ipv4         = "10.40.0.0/16"
  ip_protocol       = "tcp"
  from_port         = 5432
  to_port           = 5432
}

resource "aws_security_group" "pipeline_task" {
  name        = "${local.name}-pipeline-task"
  description = "Pipeline task: no ingress"
  vpc_id      = module.network.vpc_id
}

#trivy:ignore:AVD-AWS-0104 The pipeline calls SEC EDGAR, S3, ECR and Secrets Manager over HTTPS; no NAT gateway.
resource "aws_vpc_security_group_egress_rule" "pipeline_https_out" {
  security_group_id = aws_security_group.pipeline_task.id
  description       = "HTTPS to SEC and AWS APIs"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

resource "aws_vpc_security_group_egress_rule" "pipeline_to_db" {
  security_group_id = aws_security_group.pipeline_task.id
  description       = "Postgres inside the VPC"
  cidr_ipv4         = "10.40.0.0/16"
  ip_protocol       = "tcp"
  from_port         = 5432
  to_port           = 5432
}

module "alb" {
  source      = "../modules/alb"
  name        = local.name
  vpc_id      = module.network.vpc_id
  subnet_ids  = module.network.public_subnet_ids
  domain_name = var.app_host
}

module "rds" {
  source                    = "../modules/rds"
  name                      = local.name
  vpc_id                    = module.network.vpc_id
  subnet_ids                = module.network.public_subnet_ids
  client_security_group_ids = [aws_security_group.web_task.id, aws_security_group.pipeline_task.id]
}

# ---------------------------------------------------------------- secrets (values are set by you: see BLOCKERS.md)
#trivy:ignore:AVD-AWS-0098 The AWS-managed key is used; a customer-managed KMS key adds cost without a control benefit here.
resource "aws_secretsmanager_secret" "sec_user_agent" {
  name                    = "${local.name}/sec-user-agent"
  description             = "SEC_USER_AGENT: 'Name email' sent to SEC EDGAR"
  recovery_window_in_days = 0
}

#trivy:ignore:AVD-AWS-0098 The AWS-managed key is used; a customer-managed KMS key adds cost without a control benefit here.
resource "aws_secretsmanager_secret" "cursor" {
  name                    = "${local.name}/cursor-secret"
  description             = "HMAC key for keyset cursors (any long random string)"
  recovery_window_in_days = 0
}

#trivy:ignore:AVD-AWS-0098 The AWS-managed key is used; a customer-managed KMS key adds cost without a control benefit here.
resource "aws_secretsmanager_secret" "snowflake_key" {
  name                    = "${local.name}/snowflake-private-key"
  description             = "Snowflake service user's private key (PEM), Phase 7a"
  recovery_window_in_days = 0
}

# ---------------------------------------------------------------- shared task execution role
data "aws_iam_policy_document" "ecs_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "execution" {
  name               = "${local.name}-ecs-execution"
  assume_role_policy = data.aws_iam_policy_document.ecs_trust.json
}

resource "aws_iam_role_policy_attachment" "execution_managed" {
  role       = aws_iam_role.execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

data "aws_iam_policy_document" "execution_secrets" {
  statement {
    sid     = "ReadOnlyOurSecrets"
    actions = ["secretsmanager:GetSecretValue"]
    resources = [module.rds.master_secret_arn, aws_secretsmanager_secret.sec_user_agent.arn,
    aws_secretsmanager_secret.cursor.arn, aws_secretsmanager_secret.snowflake_key.arn]
  }
}

resource "aws_iam_role_policy" "execution_secrets" {
  name   = "read-secrets"
  role   = aws_iam_role.execution.id
  policy = data.aws_iam_policy_document.execution_secrets.json
}

module "ecs_web" {
  source             = "../modules/ecs_web"
  name               = local.name
  aws_region         = var.aws_region
  subnet_ids         = module.network.public_subnet_ids
  security_group_id  = aws_security_group.web_task.id
  target_group_arn   = module.alb.target_group_arn
  api_image          = "${local.registry}/${var.project}/api:${var.image_tag}"
  web_image          = "${local.registry}/${var.project}/web:${var.image_tag}"
  db_address         = module.rds.address
  db_secret_arn      = module.rds.master_secret_arn
  cursor_secret_arn  = aws_secretsmanager_secret.cursor.arn
  execution_role_arn = aws_iam_role.execution.arn
  depends_on         = [module.alb]
}

module "pipeline" {
  source                    = "../modules/pipeline_schedule"
  name                      = local.name
  aws_region                = var.aws_region
  cluster_arn               = module.ecs_web.cluster_arn
  subnet_ids                = module.network.public_subnet_ids
  security_group_id         = aws_security_group.pipeline_task.id
  pipeline_image            = "${local.registry}/${var.project}/pipeline:${var.image_tag}"
  data_bucket               = var.data_bucket
  db_address                = module.rds.address
  db_secret_arn             = module.rds.master_secret_arn
  sec_user_agent_secret_arn = aws_secretsmanager_secret.sec_user_agent.arn
  execution_role_arn        = aws_iam_role.execution.arn
}
