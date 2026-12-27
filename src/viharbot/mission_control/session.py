"""The Mission Control session state machine (issue #304).

Founder-directed, timed, supervised agent conversations. Pure: the clock is injected and nothing
here sends, stores, authenticates or calls a model.

Rules this module enforces (founder decisions, 2026-11-10):

* Only the founder starts a session, extends, pauses, resumes, joins, leaves, ends, addresses
  agents or observes it. An agent or anyone else is refused, and no session starts by itself.
* A session lasts 120 seconds and stops automatically. The founder may add 120 seconds at a time,
  up to a fixed ceiling and a fixed number of extensions.
* The countdown runs only while the session is running. Pausing, or the founder joining, freezes
  it; the founder leaving resumes it.
* While the founder is joined, agents address the founder only.
* Agent turns are counted against a budget; the session ends when it is spent.
* Every command is applied under one lock, after first applying any expiry that is due, so a
  command that arrives after the deadline sees an ended session. `expected_version` gives
  optimistic concurrency for callers that need it.
* Events are control metadata only (never message text) and carry increasing sequence numbers so
  a reconnecting observer can replay what it missed. No agent message is ever invented here.

Work delegation is a separate, authorized path and is not modeled here.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum

from .addressing import (
    Addressing,
    AgentProfile,
    Clarification,
    ResponsePlan,
    plan_responses,
    resolve_addressees,
)

FOUNDER = "founder"


class MissionControlError(Exception):
    """A command was refused. `code` is fixed and carries no user content."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class Role(StrEnum):
    FOUNDER = "founder"
    AGENT = "agent"
    OTHER = "other"


@dataclass(frozen=True)
class Actor:
    """Who is acting, as decided by the caller's authentication. Never derived from a message."""

    role: Role
    subject: str


class SessionStatus(StrEnum):
    RUNNING = "running"
    PAUSED = "paused"
    FOUNDER_JOINED = "founder_joined"
    ENDED = "ended"


class EndReason(StrEnum):
    EXPIRED = "expired"
    FOUNDER_ENDED = "founder_ended"
    TURN_BUDGET = "turn_budget"


@dataclass(frozen=True)
class SessionConfig:
    initial_seconds: float = 120.0
    extension_seconds: float = 120.0
    max_extensions: int = 4
    max_agent_turns: int = 40

    @property
    def max_total_seconds(self) -> float:
        return self.initial_seconds + self.max_extensions * self.extension_seconds


@dataclass(frozen=True)
class SessionEvent:
    seq: int
    type: str
    at: float
    data: dict[str, object]


def format_sse(event: SessionEvent) -> str:
    """One server-sent event. Control metadata only; `id` lets an observer resume."""
    body = json.dumps({"type": event.type, "at": event.at, **event.data}, sort_keys=True)
    return f"id: {event.seq}\nevent: {event.type}\ndata: {body}\n\n"


