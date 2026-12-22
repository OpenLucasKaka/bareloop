from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from enum import StrEnum
from time import perf_counter
from typing import Any

from bareloop.settings import PRIMARY_MODEL, client
from bareloop.telemetry import ProviderCallMetric

from .prompt_version import GOAL_GATE_SYSTEM_PROMPT

DEFAULT_STOP_HOOK_MAX_CHECKS = 8


class GoalStatus(StrEnum):
    ACTIVE = "active"
    COMPLETED = "completed"
    BLOCKED = "blocked"


@dataclass
class GoalState:
    condition: str
    feedback: list[str] = field(default_factory=list)
    status: GoalStatus = GoalStatus.ACTIVE
    iterations: int = 0
    consecutive_incomplete_checks: int = 0
    last_reason: str | None = None
    worker_rounds: int = 0
    tokens_used: int | None = 0

    def record_usage(self, call: ProviderCallMetric) -> None:
        tokens = call.total_tokens
        if tokens is None and call.input_tokens is not None and call.output_tokens is not None:
            tokens = call.input_tokens + call.output_tokens
        if tokens is None or self.tokens_used is None:
            self.tokens_used = None
        else:
            self.tokens_used += tokens

    def block(self, reason: str) -> GoalDecision:
        self.status = GoalStatus.BLOCKED
        self.last_reason = reason
        return GoalDecision(ok=False, reason=reason, impossible=True)


@dataclass(frozen=True)
class GoalDecision:
    ok: bool
    reason: str
    impossible: bool = False
    provider_call: ProviderCallMetric | None = field(default=None, compare=False, repr=False)


GoalEvaluator = Callable[[str, list[str], list[dict[str, Any]]], GoalDecision]


def parse_goal_decision(content: str) -> GoalDecision:
    try:
        value = json.loads(content)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("goal evaluator returned invalid JSON") from exc
    if not isinstance(value, dict):
        raise ValueError("goal evaluator response must be an object")

    ok = value.get("ok")
    reason = value.get("reason")
    impossible = value.get("impossible", False)
    if not isinstance(ok, bool):
        raise ValueError("goal evaluator field 'ok' must be a boolean")
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("goal evaluator field 'reason' must be a non-empty string")
    if not isinstance(impossible, bool):
        raise ValueError("goal evaluator field 'impossible' must be a boolean")
    if ok and impossible:
        raise ValueError("a completed goal cannot be impossible")
    return GoalDecision(ok=ok, reason=reason.strip(), impossible=impossible)


class OpenAIGoalEvaluator:
    def __init__(self, api_client: Any = client, model: str | None = PRIMARY_MODEL):
        self.api_client = api_client
        self.model = model

    def __call__(
        self,
        condition: str,
        feedback: list[str],
        evidence: list[dict[str, Any]],
    ) -> GoalDecision:
        payload = json.dumps(
            {"goal": condition, "feedback": feedback, "evidence": evidence},
            ensure_ascii=False,
            default=str,
        )
        started_at = perf_counter()
        response = self.api_client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": GOAL_GATE_SYSTEM_PROMPT},
                {"role": "user", "content": payload},
            ],
        )
        content = response.choices[0].message.content
        if not content:
            raise ValueError("goal evaluator returned empty content")
        call = ProviderCallMetric.succeeded_call(
            (perf_counter() - started_at) * 1000, getattr(response, "usage", None)
        )
        return replace(parse_goal_decision(content), provider_call=call)


