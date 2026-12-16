"""Account runtime, independent source health, refresh recovery, and cached snapshots."""

import asyncio
import logging
from datetime import datetime, time, timedelta, timezone

from homeassistant.core import callback
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    HomeAssistantError,
    OAuth2TokenRequestConnectionError,
    OAuth2TokenRequestError,
    OAuth2TokenRequestReauthError,
)
from homeassistant.helpers.config_entry_oauth2_flow import OAuth2Session
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import SchoolSoftClient
from .const import (
    DOMAIN,
    LUNCH_INTERVAL,
    MAX_CALENDAR_DAYS,
    PROFILE_INTERVAL,
    SCHOOL_TZ,
    UPDATE_INTERVAL,
    WORK_INTERVAL,
)
from .errors import AccessError, RateLimitError, SchoolMembershipRevoked, SchoolSoftError
from .models import StudentData, group_work, json_data, parse_profile
from .oauth import SchoolSoftOAuth

_LOGGER = logging.getLogger(__name__)


class SchoolSoftCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry):
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=UPDATE_INTERVAL
        )
        self.entry = entry
        self.api = SchoolSoftClient(hass, entry.data["tenant"])
        self.oauth = OAuth2Session(hass, entry, SchoolSoftOAuth(hass, entry.data["tenant"]))
        self.students = {}
        self.clients = {}
        self.lunch = []
        self.errors = {}
        self.lunch_updated = None
        self.lunch_monday = None
        self.profile_updated = None
        self.school_name = "SchoolSoft school"
        self._lock = asyncio.Lock()
        self._weeks = {}
        self._boundary_cancel = None
        self._closed = False
        self._next_allowed = None

    async def async_close(self):
        self._closed = True
        if self._boundary_cancel:
            self._boundary_cancel()
            self._boundary_cancel = None
        for client in self.clients.values():
            await client.async_close()
        self.clients.clear()
        self._weeks.clear()
        await self.async_shutdown()

    async def _token(self, force=False):
        now = dt_util.utcnow()
        if self._next_allowed and now < self._next_allowed:
            raise RateLimitError((self._next_allowed - now).total_seconds())
        previous = self.oauth.token.get("access_token")
        try:
            if force:
                token = await self.oauth.implementation.async_refresh_token(self.oauth.token)
                self.hass.config_entries.async_update_entry(
                    self.entry, data={**self.entry.data, "token": token}
                )
            else:
                await self.oauth.async_ensure_token_valid()
        except ConfigEntryAuthFailed:
            raise
        except RateLimitError as error:
            self._next_allowed = now + timedelta(seconds=error.retry_after)
            raise
        except SchoolSoftError:
            raise
        except OAuth2TokenRequestReauthError:
            raise ConfigEntryAuthFailed("Reconnect SchoolSoft") from None
        except TimeoutError, OAuth2TokenRequestConnectionError, OAuth2TokenRequestError:
            raise SchoolSoftError("SchoolSoft token refresh temporarily failed") from None
        current = self.oauth.token["access_token"]
        if previous != current:
            for client in self.clients.values():
                client.ready = False
        return current

    async def _perform(self, read):
        now = dt_util.utcnow()
        if self._next_allowed and now < self._next_allowed:
            raise RateLimitError((self._next_allowed - now).total_seconds())
        try:
            return await read()
        except RateLimitError as error:
            self._next_allowed = now + timedelta(seconds=error.retry_after)
            raise

    async def _profile(self):
        token = await self._token()
        try:
            return await self._perform(lambda: self.api.async_profile(token))
        except AccessError:
            token = await self._token(force=True)
            try:
                return await self._perform(lambda: self.api.async_profile(token))
            except AccessError:
                raise ConfigEntryAuthFailed(
                    "SchoolSoft guardian authorization was rejected"
                ) from None

    async def _student_read(self, client, read):
        token = await self._token()
        if not client.ready:
            try:
                await self._perform(lambda: client.async_open(token))
            except AccessError:
                # Check bearer identity before deciding whether a student refusal
                # means global authentication failure or just student access.
                await self._profile()
                await self._perform(lambda: client.async_open(self.oauth.token["access_token"]))
        try:
            return await self._perform(read)
        except AccessError:
            await self._perform(lambda: client.async_open(self.oauth.token["access_token"]))
            return await self._perform(read)

    async def _week(self, student_id, monday):
        key = (student_id, monday)
        cached = self._weeks.get(key)
        now = dt_util.utcnow()
        if cached and now - cached[0] < UPDATE_INTERVAL:
            return cached[1]
        client = self.clients[student_id]
        lessons = await self._student_read(client, lambda: client.async_lessons(monday))
        self._weeks[key] = (now, lessons)
        # Bound cache growth from calendar browsing.
        self._weeks = {
            key: value for key, value in self._weeks.items() if now - value[0] < timedelta(days=1)
        }
        return lessons

    async def _async_update_data(self):
        async with self._lock:
            now = dt_util.utcnow()
            today = now.astimezone(SCHOOL_TZ).date()
            monday = today - timedelta(days=today.weekday())
            try:
                if self.profile_updated is None or now - self.profile_updated >= PROFILE_INTERVAL:
                    try:
                        choices = parse_profile(await self._profile(), self.entry.data["org_id"])
                    except SchoolMembershipRevoked:
                        if not self.students:
                            raise UpdateFailed(
                                "SchoolSoft profile could not be loaded"
                            ) from None
                        choices = None
                        for student_id, data in self.students.items():
                            await self._deactivate_student(student_id, data)
                        self.profile_updated = now
                        self.lunch = []
                        self.lunch_updated = None
                        self.lunch_monday = None
                        self.errors["lunch"] = "No students are authorized at the configured school"
                        self.errors["profile"] = (
                            "No students are authorized at the configured school"
                        )
                    if choices is not None:
                        if choices[0].user_id != self.entry.data["guardian_id"]:
                            for student_id, data in self.students.items():
                                await self._deactivate_student(student_id, data)
                            self.lunch = []
                            self.lunch_updated = None
                            self.lunch_monday = None
                            self.errors["lunch"] = "SchoolSoft guardian identity changed"
                            self.errors["profile"] = "SchoolSoft guardian identity changed"
                            raise ConfigEntryAuthFailed("SchoolSoft guardian identity changed")
                        active = {choice.child_id for choice in choices}
                        for student_id, data in self.students.items():
                            if student_id not in active:
                                await self._deactivate_student(student_id, data)
                        for choice in choices:
                            existing = self.students.get(choice.child_id)
                            if existing is None or not existing.active:
                                self.students[choice.child_id] = StudentData(choice)
                                self.clients[choice.child_id] = self.api.student(choice)
                            else:
                                existing.choice = choice
                        self.school_name = choices[0].school_name
                        self.profile_updated = now
                        self.errors.pop("profile", None)
            except ConfigEntryAuthFailed:
                raise
            except SchoolSoftError:
                if not self.students:
                    raise UpdateFailed("SchoolSoft profile could not be loaded") from None
                self.errors["profile"] = "SchoolSoft memberships could not be refreshed"

            for student_id, data in self.students.items():
                if not data.active:
                    continue
                client = self.clients[student_id]
                try:
                    current = await self._week(student_id, monday)
                    following = await self._week(student_id, monday + timedelta(days=7))
                    data.lessons = sorted(
                        current + following, key=lambda item: item.start.timestamp()
                    )
                    data.searched_from = monday
                    data.searched_to = monday + timedelta(days=13)
                    data.updated["schedule"] = now
                    data.errors.pop("schedule", None)
                except SchoolSoftError as error:
                    data.errors["schedule"] = str(error)
                for key, fetch in (
                    ("assignments", client.async_assignments),
                    ("announced_tests", client.async_exams),
                ):
                    if (
                        key in data.updated
                        and now - data.updated[key] < WORK_INTERVAL
                        and key not in data.errors
                    ):
                        continue
                    try:
                        result = await self._student_read(client, fetch)
                        setattr(data, "assignments" if key == "assignments" else "exams", result)
                        data.updated[key] = now
                        data.errors.pop(key, None)
                    except SchoolSoftError as error:
                        data.errors[key] = str(error)
            if (
                any(data.active for data in self.students.values())
                and (
                    self.lunch_updated is None
                    or now - self.lunch_updated >= LUNCH_INTERVAL
                    or monday != self.lunch_monday
                    or "lunch" in self.errors
                )
            ):
                try:
                    token = await self._token()
                    try:
                        lunch = await self._perform(
                            lambda: self.api.async_lunch(token, self.entry.data["org_id"], monday)
                        )
                    except AccessError:
                        await self._profile()
                        lunch = await self._perform(
                            lambda: self.api.async_lunch(
                                self.oauth.token["access_token"], self.entry.data["org_id"], monday
                            )
                        )
                    self.lunch = lunch
                    self.lunch_updated = now
                    self.lunch_monday = monday
                    self.errors.pop("lunch", None)
                except SchoolSoftError as error:
                    self.errors["lunch"] = str(error)
            if not self.lunch_updated and not any(data.updated for data in self.students.values()):
                raise UpdateFailed("No SchoolSoft data sources could be loaded")
            self._schedule_boundary()
            return self.snapshot()

    async def _deactivate_student(self, student_id, data):
        data.active = False
        data.lessons.clear()
        data.assignments.clear()
        data.exams.clear()
        data.updated.clear()
        data.searched_from = None
        data.searched_to = None
        data.errors["session"] = "Student is no longer authorized at this school"
        client = self.clients.get(student_id)
        if client:
            await client.async_close()
        self._weeks = {
            key: value for key, value in self._weeks.items() if key[0] != student_id
        }

    def snapshot(self):
        now = dt_util.utcnow().astimezone(SCHOOL_TZ)
        students = []
        for data in self.students.values():
            if not data.active:
                continue
            upcoming = next(
                (item for item in data.lessons if item.start.timestamp() > now.timestamp()), None
            )
            students.append(
                {
                    "student_id": data.choice.child_id,
                    "student_name": data.choice.child_name,
                    "schedule": None
                    if "schedule" in data.errors or not data.active
                    else {
                        "classes_today": [
                            item for item in data.lessons if item.start.date() == now.date()
                        ],
                        "next_class": upcoming,
                        "searched_from": data.searched_from,
                        "searched_to": data.searched_to,
                    },
                    "assignments": None
                    if "assignments" in data.errors or not data.active
                    else group_work(data.assignments, now.date()),
                    "announced_tests": None
                    if "announced_tests" in data.errors or not data.active
                    else group_work(data.exams, now.date()),
                    "errors": dict(data.errors),
                }
            )
        return json_data(
            {
                "generated_at": now,
                "school": {"school_id": self.entry.data["org_id"], "school_name": self.school_name},
                "students": students,
                "lunch": None
                if "lunch" in self.errors
                else {
                    "today": next((day for day in self.lunch if day["date"] == now.date()), None),
                    "week": self.lunch,
                },
                "errors": dict(self.errors),
            }
        )

    async def async_calendar_lessons(self, student_id, start, end):
        if end <= start or end - start > timedelta(days=MAX_CALENDAR_DAYS):
            raise HomeAssistantError(
                "SchoolSoft calendar ranges must be positive and at most 62 days"
            )
        async with self._lock:
            student = self.students.get(student_id)
            if student is None or not student.active:
                raise HomeAssistantError("Student is not authorized")
            monday = start.astimezone(SCHOOL_TZ).date()
            monday -= timedelta(days=monday.weekday())
            lessons = []
            try:
                while monday <= end.astimezone(SCHOOL_TZ).date():
                    lessons.extend(await self._week(student_id, monday))
                    monday += timedelta(days=7)
            except SchoolSoftError:
                raise HomeAssistantError(
                    "SchoolSoft calendar data could not be retrieved"
                ) from None
            return [item for item in lessons if item.start < end and item.end > start]

    def _schedule_boundary(self):
        if self._boundary_cancel:
            self._boundary_cancel()
        now = dt_util.utcnow()
        local_today = now.astimezone(SCHOOL_TZ).date()
        midnight = datetime.combine(local_today + timedelta(days=1), time(), tzinfo=SCHOOL_TZ)
        future = [midnight.astimezone(timezone.utc)]
        for data in self.students.values():
            if data.active:
                future.extend(
                    point.astimezone(timezone.utc)
                    for item in data.lessons
                    for point in (item.start, item.end)
                    if point.timestamp() > now.timestamp()
                )

        @callback
        def recalculate(_now):
            if not self._closed:
                self.data = self.snapshot()
                self.async_update_listeners()
                self._schedule_boundary()

        self._boundary_cancel = async_track_point_in_utc_time(self.hass, recalculate, min(future))
