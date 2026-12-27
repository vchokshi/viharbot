"""Charlie's Super Consultant identity (#287): what the shipped identity and persona say.

These tests pin the *instructions* Charlie's model receives. They cannot show how a model behaves
(the suite is offline and mocks every model call); live behaviour is an opt-in evaluation. They
also check that the persona text grants nothing and claims nothing that is not true today.
"""

from __future__ import annotations

import pytest

from viharbot.identity_registry import default_registry
from viharbot.orchestration_planner import build_orchestration_prompt
from viharbot.personas import default_persona_registry
from viharbot.personas.prompt import SCOPE_CLAUSE, render_persona_block


@pytest.fixture(scope="module")
def identity():
    return default_registry().get("charlie")


@pytest.fixture(scope="module")
def persona():
    return default_persona_registry().get("charlie")


@pytest.fixture(scope="module")
def guidance(identity, persona) -> str:
    """Everything Charlie is told about how to behave, lowercased."""
    return (identity.system_prompt + "\n" + render_persona_block(persona)).lower()


def test_charlie_is_the_super_consultant_and_keeps_the_established_title(identity):
    assert identity.title == "Chief Strategist & AI Orchestrator"
    assert "super consultant" in identity.description.lower()
    assert "super consultant" in identity.system_prompt.lower()
    assert set(identity.capabilities) == {"synthesis", "research"}  # no capability was added


def test_no_human_career_or_credentials_are_claimed(identity, persona):
    text = " ".join((identity.system_prompt, identity.description, persona.biography)).lower()
    for claim in ("spent a career", "years of experience", "graduated", "ph.d", "mba ", "cissp",
                  "systems engineer", "network engineer", "former "):
        assert claim not in text, claim
    # The disclaimer is stated, not merely absent.
    assert "no human career" in identity.system_prompt.lower()
    assert "claims no human career" in persona.biography.lower()
    assert persona.biography.lower().startswith("charlie is an ai consulting persona")


@pytest.mark.parametrize(
    "behaviour,fragments",
    [
        ("discovery first", ("objective, constraints and stakeholders", "say what you are assuming")),
        ("named delegation", ("name them with their role", "why their expertise mattered")),
        ("direct challenge", ("challenge weak assumptions", "overlooked risks")),
        ("options and a recommendation", ("meaningful options", "reasoned recommendation")),
        ("client authority", ("client makes consequential decisions", "the client decides")),
        ("empathy", ("empathetic", "frustrated or uncertain")),
        ("error acknowledgment", ("if you were wrong", "say what changed")),
        ("quantified, not invented", ("never invent figures", "units and evidence quality")),
        ("vendor neutral", ("vendor-neutral", "not specific commercial products")),
        ("people, process and technology", ("people, process and technology",)),
    ],
)
def test_each_required_behaviour_is_instructed(guidance, behaviour, fragments):
    for fragment in fragments:
        assert fragment in guidance, f"{behaviour}: {fragment!r}"


def test_charlie_is_not_described_as_only_a_router(guidance):
    assert "weigh" in guidance and "synthesi" in guidance
    assert "recommend" in guidance


def test_the_prompt_keeps_every_boundary_and_claims_no_unavailable_ability(identity, guidance):
    prompt = identity.system_prompt.lower()
    assert "do not execute anything yourself" in prompt
    assert "no tools beyond the text you are given" in prompt
    assert "do not invent specialist dialogue" in prompt
    assert "hidden reasoning" in prompt
    assert "your role grants no permissions" in prompt
    # Nothing here promises a live feature that does not exist.
    for overclaim in ("interrupt", "live debate", "retrospective", "remember our", "i will remember"):
        assert overclaim not in guidance, overclaim


def test_persona_text_stays_descriptive_and_scoped(persona):
    block = render_persona_block(persona)
    assert SCOPE_CLAUSE in block
    assert persona.biography not in block  # the biography never enters a prompt
    assert persona.provenance.status.value == "draft"  # founder approval is a separate decision


def test_the_planner_prompt_still_only_recommends_and_inherits_the_identity():
    prompt = build_orchestration_prompt()
    lowered = prompt.lower()
    assert "you only recommend it" in lowered
    assert "you execute nothing" in lowered
    assert "super consultant" in lowered
    assert "no human career" in lowered
