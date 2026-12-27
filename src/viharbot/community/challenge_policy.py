"""Constructive disagreement in the orchestration loop (Epic #157, Phase C4, first slice).

A challenge here is **derived, never generated**. When a declared review edge marked
`may_challenge` produced a *material* finding (high or critical) on the author's artifact, the
application records a `Challenge` from the reviewer to the author. Every part of it comes from
that finding or from fixed application text, so no model is called, nothing is invented, and a
challenge without evidence cannot exist (the finding already cites the artifact, and the contract
requires evidence).

A challenge is resolved only by something that actually happened: the author's artifact was run
again as a newer version and the same reviewer's later review of that newer version raised no
material finding. The application never decides that a challenge was wrong (`rejected`) or
splits the difference; that would need judgment, so it is left open instead.

What is deliberately *not* here: a new model call, an agent answering a challenge, a deadline or
budget for challenges (they cost nothing to derive, and the work that resolves one is an
ordinary delegation under the unchanged budgets), and disclosure in the response, which needs the
E1 contract change. An open material challenge is recorded in per-request state and counted in the
completion log so that disclosure can be added without new derivation logic.

Pure: no network, no model, no agent invocation.
"""

from __future__ import annotations

import os

from ..identity import Capability
from ..orchestration_state import OrchestrationState
from .models import (
    Challenge,
    ChallengeRecord,
    ChallengeResolution,
    EvidenceRef,
    Finding,
    ResolutionOutcome,
    ReviewExchange,
)
from .review_policy import (
    MATERIAL_SEVERITIES,
    ReviewEdgeSet,
    _ARTIFACT_REF,
    _clip,
    peer_review_enabled,
)

CHALLENGES_FLAG = "VIHARBOT_CHALLENGES_ENABLED"
MAX_CHALLENGES_PER_REQUEST = 8
_CONSEQUENCE = (
    "Reported as {severity} by the reviewer. If the finding stands, the conclusion in the "
    "reviewed work may be unreliable and anything built on it inherits that."
)
_RESOLUTION = (
    "Run the reviewed capability again so the finding can be addressed, then have the same "
    "reviewer check the new version; or supply contrary evidence."
)


def challenges_enabled() -> bool:
    """Off unless this process's own environment turns it on. Read per request. Only has an
    effect when peer review is also on, since challenges come from recorded reviews."""
    on = os.getenv(CHALLENGES_FLAG, "false").strip().lower() in {"1", "true", "yes"}
    return on and peer_review_enabled()


def _artifact_capability(ref: str) -> Capability:
    match = _ARTIFACT_REF.fullmatch(ref)
    if match is None:
        raise ValueError("artifact reference is malformed")
    return Capability(match.group(1))


def _challenge_for(exchange: ReviewExchange, finding: Finding, number: int) -> Challenge:
    request, ref = exchange.request, exchange.request.artifact_refs[0]
    # The finding must cite the very artifact that was reviewed; anything else is not evidence
    # about this author's work and is not turned into a challenge.
    cited = tuple(item for item in finding.evidence if item.artifact_ref == ref)
    if not cited:
        raise ValueError("finding does not cite the reviewed artifact")
    return Challenge(
        message_id=f"challenge-{request.message_id.removeprefix('review-')}-{number}",
        engagement_id=request.engagement_id,
        task_id=request.task_id,
        request_id=request.request_id,
        sender=request.recipient,  # the reviewer whose finding this is
        recipient=request.author,
        artifact_ref=ref,
        disputed_conclusion=_clip(finding.summary, 1000),
        reason=_clip(finding.detail, 1000),
        evidence=cited,
        potential_consequence=_CONSEQUENCE.format(severity=finding.severity.value),
        proposed_resolution=(
            _clip(finding.suggested_resolution, 1000) if finding.suggested_resolution
            else _RESOLUTION),
    )


def derive_challenges(
    exchange: ReviewExchange,
    review_capability: Capability,
    edges: ReviewEdgeSet,
    existing: int = 0,
) -> tuple[Challenge, ...]:
    """The challenges a recorded review gives rise to. Empty unless its declared edge is marked
    `may_challenge`. `review_capability` is what the application delegated, never read from a
    message."""
    try:
        artifact = _artifact_capability(exchange.request.artifact_refs[0])
    except ValueError:
        return ()
    edge = edges.find(artifact, review_capability)
    if edge is None or not edge.may_challenge:
        return ()
    challenges: list[Challenge] = []
    for finding in exchange.report.findings:
        if finding.severity not in MATERIAL_SEVERITIES:
            continue
        if existing + len(challenges) >= MAX_CHALLENGES_PER_REQUEST:
            break
        try:
            challenges.append(_challenge_for(exchange, finding, existing + len(challenges) + 1))
        except ValueError:
            continue  # not evidence about the reviewed artifact: no challenge, and no guess
    return tuple(challenges)


def _material(exchange: ReviewExchange) -> bool:
    report = exchange.report
    return bool(report.omitted_material_findings) or any(
        finding.severity in MATERIAL_SEVERITIES for finding in report.findings)


def resolve_challenges(state: OrchestrationState) -> int:
    """Close open challenges that something real has answered. Returns how many were closed.

    A challenge on `<capability>:vN` is accepted when the author's capability now has a newer
    version and the same reviewer later reviewed that newer version with no material finding.
    """
    closed = 0
    for index, record in enumerate(state.challenges):
        if not record.is_open:
            continue
        challenge = record.challenge
        try:
            capability = _artifact_capability(challenge.artifact_ref)
        except ValueError:
            continue
        challenged_version = int(_ARTIFACT_REF.fullmatch(challenge.artifact_ref).group(2))  # type: ignore[union-attr]
        latest = state.latest(capability)
        if latest is None or latest.version <= challenged_version:
            continue
        newer = next(
            (exchange for exchange in reversed(state.reviews)
             if exchange.request.recipient == challenge.sender
             and exchange.request.author == challenge.recipient
             and exchange.request.artifact_refs[0] == f"{capability.value}:v{latest.version}"),
            None)
        if newer is None or _material(newer):
            continue
        resolution = ChallengeResolution(
            message_id=f"resolution-{challenge.message_id.removeprefix('challenge-')}",
            engagement_id=challenge.engagement_id,
            task_id=challenge.task_id,
            request_id=challenge.request_id,
            sender=challenge.recipient,
            recipient=challenge.sender,
            in_reply_to=challenge.message_id,
            outcome=ResolutionOutcome.ACCEPTED,
            rationale=(
                f"The reviewed work was run again as {capability.value} v{latest.version} and "
                "the reviewer's check of that version raised no material finding."),
            evidence=(EvidenceRef(
                artifact_ref=f"{capability.value}:v{latest.version}",
                locator="re-review: no material finding"),),
        )
        state.challenges[index] = ChallengeRecord(challenge=challenge, resolution=resolution)
        closed += 1
    return closed


def open_challenges(state: OrchestrationState) -> list[ChallengeRecord]:
    return [record for record in state.challenges if record.is_open]


def record_challenges(
    state: OrchestrationState,
    exchange: ReviewExchange,
    review_capability: Capability,
    edges: ReviewEdgeSet,
) -> int:
    """Derive and store the challenges a freshly recorded review gives rise to."""
    fresh = derive_challenges(exchange, review_capability, edges, existing=len(state.challenges))
    state.challenges.extend(ChallengeRecord(challenge=challenge) for challenge in fresh)
    return len(fresh)
