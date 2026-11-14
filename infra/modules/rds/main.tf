# PostgreSQL 18 on RDS: db.t4g.micro, 20 GB gp3, single-AZ, not publicly accessible, reachable only from the ECS security
# groups, master password managed by RDS in Secrets Manager, 1-day backups, deletion protection off (the app stack can be
# paused with make infra-down).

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

variable "vpc_id" {
  description = "VPC id"
  type        = string
}

variable "subnet_ids" {
  description = "Subnets for the DB subnet group"
  type        = list(string)
}

variable "client_security_group_ids" {
  description = "Security groups allowed to connect on 5432 (web and pipeline tasks)"
  type        = list(string)
}

variable "engine_version" {
  description = "PostgreSQL major version (RDS picks the newest minor)"
  type        = string
  default     = "18"
}

resource "aws_security_group" "db" {
  name        = "${var.name}-db"
  description = "Postgres, only from the ECS tasks"
  vpc_id      = var.vpc_id
}

resource "aws_vpc_security_group_ingress_rule" "from_clients" {
  for_each                     = toset(var.client_security_group_ids)
  security_group_id            = aws_security_group.db.id
  description                  = "Postgres from an ECS task security group"
  referenced_security_group_id = each.value
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}

resource "aws_db_subnet_group" "this" {
  name       = var.name
  subnet_ids = var.subnet_ids
}

resource "aws_db_parameter_group" "this" {
  name   = "${var.name}-pg${var.engine_version}"
  family = "postgres${var.engine_version}"
  parameter {
    name  = "rds.force_ssl"
    value = "1"
  }
  parameter {
    name  = "log_min_duration_statement"
    value = "500"
  }
}

#trivy:ignore:AVD-AWS-0177 Deletion protection is off on purpose: the app stack is destroyed and recreated to save money (data is rebuilt from S3).
#trivy:ignore:AVD-AWS-0176 The API and pipeline use password auth from the RDS-managed secret; IAM auth would need token refresh in both.
#trivy:ignore:AVD-AWS-0077 SPEC 12.4 asks for 1-day backups: the serving data is rebuilt from S3 by the pipeline, so longer retention only adds cost.
#trivy:ignore:AVD-AWS-0133 Performance Insights is not needed for a db.t4g.micro serving a small read workload.
resource "aws_db_instance" "this" {
  identifier                  = var.name
  engine                      = "postgres"
  engine_version              = var.engine_version
  instance_class              = "db.t4g.micro"
  allocated_storage           = 20
  storage_type                = "gp3"
  storage_encrypted           = true
  db_name                     = "secfin"
  username                    = "secfin_admin"
  manage_master_user_password = true
  db_subnet_group_name        = aws_db_subnet_group.this.name
  vpc_security_group_ids      = [aws_security_group.db.id]
  parameter_group_name        = aws_db_parameter_group.this.name
  publicly_accessible         = false
  multi_az                    = false
  backup_retention_period     = 1
  deletion_protection         = false
  skip_final_snapshot         = true
  auto_minor_version_upgrade  = true
  copy_tags_to_snapshot       = true
  apply_immediately           = true
}

output "endpoint" {
  description = "host:port"
  value       = aws_db_instance.this.endpoint
}

output "address" {
  description = "Host name"
  value       = aws_db_instance.this.address
}

output "master_secret_arn" {
  description = "Secrets Manager secret holding the master username and password (managed by RDS)"
  value       = aws_db_instance.this.master_user_secret[0].secret_arn
}

output "username" {
  description = "Master user name"
  value       = aws_db_instance.this.username
}
