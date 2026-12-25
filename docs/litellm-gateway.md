# LiteLLM gateway (design; not yet deployed)

Status: **planned**. Nothing in this document exists in AWS yet. The Terraform and gateway configuration land in a later pull request and are applied only when the founder asks. See [ADR-012](adr/ADR-012-self-managed-litellm-gateway.md) for the decision.

## Shape

- Image: the upstream LiteLLM proxy image, pinned by digest.
- Compute: ECS Fargate service behind an ALB, TLS from ACM, in an AWS account the founder designates.
- Database: RDS PostgreSQL (virtual keys, spend, teams). Private subnets, encrypted, automated backups.
- Name: `litellm.viharchokshi.com`. The domain is registered with DigitalOcean and its DNS is hosted there, so the ACM validation record and the alias or CNAME to the ALB are created in DigitalOcean DNS.
- Secrets: AWS Secrets Manager for the master key, the OpenAI and Gemini provider keys, and the database password.
- Config: a `config.yaml` in the repository lists model aliases and their provider models, referencing keys by environment variable only.

## Aliases the agents use today

From `deploy/digitalocean/app.yaml`: `gpt-6-luna`, `gpt-6.1-sol`, `openai/gpt-5.4`, `openai/gpt-5.4-mini`, `gemini/gemini-3.5-flash`. Providers needed: OpenAI and Google Gemini. The retired bare `gpt-5.4-mini` entry is not recreated.

## Keys

The founder creates the master (management) key and stores it in `pass`. Per-agent keys are created through the gateway key API, one per agent, each limited to that agent's alias. They are stored locally in `pass` and, for Stage, in the platform's secret store. They are never committed.

## Operating rules

- Deploy, change or tear down only on the founder's explicit request. The gateway is shared by all environments and is excluded from any broad cleanup.
- Add a row to `docs/aws-lab-change-record.md` for every AWS change.
- Verify after a deploy: ALB target health, `/health/liveliness`, one tiny completion per alias.
