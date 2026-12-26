terraform {
  required_version = ">= 1.10"

  # Remote state in the same bucket as the gateway (created outside Terraform; see docs/aws-lab-change-record.md).
  backend "s3" {
    bucket       = "viharbot-terraform-state-012079073600-usw2"
    key          = "omd/terraform.tfstate"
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
      component   = "openmetadata"
      environment = "lab"
      owner       = "vchokshi"
      managed-by  = "human-supervised"
    }
  }
}

data "aws_availability_zones" "az" { state = "available" }

locals {
  azs  = slice(data.aws_availability_zones.az.names, 0, 2)
  name = "viharbot-omd"
}

# ---------- network: the account's default VPC (an organization policy denies creating internet gateways) ----------
# The ALB and the tasks use the default VPC's existing public subnets. The database and search get two new
# private subnets in the same VPC, on a route table with no internet route. CIDRs avoid the gateway's 200/201.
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
  cidr_block        = "172.31.${210 + count.index}.0/24"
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
  description = "HTTPS (and HTTP redirect) for OpenMetadata, from allowed_cidrs only"
  ingress {
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = var.allowed_cidrs
  }
  ingress {
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = var.allowed_cidrs
  }
  egress {
    from_port   = 8585
    to_port     = 8585
    protocol    = "tcp"
    cidr_blocks = [data.aws_vpc.default.cidr_block]
  }
  lifecycle { create_before_destroy = true }
}

resource "aws_security_group" "task" {
  name_prefix = "${local.name}-task-"
  vpc_id      = data.aws_vpc.default.id
  description = "OpenMetadata tasks: inbound only from the ALB; outbound for image pull, Secrets Manager, database, search"
  ingress {
    from_port       = 8585
    to_port         = 8585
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
  description = "PostgreSQL, reachable only from the OpenMetadata tasks"
  ingress {
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.task.id]
  }
  lifecycle { create_before_destroy = true }
}

resource "aws_security_group" "search" {
  name_prefix = "${local.name}-search-"
  vpc_id      = data.aws_vpc.default.id
  description = "OpenSearch HTTPS, reachable only from the OpenMetadata tasks"
  ingress {
    from_port       = 443
    to_port         = 443
    protocol        = "tcp"
    security_groups = [aws_security_group.task.id]
  }
  lifecycle { create_before_destroy = true }
}

# ---------- database (password generated and held by RDS in Secrets Manager; never in code or outputs) ----------
resource "aws_db_subnet_group" "main" {
  name       = local.name
  subnet_ids = aws_subnet.private[*].id
}

resource "aws_db_instance" "main" {
  identifier                   = local.name
  engine                       = "postgres"
  engine_version               = "16"
  instance_class               = var.db_instance_class
  allocated_storage            = 30
  storage_type                 = "gp3"
  storage_encrypted            = true
  db_name                      = "openmetadata_db"
  username                     = "openmetadata"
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
  apply_immediately            = false
}

# ---------- search: OpenSearch in the private subnets, one node (lab scale), encrypted ----------
resource "aws_iam_service_linked_role" "opensearch" {
  count            = var.create_opensearch_service_linked_role ? 1 : 0
  aws_service_name = "es.amazonaws.com"
}

resource "aws_opensearch_domain" "main" {
  domain_name    = local.name
  engine_version = "OpenSearch_2.17"

  cluster_config {
    instance_type  = var.search_instance_type
    instance_count = 1
  }
  ebs_options {
    ebs_enabled = true
    volume_type = "gp3"
    volume_size = 30
  }
  vpc_options {
    subnet_ids         = [aws_subnet.private[0].id]
    security_group_ids = [aws_security_group.search.id]
  }
  encrypt_at_rest { enabled = true }
  node_to_node_encryption { enabled = true }
  domain_endpoint_options {
    enforce_https       = true
    tls_security_policy = "Policy-Min-TLS-1-2-2019-07"
  }
  # No fine-grained access control: the domain is in private subnets and its security group admits only
  # the OpenMetadata tasks, which is the access boundary. Documented in docs/openmetadata.md.
  access_policies = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { AWS = "*" }
      Action    = "es:*"
      Resource  = "arn:aws:es:${var.region}:${data.aws_caller_identity.current.account_id}:domain/${local.name}/*"
    }]
  })
  depends_on = [aws_iam_service_linked_role.opensearch]
}

data "aws_caller_identity" "current" {}

# ---------- Airflow (OpenMetadata ingestion) ----------
# Runs as a second container in the server's task, so the server reaches it on localhost:8080. Port 8080 is not
# exposed by the load balancer or the task security group. Pipeline definitions are kept on EFS so they survive
# task restarts. Airflow gets its own small database instance (the server's database cannot be extended from
# Terraform without a connection into the private subnet).
resource "aws_db_instance" "airflow" {
  identifier                  = "${local.name}-airflow"
  engine                      = "postgres"
  engine_version              = "16"
  instance_class              = "db.t4g.micro"
  allocated_storage           = 20
  storage_type                = "gp3"
  storage_encrypted           = true
  db_name                     = "airflow_db"
  username                    = "airflow"
  manage_master_user_password = true
  db_subnet_group_name        = aws_db_subnet_group.main.name
  vpc_security_group_ids      = [aws_security_group.db.id]
  publicly_accessible         = false
  backup_retention_period     = 7
  deletion_protection         = true
  skip_final_snapshot         = false
  final_snapshot_identifier   = "${local.name}-airflow-final"
  auto_minor_version_upgrade  = true
  apply_immediately           = false
}

