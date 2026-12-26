# OpenMetadata on AWS (`omd.viharchokshi.com`)

Status: **applied 2026-12-26** (change record rows 34-37); check the record for whether it still runs. This page describes `deploy/aws/omd/`. An organization policy denies creating internet gateways, so the first design (own VPC) failed and was torn down; the stack now uses the default VPC like the LiteLLM gateway. OpenMetadata is a separate lab service; it is not part of the ViharBot agent core and no agent depends on it.

## What it is

The upstream OpenMetadata server image, unmodified, on AWS in the lab account (`us-west-2`), in the account default VPC (an org policy denies creating internet gateways), with its own private subnets and security groups.

| Piece | Choice |
| --- | --- |
| Server | ECS Fargate on ARM64 (Graviton), 2 vCPU / 8 GB (server and ingestion containers), image `openmetadata/server` pinned by tag in `variables.tf` |
| Migration | A one-shot `migrate` container in the same task runs `openmetadata-ops.sh migrate`; the server starts only after it exits 0 |
| Database | RDS PostgreSQL 16, `db.t4g.small`, private, encrypted, 7-day backups, deletion protection, password generated and held by RDS in Secrets Manager |
| Search | Amazon OpenSearch 2.17, one `t3.medium.search` node, private subnet, encrypted at rest and in transit |
| Edge | Application Load Balancer, ACM certificate, HTTPS only (port 80 redirects), **restricted to `allowed_cidrs`** |
| State | Terraform local state in `deploy/aws/omd/` (git-ignored), as for the gateway |

Ingestion: the upstream ingestion image (Airflow 3 with the OpenMetadata pipeline plugin) runs as a second container in the server's task, so the server reaches it on `localhost:8080`. Its port is not exposed. Connectors are created and scheduled in the OpenMetadata UI; you do not use Airflow's own UI. Airflow has its own small database (`viharbot-omd-airflow`) and keeps pipeline definitions on EFS so they survive restarts. The task role can read object contents only in the buckets listed in `s3_read_bucket_arns`. With `s3_catalog_all_buckets = true` it can also list every bucket in the account and their objects, and read CloudWatch bucket metrics (needed by the S3 connector's Test Connection), but not read other buckets' contents. The Airflow admin account keeps its upstream default; it is reachable only inside the task.

## Cost (estimate, unverified; check the AWS pricing pages)

Roughly 190 USD a month while running (an estimate): Fargate about 70 (2 vCPU / 8 GB on ARM64, sized from observed use: CPU averaged 4% and memory peaked at 29% of the earlier 4 vCPU / 12 GB task), OpenSearch about 55, RDS about 30, ALB about 20, plus storage and logs. There is no NAT gateway. Set `desired_count = 0` to stop the Fargate cost; RDS and OpenSearch keep billing until destroyed.

## Security notes and limits

- OpenMetadata starts with a documented default admin login. The load balancer is therefore closed by default: `allowed_cidrs` has no default and must be set. **Log in and change the admin password before widening access.** Default basic authentication is used; SSO is future work.
- OpenSearch has no fine-grained access control. Its boundary is the private subnet and a security group that admits only the OpenMetadata tasks.
- The task has a public IP only so it can pull the image without a NAT gateway; its security group admits inbound traffic only from the load balancer.
- No credentials are in the repository. The database password lives only in Secrets Manager.
- Do not ingest sensitive production metadata until access is restricted and the admin password changed.

## Deploying (founder-approved, human-supervised)

DNS for `viharchokshi.com` is in DigitalOcean, so the certificate and the name are created there by hand (or `doctl`).

1. `cd deploy/aws/omd`, create an untracked `terraform.tfvars` with `allowed_cidrs = ["<your public IP>/32"]`.
2. `terraform init && terraform plan`, review, then `terraform apply -target=aws_acm_certificate.omd`.
3. Read `terraform output acm_validation_records` and create that CNAME in DigitalOcean DNS (for the name, strip `.viharchokshi.com`).
4. `terraform apply` (waits for the certificate to validate, then builds the rest; OpenSearch and RDS take 15 to 25 minutes).
5. Create a CNAME `omd` pointing to `terraform output alb_dns_name`.
6. Set `desired_count = 1`, apply, and wait for the target to become healthy (the first start runs the migration and can take several minutes).
7. Open `https://omd.viharchokshi.com`, sign in with the upstream default admin, change the password at once.
8. Add a row to `docs/aws-lab-change-record.md` for each AWS change.

If `AWSServiceRoleForAmazonOpenSearchService` already exists, set `create_opensearch_service_linked_role = false`.

## Teardown

`deletion_protection` is on for the database, so `terraform destroy` fails by design until it is turned off deliberately. Destroying this stack must never touch the LiteLLM gateway; they share nothing.
