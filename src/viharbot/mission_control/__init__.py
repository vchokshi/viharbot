"""Founder Mission Control: session logic only (Epic #301, issue #304).

Pure, deterministic and not wired to anything: no web route, no SSE endpoint, no model call, no
agent invocation, no storage and no authentication. The caller supplies a trusted `Actor` (who
the founder is is decided elsewhere, by the IAM epic #338) and a clock. See
docs/mission-control-session.md.
"""

from .addressing import (
    Addressing,
    AgentProfile,
    Clarification,
    ResponsePlan,
    plan_responses,
    resolve_addressees,
    roster_from_registry,
)
from .session import (
    Actor,
    EndReason,
    MissionControlError,
    Role,
    Session,
    SessionConfig,
    SessionEvent,
    SessionStatus,
    format_sse,
)

__all__ = [
    "Actor", "Addressing", "AgentProfile", "Clarification", "EndReason", "MissionControlError",
    "ResponsePlan", "Role", "Session", "SessionConfig", "SessionEvent", "SessionStatus",
    "format_sse", "plan_responses", "resolve_addressees", "roster_from_registry",
]
