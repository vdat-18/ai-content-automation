"""The sample ledger: free samples asked from sellers, when they came and the deadline to post.

A sample that came is the chance to film a real part of your own, and the ledger is the record
that the product was really used (the advertising law forbids advertising a product you have not
used). Missing a posting deadline lowers the chance of getting the next sample.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Any, Literal
from uuid import uuid4

from ai_content.platform.notifications import Notification, NotificationRepository

from .media_store import MediaStore
from .sample_repository import CHANGEABLE, PostgresSampleRepository

# Assumption from a third-party TikTok Shop guide, not verified for TikTok Shop Vietnam: a creator
# has 14 days from delivery to post. The date stays editable on every sample.
DEFAULT_POST_DAYS = 14
DUE_SOON_DAYS = 3

# Vietnam has no daylight saving time: its date is the UTC date shifted by a fixed 7 hours
_VIETNAM = timezone(timedelta(hours=7))


def vietnam_date(moment: datetime) -> date:
    """The date in Vietnam of a moment, whatever the time zone of the server (a container runs on
    UTC, which is a day behind from midnight to 7 am in Vietnam)."""
    return moment.astimezone(_VIETNAM).date()


def vietnam_hour(moment: datetime) -> int:
    return moment.astimezone(_VIETNAM).hour


def vietnam_today(now: datetime | None = None) -> date:
    return vietnam_date(now or datetime.now(UTC))


Deadline = Literal["due_soon", "overdue"]
_TITLES = {
    "due_soon": "A sample video is due soon",
    "overdue": "A sample video is overdue",
}


class SampleNotFound(LookupError):
    pass


def deadline_state(sample: dict[str, Any], today: date) -> Deadline | None:
    """A sample in hand and not posted yet is due soon within 3 days of its deadline, then overdue."""
    if sample["status"] != "received" or sample["post_by"] is None:
        return None
    days_left = (sample["post_by"] - today).days
    if days_left < 0:
        return "overdue"
    return "due_soon" if days_left <= DUE_SOON_DAYS else None


def _with_defaults(sample: dict[str, Any], given: set[str], today: date) -> dict[str, Any]:
    """Fill what follows from the dates and was not given: the deadline after delivery, that a
    delivered sample is in hand, and the posting date."""
    moved = sample["post_by"] is None or "received_on" in given
    if sample["received_on"] is not None and "post_by" not in given and moved:
        sample["post_by"] = sample["received_on"] + timedelta(days=DEFAULT_POST_DAYS)
    if "status" not in given and sample["status"] == "requested" and sample["received_on"]:
        sample["status"] = "received"
    if sample["status"] == "posted" and sample["posted_on"] is None:
        sample["posted_on"] = today
    return sample


class SampleService:
    def __init__(
        self,
        repository: PostgresSampleRepository,
        notifications: NotificationRepository,
        media: MediaStore,
        today: Callable[[], date] = vietnam_today,
    ) -> None:
        self._repository = repository
        self._notifications = notifications
        self._media = media
        self._today = today

    async def create(self, values: dict[str, Any]) -> dict[str, Any]:
        if not await self._repository.product_exists(values["product_id"]):
            raise SampleNotFound("Product not captured")
        sample = {
            "received_on": None,
            "post_by": None,
            "collaboration": "open",
            "commission_rate": None,
            "status": "requested",
            "posted_on": None,
            "note": "",
            **values,
            "sample_id": uuid4().hex,
        }
        await self._repository.create(_with_defaults(sample, set(values), self._today()))
        return await self._describe(await self._get(sample["sample_id"]))

    async def update(self, sample_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        current = await self._get(sample_id)
        merged = _with_defaults({**current, **changes}, set(changes), self._today())
        await self._repository.update(
            sample_id, {key: merged[key] for key in CHANGEABLE if merged[key] != current[key]}
        )
        return await self._describe(await self._get(sample_id))

    async def delete(self, sample_id: str) -> None:
        if not await self._repository.delete(sample_id):
            raise SampleNotFound("No such sample")

    async def list(self) -> list[dict[str, Any]]:
        """Every sample, soonest deadline first; leaves a notification for each one that is due."""
        samples = [await self._describe(sample) for sample in await self._repository.list()]
        for sample in samples:
            if sample["deadline"] is not None:
                await self._announce(sample)
        return samples

    async def _get(self, sample_id: str) -> dict[str, Any]:
        sample = await self._repository.get(sample_id)
        if sample is None:
            raise SampleNotFound("No such sample")
        return sample

    async def _describe(self, sample: dict[str, Any]) -> dict[str, Any]:
        today = self._today()
        projects = await self._repository.projects(sample["product_id"])
        finished = [
            project
            for project in projects
            if await self._media.exists(f"videos/{project}/video.mp4")
        ]
        return {
            **sample,
            "days_left": (sample["post_by"] - today).days if sample["post_by"] else None,
            "deadline": deadline_state(sample, today),
            "projects": projects,
            "finished_videos": finished,
        }

    async def _announce(self, sample: dict[str, Any]) -> None:
        """One notification per sample, state and deadline: reading the list again adds none."""
        state = sample["deadline"]
        now = datetime.now(UTC)
        name = sample["product_title"] or sample["product_id"]
        await self._notifications.save(
            Notification(
                notification_id=f"sample-{sample['sample_id']}-{state}-{sample['post_by']}",
                scope_type="product",
                scope_id=sample["product_id"],
                kind=f"sample_{state}",
                title=_TITLES[state],
                detail=f"{name}: post the video by {sample['post_by'].isoformat()}",
                created_at=now,
                updated_at=now,
                action_path="/samples",
            )
        )
