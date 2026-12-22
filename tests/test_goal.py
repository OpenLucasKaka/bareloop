from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from bareloop.goal import (
    GoalController,
    GoalDecision,
    GoalStatus,
    OpenAIGoalEvaluator,
    create_goal_controller,
    parse_goal_decision,
)


def test_first_instruction_stays_condition_and_later_input_is_feedback() -> None:
    controller = GoalController(lambda *_args: GoalDecision(True, "done"))

    first = controller.accept_user_input("Fix login and run tests")
    first.status = GoalStatus.COMPLETED
    second = controller.accept_user_input("It still fails; continue")

    assert second is first
    assert second.condition == "Fix login and run tests"
    assert second.feedback == ["It still fails; continue"]
    assert second.status == GoalStatus.ACTIVE


def test_leaving_goal_mode_clears_persistent_goal() -> None:
    controller = GoalController(lambda *_args: GoalDecision(True, "done"))
    controller.accept_user_input("first goal")

    controller.leave_goal_mode()
    controller.enter_goal_mode()
    state = controller.accept_user_input("next goal")

    assert state.condition == "next goal"
    assert state.feedback == []


def test_incomplete_decision_blocks_until_cap_then_returns_control() -> None:
    controller = GoalController(
        lambda *_args: GoalDecision(False, "more work"),
        max_incomplete_checks=2,
    )
    state = controller.accept_user_input("finish task")

    first = controller.evaluate_stop([{"role": "assistant", "content": "attempt 1"}])
    second = controller.evaluate_stop([{"role": "assistant", "content": "attempt 2"}])

    assert first == GoalDecision(False, "more work")
    assert second.impossible is True
    assert "limit reached" in second.reason
    assert state.status == GoalStatus.BLOCKED
    assert state.iterations == 2


def test_evaluator_error_blocks_goal_without_claiming_completion() -> None:
    def fail(*_args):
        raise RuntimeError("provider unavailable")

    controller = GoalController(fail)
    state = controller.accept_user_input("finish task")

    decision = controller.evaluate_stop([])

    assert decision.ok is False
    assert decision.impossible is True
    assert "provider unavailable" in decision.reason
    assert state.status == GoalStatus.BLOCKED


@pytest.mark.parametrize(
    "content",
    [
        "not-json",
        "[]",
        '{"ok": true, "reason": "done", "impossible": true}',
        '{"ok": false, "reason": "", "impossible": false}',
    ],
)
def test_parse_goal_decision_rejects_malformed_contract(content: str) -> None:
    with pytest.raises(ValueError):
        parse_goal_decision(content)


def test_live_evaluator_uses_separate_messages_and_persistent_goal_payload() -> None:
    calls = []
    response = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content='{"ok": false, "reason": "run tests", "impossible": false}'
                )
            )
        ]
    )
    api_client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(create=lambda **kwargs: calls.append(kwargs) or response)
        )
    )
    evaluator = OpenAIGoalEvaluator(api_client=api_client, model="test-model")
    evidence = [{"role": "tool", "content": "edited login.py"}]

    decision = evaluator("fix login", ["still broken"], evidence)

    assert decision == GoalDecision(False, "run tests")
    assert calls[0]["model"] == "test-model"
    assert calls[0]["messages"][0]["role"] == "system"
    payload = json.loads(calls[0]["messages"][1]["content"])
    assert payload == {
        "goal": "fix login",
        "feedback": ["still broken"],
        "evidence": evidence,
    }