class GoalController:
    def __init__(
        self,
        evaluator: GoalEvaluator,
        max_incomplete_checks: int = DEFAULT_STOP_HOOK_MAX_CHECKS,
        *,
        max_rounds: int | None = None,
        max_tokens: int | None = None,
    ):
        if max_incomplete_checks < 1:
            raise ValueError("max_incomplete_checks must be greater than 0")
        for name, limit in (("max_rounds", max_rounds), ("max_tokens", max_tokens)):
            if limit is not None and (type(limit) is not int or limit < 1):
                raise ValueError(f"{name} must be a positive integer")
        self.evaluator = evaluator
        self.max_incomplete_checks = max_incomplete_checks
        self.max_rounds = max_rounds
        self.max_tokens = max_tokens
        self.active: GoalState | None = None

    def enter_goal_mode(self) -> None:
        self.active = None

    def leave_goal_mode(self) -> None:
        self.active = None

    def accept_user_input(self, content: str) -> GoalState:
        normalized = content.strip()
        if not normalized:
            raise ValueError("goal input must be non-empty")
        if self.active is None:
            self.active = GoalState(condition=normalized)
        else:
            self.active.feedback.append(normalized)
            self.active.status = GoalStatus.ACTIVE
            self.active.consecutive_incomplete_checks = 0
            self.active.last_reason = None
            self.active.worker_rounds = 0
            self.active.tokens_used = 0
        return self.active

    def budget_stop(self, *, next_round: bool) -> GoalDecision | None:
        state = self.active
        if state is None:
            return None
        if self.max_tokens is not None:
            if state.tokens_used is None:
                return state.block("Cannot enforce goal token budget: provider usage unavailable")
            if state.tokens_used >= self.max_tokens:
                return state.block(
                    f"Goal token budget reached ({state.tokens_used}/{self.max_tokens})"
                )
        if next_round and self.max_rounds is not None and state.worker_rounds >= self.max_rounds:
            return state.block(f"Goal round budget reached ({self.max_rounds})")
        return None

    def record_worker_response(self, call: ProviderCallMetric) -> GoalDecision | None:
        state = self.active
        if state is None:
            raise RuntimeError("cannot record a worker response without an active goal")
        state.worker_rounds += 1
        state.record_usage(call)
        return self.budget_stop(next_round=False)

    def evaluate_stop(self, evidence: list[dict[str, Any]]) -> GoalDecision:
        state = self.active
        if state is None:
            raise RuntimeError("cannot evaluate without an active goal")
        try:
            decision = self.evaluator(state.condition, list(state.feedback), evidence)
            if decision.ok and decision.impossible:
                raise ValueError("a completed goal cannot be impossible")
        except Exception as exc:
            decision = GoalDecision(
                ok=False,
                reason=f"Goal evaluator failed: {type(exc).__name__}: {exc}",
                impossible=True,
            )

        if decision.provider_call is not None:
            state.record_usage(decision.provider_call)
            if blocked := self.budget_stop(next_round=False):
                return blocked
        state.last_reason = decision.reason
        if decision.ok:
            state.status = GoalStatus.COMPLETED
            state.consecutive_incomplete_checks = 0
            return decision
        if decision.impossible:
            state.status = GoalStatus.BLOCKED
            return decision

        state.iterations += 1
        state.consecutive_incomplete_checks += 1
        if state.consecutive_incomplete_checks >= self.max_incomplete_checks:
            return state.block(
                "Goal continuation limit reached after "
                f"{self.max_incomplete_checks} blocked stop attempts"
            )

        if blocked := self.budget_stop(next_round=True):
            return blocked
        state.status = GoalStatus.ACTIVE
        return decision

    def continuation_message(self, reason: str) -> str:
        state = self.active
        if state is None:
            raise RuntimeError("cannot continue without an active goal")
        feedback = "\n".join(f"- {item}" for item in state.feedback) or "- None"
        return (
            "[Goal still active]\n"
            f"Original goal: {state.condition}\n"
            f"User feedback:\n{feedback}\n"
            f"Evaluator: {reason}\n"
            "Continue working toward the original goal."
        )


def _goal_limit(name: str) -> int | None:
    value = os.getenv(name, "").strip()
    if not value:
        return None
    if not value.isdecimal() or (limit := int(value)) < 1:
        raise ValueError(f"{name} must be a positive integer")
    return limit


def create_goal_controller() -> GoalController:
    return GoalController(
        OpenAIGoalEvaluator(),
        max_rounds=_goal_limit("BARELOOP_GOAL_MAX_ROUNDS"),
        max_tokens=_goal_limit("BARELOOP_GOAL_MAX_TOKENS"),
    )


def stop_goal_gate(
    controller: GoalController,
    evidence: list[dict[str, Any]],
) -> GoalDecision:
    return controller.evaluate_stop(evidence)
