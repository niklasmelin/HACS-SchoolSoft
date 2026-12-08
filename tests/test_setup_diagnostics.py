"""A returned browser callback and later setup failures are separate stages."""

import asyncio
from unittest.mock import patch
from urllib.parse import parse_qs

import aiohttp
import pytest
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from yarl import URL

from custom_components.schoolsoft.api import request
from custom_components.schoolsoft.const import CALLBACK_PATH
from custom_components.schoolsoft.errors import AuthenticationError, FailureReason, SchoolSoftError
from custom_components.schoolsoft.oauth import normalize_token

from .conftest import BASE
from .test_auth import finish, start


@pytest.mark.parametrize(
    "stage,ui_reason,log_reason,status",
    [
        ("token_exchange", "token_exchange_failed", "http_error", 500),
        ("token_exchange", "invalid_auth", "authorization_rejected", 400),
        ("guardian_profile", "guardian_profile_failed", "http_error", 500),
        ("student_session", "student_session_failed", "access_denied", 403),
    ],
)
async def test_failed_requests_report_safe_stage(
    hass, provider, caplog, stage, ui_reason, log_reason, status
):
    if stage == "token_exchange":
        provider.token_status = status
    else:
        path = (
            "/eva/api/v1/parent" if stage == "guardian_profile" else "/eva-apps/auth/login/parent"
        )
        provider.fail[path] = status
    result, flow = await finish(hass, await start(hass))
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == ui_reason
    assert f"failed at {stage} (reason={log_reason}, http_status={status})" in caplog.text
    assert flow._token is None and flow._profile is None and not flow.flow_impl.code_verifier
    for private in (
        "SYNTHETIC_CODE",
        "ROTATED_ACCESS",
        "ROTATED_REFRESH",
        "SYNTHETIC_PRIVATE_ERROR",
        "/rest-api/login/token?",
    ):
        assert private not in caplog.text


@pytest.mark.parametrize(
    "response,ui_reason,log_reason",
    [
        ([], "invalid_token_response", "invalid_token_response"),
        (
            {"refresh_token": "PRIVATE_REFRESH", "expires": 3600},
            "invalid_token_response",
            "missing_access_token",
        ),
        (
            {"access_token": "PRIVATE_ACCESS", "expires": 3600},
            "missing_refresh_token",
            "missing_refresh_token",
        ),
        (
            {
                "access_token": "PRIVATE_ACCESS",
                "refresh_token": "PRIVATE_REFRESH",
                "expires": "PRIVATE_EXPIRY",
            },
            "invalid_token_response",
            "invalid_token_expiry",
        ),
    ],
)
async def test_unusable_token_fields_have_specific_reason(
    hass, provider, caplog, response, ui_reason, log_reason
):
    provider.token_response = response
    result, _ = await finish(hass, await start(hass))
    assert result["reason"] == ui_reason
    assert f"reason={log_reason}, http_status=none" in caplog.text
    assert "PRIVATE_ACCESS" not in caplog.text
    assert "PRIVATE_REFRESH" not in caplog.text
    assert "PRIVATE_EXPIRY" not in caplog.text
    assert not hass.config_entries.async_entries("schoolsoft")


async def test_membership_failure_is_separate_from_profile_fetch(hass, provider, caplog):
    provider.profile["children"][1]["schools"][0]["orgId"] = 999
    result, _ = await finish(hass, await start(hass))
    assert result["reason"] == "school_memberships_failed"
    assert "failed at school_memberships (reason=unsupported_data" in caplog.text


async def test_identity_verification_is_named_in_safe_log(hass, provider, caplog):
    provider.mismatched_header = True
    result, _ = await finish(hass, await start(hass))
    assert result["reason"] == "student_session_failed"
    assert "reason=student_identity_mismatch" in caplog.text


async def test_native_callback_completes_before_token_failure(
    hass, provider, hass_client_no_auth, caplog
):
    provider.token_status = 500
    result = await start(hass)
    client = await hass_client_no_auth()
    state = parse_qs(URL(result["url"]).fragment.split("?", 1)[1])["state"][0]
    response = await client.get(
        CALLBACK_PATH,
        params={
            "state": state,
            "code": "SYNTHETIC_CODE",
            "redirect_uri": f"https://ha.example.org{CALLBACK_PATH}",
        },
    )
    assert response.status == 200
    assert "window.close()" in await response.text()
    finished = await hass.config_entries.flow.async_configure(result["flow_id"])
    assert finished["reason"] == "token_exchange_failed"
    assert "failed at token_exchange (reason=http_error, http_status=500)" in caplog.text