@dataclass
class Session:
    session_id: str
    roster: tuple[AgentProfile, ...]
    config: SessionConfig = field(default_factory=SessionConfig)
    clock: Callable[[], float] = field(default=lambda: 0.0)

    status: SessionStatus = SessionStatus.RUNNING
    end_reason: EndReason | None = None
    version: int = 0
    extensions: int = 0
    agent_turns: int = 0
    events: list[SessionEvent] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._lock = threading.Lock()
        self._remaining = self.config.initial_seconds
        self._anchor: float | None = None

    # --- Creation ----------------------------------------------------------------------------

    @classmethod
    def start(
        cls, actor: Actor, session_id: str, roster: tuple[AgentProfile, ...],
        clock: Callable[[], float], config: SessionConfig | None = None,
    ) -> "Session":
        """Only the founder starts a session. There is no other way to create one."""
        _require_founder(actor)
        if not roster:
            raise MissionControlError("empty_roster")
        session = cls(session_id=session_id, roster=roster, config=config or SessionConfig(),
                      clock=clock)
        now = clock()
        session._anchor = now
        session._emit("session_started", now, seconds=session.config.initial_seconds,
                      agents=[p.agent_id for p in roster])
        return session

    # --- Time --------------------------------------------------------------------------------

    def _remaining_at(self, now: float) -> float:
        if self.status is SessionStatus.RUNNING and self._anchor is not None:
            return max(self._remaining - (now - self._anchor), 0.0)
        return self._remaining

    def remaining_seconds(self) -> float:
        with self._lock:
            return self._remaining_at(self.clock())

    def _freeze(self, now: float) -> None:
        self._remaining = self._remaining_at(now)
        self._anchor = None

    def _expire_if_due(self, now: float) -> None:
        if self.status is SessionStatus.RUNNING and self._remaining_at(now) <= 0.0:
            self._remaining, self._anchor = 0.0, None
            self._end(EndReason.EXPIRED, now)

    def tick(self) -> SessionStatus:
        """Apply any expiry that is due. Safe to call at any time and from any thread."""
        with self._lock:
            self._expire_if_due(self.clock())
            return self.status

    # --- Internals ---------------------------------------------------------------------------

    def _emit(self, type_: str, now: float, **data: object) -> None:
        self.version += 1
        self.events.append(SessionEvent(len(self.events) + 1, type_, now, dict(data)))

    def _end(self, reason: EndReason, now: float) -> None:
        self.status, self.end_reason = SessionStatus.ENDED, reason
        self._emit("session_ended", now, reason=reason.value, agent_turns=self.agent_turns)

    def _command(self, actor: Actor, expected_version: int | None) -> float:
        """Common preamble, called with the lock held."""
        _require_founder(actor)
        now = self.clock()
        self._expire_if_due(now)
        if expected_version is not None and expected_version != self.version:
            raise MissionControlError("version_conflict")
        if self.status is SessionStatus.ENDED:
            raise MissionControlError("session_ended")
        return now

    # --- Founder commands --------------------------------------------------------------------

    def pause(self, actor: Actor, expected_version: int | None = None) -> None:
        with self._lock:
            now = self._command(actor, expected_version)
            if self.status is not SessionStatus.RUNNING:
                raise MissionControlError("invalid_transition")
            self._freeze(now)
            self.status = SessionStatus.PAUSED
            self._emit("paused", now, remaining=self._remaining)

    def resume(self, actor: Actor, expected_version: int | None = None) -> None:
        with self._lock:
            now = self._command(actor, expected_version)
            if self.status is not SessionStatus.PAUSED:
                raise MissionControlError("invalid_transition")
            self.status, self._anchor = SessionStatus.RUNNING, now
            self._emit("resumed", now, remaining=self._remaining)

    def join(self, actor: Actor, expected_version: int | None = None) -> None:
        """The founder joins: the countdown freezes and agents address the founder only."""
        with self._lock:
            now = self._command(actor, expected_version)
            if self.status is SessionStatus.FOUNDER_JOINED:
                raise MissionControlError("invalid_transition")
            self._freeze(now)
            self.status = SessionStatus.FOUNDER_JOINED
            self._emit("founder_joined", now, remaining=self._remaining)

    def leave(self, actor: Actor, expected_version: int | None = None) -> None:
        """The founder leaves: the countdown resumes."""
        with self._lock:
            now = self._command(actor, expected_version)
            if self.status is not SessionStatus.FOUNDER_JOINED:
                raise MissionControlError("invalid_transition")
            self.status, self._anchor = SessionStatus.RUNNING, now
            self._emit("founder_left", now, remaining=self._remaining)

    def extend(self, actor: Actor, increments: int = 1, expected_version: int | None = None) -> None:
        """Add 120 seconds per increment, within the fixed number of extensions."""
        with self._lock:
            now = self._command(actor, expected_version)
            if isinstance(increments, bool) or not isinstance(increments, int) or increments < 1:
                raise MissionControlError("invalid_increment")
            if self.extensions + increments > self.config.max_extensions:
                raise MissionControlError("extension_limit")
            self._remaining = self._remaining_at(now) + increments * self.config.extension_seconds
            if self._anchor is not None:
                self._anchor = now
            self.extensions += increments
            self._emit("extended", now, extensions=self.extensions, remaining=self._remaining)

    def end(self, actor: Actor, expected_version: int | None = None) -> None:
        with self._lock:
            now = self._command(actor, expected_version)
            self._freeze(now)
            self._end(EndReason.FOUNDER_ENDED, now)

    def founder_message(
        self, actor: Actor, text: str, expected_version: int | None = None
    ) -> ResponsePlan | Clarification:
        """The founder, joined, says something. Who answers, and in what order, or a question
        back if it is unclear who is meant. The text itself is never stored or emitted."""
        with self._lock:
            now = self._command(actor, expected_version)
            if self.status is not SessionStatus.FOUNDER_JOINED:
                raise MissionControlError("founder_not_joined")
            resolved = resolve_addressees(text, self.roster)
            if isinstance(resolved, Clarification):
                self._emit("clarification_requested", now, reason=resolved.reason,
                           candidates=list(resolved.candidates))
                return resolved
            plan = plan_responses(resolved, text, self.roster)
            self._emit("founder_addressed", now, order=list(plan.order),
                       everyone=resolved.everyone)
            return plan

    # --- Agent turns -------------------------------------------------------------------------

    def begin_agent_turn(self, speaker: Actor, recipient: str) -> int:
        """An agent is about to speak. Refused unless the session is live and the addressing
        rule holds. Returns the turn number. Counts against the turn budget."""
        if speaker.role is not Role.AGENT:
            raise MissionControlError("not_an_agent")
        known = {p.agent_id for p in self.roster}
        if speaker.subject not in known:
            raise MissionControlError("unknown_agent")
        with self._lock:
            now = self.clock()
            self._expire_if_due(now)
            if self.status is SessionStatus.ENDED:
                raise MissionControlError("session_ended")
            if self.status is SessionStatus.PAUSED:
                raise MissionControlError("session_paused")
            if self.status is SessionStatus.FOUNDER_JOINED and recipient != FOUNDER:
                raise MissionControlError("address_founder_only")
            if recipient != FOUNDER and recipient not in known:
                raise MissionControlError("unknown_recipient")
            if recipient == speaker.subject:
                raise MissionControlError("self_address")
            self.agent_turns += 1
            self._emit("turn_started", now, speaker=speaker.subject, recipient=recipient,
                       turn=self.agent_turns)
            if self.agent_turns >= self.config.max_agent_turns:
                self._freeze(now)
                self._end(EndReason.TURN_BUDGET, now)
            return self.agent_turns

    # --- Observation -------------------------------------------------------------------------

    def events_since(self, actor: Actor, last_seq: int = 0) -> tuple[SessionEvent, ...]:
        """Replay for a (re)connecting observer. Founder only."""
        _require_founder(actor)
        with self._lock:
            self._expire_if_due(self.clock())
            return tuple(e for e in self.events if e.seq > max(last_seq, 0))

    def snapshot(self, actor: Actor) -> dict[str, object]:
        _require_founder(actor)
        with self._lock:
            self._expire_if_due(self.clock())
            return {
                "session_id": self.session_id, "status": self.status.value,
                "end_reason": self.end_reason.value if self.end_reason else None,
                "remaining_seconds": round(self._remaining_at(self.clock()), 3),
                "extensions": self.extensions, "agent_turns": self.agent_turns,
                "version": self.version,
            }


def _require_founder(actor: Actor) -> None:
    if actor.role is not Role.FOUNDER or not actor.subject:
        raise MissionControlError("not_founder")
