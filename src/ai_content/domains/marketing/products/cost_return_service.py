"""The "Cost and return" card of the Results page: reads the results ledger and the finished
outputs, never writes."""

from __future__ import annotations

from typing import Any

from .post_costs import cost_summary
from .results import ResultService
from .today_service import TodayService


class CostReturnService:
    def __init__(self, results: ResultService, today: TodayService) -> None:
        self._results = results
        self._today = today

    async def summary(self) -> dict[str, Any]:
        ledger = await self._results.ledger()
        sources = await self._results.source_costs() or {}
        return cost_summary(ledger["posts"], sources, await self._today.finished_outputs())
