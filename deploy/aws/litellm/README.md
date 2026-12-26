# LiteLLM gateway on AWS (ADR-012)

Terraform and configuration for the ViharBot LiteLLM gateway. Design and decisions: [`docs/litellm-gateway.md`](../../../docs/litellm-gateway.md) and ADR-012. What was actually created and when: `docs/aws-lab-change-record.md`, rows 25 to 31.

Apply only on the founder's explicit request, and add a change-record row for every change. Never delete or tear down the gateway as part of another cleanup; it is shared by every environment.

## Files

- `main.tf`, `variables.tf`, `outputs.tf`: ECS Fargate behind an ALB in the account's default VPC, RDS PostgreSQL in two private subnets, Secrets Manager containers, ACM certificate.
- `config.yaml`: model aliases (no secrets; keys come from environment variables that ECS injects from Secrets Manager). The task writes it to `/tmp` at start-up, so the upstream image stays unmodified.
- `config.plumbing.yaml`: no models, used with `-var provider_keys_stored=false` to test the load balancer, certificate and database before provider keys exist.

## Rebuilding from nothing

1. Make sure the state bucket exists (row 32), then `terraform init`, then `terraform apply -target=aws_acm_certificate.litellm`.
2. Create the validation CNAME printed by `terraform output acm_validation_records` in the `viharchokshi.com` zone in DigitalOcean DNS, and wait for the certificate to be `ISSUED`.
3. `terraform apply -var desired_count=0 -var provider_keys_stored=false`.
4. Store the three secret values (`viharbot/litellm/master-key`, `openai-api-key`, `gemini-api-key`) by clipboard or pipe only, never in a file or this repository. The master key must start with `sk-`.
5. `terraform apply` (defaults are one task and the full config).
6. Create the `litellm` CNAME to `terraform output alb_dns_name` in DigitalOcean DNS.
7. Verify: target health, `/health/liveliness`, `/health/readiness` (`db: connected`), and one tiny completion per alias.

State is remote: S3 bucket `viharbot-terraform-state-012079073600-usw2`, key `litellm-gateway/terraform.tfstate`, native locking (change record rows 32 and 33). The bucket is created outside Terraform, so it must exist before `terraform init` when rebuilding in a new account. State holds resource IDs, not secret values. The image is pinned by digest in `variables.tf`; change it deliberately.

## Known limits

One task and one database instance, so no redundancy. The task runs in a public subnet with a public IP, protected by its security group (inbound only from the ALB). Cost is an estimate until a bill shows it.