def test_only_direct_goal_mode_input_updates_goal(monkeypatch: pytest.MonkeyPatch) -> None:
    from bareloop import main

    controller = GoalController(lambda *_args: GoalDecision(True, "done"))
    messages = [{"role": "system", "content": "system"}]
    calls = []
    monkeypatch.setattr(main, "trigger_hook", lambda *_args: None)
    monkeypatch.setattr(main, "agent_loop", lambda *args: calls.append(args))

    main.run_agent_turn_locked(
        messages,
        SimpleNamespace(),
        "fix login",
        main.AgentMode.GOAL,
        controller,
    )
    main.run_agent_turn_locked(
        messages,
        SimpleNamespace(),
        None,
        main.AgentMode.GOAL,
        controller,
    )

    assert controller.active is not None
    assert controller.active.condition == "fix login"
    assert controller.active.feedback == []
    assert len(calls) == 2


def _response(content: str, *, usage=None, tool_calls=None):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content, tool_calls=tool_calls))],
        usage=usage,
    )


def _prepare_agent_loop(monkeypatch: pytest.MonkeyPatch, replies: list[SimpleNamespace]):
    from bareloop import loop

    class NoLoading:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

    responses = iter(replies)
    model_calls = []

    def create(**kwargs):
        model_calls.append(kwargs)
        return next(responses)

    monkeypatch.setattr(loop, "ModelLoading", NoLoading)
    monkeypatch.setattr(loop, "consume_cron_queue", lambda: [])
    monkeypatch.setattr(loop, "load_memories", lambda _messages: "")
    monkeypatch.setattr(loop, "schedule_memory_maintenance", lambda _messages: None)
    monkeypatch.setattr(loop, "persist_run_telemetry", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(loop, "trigger_hook", lambda *_args: None)
    monkeypatch.setattr(loop, "inject_background_results", lambda _messages: None)
    monkeypatch.setattr(loop, "tool_budget_result", lambda messages: messages)
    monkeypatch.setattr(loop, "micro_compact", lambda messages: messages)
    monkeypatch.setattr(loop, "get_tool_schemas", lambda: [])
    monkeypatch.setattr(
        loop,
        "tokenizer",
        SimpleNamespace(apply_chat_template=lambda *_args, **_kwargs: []),
    )
    monkeypatch.setattr(
        loop.client,
        "chat",
        SimpleNamespace(completions=SimpleNamespace(create=create)),
    )
    return loop, model_calls


def test_incomplete_goal_continues_same_loop_then_finalizes_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    loop, model_calls = _prepare_agent_loop(
        monkeypatch, [_response("attempt one"), _response("done")]
    )
    decisions = iter(
        [
            GoalDecision(False, "run tests"),
            GoalDecision(True, "verified"),
        ]
    )
    controller = GoalController(lambda *_args: next(decisions))
    controller.accept_user_input("fix login")
    stop_events = []
    memory_turns = []
    monkeypatch.setattr(
        loop,
        "trigger_hook",
        lambda event, *_args: stop_events.append(event) or None,
    )
    monkeypatch.setattr(
        loop,
        "schedule_memory_maintenance",
        lambda messages: memory_turns.append(messages),
    )
    messages = [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "fix login"},
    ]

    loop.agent_loop(
        messages,
        SimpleNamespace(write=lambda **_kwargs: None),
        loop.AgentMode.GOAL,
        controller,
    )

    assert len(model_calls) == 2
    assert (
        sum(message.get("content", "").startswith("[Goal still active]") for message in messages)
        == 1
    )
    assert stop_events == ["Stop"]
    assert len(memory_turns) == 1
    assert controller.active is not None
    assert controller.active.status == GoalStatus.COMPLETED


