"""Synthetic SchoolSoft service and the actual Home Assistant test runtime."""

import time
from copy import deepcopy
from datetime import datetime, timezone

import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMockResponse

BASE = "https://sms.schoolsoft.se/nacka"
NOW = datetime(2026, 12, 8, 6, tzinfo=timezone.utc)
PROFILE = {
    "userId": 100001,
    "children": [
        {
            "studentId": student,
            "firstName": first,
            "lastName": "Example",
            "schools": [{"orgId": 300001, "name": "Example school"}],
        }
        for student, first in ((200001, "Alex"), (200002, "Robin"))
    ],
}


@pytest.fixture
def hass_config_dir(hass_tmp_config_dir):
    return hass_tmp_config_dir


@pytest.fixture(autouse=True)
def fixed_time(freezer):
    freezer.move_to(NOW)


@pytest.fixture
def entry(hass):
    entry = MockConfigEntry(
        domain="schoolsoft",
        title="SchoolSoft — Example school",
        unique_id="nacka:100001",
        data={
            "tenant": "nacka",
            "guardian_id": 100001,
            "org_id": 300001,
            "auth_implementation": "schoolsoft",
            "token": {
                "access_token": "SYNTHETIC_ACCESS",
                "refresh_token": "SYNTHETIC_REFRESH",
                "expires_in": 3600,
                "expires_at": time.time() + 3600,
            },
        },
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
def provider(aioclient_mock):
    """Use actual HTTP transport code; fixtures are wholly invented."""

    class Provider:
        profile = deepcopy(PROFILE)
        fail = {}
        focus = None
        mismatched_header = False
        token_status = 200
        token_response = None

        async def respond(self, method, url, data):
            path = url.path.removeprefix("/nacka")
            status = self.fail.get(path, 200)
            cookies = None
            headers = {"Content-Type": "application/json"}
            if status != 200:
                result = {"error": "SYNTHETIC_PRIVATE_ERROR"}
                headers["Retry-After"] = "120"
            elif path == "/eva/api/v1/parent":
                result = self.profile
            elif path == "/rest-api/login/token":
                status = self.token_status
                result = {
                    "access_token": "ROTATED_ACCESS",
                    "refresh_token": "ROTATED_REFRESH",
                    "expires": 3600,
                }
                if self.token_response is not None:
                    result = self.token_response
            elif path == "/eva-apps/auth/login/parent":
                self.focus = int(aioclient_mock.mock_calls[-1][3]["childInFocus"])
                cookies = {"JSESSIONID": f"session-{self.focus}", "hash": f"hash-{self.focus}"}
                result = {}
            elif path == "/rest-api/session":
                result = {"organization": {"id": 300001}, "userType": {"id": 2}}
            elif path == "/rest-api/parent/header/parent":
                result = {
                    "currentChildId": 999 if self.mismatched_header else self.focus,
                    "currentOrgId": 300001,
                }
            elif "/calendar/lessons/week/" in path:
                result = (
                    []
                    if path.endswith("/51")
                    else [
                        {
                            "eventId": 1,
                            "name": "Mathematics",
                            "startDate": "2026-12-08T09:00:00",
                            "endDate": "2026-12-08T10:00:00",
                            "room": "A1",
                            "teacher": "Example Teacher",
                        }
                    ]
                )
            elif path.endswith("assignments/grid/rows"):
                result = [
                    {
                        "assignmentId": 41,
                        "title": "Practice fractions",
                        "assignmentType": "Homework",
                        "startDate": "2026-12-08",
                        "endDate": "2026-12-11",
                    }
                ]
            elif path.endswith("exam-schedule"):
                result = [
                    {
                        "entityId": 51,
                        "name": "Science test",
                        "typeName": "Test",
                        "startDate": "2026-12-10",
                        "endDate": "2026-12-10",
                    }
                ]
            elif "/lunchmenu/" in path:
                result = [
                    {
                        "week": 50,
                        "dayId": 2,
                        "dishes": [{"mealType": 1, "description": "Vegetable soup"}],
                    }
                ]
            else:
                raise AssertionError(f"Unexpected synthetic provider path: {path}")
            return AiohttpClientMockResponse(
                method, url, status=status, json=result, cookies=cookies, headers=headers
            )

    import re

    provider = Provider()
    aioclient_mock.get(
        re.compile(r"https://sms\.schoolsoft\.se/nacka/.*"), side_effect=provider.respond
    )
    aioclient_mock.post(BASE + "/rest-api/login/token", side_effect=provider.respond)
    return provider


@pytest.fixture
async def loaded(hass, entry, provider):
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    yield entry
    if getattr(entry, "runtime_data", None) is not None:
        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
