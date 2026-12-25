# LiteLLM gateway

Status: **deployed 2026-12-24/25** in the AWS lab account (`us-west-2`) and serving `https://litellm.viharchokshi.com`. The infrastructure code and gateway configuration are in [`deploy/aws/litellm/`](../deploy/aws/litellm/README.md); every AWS change is a row in [`aws-lab-change-record.md`](aws-lab-change-record.md) (rows 25 to 31). See [ADR-012](adr/ADR-012-self-managed-litellm-gateway.md) for the decision. Per-agent keys were not created yet; until they are, only the master key works.

## Shape

- Image: the upstream LiteLLM proxy image, pinned by digest.
- Compute: ECS Fargate service (one task) behind an ALB, TLS from ACM, in the founder-designated lab account.
- Network: the account's **default VPC**. An AWS Organizations policy denies creating internet gateways, so a new VPC could not be reached from the internet; the ALB and task use the default VPC's existing public subnets (the task accepts traffic only from the ALB).
- Database: RDS PostgreSQL (virtual keys, spend, teams) in two new private subnets of that VPC (no internet route), encrypted, 7-day automated backups, deletion protection. Its password is generated and held by RDS in Secrets Manager.
- Name: `litellm.viharchokshi.com`. The domain is registered with DigitalOcean and its DNS is hosted there, so the ACM validation record and the alias or CNAME to the ALB are created in DigitalOcean DNS.
- Secrets: AWS Secrets Manager for the master key, the OpenAI and Gemini provider keys, and the database password.
- Config: a `config.yaml` in the repository lists model aliases and their provider models, referencing keys by environment variable only.

## Aliases the agents use today

From `deploy/digitalocean/app.yaml`: `gpt-6-luna`, `gpt-6.1-sol`, `openai/gpt-5.4`, `openai/gpt-5.4-mini`, `gemini/gemini-3.5-flash`. Providers needed: OpenAI and Google Gemini. The retired bare `gpt-5.4-mini` entry is not recreated. All five answered a tiny completion on 2026-12-25 (change record row 30).

## Keys

The master key was generated on 2026-12-25, stored in Secrets Manager (`viharbot/litellm/master-key`) and copied by the founder into `pass` as `LITELLM_MASTER_KEY`. Per-agent keys are created through the gateway key API, one per agent, each limited to that agent's alias. They are stored locally in `pass` and, for Stage, in the platform's secret store. They are never committed.

## Operating rules

- Deploy, change or tear down only on the founder's explicit request. The gateway is shared by all environments and is excluded from any broad cleanup.
- Add a row to `docs/aws-lab-change-record.md` for every AWS change.
- Verify after a deploy: ALB target health, `/health/liveliness`, one tiny completion per alias.