async def test_school_selection_failure_remains_actionable(hass, provider, caplog):
    for child in provider.profile["children"]:
        child["schools"].append({"orgId": 300002, "name": "Second school"})
    result, flow = await finish(hass, await start(hass))
    assert result["step_id"] == "school"
    provider.mismatched_header = True
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"org_id": "300001"})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"]["base"] == "student_session_failed"
    assert flow._token is not None  # The form can retry without losing its token.
    provider.mismatched_header = False
    with patch("custom_components.schoolsoft.async_setup_entry", return_value=True):
        completed = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"org_id": "300001"}
        )
        await hass.async_block_till_done()
    assert completed["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize(
    "failure,expected",
    [
        ("connection", FailureReason.CONNECTION_FAILED),
        ("invalid_json", FailureReason.INVALID_JSON),
    ],
)
async def test_transport_reason_does_not_expose_provider_text(
    hass, aioclient_mock, failure, expected
):
    if failure == "connection":
        aioclient_mock.post(
            BASE + "/rest-api/login/token", exc=aiohttp.ClientConnectionError("PRIVATE_TOKEN_URL")
        )
    else:
        aioclient_mock.post(BASE + "/rest-api/login/token", text="PRIVATE_TOKEN_BODY")
    with pytest.raises(SchoolSoftError) as caught:
        await request(
            async_get_clientsession(hass),
            BASE + "/rest-api/login/token",
            method="POST",
            params={"code": "PRIVATE_CODE"},
        )
    assert caught.value.reason is expected
    assert "PRIVATE" not in str(caught.value)


async def test_arbitrary_exception_text_is_not_logged(hass, provider, caplog):
    error = SchoolSoftError(
        "PRIVATE_MESSAGE", reason="PRIVATE_REASON", http_status="PRIVATE_STATUS"
    )
    with patch(
        "custom_components.schoolsoft.oauth.SchoolSoftOAuth.async_resolve_external_data",
        side_effect=error,
    ):
        result, _ = await finish(hass, await start(hass))
    assert result["reason"] == "token_exchange_failed"
    assert "reason=request_failed, http_status=none" in caplog.text
    assert "PRIVATE" not in caplog.text


async def test_duplicate_callback_during_exchange_does_not_redeem_code_twice(
    hass, provider, hass_client_no_auth
):
    result = await start(hass)
    query = parse_qs(URL(result["url"]).fragment.split("?", 1)[1])
    path = URL(query["redirect_uri"][0]).path
    params = {"state": query["state"][0], "code": "SYNTHETIC_CODE"}
    flow = hass.config_entries.flow._progress[result["flow_id"]]
    entered, release = asyncio.Event(), asyncio.Event()
    attempts = 0

    async def exchange(external_data):
        nonlocal attempts
        attempts += 1
        if attempts > 1:
            raise AuthenticationError("Synthetic consumed code", http_status=404)
        entered.set()
        await release.wait()
        return normalize_token(
            {
                "access_token": "SYNTHETIC_ACCESS",
                "refresh_token": "SYNTHETIC_REFRESH",
                "expires": 3600,
            }
        )

    client = await hass_client_no_auth()
    with (
        patch.object(flow.flow_impl, "async_resolve_external_data", side_effect=exchange),
        patch("custom_components.schoolsoft.async_setup_entry", return_value=True),
    ):
        response = await client.get(path, params=params)
        assert response.status == 200
        creation = asyncio.create_task(hass.config_entries.flow.async_configure(result["flow_id"]))
        try:
            await entered.wait()
            duplicate = await client.get(path, params=params)
            assert duplicate.status == 200
            release.set()
            completed = await creation
            await hass.async_block_till_done()
            assert completed["type"] is FlowResultType.CREATE_ENTRY
            assert attempts == 1
        finally:
            release.set()
            await asyncio.gather(creation, return_exceptions=True)
