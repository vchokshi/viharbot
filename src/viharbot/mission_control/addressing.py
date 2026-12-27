"""Who the founder is talking to, and in what order they answer (issue #304).

Deterministic and pure. Resolving names is a heuristic over the founder's own text, so anything
unclear becomes a `Clarification` rather than a guess. Ordering uses overlap between the message
and each agent's declared expertise; it is a stable, explainable tie-breaker, not a judgment of
who is right. The roster is data: nothing here depends on a team size.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from ..identity_registry import AgentRegistry

EVERYONE = ("all", "everyone", "everybody", "team", "all of you", "you all", "y'all")
_STOP = frozenset(
    "a an and are as at be by for from how in is it of on or the to what when where which who "
    "why with you your we our i me my do does can could should would about this that".split())


@dataclass(frozen=True)
class AgentProfile:
    agent_id: str
    names: tuple[str, ...]  # display names and aliases the founder might use
    expertise: tuple[str, ...] = ()


@dataclass(frozen=True)
class Addressing:
    agent_ids: tuple[str, ...]  # resolved, in roster order, no duplicates
    everyone: bool = False


@dataclass(frozen=True)
class Clarification:
    """The founder must say who they mean. `candidates` are the agents that could match."""

    reason: str  # "no_addressee" | "ambiguous"
    candidates: tuple[str, ...] = ()


@dataclass(frozen=True)
class ResponsePlan:
    """Sequential answers: each responder may take the earlier answers into account."""

    order: tuple[str, ...]
    scores: tuple[tuple[str, int], ...]
    each_sees_prior_answers: bool = True


def roster_from_registry(registry: AgentRegistry) -> tuple[AgentProfile, ...]:
    """Every registered identity. Whether one can actually speak is the caller's decision."""
    return tuple(
        AgentProfile(i.id, (i.id, i.name, i.name.split()[0]), tuple(i.expertise))
        for i in registry.list())


def _pattern(term: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![\w]){re.escape(term.lower())}(?![\w])")


def _address_segment(text: str) -> str:
    """The part of the message that names the addressees: before the first colon if there is
    one ("Nova, Cipher: what do you think?"), else the whole message."""
    head, colon, _ = text.partition(":")
    return head if colon and len(head) <= 120 else text


def resolve_addressees(text: str, roster: Sequence[AgentProfile]) -> Addressing | Clarification:
    segment = _address_segment(text).lower()
    wants_everyone = any(_pattern(term).search(segment) for term in EVERYONE)
    matched: dict[str, None] = {}
    claimed_by: dict[str, list[str]] = {}
    for profile in roster:
        for name in profile.names:
            if name.strip() and _pattern(name).search(segment):
                matched[profile.agent_id] = None
                claimed_by.setdefault(name.lower(), []).append(profile.agent_id)
    # One name that belongs to more than one agent cannot be resolved by guessing.
    shared = sorted({a for ids in claimed_by.values() if len(set(ids)) > 1 for a in ids})
    if shared:
        return Clarification("ambiguous", tuple(shared))
    if wants_everyone and matched:  # "all except Nova" and the like
        return Clarification("ambiguous", tuple(matched))
    if wants_everyone:
        return Addressing(tuple(p.agent_id for p in roster), everyone=True)
    if not matched:
        return Clarification("no_addressee", tuple(p.agent_id for p in roster))
    return Addressing(tuple(p.agent_id for p in roster if p.agent_id in matched))


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in _STOP and len(t) > 2}


def plan_responses(
    addressing: Addressing, message: str, roster: Iterable[AgentProfile]
) -> ResponsePlan:
    """Most relevant first by overlap with declared expertise; ties keep roster order."""
    words = _tokens(message)
    profiles = [p for p in roster if p.agent_id in addressing.agent_ids]
    scored = [
        (p.agent_id, len(words & set().union(*(_tokens(e) for e in p.expertise))) if p.expertise else 0)
        for p in profiles]
    ranked = sorted(enumerate(scored), key=lambda item: (-item[1][1], item[0]))
    return ResponsePlan(
        order=tuple(agent for _, (agent, _) in ranked),
        scores=tuple(score for _, score in ranked))
