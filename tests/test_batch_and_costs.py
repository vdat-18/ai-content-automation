import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from tests.pgstore import product_repository, usage_repository
from tests.test_products_api import PRODUCT_ID, _capture_product, client, repository  # noqa: F401

from ai_content.domains.marketing.products.costs import cost_ledger, load_prices
from ai_content.domains.marketing.products.projects import next_stage
from ai_content.domains.marketing.products.service import ProductCatalogService
from ai_content.entrypoints.api import products as products_api
from ai_content.platform.ai_usage import AIUsageTracker

CONFIG = Path(__file__).resolve().parents[1] / "config" / "model_prices.json"
RECORD = {"brief": {"shots": [{}, {}, {}]}}


def _frames(*statuses: str) -> list[dict[str, object]]:
    return [{"shot_index": index, "status": status} for index, status in enumerate(statuses)]


def test_the_next_stage_is_what_the_studio_button_would_run() -> None:
    assert next_stage(None, [], False) == ("images", "")
    assert next_stage(RECORD, [], False) == ("images", "")
    assert next_stage(RECORD, _frames("failed"), False) == ("images", "")
    assert next_stage(RECORD, _frames("ready"), False)[0] is None
    assert next_stage(RECORD, _frames("approved"), False) == ("images", "")
    assert next_stage(RECORD, _frames("approved", "ready", "approved"), False)[0] is None
    assert next_stage(RECORD, _frames("approved", "approved", "approved"), False) == ("video", "")
    assert next_stage(RECORD, _frames("approved", "approved", "approved"), True)[0] is None


def test_the_ledger_prices_only_what_has_a_known_price_and_counts_remakes() -> None:
    prices = load_prices(CONFIG)
    assert prices == {"video": 999, "tts": 20}
    rows = [
        {"operation": "keyframe", "backend": "image", "status": "succeeded", "requests": 4},
        {"operation": "clip", "backend": "video", "status": "succeeded", "requests": 3},
        {"operation": "clip", "backend": "video", "status": "failed", "requests": 1},
        {"operation": "voiceover", "backend": "tts", "status": "succeeded", "requests": 2},
    ]
    ledger = cost_ledger(rows, 3, prices)
    assert ledger["vnd"] == 3 * 999 + 2 * 20
    assert ledger["unpriced_requests"] == 4
    assert ledger["remade"] == {"keyframe": 1, "clip": 0}
    assert ledger["steps"]["clip"] == {"backend": "video", "requests": 3, "failed": 1, "vnd": 2997}
    assert ledger["steps"]["keyframe"]["vnd"] is None


class _Model:
    model = "m"


async def test_each_video_has_its_own_ledger(tmp_path: Path) -> None:
    products = product_repository()
    await products.upsert_detail({"product_id": "61", "title": "Kem", "images": ["u"]})
    for project in ("61", "61-vb"):
        await products.save_brief(project, "", {"title": project, "shots": [{}, {}]}, "draft")
    service = ProductCatalogService(
        products, usage=AIUsageTracker(usage_repository()), prices=load_prices(CONFIG)
    )
    for _ in range(3):
        await service._count_call("61", "keyframe", "image", _Model())
    await service._count_call("61", "clip", "video", _Model(), count=2)
    await service._count_call("61", "clip", "video", _Model(), failure="boom")
    await service._count_call("61-vb", "voiceover", "tts", _Model())
    ledgers = {ledger["product_id"]: ledger for ledger in await service.cost_ledgers(tmp_path)}
    assert ledgers["61"]["vnd"] == 2 * 999 and ledgers["61"]["remade"] == {"keyframe": 1, "clip": 0}
    assert ledgers["61"]["steps"]["clip"]["failed"] == 1 and not ledgers["61"]["finished"]
    assert ledgers["61-vb"]["vnd"] == 20 and ledgers["61-vb"]["unpriced_requests"] == 0
    assert list(ledgers) == ["61", "61-vb"]  # most expensive first


def test_a_batch_queues_what_can_go_on_and_names_what_waits(
    client: TestClient,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started: list[tuple[str, str]] = []

    async def fake_run(service, product_id, media_root, *, until, **kwargs) -> None:
        started.append((product_id, until))

    monkeypatch.setattr(products_api, "run_pipeline", fake_run)
    monkeypatch.setattr(products_api, "_pipeline_runs", {})
    _capture_product(client)
    busy = "1730000000000000001-vbusy"
    products_api._pipeline_runs[busy] = {"status": "running", "step": "", "message": ""}
    answer = client.post(
        "/api/v1/products/batch", json={"product_ids": [PRODUCT_ID, "missing", PRODUCT_ID, busy]}
    )
    assert answer.status_code == 200
    assert [(item["product_id"], item["status"], item["message"]) for item in answer.json()] == [
        (PRODUCT_ID, "queued", "images"),
        ("missing", "skipped", "Product not captured"),
        (busy, "skipped", "Already being made"),
    ]
    assert (
        client.post("/api/v1/products/batch", json={"product_ids": ["bad id!"]}).status_code == 422
    )
    assert client.post(f"/api/v1/products/{busy}/pipeline", json={}).status_code == 409


def test_a_queued_run_counts_as_interrupted_after_a_restart(
    repository,  # noqa: F811
) -> None:
    asyncio.run(repository.save_run(PRODUCT_ID, "queued", ""))
    assert asyncio.run(repository.interrupt_runs()) == 1
    assert asyncio.run(repository.get_run(PRODUCT_ID))["status"] == "interrupted"
