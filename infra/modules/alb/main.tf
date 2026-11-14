# Internet-facing ALB with an ACM certificate for the app host (DNS validation: the CNAME is an output you add at your
# DNS provider), HTTPS listener, HTTP -> HTTPS redirect, and a target group whose health check is the API's readiness
# through nginx (/readyz).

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
  description = "Public subnets for the ALB"
  type        = list(string)
}

variable "domain_name" {
  description = "App host name, e.g. sec.example.com"
  type        = string
}

variable "target_port" {
  description = "nginx port in the web task"
  type        = number
  default     = 8081
}

resource "aws_security_group" "alb" {
  name        = "${var.name}-alb"
  description = "Public HTTPS (and HTTP for the redirect) to the ALB"
  vpc_id      = var.vpc_id
}

#trivy:ignore:AVD-AWS-0107 The ALB is the public entry point; 80 only redirects to 443.
resource "aws_vpc_security_group_ingress_rule" "https" {
  security_group_id = aws_security_group.alb.id
  description       = "HTTPS from anywhere"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

#trivy:ignore:AVD-AWS-0107 HTTP is accepted only to redirect to HTTPS.
resource "aws_vpc_security_group_ingress_rule" "http" {
  security_group_id = aws_security_group.alb.id
  description       = "HTTP from anywhere (redirected to HTTPS)"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 80
  to_port           = 80
}

resource "aws_vpc_security_group_egress_rule" "to_targets" {
  security_group_id = aws_security_group.alb.id
  description       = "Only to nginx in the web task, inside the VPC"
  cidr_ipv4         = "10.0.0.0/8"
  ip_protocol       = "tcp"
  from_port         = var.target_port
  to_port           = var.target_port
}

#trivy:ignore:AVD-AWS-0053 Public by design: this ALB serves the public web app.
resource "aws_lb" "this" {
  name                       = var.name
  load_balancer_type         = "application"
  internal                   = false
  security_groups            = [aws_security_group.alb.id]
  subnets                    = var.subnet_ids
  drop_invalid_header_fields = true
  enable_deletion_protection = false # the app stack is destroyed and recreated to save money
  idle_timeout               = 60
}

resource "aws_lb_target_group" "web" {
  name        = "${var.name}-web"
  port        = var.target_port
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = var.vpc_id
  health_check {
    path                = "/readyz"
    matcher             = "200"
    interval            = 15
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }
  deregistration_delay = 15
}

resource "aws_acm_certificate" "this" {
  domain_name       = var.domain_name
  validation_method = "DNS"
  lifecycle {
    create_before_destroy = true
  }
}

# Waits until you add the validation CNAME (output acm_validation_records) at your DNS provider.
resource "aws_acm_certificate_validation" "this" {
  certificate_arn         = aws_acm_certificate.this.arn
  validation_record_fqdns = [for o in aws_acm_certificate.this.domain_validation_options : o.resource_record_name]
}

resource "aws_lb_listener" "https" {
  load_balancer_arn = aws_lb.this.arn
  port              = 443
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = aws_acm_certificate_validation.this.certificate_arn
  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.web.arn
  }
}

resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.this.arn
  port              = 80
  protocol          = "HTTP"
  default_action {
    type = "redirect"
    redirect {
      port        = "443"
      protocol    = "HTTPS"
      status_code = "HTTP_301"
    }
  }
}

output "security_group_id" {
  description = "ALB security group"
  value       = aws_security_group.alb.id
}

output "target_group_arn" {
  description = "Target group of the web service"
  value       = aws_lb_target_group.web.arn
}

output "dns_name" {
  description = "ALB DNS name: point a CNAME (or alias) for the app host at it"
  value       = aws_lb.this.dns_name
}

output "acm_validation_records" {
  description = "CNAME record(s) to add at your DNS provider so ACM can issue the certificate"
  value = [for o in aws_acm_certificate.this.domain_validation_options : {
    name  = o.resource_record_name
    type  = o.resource_record_type
    value = o.resource_record_value
  }]
}

output "https_listener_arn" {
  description = "HTTPS listener (the service depends on it)"
  value       = aws_lb_listener.https.arn
}