def test_impossible_goal_returns_control_without_finalizers(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    loop, model_calls = _prepare_agent_loop(monkeypatch, [_response("need user input")])
    controller = GoalController(
        lambda *_args: GoalDecision(False, "missing credentials", impossible=True)
    )
    controller.accept_user_input("deploy service")
    stop_events = []
    memory_turns = []
    monkeypatch.setattr(
        loop,
        "trigger_hook",
        lambda event, *_args: stop_events.append(event) or None,
    )
    monkeypatch.setattr(
        loop,
        "schedule_memory_maintenance",
        lambda messages: memory_turns.append(messages),
    )

    loop.agent_loop(
        [
            {"role": "system", "content": "system"},
            {"role": "user", "content": "deploy service"},
        ],
        SimpleNamespace(write=lambda **_kwargs: None),
        loop.AgentMode.GOAL,
        controller,
    )

    assert len(model_calls) == 1
    assert stop_events == []
    assert memory_turns == []
    assert "[goal blocked] missing credentials" in (capsys.readouterr().out + caplog.text)


@pytest.mark.parametrize(
    ("rounds", "tokens", "expected_calls", "error"),
    [
        pytest.param("1", "", 2, "round budget", id="incomplete-last-round"),
        pytest.param("", "4", 1, "token budget", id="worker-at-limit"),
        pytest.param("", "6", 2, "token budget", id="evaluator-over-limit"),
        pytest.param("2", "11", 3, "token budget", id="continuation-at-limit"),
        pytest.param("2", "14", 4, "token budget", id="evaluation-at-limit"),
        pytest.param("2", "15", 4, None, id="verified-on-last-round"),
    ],
)
def test_goal_budgets_gate_worker_and_evaluator_calls(
    monkeypatch: pytest.MonkeyPatch,
    rounds: str,
    tokens: str,
    expected_calls: int,
    error: str | None,
) -> None:
    monkeypatch.setenv("BARELOOP_GOAL_MAX_ROUNDS", rounds)
    monkeypatch.setenv("BARELOOP_GOAL_MAX_TOKENS", tokens)
    worker = SimpleNamespace(total_tokens=4)
    evaluator = SimpleNamespace(prompt_tokens=2, completion_tokens=1)
    loop, calls = _prepare_agent_loop(
        monkeypatch,
        [
            _response("first attempt", usage=worker),
            _response('{"ok": false, "reason": "check again"}', usage=evaluator),
            _response("revised answer", usage=worker),
            _response('{"ok": true, "reason": "verified"}', usage=evaluator),
        ],
    )
    finalizers = []
    monkeypatch.setattr(loop, "trigger_hook", lambda event, *_args: finalizers.append(event))
    monkeypatch.setattr(loop, "schedule_memory_maintenance", lambda _: finalizers.append("memory"))
    controller = create_goal_controller()
    state = controller.accept_user_input("finish task")
    messages = [{"role": "user", "content": state.condition}]

    result = loop.agent_loop(
        messages, SimpleNamespace(write=lambda **_: None), loop.AgentMode.GOAL, controller
    )

    assert len(calls) == expected_calls
    assert all(("tools" in call) == (i % 2 == 0) for i, call in enumerate(calls))
    assert messages[-1]["role"] == "assistant"
    continuations = [m for m in messages if m["content"].startswith("[Goal still active]")]
    assert len(continuations) == (1 if expected_calls > 2 else 0)
    if error:
        assert not result.completed
        assert result.termination == loop.RunTermination.GOAL_BLOCKED
        assert state.status == GoalStatus.BLOCKED
        assert result.error == state.last_reason
        assert error in result.error
        assert finalizers == []
    else:
        assert result.completed
        assert result.final_output == "revised answer"
        assert state.status == GoalStatus.COMPLETED
        assert finalizers == ["Stop", "memory"]


@pytest.mark.parametrize("missing", ["worker", "evaluator"])
def test_token_budget_stops_on_unreported_usage(
    monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    usage = SimpleNamespace(total_tokens=1)
    replies = [
        _response("answer", usage=usage),
        _response('{"ok":true,"reason":"done"}', usage=usage),
    ]
    replies[0 if missing == "worker" else 1].usage = None
    loop, calls = _prepare_agent_loop(monkeypatch, replies)
    controller = GoalController(OpenAIGoalEvaluator(), max_tokens=10)
    controller.accept_user_input("finish task")

    result = loop.agent_loop(
        [], SimpleNamespace(write=lambda **_: None), loop.AgentMode.GOAL, controller
    )

    assert not result.completed
    assert "usage unavailable" in result.error
    assert len(calls) == (1 if missing == "worker" else 2)


@pytest.mark.parametrize(
    ("initial_tokens", "reason", "last_role"),
    [(2, "round budget", "tool"), (6, "token budget", "user")],
)
def test_only_direct_user_input_renews_budgets_after_tool_request(
    monkeypatch: pytest.MonkeyPatch,
    initial_tokens: int,
    reason: str,
    last_role: str,
) -> None:
    from bareloop import main

    tool = SimpleNamespace(id="call_one", function=SimpleNamespace(name="fake", arguments="{}"))
    usage = SimpleNamespace(total_tokens=2)
    loop, calls = _prepare_agent_loop(
        monkeypatch,
        [
            _response("", usage=SimpleNamespace(total_tokens=initial_tokens), tool_calls=[tool]),
            _response("answer", usage=usage),
            _response('{"ok":true,"reason":"verified"}', usage=usage),
        ],
    )
    monkeypatch.setattr(main, "wait_for_mcp_init", lambda: None)
    monkeypatch.setattr(
        loop, "trigger_hook", lambda event, *_: "blocked" if event == "PreToolUse" else None
    )
    controller = GoalController(OpenAIGoalEvaluator(), max_rounds=1, max_tokens=5)
    messages = []
    trace = SimpleNamespace(write=lambda **_: None)

    def run(prompt):
        return main.run_agent_turn_locked(messages, trace, prompt, loop.AgentMode.GOAL, controller)

    first = run("finish task")
    assert not first.completed
    assert reason in first.error
    assert messages[-1]["role"] == last_role
    assert not run(None).completed
    assert len(calls) == 1

    assert run("try again").completed
    assert len(calls) == 3
    assert controller.active is not None
    assert controller.active.condition == "finish task"
    assert controller.active.feedback == ["try again"]


def test_normal_mode_ignores_goal_budgets(monkeypatch: pytest.MonkeyPatch) -> None:
    loop, calls = _prepare_agent_loop(monkeypatch, [_response("answer")])
    controller = GoalController(OpenAIGoalEvaluator(), max_rounds=1, max_tokens=1)
    state = controller.accept_user_input("finish task")

    result = loop.agent_loop(
        [], SimpleNamespace(write=lambda **_: None), loop.AgentMode.NORMAL, controller
    )

    assert result.completed
    assert len(calls) == 1
    assert state.worker_rounds == 0
    assert state.status == GoalStatus.ACTIVE


@pytest.mark.parametrize(
    ("name", "value"), [("BARELOOP_GOAL_MAX_ROUNDS", "0"), ("BARELOOP_GOAL_MAX_TOKENS", "many")]
)
def test_goal_limits_must_be_positive_integers(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=name):
        create_goal_controller()


def test_invalid_budget_only_prevents_entering_goal_mode(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from bareloop import main

    monkeypatch.setenv("BARELOOP_GOAL_MAX_TOKENS", "-1")
    for name in ("init_hooks", "start_background_mcp_init", "_scan_skills", "start_cron_scheduler"):
        monkeypatch.setattr(main, name, lambda *_args: None)
    monkeypatch.setattr(main, "TraceWriter", lambda: SimpleNamespace(write=lambda **_: None))
    monkeypatch.setattr(main, "build_system", lambda: "system")
    modes = []

    async def choose_mode(mode):
        modes.append(mode)
        if len(modes) == 1:
            return "next", None, main.AgentMode.GOAL
        return "quit", None, mode

    monkeypatch.setattr(main, "wait_for_cli_event", choose_mode)
    main.create_session()

    assert modes == [main.AgentMode.NORMAL, main.AgentMode.NORMAL]
    assert "BARELOOP_GOAL_MAX_TOKENS" in capsys.readouterr().out