resource "aws_security_group" "efs" {
  name_prefix = "${local.name}-efs-"
  vpc_id      = data.aws_vpc.default.id
  description = "EFS for Airflow pipeline definitions, reachable only from the OpenMetadata tasks"
  ingress {
    from_port       = 2049
    to_port         = 2049
    protocol        = "tcp"
    security_groups = [aws_security_group.task.id]
  }
  lifecycle { create_before_destroy = true }
}

resource "aws_efs_file_system" "airflow" {
  encrypted = true
  tags      = { Name = "${local.name}-airflow" }
}

resource "aws_efs_mount_target" "airflow" {
  count           = 2
  file_system_id  = aws_efs_file_system.airflow.id
  subnet_id       = aws_subnet.private[count.index].id
  security_groups = [aws_security_group.efs.id]
}

resource "aws_efs_access_point" "airflow" {
  for_each       = toset(["dag_generated_configs", "dags"])
  file_system_id = aws_efs_file_system.airflow.id
  posix_user {
    uid = 50000
    gid = 0
  }
  root_directory {
    path = "/${each.key}"
    creation_info {
      owner_uid   = 50000
      owner_gid   = 0
      permissions = "0755"
    }
  }
}

# Task role: what the running containers may do. Distinct from the execution role, which only starts the task.
resource "aws_iam_role" "task" {
  name               = "${local.name}-task"
  assume_role_policy = data.aws_iam_policy_document.ecs_assume.json
}

data "aws_iam_policy_document" "task" {
  statement {
    actions   = ["elasticfilesystem:ClientMount", "elasticfilesystem:ClientWrite"]
    resources = [aws_efs_file_system.airflow.arn]
  }
  dynamic "statement" {
    for_each = length(var.s3_read_bucket_arns) > 0 ? [1] : []
    content {
      actions   = ["s3:ListBucket", "s3:GetBucketLocation"]
      resources = var.s3_read_bucket_arns
    }
  }
  dynamic "statement" {
    for_each = var.s3_catalog_all_buckets ? [1] : []
    content {
      actions   = ["s3:ListAllMyBuckets", "cloudwatch:GetMetricData"]
      resources = ["*"]
    }
  }
  dynamic "statement" {
    for_each = var.s3_catalog_all_buckets ? [1] : []
    content {
      actions   = ["s3:ListBucket", "s3:GetBucketLocation"]
      resources = ["arn:aws:s3:::*"]
    }
  }
  dynamic "statement" {
    for_each = length(var.s3_read_bucket_arns) > 0 ? [1] : []
    content {
      actions   = ["s3:GetObject"]
      resources = [for b in var.s3_read_bucket_arns : "${b}/*"]
    }
  }
}

resource "aws_iam_role_policy" "task" {
  name   = "airflow-efs-and-s3-read"
  role   = aws_iam_role.task.id
  policy = data.aws_iam_policy_document.task.json
}

# ---------- logs and execution role ----------
resource "aws_cloudwatch_log_group" "omd" {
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
    actions   = ["secretsmanager:GetSecretValue"]
    resources = [aws_db_instance.main.master_user_secret[0].secret_arn, aws_db_instance.airflow.master_user_secret[0].secret_arn]
  }
}

resource "aws_iam_role_policy" "execution_secrets" {
  name   = "read-omd-db-secret-only"
  role   = aws_iam_role.execution.id
  policy = data.aws_iam_policy_document.execution_secrets.json
}

# ---------- certificate (validated through a DNS record created in DigitalOcean; see docs/openmetadata.md) ----------
resource "aws_acm_certificate" "omd" {
  domain_name       = var.domain_name
  validation_method = "DNS"
  lifecycle { create_before_destroy = true }
}

resource "aws_acm_certificate_validation" "omd" {
  certificate_arn = aws_acm_certificate.omd.arn
}

# ---------- load balancer ----------
resource "aws_lb" "main" {
  name                       = local.name
  load_balancer_type         = "application"
  security_groups            = [aws_security_group.alb.id]
  subnets                    = data.aws_subnet.public[*].id
  idle_timeout               = 120
  drop_invalid_header_fields = true
}

