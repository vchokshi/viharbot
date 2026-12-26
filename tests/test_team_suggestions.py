"""Full team by default, synthesis last, and Charlie's display-only suggestions.

Covers `finish_blocker` (the application refuses a finish while synthesis could still run), the
lenient parsing of suggestions (a long or malformed suggestion must never fail a run), that
suggestions are kept only from a finish the application accepted, and that nothing in a proposed
agent can name something executable.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from orchestration_helpers import C, FIXED_TIME_BUDGET, Script, delegate, finish, make_step, with_steps
from pipeline_fixtures import RID, URLS, FakeSend
from viharbot import web_app
from viharbot.chat_models import TeamSuggestions, suggestions_from
from viharbot.iterative_execution import run_iterative_pipeline
from viharbot.orchestration_planner import ORCHESTRATION_INSTRUCTIONS
from viharbot.orchestration_policy import OrchestrationAction, finish_blocker
from viharbot.orchestration_state import (
    ExecutionBudget,
    ProposedAgent,
    rejection_notice,
)
from viharbot.orchestration_view import build_orchestration_meta

SERVICE_URLS = {"fact_check": "u-f", "source_quality": "u-s", "privacy_review": "u-p",
                "synthesis": "u-y"}
QUESTIONS = ["What data does this bucket hold?", "Who can read it today?"]
AGENT = {"name": "Cloud Config Auditor", "purpose": "Checks bucket policies against a baseline.",
         "why_it_helps": "Confirms exposure instead of inferring it."}


def run(decide, **kwargs):
    kwargs.setdefault("budget", FIXED_TIME_BUDGET)
    return run_iterative_pipeline(
        "q", RID, research_url="u-r", security_url="u-sec",
        specialist_urls=kwargs.pop("specialist_urls", SERVICE_URLS), send=FakeSend(),
        decide=decide, **kwargs)


def finish_with(**fields):
    return OrchestrationAction(action="finish", rationale="Team done.", **fields)


# ---- finish_blocker --------------------------------------------------------------------------

def research_and_security():
    return with_steps(make_step(C.RESEARCH), make_step(C.SECURITY_ASSESSMENT, based_on={"research": 1}))


def test_finish_waits_for_synthesis_when_synthesis_could_run():
    state = research_and_security()
    assert finish_blocker(state, (C.SYNTHESIS,)) == "synthesis_pending"


def test_finish_is_allowed_when_synthesis_is_not_authorizable():
    # No synthesis service, no time or no repeats left: the application never demands the impossible.
    assert finish_blocker(research_and_security(), ()) is None


def test_final_evaluation_only_needs_the_mandatory_results():
    state = research_and_security()
    assert finish_blocker(state, (C.SYNTHESIS,), final_evaluation=True) is None


def test_mandatory_results_are_still_required_first():
    assert finish_blocker(with_steps(make_step(C.RESEARCH)), (C.SYNTHESIS,)) == "mandatory_missing"


def test_a_current_synthesis_lets_the_team_finish():
    state = research_and_security()
    state.completed_steps.append(
        make_step(C.SYNTHESIS, based_on={"research": 1, "security_assessment": 1}))
    assert finish_blocker(state, (C.SYNTHESIS,)) is None


def test_the_rejection_notice_tells_charlie_what_to_do():
    notice = rejection_notice("synthesis_pending").result_summary
    assert "synthesis_pending" in notice and "Request synthesis" in notice
    # Other codes keep the plain, content-free wording.
    assert rejection_notice("execution_budget").result_summary == (
        "The application rejected your last action: execution_budget.")


# ---- the live loop ---------------------------------------------------------------------------

def test_an_early_finish_is_rejected_until_synthesis_has_run():
    script = Script(delegate(C.RESEARCH), delegate(C.SECURITY_ASSESSMENT),
                    finish_with(follow_up_questions=["too soon?"]),
                    delegate(C.SYNTHESIS), finish_with(follow_up_questions=QUESTIONS))
    result = run(script)
    state = result.orchestration
    assert [s.capability for s in state.completed_steps][-1] is C.SYNTHESIS
    assert (state.completion_kind, state.completion_reason) == ("charlie_approved", "charlie_finished")
    assert state.rejected_actions == 1
    # The planner was told why the first finish was refused.
    assert "synthesis_pending" in script.calls[3]["notice"]
    # Finishing is not offered until synthesis is current: not at the refused finish (call 3), not
    # while synthesis is requested (call 4), only after it ran (call 5).
    assert [c["finish_allowed"] for c in script.calls[2:]] == [False, False, True]


def test_suggestions_come_only_from_the_finish_the_application_accepted():
    script = Script(delegate(C.RESEARCH), delegate(C.SECURITY_ASSESSMENT),
                    finish_with(follow_up_questions=["from the rejected finish"]),
                    delegate(C.SYNTHESIS), finish_with())
    state = run(script).orchestration
    assert state.follow_up_questions == [] and state.proposed_agents == []


def test_accepted_finish_suggestions_are_stored_and_reach_the_response():
    script = Script(delegate(C.RESEARCH), delegate(C.SECURITY_ASSESSMENT), delegate(C.SYNTHESIS),
                    finish_with(follow_up_questions=QUESTIONS, proposed_agents=[AGENT]))
    result = run(script)
    state = result.orchestration
    assert state.follow_up_questions == QUESTIONS
    assert [a.name for a in state.proposed_agents] == ["Cloud Config Auditor"]
    response = web_app.build_chat_response(
        result.to_legacy_dict(), RID, build_orchestration_meta(result), None, suggestions_from(state))
    body = response.model_dump(exclude_unset=True)
    assert body["suggestions"]["follow_up_questions"] == QUESTIONS
    assert body["suggestions"]["proposed_agents"][0]["purpose"].startswith("Checks bucket")


def test_a_response_without_suggestions_omits_the_field():
    script = Script(delegate(C.RESEARCH), delegate(C.SECURITY_ASSESSMENT), delegate(C.SYNTHESIS),
                    finish_with())
    result = run(script)
    assert suggestions_from(result.orchestration) is None
    response = web_app.build_chat_response(
        result.to_legacy_dict(), RID, build_orchestration_meta(result), None, None)
    assert "suggestions" not in response.model_dump(exclude_unset=True)


def test_suggestions_on_a_delegate_are_never_stored():
    script = Script(
        OrchestrationAction(action="delegate", capability="research", rationale="r",
                            follow_up_questions=["ignored"], proposed_agents=[AGENT]),
        delegate(C.SECURITY_ASSESSMENT), delegate(C.SYNTHESIS), finish_with())
    state = run(script).orchestration
    assert state.follow_up_questions == [] and state.proposed_agents == []


def test_without_a_synthesis_service_the_team_may_finish_early():
    urls = {k: v for k, v in SERVICE_URLS.items() if k != "synthesis"}
    script = Script(delegate(C.RESEARCH), delegate(C.SECURITY_ASSESSMENT), finish_with())
    result = run(script, specialist_urls=urls)
    assert result.orchestration.completion_reason == "charlie_finished"


# ---- parsing: lenient on length, strict on shape ---------------------------------------------

def test_over_long_and_excess_suggestions_are_clipped_not_rejected():
    action = finish_with(
        follow_up_questions=["q" * 500, "second", "third", "fourth, dropped"],
        proposed_agents=[{**AGENT, "name": "n" * 90, "purpose": "p" * 400}] + [AGENT] * 5)
    assert len(action.follow_up_questions) == 3 and len(action.follow_up_questions[0]) == 200
    assert len(action.proposed_agents) == 3
    assert len(action.proposed_agents[0].name) == 40 and len(action.proposed_agents[0].purpose) == 200


@pytest.mark.parametrize("bad", ["a string", 7, {"name": "x"}, None])
def test_malformed_suggestion_containers_become_empty(bad):
    action = OrchestrationAction.model_validate(
        {"action": "finish", "rationale": "r", "follow_up_questions": bad, "proposed_agents": bad})
    assert action.follow_up_questions == () and action.proposed_agents == ()


def test_a_proposal_cannot_carry_anything_executable():
    # Extra keys (a URL, a service, a model alias, a permission) make the whole proposal be dropped.
    smuggled = [{**AGENT, "service": "http://evil"}, {**AGENT, "model_alias": "gpt-6.1-sol"},
                {**AGENT, "permissions": ["all"]}, {"name": "No purpose"}, "just text", 42]
    action = finish_with(proposed_agents=smuggled + [AGENT])
    assert [a.name for a in action.proposed_agents] == ["Cloud Config Auditor"]
    assert set(ProposedAgent.model_fields) == {"name", "purpose", "why_it_helps"}


def test_the_public_models_are_bounded_and_closed():
    with pytest.raises(ValidationError):
        TeamSuggestions(follow_up_questions=["a", "b", "c", "d"])
    with pytest.raises(ValidationError):
        TeamSuggestions.model_validate({"follow_up_questions": [], "service": "x"})
    with pytest.raises(ValidationError):
        ProposedAgent(name="x", purpose="y", why_it_helps="z", url="http://x")


# ---- budgets and instructions ----------------------------------------------------------------

def test_the_default_budget_fits_the_full_team():
    budget = ExecutionBudget()
    # research, security, fact check, source quality, privacy, Sage, synthesis, plus a repeat
    assert budget.max_executions >= 8 and budget.max_decisions >= budget.max_executions + 1


def test_the_instructions_ask_for_the_full_team_synthesis_last_and_proposals():
    text = ORCHESTRATION_INSTRUCTIONS
    assert "full team by default" in text
    assert "synthesis last" in text
    assert "follow_up_questions" in text and "proposed_agents" in text
    assert "does not exist, cannot run and gets no permissions" in text
    assert "Finish as soon as the evidence is sufficient" not in text
