"""Read-only asynchronous SchoolSoft transport with isolated student cookie jars."""

import asyncio
import re

import aiohttp
from homeassistant.helpers.aiohttp_client import async_create_clientsession, async_get_clientsession

from .const import HTTP_TIMEOUT
from .errors import (
    AccessError,
    AuthenticationError,
    FailureReason,
    RateLimitError,
    SchemaError,
    SchoolSoftError,
)
from .models import parse_lessons, parse_lunch, parse_work


def tenant_base(tenant):
    if not isinstance(tenant, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", tenant):
        raise SchemaError("Invalid SchoolSoft tenant slug")
    return f"https://sms.schoolsoft.se/{tenant}"


async def request(
    session,
    url,
    *,
    method="GET",
    headers=None,
    params=None,
    exchange=False,
    auth=False,
    skip_auto_headers=None,
):
    """Never include provider bodies or credential-bearing URLs in propagated errors."""
    try:
        async with asyncio.timeout(HTTP_TIMEOUT):
            async with session.request(
                method,
                url,
                headers={
                    "Accept": "application/json",
                    "User-Agent": "SchoolSoft-HA/0.1",
                    **(headers or {}),
                },
                params=params,
                skip_auto_headers=skip_auto_headers,
                allow_redirects=False,
            ) as response:
                status = response.status
                if auth and status in (400, 401, 403, 404):
                    raise AuthenticationError(
                        "SchoolSoft rejected authorization credentials", http_status=status
                    )
                if status == 429:
                    try:
                        delay = min(3600, max(1, float(response.headers.get("Retry-After", "60"))))
                    except ValueError:
                        delay = 60
                    raise RateLimitError(delay)
                if status in (401, 403):
                    raise AccessError(
                        "SchoolSoft refused this resource or session", http_status=status
                    )
                if exchange and status in (200, 302, 303):
                    return set(response.cookies)
                if status != 200:
                    raise SchoolSoftError(
                        f"SchoolSoft request failed (HTTP {status})",
                        reason=FailureReason.HTTP_ERROR,
                        http_status=status,
                    )
                try:
                    return await response.json()
                except ValueError, aiohttp.ContentTypeError:
                    raise SchemaError(
                        "SchoolSoft returned invalid JSON or a login page",
                        reason=FailureReason.INVALID_JSON,
                    ) from None
    except TimeoutError, aiohttp.ClientError:
        raise SchoolSoftError(
            "SchoolSoft connection failed or timed out", reason=FailureReason.CONNECTION_FAILED
        ) from None


class SchoolSoftClient:
    """Bearer reads; the injected/shared HA session never gets global auth headers."""

    def __init__(self, hass, tenant):
        self.hass = hass
        self.base = tenant_base(tenant)
        self.session = async_get_clientsession(hass)

    async def async_profile(self, token):
        return await request(
            self.session,
            self.base + "/eva/api/v1/parent",
            headers={"Authorization": f"Bearer {token}"},
        )

    async def async_lunch(self, token, org_id, monday):
        data = await request(
            self.session,
            self.base + f"/eva/api/v1/schools/{org_id}/lunchmenu/{monday.isocalendar().week}",
            headers={"Authorization": f"Bearer {token}"},
        )
        return parse_lunch(data, monday)

    def student(self, choice):
        return StudentClient(self.hass, self.base, choice)


class StudentClient:
    """One owned HA-managed session per student; no mutable shared cookie context."""

    def __init__(self, hass, base, choice):
        self.base = base
        self.choice = choice
        self.session = async_create_clientsession(hass, cookie_jar=aiohttp.CookieJar())
        self.ready = False

    async def async_close(self):
        self.ready = False
        self.session.cookie_jar.clear()
        # HA owns the shared connector. Its close() wrapper warns and does not
        # dispose this session; detach releases only our student wrapper.
        self.session.detach()

    async def async_open(self, token):
        self.ready = False
        self.session.cookie_jar.clear()
        choice = self.choice
        cookies = await request(
            self.session,
            self.base + "/eva-apps/auth/login/parent",
            exchange=True,
            headers={
                "token": token,
                "userId": str(choice.user_id),
                "orgId": str(choice.org_id),
                "childInFocus": str(choice.child_id),
                "userOS": "android",
                "language": "sw",
                "redirecturl": self.base + "/react/#/parent/start",
            },
        )
        if not {"JSESSIONID", "hash"} <= cookies:
            raise AccessError(
                "Student session cookies were not issued",
                reason=FailureReason.MISSING_SESSION_COOKIES,
            )
        session = await request(self.session, self.base + "/rest-api/session")
        if (
            not isinstance(session, dict)
            or not isinstance(session.get("organization"), dict)
            or not isinstance(session.get("userType"), dict)
            or session["organization"].get("id") != choice.org_id
            or session["userType"].get("id") != 2
        ):
            raise AccessError(
                "Student school or guardian role did not match",
                reason=FailureReason.GUARDIAN_ROLE_MISMATCH,
            )
        header = await request(self.session, self.base + "/rest-api/parent/header/parent")
        if (
            not isinstance(header, dict)
            or header.get("currentChildId") != choice.child_id
            or header.get("currentOrgId") != choice.org_id
        ):
            raise AccessError(
                "Selected student identity did not match",
                reason=FailureReason.STUDENT_IDENTITY_MISMATCH,
            )
        self.ready = True

    async def async_get(self, path):
        if not self.ready:
            raise AccessError("A verified student session is required")
        return await request(self.session, self.base + path)

    async def async_lessons(self, monday):
        data = await self.async_get(
            f"/rest-api/parent/calendar/lessons/week/{monday.isocalendar().week}"
        )
        return parse_lessons(data, monday)

    async def async_assignments(self):
        return parse_work(
            await self.async_get("/rest-api/parent/ps/subjectroom/assignments/grid/rows")
        )

    async def async_exams(self):
        return parse_work(
            await self.async_get("/rest-api/parent/calendar/subject_room/exam-schedule"), exams=True
        )
