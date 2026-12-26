terraform {
  required_version = ">= 1.10"

  # Remote state (S3 native locking). The bucket is created outside Terraform (it must exist first):
  # see docs/aws-lab-change-record.md. State holds resource IDs, not secret values.
  backend "s3" {
    bucket       = "viharbot-terraform-state-012079073600-usw2"
    key          = "litellm-gateway/terraform.tfstate"
    region       = "us-west-2"
    encrypt      = true
    use_lockfile = true
  }

  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 5.0" }
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = {
      project     = "viharbot"
      component   = "litellm-gateway"
      environment = "shared"
      owner       = "vchokshi"
      managed-by  = "human-supervised"
    }
  }
}

data "aws_availability_zones" "az" { state = "available" }

locals {
  azs  = slice(data.aws_availability_zones.az.names, 0, 2)
  name = "viharbot-litellm"

  # With provider_keys_stored = false the container starts with no models and no provider secrets (plumbing test).
  config_file = var.provider_keys_stored ? "config.yaml" : "config.plumbing.yaml"
  provider_secrets = var.provider_keys_stored ? [
    { name = "OPENAI_API_KEY", valueFrom = aws_secretsmanager_secret.openai.arn },
    { name = "GEMINI_API_KEY", valueFrom = aws_secretsmanager_secret.gemini.arn },
  ] : []
}

# ---------- network: the account's default VPC (an organization policy denies creating internet gateways) ----------
# The ALB and the tasks use the default VPC's existing public subnets. The database gets two new private
# subnets in the same VPC, on a route table with no internet route.
data "aws_vpc" "default" { default = true }

data "aws_subnet" "public" {
  count             = 2
  vpc_id            = data.aws_vpc.default.id
  availability_zone = local.azs[count.index]
  default_for_az    = true
}

resource "aws_subnet" "private" {
  count             = 2
  vpc_id            = data.aws_vpc.default.id
  cidr_block        = "172.31.${200 + count.index}.0/24"
  availability_zone = local.azs[count.index]
  tags              = { Name = "${local.name}-private-${count.index}" }
}

resource "aws_route_table" "private" {
  vpc_id = data.aws_vpc.default.id
  tags   = { Name = "${local.name}-private" }
}

resource "aws_route_table_association" "private" {
  count          = 2
  subnet_id      = aws_subnet.private[count.index].id
  route_table_id = aws_route_table.private.id
}

