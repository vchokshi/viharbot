# Development status

## December 26 reconciliation (repository evidence, not a new audit)

| Merged PR | Change | Evidence boundary |
|---|---|---|
| #369–371 | ADR-012 self-managed AWS LiteLLM; ECS/Fargate, ALB, private PostgreSQL, Secrets Manager, ACM; encrypted S3 Terraform state and native locking | Merged infrastructure and deployment documentation; current health not independently checked |
| #372 | Full-team default, explicit skip rationale, synthesis-last completion policy, display-only suggestions | Merged behavior; Charlie memory/synthesis end-to-end revalidation pending |
| #373–375 | Separate OpenMetadata lab, Airflow ingestion, S3 discovery option; integration landed on main | Merged infrastructure; not a dependency of agents |
| #376 | OpenMetadata ARM64 right-sizing (2 vCPU, 8 GB) | PR reports observed utilization; no fresh cost or health measurement |

Nine identities, six bound; Atlas, Orbit and Kepler runtime activation remain planned. Docker Desktop is dev, DigitalOcean Stage is integration, AWS is the target production environment. No automatic deployment or new test run is claimed. Historical audit tables below remain historical.

### Roadmap reconciliation

- #40: Charlie-only governed memory; remaining failure drills and post-#372 validation outstanding.
- #338 / #235 / #95: shared IAM, Stage service authentication and delegation authorization remain open work.
- #301 / #306: founder Mission Control and agent websites remain planned.
- #287: [Charlie persona specification](charlie-consulting-persona.md) is design only; implementation and tests deferred.
- #289 / #273 / #263 / #198: Nova research, Cipher consulting, Orbit AWS operations and Kepler runtime remain future work.
- #254 / #255: remeasure status and prevent documentation drift; this reconciliation does not close either issue.


