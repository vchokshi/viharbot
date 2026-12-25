# ADR-012: ViharBot deploys and operates its own LiteLLM gateway on AWS

**Status: Proposed (2026-12-24, founder direction; becomes Accepted when the founder merges this PR).**

## Context

`AGENTS.md` said ViharBot never deploys or modifies LiteLLM, because the gateway was a separate project run elsewhere. That gateway was running as a DigitalOcean App Platform app and was deleted by mistake on 2026-12-04. Every model-using agent depends on it, so nothing that needs inference works until a gateway exists again. The rule "never deploy" now blocks recovery, and the gateway's configuration (aliases, per-agent keys, provider credentials) was never recorded in the repository, which made the loss unrecoverable from source.

## Decision

1. ViharBot deploys and operates LiteLLM, as the unmodified upstream open-source image. ViharBot does not fork or patch it.
2. It runs in an AWS account the founder designates (recorded in `docs/aws-lab-change-record.md` before anything is created) as ECS Fargate behind an Application Load Balancer, with RDS PostgreSQL for keys and spend (PostgreSQL is an approved store). The public name is `https://litellm.viharchokshi.com`; the domain is registered with DigitalOcean, which hosts the DNS records. The agents' `LITELLM_BASE_URL` does not change.
3. This is a production service: it holds provider API keys. The LiteLLM master key, the provider keys and the database password live in AWS Secrets Manager. They are never in the repository, Terraform state output, logs or images.
4. The gateway configuration (model aliases and routing, no secrets) and the infrastructure code live in the repository, so a deletion can be rebuilt from source.
5. Every inference path other than Kepler's Bedrock exception (ADR-011) still goes through this gateway. Per-agent keys are created through the gateway's key API, each scoped to that agent's alias, and are never committed.
6. Deployment, changes and teardown happen only on the founder's explicit request. Each AWS change gets a row in `docs/aws-lab-change-record.md`. The gateway is excluded from any broad teardown.

## Consequences

- Positive: the gateway is reproducible from source; the repository describes what actually runs.
- Negative: ViharBot now owns the gateway's availability, patching, backup and spend. Provider keys held in AWS are a high-value secret set. Running costs are expected to be a few tens of dollars a month plus provider token spend; not verified until built.
- The earlier "external gateway" wording in architecture documents remains accurate in the sense that the gateway is a separate deployable. It no longer means a different owner.

## Not decided here

How the master key is first set, and the exact alias list, are in `docs/litellm-gateway.md`. This ADR provisions nothing.
