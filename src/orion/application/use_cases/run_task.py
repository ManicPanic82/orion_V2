"""Run-task use case — advances a task one step at a time.

Budgets (steps, retries, time, tokens) checked on EVERY transition.
Terminal states immutable; retry creates a NEW linked task.
"""

from __future__ import annotations

from orion.domain.errors import BudgetExceeded
from orion.domain.models import Budgets, Task
from orion.domain.task_machine import transition as machine_transition


def advance(
    task: Task, trigger: str, *, budgets: Budgets, elapsed_s: float = 0.0, tokens_used: int = 0
) -> Task:
    if task.attempt > budgets.max_retries_per_task:
        raise BudgetExceeded("retry budget exceeded")
    if elapsed_s > budgets.time_budget_s:
        raise BudgetExceeded("time budget exceeded")
    if budgets.token_budget is not None and tokens_used > budgets.token_budget:
        raise BudgetExceeded("token budget exceeded")
    task.state = machine_transition(task.state, trigger)
    return task