> **Reconciliation note (2026-11-06, `main` at `9e149d2`).** The tables below were last measured on 2026-10-28 and were not re-measured; no tests were run for this update. Known changes since then: service authentication was implemented opt-in on the four specialist services and is now (#235) on all eight agent services and on by default in local Compose only; Pixel and Sage run in the dev stack; the identity-routing and delegation flags no longer exist and their modules are unreachable from the web app; nine identities are defined (the design envelope is 8 to 12); the Kepler steward core and AWS lab foundation exist (not deployed); a fourth flag, `VIHARBOT_PERSONA_PROMPT_ENABLED`, was added (set nowhere); the Stage template has six agents and no Pixel or Sage. Open follow-ups are on the [issue tracker](https://github.com/vchokshi/viharbot/issues), starting with [#225](https://github.com/vchokshi/viharbot/issues/225) (dev-stack flags) and [#239](https://github.com/vchokshi/viharbot/issues/239) (documentation).

An evidence-based snapshot. Maturity levels are kept separate, because each says something different:

**Implemented** (code exists) → **Tested** (automated tests cover it) → **Integrated** (wired into the running application) → **Deployed** (ran in a deployed environment) → **Operationally validated** (observed working against real inference).

| Item | Value |
|---|---|
| Audited revision | `f6fa545d84b2e005d5d48f7935a77bfa5a2e5ac3` on `main` (merge of PR #14) |
| Audit date (UTC) | 2026-10-28 |
| Working tree | clean (one unrelated untracked file) |
| Details and evidence | [Phase 6.5 architecture audit](audits/phase-6.5-architecture-audit.md) |

## Phases

| Phase | PR | What it added | Maturity reached |
|---|---|---|---|
| 1. Typed pipeline state | #1 | validated agent contracts, `PipelineState` | integrated; tested |
| 2. Agent identities | #2 | eight identities, capabilities | integrated (declarative); tested |
| 3. Identity execution | #3 | bindings, identity-attributed pipeline | integrated behind a flag; tested |
| 4. Personality-aware inference | #4 | identity prompts on services | implemented, tested; **flag set nowhere** |
| 5. Controlled delegation | #5 | Charlie picks a workflow | integrated behind a flag; tested |
| 6. Iterative orchestration | #6 | stateful loop, policy, planner | integrated behind flags; tested |
| 6.1 Hardening | #7 | deadline, freshness, completion kinds | tested |
| 6.2 UI integration | #8 | `orchestration` object and panel | tested (Node fake DOM) |
| 6.3 Local Dev validation | #9 | web receives flags, planner alias, opt-in key | integrated; locally exercised |
| Meet the team | #10 | team page and portraits | tested |
| 6.4 Live observability | #11 | `/api/chat/stream`, 14 events, live UI | tested; one Stage stream check (deleted) |
| Follow-ups | #12, #13, #14 | full-team prompts, chat panel, Gemini for Scout's agents, model labels, Fact Check citations and eval | tested; Gemini agents answered live calls |
| 6.5 Audit and baseline | this branch | documentation reconciliation only | n/a |

## Maturity by capability

| Capability | Implemented | Tested | Integrated | Deployed | Operationally validated |
|---|---|---|---|---|---|
| Fixed pipeline | yes | yes | yes | no evidence | not evidenced here |
| Identity, delegation, personality modes | yes | yes | yes (flags off by default) | no | no |
| Iterative orchestration | yes | yes | yes (flags off by default) | one Stage run on 2026-10-27, since deleted | one live request through Research and Security |
| Live streaming (`/api/chat/stream`) | yes | yes, including a real loopback server | yes | one Stage stream, since deleted | that one request, events arrived incrementally |
| Chat-style live UI and model labels | yes | yes (Node fake DOM only) | yes | no | **no real-browser check recorded** |
| Fact Check on Gemini | yes | yes (mocked) | yes | no | direct calls and an evaluation run on 2026-10-27 |
| Fact Check citation guard | yes | yes (unit and service tests) | yes | no | the downgrade path was never triggered by a live model |
| Privacy Review, Synthesis (live inference) | yes | yes (mocked) | yes | no | no evidence in this audit |
| AgentCore compatibility | adapters | partly | no | no | no |
| Stage deployment | template | shipped-config tests | n/a | deleted | n/a |

## Feature flags

All default to `false`. None is set in the committed `compose.yaml` defaults or `deploy/digitalocean/app.yaml`.

| Flag | Effect | Needs |
|---|---|---|
| *(no flag)* the live team conversation | iterative loop, the live stream and Pixel in the conversation | a planner alias (`gpt-6-luna` by default) and `WEB_LITELLM_API_KEY` for the web container |
| `VIHARBOT_PPT_GENERATION_ENABLED` | slide-deck generation by the pixel service (true in local Compose while testing) | `PIXEL_MODEL`, `LITELLM_API_KEY` on the pixel service |
| `VIHARBOT_PERSONALITY_INFERENCE_ENABLED` | identity prompts on services | identity routing |
| `VIHARBOT_PERSONA_PROMPT_ENABLED` | adds the persona section (Epic #157 Phase B) on top of identity prompts; ignored unless the personality flag is also on in the same service | `VIHARBOT_PERSONALITY_INFERENCE_ENABLED` |
| `VIHARBOT_PEER_REVIEW_ENABLED` | records typed peer-review exchanges for delegations the orchestrator already authorizes (Epic #157 C2); changes nothing that is delegated or returned | iterative mode |
| `VIHARBOT_CHALLENGES_ENABLED` | records a challenge for each material peer-review finding and closes it only when a re-run is re-reviewed clean (Epic #157 C4, first slice); no model call, nothing delegated or returned changes; ignored unless `VIHARBOT_PEER_REVIEW_ENABLED` is also on | `VIHARBOT_PEER_REVIEW_ENABLED` |
| `VIHARBOT_DEV_DIAGNOSTICS_ENABLED` | planner rationale and model aliases in the stream | iterative mode |

A developer's `.env` can turn these on and changes test outcomes (see below).

## Test results

Run on 2026-10-28 against the audited revision plus the documentation changes of this branch. No billable call was made.

| Environment and command | Executed | Passed | Failed | Skipped | Notes |
|---|---|---|---|---|---|
| Host, `python -m pytest -q`, `.env` moved aside | 1198 | 1195 | 0 | 3 | the three skips are the opt-in live checks (`RUN_LITELLM_INTEGRATION`, `RUN_LITELLM_INFERENCE`) |
| Host, same, with the developer's `.env` present | 1198 | 1180 | 15 | 3 | `.env` turns the orchestration flags on; python-dotenv loads it on import |
| Docker, `docker compose --profile tests run --build --rm tests` | 0 | 0 | 1 collection error | 0 | `tests/test_dev_configuration.py` cannot find `/app/compose.yaml` |
| Docker, same with `--ignore=tests/test_dev_configuration.py` | 1190 | 1112 | 7 | 71 | 3 tests need `.env.example`, 3 need `images/`, 1 UI test lacks its Node guard (D2); 51 skips are Node-dependent UI tests and the 3 opt-in checks, plus 20 documentation checks that skip because `docs/` is not in the image |

By area on the host (clean environment): streaming events, emitter and SSE transport 289 passed; frontend and team status 72 passed; Fact Check guard and eval scoring 27 passed; orchestration policy, state, freshness, deadline 315 passed; identity, delegation, personality, configuration and API contract 220 passed with 3 skipped. The frontend tests run the page's own script against a fake DOM in Node 24; they do not use a real browser.

Why the Docker profile differed on 2026-10-28: `Dockerfile.tests` copied only `pyproject.toml`, `README.md`, `src`, `tests` and `scripts`, and had no Node. Issues #19 and #20 change this: the image now carries Node 24, `git` and the repository files the suite reads, and the Docker profile runs the whole offline suite with no network. The table above is the dated record and is not rewritten; the fresh Docker and host results for the fix are in its pull request, and the fix is not in a release until that pull request is merged. The host suite remains the reference.

## Verified and unverified

**Verified by code or tests:** every modeled behavior in the audit (dependencies, freshness, budgets, deadline, event schema and ordering, SSE framing, terminal rules, citation verification, sanitized rendering, shipped config keeping modes off); the sidebar status labels against the registry and bindings.

**Verified by observation:** the seven Compose services healthy locally; one Stage deployment and stream on 2026-10-27 (now deleted); direct Gemini calls and a 62-call evaluation on 2026-10-27.

**Not verified:** the UI in a real browser (layout, mobile), a live end-to-end run of all six agents, the guard's downgrade path against a live model, AgentCore end to end, any AWS resource, token and cost metrics, behavior under many concurrent users.

## Fact Check evaluation

Assets: `scripts/fact_check_eval/cases.json` (31 cases, 37 claims) and `run.py` (needs `--confirm-billable`, LiteLLM settings, and a container for the gateway CA). No results are committed. An uncommitted run on 2026-10-27 gave 97% exact and 100% acceptable for `gemini/gemini-3.5-flash` and 86% and 95% for `openai/gpt-5.4-mini`, with zero false support and 100% injection pass for both. That is one run on a self-written set with debatable labels; it is indicative only and was not repeated for this audit.

## Known limitations and defects

* Agent services verify signed assertions only where `VIHARBOT_SERVICE_AUTH` is on (local Compose; not Stage), with no delegation grants; the web uses one shared Basic credential.
* Agent memory (`remember()` JSONL) is written and never read, and is ephemeral on App Platform. The governed memory service is wired for Charlie (synthesis) only, with no feature flag: it is active where a memory URL is set, which is local Compose (it is part of the default stack, with development TLS certificates and generated throwaway credentials) ; no other agent has governed memory. Stage history is described next. Production has no memory service or design. **On Stage, memory was deployed on 2026-11-24 in a first 3-day window** (about 2026-11-24 06:24 UTC to about 2026-11-27 06:30 UTC; `main` commit `3bfc6c6`; managed PostgreSQL, the memory service and a pre-deploy bootstrap job in the `viharbot-stage` app). It is Charlie only, five metadata fields, fail-open. Observed: the bootstrap ran twice (12 steps ok each), the conformance suite passed on the window's first cluster (82 passed, 0 failed, 1 skipped; not re-run on the rebuilt cluster), health, a write, restart and read, and two failure drills (memory down, database unreachable) in which Charlie still answered. **Not yet run:** the wrong-certificate, wrong-signing-key and expired-certificate drills, so gate G4 is partial; the memory service's own `/health` was not observable from outside; cost is not read from an invoice; teardown is not done. **Limitation:** Stage web now runs the iterative live team, and memory is used only when Charlie's planner schedules the synthesis capability (two ordinary questions finished without calling synthesis, so no memory read or write happened); #372 subsequently strengthened synthesis scheduling; revalidate the memory path before claiming this limitation is resolved. This is observation on one account, not operational validation. See the [runbook](stage-memory-runbook.md), the [acceptance checklist](stage-memory-acceptance.md) and [memory service](memory-service.md). Issue #40 and its gates are not complete.
* Execution is sequential; cancellation is cooperative and does not stop in-flight model or agent calls.
* The live stream cannot send a terminal event after a lost connection, and would also end without one if the emitter hit an internal contract error (untested path).
* The failure code `cancelled` is declared, reserved and never emitted; the emitter refuses it (issue #22, pull request pending merge).
* Aliases in `agent_activity` of the final response are present even when diagnostics are off.
* **D1** the Docker test profile does not run the suite (fixed in #192, merged). **D2** `test_the_fact_check_section_shows_the_cited_quote_and_whether_it_was_found` lacks `@needs_node` (fixed in #192, merged). **D3** a local `.env` changes test results (fixed by the pull request for #21, pending merge). Details in the audit.
* Model availability is account-specific: on this account Gemini 2.5 aliases return 404, 3.7 and 3.8 flash returned 503, and the Pro models returned 429 on 2026-10-27.
* Streaming is not bridged through AgentCore.

## Deployment status

| Environment | State |
|---|---|
| Local Dev | running and healthy; the reference environment |
| Stage (DigitalOcean) | `viharbot-stage` exists since 2026-11-24 (first 3-day memory window, from `main` commit `3bfc6c6`: web, six agents, memory service, bootstrap job, managed PostgreSQL); it is not a permanent deployment and nothing is torn down yet. The committed spec carries the live-team planner alias and an empty gateway-key slot, so the Stage built from it runs the live team once the key is filled |
| AWS | nothing deployed |

A push to `main` deploys nothing. To deploy Stage, follow the promotion gate in [deployment strategy](deployment-strategy.md).

## Recommended next milestone

**Phase 6.6: test and baseline stabilization** (details in the audit): fix D1 to D3, guarantee a terminal event on emitter errors, then run a committed, repeatable Fact Check evaluation and one live end-to-end run with explicit approval. Authenticated agent-to-agent calls come before any multi-user or distributed deployment. No Phase 7 feature work is recommended until the baseline tests are trustworthy.
