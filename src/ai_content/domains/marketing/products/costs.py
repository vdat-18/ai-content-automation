"""What each video cost: its paid calls by step, the known prices, and how many were made again.

Only requests that succeeded are priced (a failed request was not delivered). A backend without
a known price (see config/model_prices.json) is counted but left unpriced, never guessed.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# the steps that make one thing per scene, so more requests than scenes means some were remade
_PER_SCENE = ("keyframe", "clip")


def load_prices(path: Path) -> dict[str, int]:
    """The price per request of each backend, from the versioned file in config."""
    return dict(json.loads(path.read_text(encoding="utf-8"))["per_request"])


def cost_ledger(rows: list[dict[str, Any]], scenes: int, prices: dict[str, int]) -> dict[str, Any]:
    """One video's ledger from its usage rows (operation, backend, status, requests)."""
    steps: dict[str, dict[str, Any]] = {}
    for row in rows:
        step = steps.setdefault(
            row["operation"], {"backend": row["backend"], "requests": 0, "failed": 0}
        )
        step["requests" if row["status"] == "succeeded" else "failed"] += row["requests"]
    priced = unpriced = 0
    for step in steps.values():
        price = prices.get(step["backend"])
        step["vnd"] = None if price is None else price * step["requests"]
        if price is None:
            unpriced += step["requests"]
        else:
            priced += step["vnd"]
    return {
        "steps": steps,
        "vnd": priced,
        "unpriced_requests": unpriced,
        "remade": {
            name: max(steps[name]["requests"] - scenes, 0) for name in _PER_SCENE if name in steps
        },
    }