resource "aws_lb_target_group" "omd" {
  name        = local.name
  port        = 8585
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = data.aws_vpc.default.id
  health_check {
    path                = "/api/v1/system/version"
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
  certificate_arn   = aws_acm_certificate_validation.omd.certificate_arn
  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.omd.arn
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

locals {
  omd_env = [
    { name = "SERVER_HOST_API_URL", value = "http://localhost:8585/api" },
    { name = "PIPELINE_SERVICE_CLIENT_ENDPOINT", value = "http://localhost:8080" },
    { name = "OPENMETADATA_HEAP_OPTS", value = "-Xmx3G -Xms3G" },
    { name = "DB_DRIVER_CLASS", value = "org.postgresql.Driver" },
    { name = "DB_SCHEME", value = "postgresql" },
    { name = "DB_HOST", value = aws_db_instance.main.address },
    { name = "DB_PORT", value = "5432" },
    { name = "OM_DATABASE", value = "openmetadata_db" },
    { name = "DB_USER", value = "openmetadata" },
    { name = "DB_PARAMS", value = "sslmode=require" },
    { name = "SEARCH_TYPE", value = "opensearch" },
    { name = "ELASTICSEARCH_HOST", value = aws_opensearch_domain.main.endpoint },
    { name = "ELASTICSEARCH_PORT", value = "443" },
    { name = "ELASTICSEARCH_SCHEME", value = "https" },
  ]
  omd_secrets = [
    { name = "DB_USER_PASSWORD", valueFrom = "${aws_db_instance.main.master_user_secret[0].secret_arn}:password::" },
  ]
  omd_logs = {
    logDriver = "awslogs"
    options = {
      awslogs-group         = aws_cloudwatch_log_group.omd.name
      awslogs-region        = var.region
      awslogs-stream-prefix = "omd"
    }
  }
}

resource "aws_ecs_task_definition" "omd" {
  family                   = local.name
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 4096
  memory                   = 12288
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.task.arn

  dynamic "volume" {
    for_each = aws_efs_access_point.airflow
    content {
      name = volume.key
      efs_volume_configuration {
        file_system_id     = aws_efs_file_system.airflow.id
        transit_encryption = "ENABLED"
        authorization_config {
          access_point_id = volume.value.id
          iam             = "ENABLED"
        }
      }
    }
  }
  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }
  container_definitions = jsonencode([
    {
      # One-shot schema migration and search-index setup, as the upstream docker-compose does.
      # The server container starts only after this exits 0.
      name             = "migrate"
      image            = var.omd_image
      essential        = false
      entryPoint       = ["/bin/bash", "-c"]
      command          = ["./bootstrap/openmetadata-ops.sh migrate"]
      environment      = local.omd_env
      secrets          = local.omd_secrets
      logConfiguration = local.omd_logs
    },
    {
      name       = "ingestion"
      image      = var.ingestion_image
      essential  = false
      entryPoint = ["/bin/bash"]
      command    = ["/opt/airflow/ingestion_dependency.sh"]
      mountPoints = [
        { sourceVolume = "dag_generated_configs", containerPath = "/opt/airflow/dag_generated_configs" },
        { sourceVolume = "dags", containerPath = "/opt/airflow/dags" },
      ]
      environment = [
        { name = "AIRFLOW__API__AUTH_BACKENDS", value = "airflow.api.auth.backend.basic_auth,airflow.api.auth.backend.session" },
        { name = "AIRFLOW__CORE__EXECUTOR", value = "LocalExecutor" },
        { name = "AIRFLOW__OPENMETADATA_AIRFLOW_APIS__DAG_GENERATED_CONFIGS", value = "/opt/airflow/dag_generated_configs" },
        { name = "DB_SCHEME", value = "postgresql+psycopg2" },
        { name = "DB_HOST", value = aws_db_instance.airflow.address },
        { name = "DB_PORT", value = "5432" },
        { name = "AIRFLOW_DB", value = "airflow_db" },
        { name = "DB_USER", value = "airflow" },
        { name = "DB_PROPERTIES", value = "?sslmode=require" },
      ]
      secrets = [
        { name = "DB_PASSWORD", valueFrom = "${aws_db_instance.airflow.master_user_secret[0].secret_arn}:password::" },
      ]
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          awslogs-group         = aws_cloudwatch_log_group.omd.name
          awslogs-region        = var.region
          awslogs-stream-prefix = "airflow"
        }
      }
    },
    {
      name             = "omd"
      image            = var.omd_image
      essential        = true
      portMappings     = [{ containerPort = 8585, protocol = "tcp" }]
      dependsOn        = [{ containerName = "migrate", condition = "SUCCESS" }]
      environment      = local.omd_env
      secrets          = local.omd_secrets
      logConfiguration = local.omd_logs
    },
  ])
}

resource "aws_ecs_service" "omd" {
  name                              = local.name
  cluster                           = aws_ecs_cluster.main.id
  task_definition                   = aws_ecs_task_definition.omd.arn
  desired_count                     = var.desired_count
  launch_type                       = "FARGATE"
  health_check_grace_period_seconds = 600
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
    target_group_arn = aws_lb_target_group.omd.arn
    container_name   = "omd"
    container_port   = 8585
  }
  depends_on = [aws_lb_listener.https]
}
