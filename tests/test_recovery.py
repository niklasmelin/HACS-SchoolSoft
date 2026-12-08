"""Failure classification, safe retries, membership changes and reauthentication."""

import json
from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from .conftest import NOW
from .test_auth import finish


async def test_removed_and_added_students(hass, loaded, provider, freezer):
    removed_client = loaded.runtime_data.clients[200002]
    provider.profile["children"][1]["studentId"] = 200003
    provider.profile["children"][1]["firstName"] = "Casey"
    freezer.move_to(NOW + timedelta(days=1, minutes=1))
    await loaded.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert removed_client.session.closed
    assert hass.states.get("sensor.robin_example_next_class").state == "unavailable"
    assert hass.states.get("sensor.casey_example_next_class") is not None
    assert len(er.async_entries_for_config_entry(er.async_get(hass), loaded.entry_id)) == 17


async def test_rate_limit_stops_other_source_requests(
    hass, loaded, provider, freezer, aioclient_mock
):
    provider.fail["/rest-api/parent/calendar/lessons/week/50"] = 429
    freezer.move_to(NOW + timedelta(minutes=11))
    before = aioclient_mock.call_count
    await loaded.runtime_data.async_refresh()
    assert aioclient_mock.call_count == before + 1
    assert "schedule" in loaded.runtime_data.students[200001].errors
    await loaded.runtime_data.async_refresh()
    assert aioclient_mock.call_count == before + 1
    provider.fail.clear()
    freezer.move_to(NOW + timedelta(minutes=14))
    await loaded.runtime_data.async_refresh()
    assert "schedule" not in loaded.runtime_data.students[200001].errors


async def test_initial_profile_failure_retries_setup(hass, entry, provider):
    provider.fail["/eva/api/v1/parent"] = 500
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert getattr(entry, "runtime_data", None) is None


async def test_bad_refresh_starts_reauth(hass, entry, provider, caplog):
    provider.token_status = 400
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, "token": {**entry.data["token"], "expires_at": 0}}
    )
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert any(
        flow["context"]["source"] == "reauth" for flow in hass.config_entries.flow.async_progress()
    )
    assert "SYNTHETIC_REFRESH" not in caplog.text


async def test_profile_forbidden_refreshes_once(hass, entry, provider, aioclient_mock):
    provider.fail["/eva/api/v1/parent"] = 403
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    posts = [call for call in aioclient_mock.mock_calls if call[0].lower() == "post"]
    assert len(posts) == 1
    assert entry.state is ConfigEntryState.SETUP_ERROR


async def test_wrong_student_never_yields_personal_data(hass, entry, provider):
    provider.mismatched_header = True
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    snapshot = entry.runtime_data.snapshot()
    assert snapshot["lunch"] is not None
    assert all(
        item["schedule"] is None and item["assignments"] is None for item in snapshot["students"]
    )
    assert "Practice fractions" not in json.dumps(snapshot)
    await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("same_guardian", [True, False])
async def test_reauth_account_identity(hass, entry, provider, same_guardian):
    hass.config.external_url = "https://ha.example.org"
    if not same_guardian:
        provider.profile["userId"] = 999
    result = await hass.config_entries.flow.async_init(
        "schoolsoft", context={"source": "reauth", "entry_id": entry.entry_id}, data=entry.data
    )
    assert result["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    with patch.object(hass.config_entries, "async_reload", return_value=True) as reload:
        result, _ = await finish(hass, result)
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    if same_guardian:
        assert result["reason"] == "reauth_successful"
        assert entry.data["token"]["refresh_token"] == "ROTATED_REFRESH"
        reload.assert_called_once()
    else:
        assert result["reason"] == "unique_id_mismatch"
        reload.assert_not_called()
