"""Exercise installation, real HA platforms, actions, and cleanup."""

import json
from datetime import timedelta

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import Context
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant.common import async_fire_time_changed

from custom_components.schoolsoft.calendar import SchoolSoftCalendar
from custom_components.schoolsoft.diagnostics import async_get_config_entry_diagnostics

from .conftest import NOW


async def test_real_setup_entities_and_snapshot(hass, loaded, aioclient_mock):
    assert loaded.state is ConfigEntryState.LOADED
    registry = er.async_get(hass)
    entities = er.async_entries_for_config_entry(registry, loaded.entry_id)
    assert len(entities) == 12  # Five per student and two shared lunch sensors.
    assert len([item for item in entities if item.domain == "calendar"]) == 4
    assert len(dr.async_entries_for_config_entry(dr.async_get(hass), loaded.entry_id)) == 3
    assert all(hass.states.get(item.entity_id).state != "unavailable" for item in entities)
    admin = await hass.auth.async_create_user("admin")
    response = await hass.services.async_call(
        "schoolsoft",
        "get_snapshot",
        {},
        blocking=True,
        return_response=True,
        context=Context(user_id=admin.id),
    )
    assert [student["student_name"] for student in response["students"]] == [
        "Alex Example",
        "Robin Example",
    ]
    assert response["lunch"]["today"]["dishes"][0]["description"] == "Vegetable soup"
    assert response["students"][0]["schedule"]["next_class"]["start"].endswith("+01:00")
    assert len([call for call in aioclient_mock.mock_calls if "/lunchmenu/" in call[1].path]) == 1
    exported = json.dumps(response)
    diagnostics = json.dumps(await async_get_config_entry_diagnostics(hass, loaded))
    for secret in ("SYNTHETIC_ACCESS", "SYNTHETIC_REFRESH", "JSESSIONID", "hash-"):
        assert secret not in exported + diagnostics
    assert "Alex" not in diagnostics


async def test_calendar_real_action_and_ranges(hass, loaded):
    response = await hass.services.async_call(
        "calendar",
        "get_events",
        {
            "entity_id": "calendar.alex_example_classes",
            "start_date_time": NOW,
            "end_date_time": NOW + timedelta(days=1),
        },
        blocking=True,
        return_response=True,
    )
    events = response["calendar.alex_example_classes"]["events"]
    assert len(events) == 1
    assert events[0]["summary"] == "Mathematics"
    calendar = SchoolSoftCalendar(loaded.runtime_data, "assignments", 200001)
    work = await calendar.async_get_events(hass, NOW, NOW + timedelta(days=7))
    assert str(work[0].end) == "2026-12-12"  # HA all-day end is exclusive.
    assert "not a confirmed" in work[0].description
    for kind in ("classes", "assignments"):
        with pytest.raises(HomeAssistantError):
            await SchoolSoftCalendar(loaded.runtime_data, kind, 200001).async_get_events(
                hass, NOW, NOW + timedelta(days=63)
            )


async def test_boundary_changes_without_network(hass, loaded, freezer, aioclient_mock):
    # Isolate the boundary timer from the independent network polling timer.
    loaded.runtime_data._async_unsub_refresh()
    previous_calls = aioclient_mock.call_count
    freezer.move_to(NOW + timedelta(hours=2))  # 09:00 Stockholm: next class has started.
    async_fire_time_changed(hass, NOW + timedelta(hours=2), fire_all=True)
    await hass.async_block_till_done()
    assert loaded.runtime_data.snapshot()["students"][0]["schedule"]["next_class"] is None
    assert hass.states.get("sensor.alex_example_next_class").state == "unknown"
    assert aioclient_mock.call_count == previous_calls


async def test_source_failure_is_local(hass, loaded, provider, freezer):
    provider.fail["/rest-api/parent/ps/subjectroom/assignments/grid/rows"] = 500
    freezer.move_to(NOW + timedelta(minutes=21))
    await loaded.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.alex_example_next_work_date").state == "unavailable"
    assert hass.states.get("sensor.alex_example_next_class").state != "unavailable"
    snapshot = loaded.runtime_data.snapshot()
    assert snapshot["students"][0]["assignments"] is None
    assert snapshot["lunch"] is not None
    assert "SYNTHETIC_PRIVATE_ERROR" not in json.dumps(snapshot)


async def test_unload_closes_sessions_and_reloads(hass, loaded):
    coordinator = loaded.runtime_data
    shared = async_get_clientsession(hass)
    connector = shared.connector
    sessions = [client.session for client in coordinator.clients.values()]
    assert sessions[0].cookie_jar is not sessions[1].cookie_jar
    assert await hass.config_entries.async_unload(loaded.entry_id)
    assert all(session.closed for session in sessions)
    assert not shared.closed and not connector.closed
    assert coordinator._boundary_cancel is None
    assert getattr(loaded, "runtime_data", None) is None
    assert await hass.config_entries.async_setup(loaded.entry_id)
    await hass.async_block_till_done()
    assert len(er.async_entries_for_config_entry(er.async_get(hass), loaded.entry_id)) == 12


async def test_cannot_read_snapshot_without_loaded_entry(hass, entry):
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "schoolsoft", {})
    admin = await hass.auth.async_create_user("admin")
    with pytest.raises(HomeAssistantError, match="Select one"):
        await hass.services.async_call(
            "schoolsoft",
            "get_snapshot",
            {},
            blocking=True,
            return_response=True,
            context=Context(user_id=admin.id),
        )


async def test_snapshot_rejects_non_admin_and_anonymous_calls(hass, loaded):
    admin = await hass.auth.async_create_user("admin")
    assert admin.is_admin
    with pytest.raises(HomeAssistantError, match="Administrator access"):
        await hass.services.async_call(
            "schoolsoft", "get_snapshot", {}, blocking=True, return_response=True
        )

    user = await hass.auth.async_create_user("operator")
    assert not user.is_admin
    with pytest.raises(HomeAssistantError, match="Administrator access"):
        await hass.services.async_call(
            "schoolsoft",
            "get_snapshot",
            {},
            blocking=True,
            return_response=True,
            context=Context(user_id=user.id),
        )