# ---------- security groups ----------
resource "aws_security_group" "alb" {
  name_prefix = "${local.name}-alb-"
  vpc_id      = data.aws_vpc.default.id
  description = "Public HTTPS and HTTP-redirect for the LiteLLM gateway"
  ingress {
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
  ingress {
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
  egress {
    from_port   = 4000
    to_port     = 4000
    protocol    = "tcp"
    cidr_blocks = [data.aws_vpc.default.cidr_block]
  }
  lifecycle { create_before_destroy = true }
}

resource "aws_security_group" "task" {
  name_prefix = "${local.name}-task-"
  vpc_id      = data.aws_vpc.default.id
  description = "LiteLLM tasks: inbound only from the ALB; outbound to providers, ECR/ghcr, Secrets Manager, database"
  ingress {
    from_port       = 4000
    to_port         = 4000
    protocol        = "tcp"
    security_groups = [aws_security_group.alb.id]
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
  lifecycle { create_before_destroy = true }
}

resource "aws_security_group" "db" {
  name_prefix = "${local.name}-db-"
  vpc_id      = data.aws_vpc.default.id
  description = "PostgreSQL, reachable only from the LiteLLM tasks"
  ingress {
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.task.id]
  }
  lifecycle { create_before_destroy = true }
}

# ---------- database (password is generated and held by RDS in Secrets Manager, never in state output) ----------
# A new name, because the old group is in the previous (now removed) VPC and a group cannot change VPC.
resource "aws_db_subnet_group" "main" {
  name       = "${local.name}-default-vpc"
  subnet_ids = aws_subnet.private[*].id
  lifecycle { create_before_destroy = true }
}

resource "aws_db_instance" "main" {
  identifier                   = local.name
  engine                       = "postgres"
  engine_version               = "16"
  instance_class               = "db.t4g.micro"
  allocated_storage            = 20
  storage_type                 = "gp3"
  storage_encrypted            = true
  db_name                      = "litellm"
  username                     = "litellm"
  manage_master_user_password  = true
  db_subnet_group_name         = aws_db_subnet_group.main.name
  vpc_security_group_ids       = [aws_security_group.db.id]
  publicly_accessible          = false
  backup_retention_period      = 7
  deletion_protection          = true
  skip_final_snapshot          = false
  final_snapshot_identifier    = "${local.name}-final"
  auto_minor_version_upgrade   = true
  performance_insights_enabled = false
  apply_immediately            = true # needed to move the instance to the new subnet group now (empty database; brief downtime is fine)
}

# ---------- secrets: containers only. The founder stores the values (see README); none is in code or state ----------
resource "aws_secretsmanager_secret" "master_key" {
  name                    = "viharbot/litellm/master-key"
  description             = "LiteLLM master key; must start with sk-"
  recovery_window_in_days = 30
}

resource "aws_secretsmanager_secret" "openai" {
  name                    = "viharbot/litellm/openai-api-key"
  recovery_window_in_days = 30
}

resource "aws_secretsmanager_secret" "gemini" {
  name                    = "viharbot/litellm/gemini-api-key"
  recovery_window_in_days = 30
}

# ---------- logs and execution role ----------
resource "aws_cloudwatch_log_group" "litellm" {
  name              = "/ecs/${local.name}"
  retention_in_days = 30
}

data "aws_iam_policy_document" "ecs_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "execution" {
  name               = "${local.name}-execution"
  assume_role_policy = data.aws_iam_policy_document.ecs_assume.json
}

resource "aws_iam_role_policy_attachment" "execution_managed" {
  role       = aws_iam_role.execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

data "aws_iam_policy_document" "execution_secrets" {
  statement {
    actions = ["secretsmanager:GetSecretValue"]
    resources = [
      aws_secretsmanager_secret.master_key.arn,
      aws_secretsmanager_secret.openai.arn,
      aws_secretsmanager_secret.gemini.arn,
      aws_db_instance.main.master_user_secret[0].secret_arn,
    ]
  }
}

resource "aws_iam_role_policy" "execution_secrets" {
  name   = "read-litellm-secrets-only"
  role   = aws_iam_role.execution.id
  policy = data.aws_iam_policy_document.execution_secrets.json
}

# ---------- certificate (validated through a DNS record created in DigitalOcean; see README) ----------
resource "aws_acm_certificate" "litellm" {
  domain_name       = var.domain_name
  validation_method = "DNS"
  lifecycle { create_before_destroy = true }
}

resource "aws_acm_certificate_validation" "litellm" {
  certificate_arn = aws_acm_certificate.litellm.arn
}

# ---------- load balancer ----------
resource "aws_lb" "main" {
  name                       = local.name
  load_balancer_type         = "application"
  security_groups            = [aws_security_group.alb.id]
  subnets                    = data.aws_subnet.public[*].id
  idle_timeout               = 300
  drop_invalid_header_fields = true
}

resource "aws_lb_target_group" "litellm" {
  name        = local.name
  port        = 4000
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = data.aws_vpc.default.id
  health_check {
    path                = "/health/liveliness"
    healthy_threshold   = 2
    unhealthy_threshold = 3
    interval            = 30
    timeout             = 10
  }
}

resource "aws_lb_listener" "https" {
  load_balancer_arn = aws_lb.main.arn
  port              = 443
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = aws_acm_certificate_validation.litellm.certificate_arn
  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.litellm.arn
  }
}

resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.main.arn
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

# ---------- ECS ----------
resource "aws_ecs_cluster" "main" {
  name = local.name
}

resource "aws_ecs_task_definition" "litellm" {
  family                   = local.name
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 1024
  memory                   = 2048
  execution_role_arn       = aws_iam_role.execution.arn
  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }
  container_definitions = jsonencode([{
    name         = "litellm"
    image        = var.litellm_image
    essential    = true
    portMappings = [{ containerPort = 4000, protocol = "tcp" }]
    # The upstream image is used unmodified. The (non-secret) config.yaml from this repository is
    # written to /tmp at start-up, so the config lives in git without building a custom image.
    entryPoint = ["/bin/sh", "-c"]
    command    = ["printf '%s' \"$LITELLM_CONFIG_YAML\" > /tmp/config.yaml && exec litellm --config /tmp/config.yaml --port 4000"]
    environment = [
      { name = "LITELLM_CONFIG_YAML", value = file("${path.module}/${local.config_file}") },
      { name = "DATABASE_HOST", value = "${aws_db_instance.main.address}:5432" },
      { name = "DATABASE_USERNAME", value = "litellm" },
      { name = "DATABASE_NAME", value = "litellm" },
    ]
    secrets = concat([
      { name = "LITELLM_MASTER_KEY", valueFrom = aws_secretsmanager_secret.master_key.arn },
      { name = "DATABASE_PASSWORD", valueFrom = "${aws_db_instance.main.master_user_secret[0].secret_arn}:password::" },
    ], local.provider_secrets)
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.litellm.name
        awslogs-region        = var.region
        awslogs-stream-prefix = "litellm"
      }
    }
  }])
}

resource "aws_ecs_service" "litellm" {
  name                              = local.name
  cluster                           = aws_ecs_cluster.main.id
  task_definition                   = aws_ecs_task_definition.litellm.arn
  desired_count                     = var.desired_count
  launch_type                       = "FARGATE"
  health_check_grace_period_seconds = 180
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }
  network_configuration {
    subnets          = data.aws_subnet.public[*].id
    security_groups  = [aws_security_group.task.id]
    assign_public_ip = true
  }
  load_balancer {
    target_group_arn = aws_lb_target_group.litellm.arn
    container_name   = "litellm"
    container_port   = 4000
  }
  depends_on = [aws_lb_listener.https]
}
