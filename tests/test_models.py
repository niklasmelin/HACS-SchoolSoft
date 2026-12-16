"""Date, membership, and payload validation at the unofficial API boundary."""

from copy import deepcopy
from datetime import date

import pytest

from custom_components.schoolsoft.errors import SchemaError, SchoolMembershipRevoked
from custom_components.schoolsoft.models import (
    group_work,
    json_data,
    parse_date,
    parse_lessons,
    parse_lunch,
    parse_profile,
    parse_time,
    parse_work,
)

from .conftest import PROFILE


@pytest.mark.parametrize(
    "value",
    [None, "not-a-date", "2026-03-29T02:30:00", "2026-10-25T02:30:00", "2026-99-99T12:00:00"],
)
def test_reject_invalid_or_ambiguous_time(value):
    with pytest.raises(SchemaError):
        parse_time(value)


def test_timezones_and_source_dates():
    assert parse_time("2026-07-01T10:00:00Z").hour == 12
    assert parse_time("2026-12-01T10:00:00Z").hour == 11
    assert parse_date("2026-12-08") == date(2026, 12, 8)
    assert parse_date(None) is None
    with pytest.raises(SchemaError):
        parse_date("2026-02-31")


def test_profile_uses_ids_and_shared_school():
    profile = deepcopy(PROFILE)
    profile["children"][1]["firstName"] = "Alex"
    choices = parse_profile(profile)
    assert choices[0].child_name == choices[1].child_name
    assert choices[0].child_id != choices[1].child_id
    profile["children"][1]["schools"][0]["orgId"] = 999
    with pytest.raises(SchemaError):
        parse_profile(profile)


def test_profile_distinguishes_revoked_membership_from_invalid_shape():
    with pytest.raises(SchoolMembershipRevoked):
        parse_profile({"userId": 1, "children": []}, org_id=300001)


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"userId": True, "children": []},
        {"userId": 1, "children": []},
        {"userId": 1, "children": [None]},
    ],
)
def test_reject_bad_profile(data):
    with pytest.raises(SchemaError):
        parse_profile(data)


def test_lessons_validate_year_and_preserve_opaque_status():
    row = {
        "name": "Break or lesson",
        "startDate": "2026-12-08T09:00:00",
        "endDate": "2026-12-08T10:00:00",
        "status": 4,
    }
    items = parse_lessons([row], date(2026, 12, 7))
    assert items[0].source_status == "status=4"
    assert json_data(items)[0]["start"] == "2026-12-08T09:00:00+01:00"
    with pytest.raises(SchemaError):
        parse_lessons([row], date(2027, 12, 13))
    with pytest.raises(SchemaError):
        parse_lessons([{**row, "endDate": row["startDate"]}], date(2026, 12, 7))


def test_work_retains_uncertain_dates_and_duplicate_announcements():
    items = parse_work(
        [
            {"title": "Old", "endDate": "2026-12-01"},
            {"title": "Undated"},
            {"title": "Started", "startDate": "2026-12-01"},
            {"title": "Upcoming", "endDate": "2026-12-09"},
        ]
    )
    grouped = group_work(items, date(2026, 12, 8))
    assert [item.title for item in grouped["dated"]] == ["Upcoming"]
    assert {item.title for item in grouped["uncertain"]} == {"Undated", "Started"}
    with pytest.raises(SchemaError):
        parse_work([{"title": "Bad", "startDate": "2026-12-10", "endDate": "2026-12-08"}])


@pytest.mark.parametrize(
    "data",
    [
        {},
        [{"week": 49, "dayId": 2, "dishes": []}],
        [{"week": 50, "dayId": 8, "dishes": []}],
        [{"week": 50, "dayId": 2, "dishes": [{}]}],
    ],
)
def test_lunch_rejects_malformed_or_wrong_week(data):
    with pytest.raises(SchemaError):
        parse_lunch(data, date(2026, 12, 7))
