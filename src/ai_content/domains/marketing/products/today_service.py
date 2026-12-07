"""The Today board and the posting calendar: reads the other ledgers, never posts anything."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid4

from ai_content.platform.notifications import Notification, NotificationRepository

from .calendar_export import build_ics
from .capture_repository import PostgresCaptureRepository
from .media_store import MediaStore
from .originality import verdict
from .originality_repository import PostgresOriginalityRepository
from .reminders import due_reminders, notification_id
from .result_repository import PostgresResultRepository
from .results import VARIANT_RULE, ResultService, check_account, variant_fits
from .sample_repository import PostgresSampleRepository
from .samples import vietnam_today
from .silent import SILENT_VARIANT
from .today import (
    CLOSE,
    DAILY_DEFAULT,
    DAILY_MAX,
    DAILY_MIN,
    PLATFORMS,
    WEEKLY_MAX,
    WEEKLY_MIN,
    account_names,
    build_board,
    busy_days,
    day_summary,
    fingerprint_id,
    fix_first,
    output_name,
    plan_warnings,
    preflight_output,
    source_link,
)
from .today_repository import PostgresTodayRepository
from .trends import TrendService
from .weekly import build_week

# Plans that were done or skipped stay on the calendar this long
KEEP_FINISHED = timedelta(days=14)


# (project id, output such as "video" or "hook_2", stored originality verdict) -> preflight result
Preflight = Callable[[str, str, dict[str, Any] | None], Awaitable[dict[str, Any] | None]]


class PlanNotFound(LookupError):
    pass


class PlanConflict(Exception):
    pass


class TodayService:
    def __init__(
        self,
        repository: PostgresTodayRepository,
        results: ResultService,
        result_repository: PostgresResultRepository,
        samples: PostgresSampleRepository,
        trends: TrendService,
        originality: PostgresOriginalityRepository,
        media: MediaStore,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        today: Callable[[], date] = vietnam_today,
        captures: PostgresCaptureRepository | None = None,
        notifications: NotificationRepository | None = None,
        preflight: Preflight | None = None,
    ) -> None:
        self._repository = repository
        self._results = results
        self._result_repository = result_repository
        self._samples = samples
        self._trends = trends
        self._originality = originality
        self._media = media
        self._now = now
        self._today = today
        self._captures = captures
        self._notifications = notifications
        self._preflight = preflight

    async def board(self) -> dict[str, Any]:
        projects = await self._repository.projects()
        ledger = await self._results.ledger()
        samples = await self._samples.list()
        plans = await self._repository.list_plans()
        titles = await self._repository.titles()
        await self._remind(ledger["posts"], plans, samples, titles)
        now, today = self._now(), self._today()
        board = build_board(
            now=now,
            today=today,
            described=ledger["posts"],
            accounts=ledger["accounts"],
            samples=samples,
            plans=plans,
            finished=await self._finished(projects),
            series=await self._repository.series(),
            trends=(await self._trends.overview())["products"],
            projects=projects,
            titles=titles,
        )
        target = await self.daily_target()
        names = account_names(ledger["accounts"])
        return {
            **board,
            "items": await self._with_preflight(board["items"]),
            "rules": {"weekly_min": WEEKLY_MIN, "weekly_max": WEEKLY_MAX, "close_days": CLOSE.days},
            "summary": day_summary(plans, ledger["posts"], now, today),
            "daily": {
                "target": target,
                "min": DAILY_MIN,
                "max": DAILY_MAX,
                "busy": busy_days(plans, ledger["posts"], today, target, names),
            },
        }

    async def daily_target(self) -> int:
        """Posts per day per account the board hints at (default 1)."""
        return int((await self._repository.settings()).get("posts_per_day", DAILY_DEFAULT))

    async def set_daily_target(self, posts_per_day: int) -> int:
        if not DAILY_MIN <= posts_per_day <= DAILY_MAX:
            raise ValueError(f"Posts per day must be {DAILY_MIN}-{DAILY_MAX}")
        await self._repository.save_settings({"posts_per_day": posts_per_day})
        return posts_per_day

    async def _with_preflight(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The "Ready to post" items with their "Fix first" badge, from the stored data only: at
        most MAX_READY outputs, one brief read each, the fingerprints read once."""
        ready = [i for i in items if i["kind"] == "post"]
        if self._preflight is None or not ready:
            return items
        fingerprints = {f["output_id"]: f for f in await self._originality.all()}
        for item in ready:
            source = item["source"]
            output = preflight_output(source["source_kind"], source["variant_id"])
            if output is None:
                continue
            target = fingerprints.get(
                fingerprint_id(source["source_kind"], source["source_id"], source["variant_id"])
            )
            stored = (
                verdict(target, [f for f in fingerprints.values() if f is not target])
                if target
                else None
            )
            result = await self._preflight(source["source_id"], output, stored)
            if result is not None:
                item["preflight"] = fix_first(result)
        return items

    async def finished_outputs(self) -> list[dict[str, Any]]:
        """Every made output of every project, posted or not."""
        return await self._finished(await self._repository.projects())

    async def _remind(
        self,
        described: list[dict[str, Any]],
        plans: list[dict[str, Any]],
        samples: list[dict[str, Any]],
        titles: dict[str, str],
    ) -> None:
        """Leave one notification per kind and day: the id repeats, so a reload saves nothing."""
        if self._notifications is None:
            return
        now, today = self._now(), self._today()
        for reminder in due_reminders(
            now=now, today=today, described=described, plans=plans, samples=samples, titles=titles
        ):
            await self._notifications.save(
                Notification(
                    notification_id=notification_id(reminder["kind"], today),
                    scope_type="workspace",
                    scope_id="today",
                    created_at=now,
                    updated_at=now,
                    **reminder,
                )
            )

    async def week(self) -> dict[str, Any]:
        """The review of the last 7 days: per account, with next actions."""
        projects = await self._repository.projects()
        ledger = await self._results.ledger()
        return build_week(
            now=self._now(),
            today=self._today(),
            described=ledger["posts"],
            baselines=ledger["baselines"],
            accounts=ledger["accounts"],
            plans=await self._repository.list_plans(),
            samples=await self._samples.list(),
            finished=await self._finished(projects),
            comments=await self._captures.linked_comments() if self._captures else [],
            titles=await self._repository.titles(),
        )

    async def calendar_file(self, today_url: str) -> str:
        """The plans still to do as an iCalendar file."""
        return build_ics(await self.plans(), self._now(), today_url)

    async def plans(self) -> list[dict[str, Any]]:
        """Plans still to do, and those done or skipped in the last 14 days, soonest first."""
        everything = await self._repository.list_plans()
        since = self._now() - KEEP_FINISHED
        shown = [p for p in everything if p["status"] == "planned" or p["planned_at"] >= since]
        return [await self._describe(plan, everything) for plan in shown]

    async def create_plan(self, values: dict[str, Any]) -> dict[str, Any]:
        kind, variant = values["source_kind"], values.get("variant_id")
        if not variant_fits(kind, variant):
            raise ValueError(VARIANT_RULE)
        if not await self._result_repository.source_exists(kind, values["source_id"]):
            raise PlanNotFound("No such video, photo post or dub")
        await check_account(self._result_repository, values.get("account_id"), values["platform"])
        plan = {"variant_id": None, **values, "plan_id": uuid4().hex, "status": "planned"}
        await self._repository.create_plan(plan)
        return await self._described(plan["plan_id"])

    async def reschedule(self, plan_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        """Move a plan to another time, platform or account; an empty `account_id` removes the
        account."""
        plan = await self._open_plan(plan_id)
        if "account_id" in changes:
            changes = {**changes, "account_id": changes["account_id"] or None}
        if "account_id" in changes or "platform" in changes:
            await check_account(
                self._result_repository,
                changes["account_id"] if "account_id" in changes else plan["account_id"],
                changes.get("platform", plan["platform"]),
            )
        await self._repository.update_plan(plan_id, changes)
        return await self._described(plan_id)

    async def mark_done(
        self, plan_id: str, post_url: str, posted_at: datetime | None
    ) -> dict[str, Any]:
        """Record the real post (the link the user pasted) in the results ledger."""
        plan = await self._open_plan(plan_id)
        post = await self._results.create_post(
            {
                "source_kind": plan["source_kind"],
                "source_id": plan["source_id"],
                "platform": plan["platform"],
                "post_url": post_url,
                "posted_at": posted_at or self._now(),
                **({"variant_id": plan["variant_id"]} if plan["variant_id"] else {}),
                **({"account_id": plan["account_id"]} if plan["account_id"] else {}),
            }
        )
        await self._repository.update_plan(plan_id, {"status": "done", "post_id": post["post_id"]})
        return {"plan": await self._described(plan_id), "post": post}

    async def skip(self, plan_id: str) -> dict[str, Any]:
        await self._open_plan(plan_id)
        await self._repository.update_plan(plan_id, {"status": "skipped"})
        return await self._described(plan_id)

    async def delete_plan(self, plan_id: str) -> None:
        if not await self._repository.delete_plan(plan_id):
            raise PlanNotFound("No such plan")

    async def _open_plan(self, plan_id: str) -> dict[str, Any]:
        plan = await self._repository.get_plan(plan_id)
        if plan is None:
            raise PlanNotFound("No such plan")
        if plan["status"] != "planned":
            raise PlanConflict(f"This plan is already {plan['status']}")
        return plan

    async def _described(self, plan_id: str) -> dict[str, Any]:
        everything = await self._repository.list_plans()
        plan = next(p for p in everything if p["plan_id"] == plan_id)
        return await self._describe(plan, everything)

    async def _describe(
        self, plan: dict[str, Any], everything: list[dict[str, Any]]
    ) -> dict[str, Any]:
        titles = await self._repository.titles()
        names = account_names(await self._result_repository.list_accounts())
        warnings = []
        if plan["status"] == "planned":
            fingerprints = {f["output_id"]: f for f in await self._originality.all()}
            warnings = plan_warnings(
                plan, (await self._results.ledger())["posts"], everything, fingerprints, names
            )
        return {
            **plan,
            "account_label": names.get(plan["account_id"] or ""),
            "name": output_name(plan["source_kind"], plan["source_id"], plan["variant_id"], titles),
            "platform_name": PLATFORMS[plan["platform"]],
            "link": source_link(plan["source_kind"], plan["source_id"]),
            "warnings": warnings,
        }

    async def _json(self, relative: str) -> dict[str, Any]:
        return (
            json.loads(await self._media.read(relative))
            if await self._media.exists(relative)
            else {}
        )

    async def _finished(self, projects: list[str]) -> list[dict[str, Any]]:
        """Every made output of every project: its video, hook variants, replies, silent version
        and photo post."""
        found = []

        async def add(kind: str, project: str, variant: str, video: str) -> None:
            if await self._media.exists(video):
                found.append(
                    {"source_kind": kind, "source_id": project, "variant_id": variant or None}
                )

        for project in projects:
            where = f"videos/{project}"
            await add("video", project, "", f"{where}/video.mp4")
            for hook in (await self._json(f"{where}/hooks.json")).get("hooks") or []:
                await add("hook", project, hook["id"], f"{where}/{hook['id']}/video.mp4")
            for reply in (await self._json(f"{where}/replies.json")).get("replies") or []:
                await add("reply", project, reply["id"], f"{where}/{reply['id']}/video.mp4")
            await add("silent", project, "", f"{where}/{SILENT_VARIANT}/video.mp4")
            await add("carousel", project, "", f"photos/{project}/post.json")
        return [*found, *await self._repository.live_clips()]
