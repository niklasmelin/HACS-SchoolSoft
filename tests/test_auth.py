"""OAuth setup, native callback security, refresh persistence, and reauth."""

import asyncio
import base64
import hashlib
import time
from copy import deepcopy
from unittest.mock import patch
from urllib.parse import parse_qs

import jwt
import pytest
from homeassistant.config_entries import ConfigEntries
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.config_entry_oauth2_flow import OAuth2Session, _decode_jwt, _encode_jwt
from yarl import URL

from custom_components.schoolsoft.const import CALLBACK_PATH
from custom_components.schoolsoft.errors import SchemaError, SchoolSoftError
from custom_components.schoolsoft.oauth import SchoolSoftOAuth, normalize_token


async def start(hass):
    hass.config.external_url = "https://ha.example.org"
    result = await hass.config_entries.flow.async_init("schoolsoft", context={"source": "user"})
    assert result["type"] is FlowResultType.FORM
    return await hass.config_entries.flow.async_configure(result["flow_id"], {"tenant": "nacka"})


async def finish(hass, result, state=None):
    flow_id = result["flow_id"]
    flow = hass.config_entries.flow._progress[flow_id]
    state = state or _decode_jwt(
        hass, parse_qs(URL(result["url"]).fragment.split("?", 1)[1])["state"][0]
    )
    done = await hass.config_entries.flow.async_configure(
        flow_id, {"state": state, "code": "SYNTHETIC_CODE"}
    )
    assert done["type"] is FlowResultType.EXTERNAL_STEP_DONE
    with patch("custom_components.schoolsoft.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(flow_id)
        await hass.async_block_till_done()
    return result, flow


async def test_pkce_and_entry(hass, provider, aioclient_mock, caplog):
    result = await start(hass)
    assert result["type"] is FlowResultType.EXTERNAL_STEP
    url = URL(result["url"])
    assert not url.query
    assert url.host == "sms.schoolsoft.se"
    params = parse_qs(url.fragment.split("?", 1)[1])
    assert params["client_id"] == ["vApp"]
    assert params["redirect_uri"] == [f"https://ha.example.org{CALLBACK_PATH}"]
    flow = hass.config_entries.flow._progress[result["flow_id"]]
    verifier = flow.flow_impl.code_verifier
    expected = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    )
    assert params["code_challenge"] == [expected]
    created, flow = await finish(hass, result)
    assert created["type"] is FlowResultType.CREATE_ENTRY
    assert created["result"].unique_id == "nacka:100001"
    assert created["data"]["token"]["refresh_token"] == "ROTATED_REFRESH"
    assert not flow.flow_impl.code_verifier
    assert flow._token is None and flow.external_data is None
    request = next(call for call in aioclient_mock.mock_calls if call[0].lower() == "post")
    assert request[1].query["codeVerifier"] == verifier
    assert request[1].query["grantType"] == "code"
    assert "SYNTHETIC_CODE" not in caplog.text and "ROTATED_REFRESH" not in caplog.text


async def test_native_callback_signed_state(hass, provider, hass_client_no_auth):
    result = await start(hass)
    client = await hass_client_no_auth()
    state = parse_qs(URL(result["url"]).fragment.split("?", 1)[1])["state"][0]
    invalid = await client.get(CALLBACK_PATH, params={"state": state + "tampered", "code": "bad"})
    assert invalid.status == 400
    response = await client.get(CALLBACK_PATH, params={"state": state, "code": "SYNTHETIC_CODE"})
    assert response.status == 200
    with patch("custom_components.schoolsoft.async_setup_entry", return_value=True):
        created = await hass.config_entries.flow.async_configure(result["flow_id"])
        await hass.async_block_till_done()
    assert created["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize(
    "kind",
    ["missing_state", "malformed_state", "removed_flow", "foreign_handler", "wrong_redirect"],
)
async def test_guarded_callback_rejects_invalid_or_unrelated_return(
    hass, hass_client_no_auth, aioclient_mock, kind
):
    result = await start(hass)
    query = parse_qs(URL(result["url"]).fragment.split("?", 1)[1])
    state = query["state"][0]
    if kind == "removed_flow":
        hass.config_entries.flow.async_abort(result["flow_id"])
    elif kind == "malformed_state":
        state = "not-a-signed-state"
    elif kind == "wrong_redirect":
        state = _encode_jwt(
            hass,
            {"flow_id": result["flow_id"], "redirect_uri": "https://elsewhere.example/callback"},
        )
    params = {"code": "SYNTHETIC_CODE"}
    if kind != "missing_state":
        params["state"] = state
    client = await hass_client_no_auth()
    if kind == "foreign_handler":
        with patch.object(
            hass.config_entries.flow,
            "async_get",
            return_value={"handler": "another_integration", "step_id": "auth"},
        ):
            response = await client.get(CALLBACK_PATH, params=params)
    else:
        response = await client.get(CALLBACK_PATH, params=params)
    if kind == "wrong_redirect":
        # HA verifies the signed state's redirect URI inside the integration flow.
        assert response.status == 200
        aborted = await hass.config_entries.flow.async_configure(result["flow_id"])
        assert aborted["reason"] == "invalid_state"
    else:
        assert response.status == 400
        assert "SYNTHETIC_CODE" not in await response.text()
    assert aioclient_mock.call_count == 0


async def test_guarded_callback_catches_flow_removed_during_dispatch(hass, hass_client_no_auth):
    from homeassistant.data_entry_flow import UnknownFlow

    result = await start(hass)
    state = parse_qs(URL(result["url"]).fragment.split("?", 1)[1])["state"][0]
    client = await hass_client_no_auth()
    with patch.object(hass.config_entries.flow, "async_configure", side_effect=UnknownFlow):
        response = await client.get(
            CALLBACK_PATH, params={"state": state, "code": "SYNTHETIC_CODE"}
        )
    assert response.status == 400
    assert "expired" in await response.text()


@pytest.mark.parametrize(
    "state",
    [{}, {"flow_id": "different", "redirect_uri": f"https://ha.example.org{CALLBACK_PATH}"}],
)
async def test_reject_cross_flow_callback(hass, state):
    result = await start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"state": state, "code": "bad"}
    )
    assert result["type"] is FlowResultType.EXTERNAL_STEP_DONE
    result = await hass.config_entries.flow.async_configure(result["flow_id"])
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "invalid_state"


async def test_expired_flow(hass):
    result = await start(hass)
    flow = hass.config_entries.flow._progress[result["flow_id"]]
    flow._started -= 301
    done = await flow.async_step_auth({"code": "bad"})
    assert done["type"] is FlowResultType.EXTERNAL_STEP_DONE
    aborted = await flow.async_step_auth_error()
    assert aborted["reason"] == "oauth_timeout"
    assert flow._token is None and not flow.flow_impl.code_verifier


async def test_duplicate_account(hass, provider, entry):
    result, flow = await finish(hass, await start(hass))
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert flow._token is None and flow._profile is None


async def test_session_identity_mismatch_blocks_creation(hass, provider):
    provider.mismatched_header = True
    result, _ = await finish(hass, await start(hass))
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "student_session_failed"


async def test_multiple_schools(hass, provider):
    for child in provider.profile["children"]:
        child["schools"].append({"orgId": 300002, "name": "Second school"})
    result, flow = await finish(hass, await start(hass))
    assert result["step_id"] == "school"
    with patch("custom_components.schoolsoft.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"org_id": "300001"}
        )
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_requires_external_https(hass):
    result = await hass.config_entries.flow.async_init("schoolsoft", context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"tenant": "nacka"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_url_available"


async def test_refresh_lock_rotation_and_restart(
    hass, entry, provider, aioclient_mock, caplog, hass_storage
):
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, "token": {**entry.data["token"], "expires_at": 0}}
    )
    oauth = OAuth2Session(hass, entry, SchoolSoftOAuth(hass, "nacka"))
    await asyncio.gather(*(oauth.async_ensure_token_valid() for _ in range(5)))
    assert len([call for call in aioclient_mock.mock_calls if call[0].lower() == "post"]) == 1
    refresh_call = aioclient_mock.mock_calls[0]
    assert refresh_call[1].query["grantType"] == "refresh_token"
    assert refresh_call[1].query["refreshToken"] == "SYNTHETIC_REFRESH"
    assert entry.data["token"]["refresh_token"] == "ROTATED_REFRESH"
    # Exercise HA's real storage serializer rather than asserting only memory mutation.
    await hass.config_entries._store.async_save(hass.config_entries._data_to_save())
    stored = hass_storage["core.config_entries"]["data"]["entries"]
    saved = next(item for item in stored if item["entry_id"] == entry.entry_id)
    assert saved["data"]["token"]["refresh_token"] == "ROTATED_REFRESH"
    reloaded_manager = ConfigEntries(hass, {})
    await reloaded_manager.async_initialize()
    restored_entry = reloaded_manager.async_get_entry(entry.entry_id)
    assert restored_entry is not entry
    assert restored_entry.data["token"]["refresh_token"] == "ROTATED_REFRESH"
    restored = OAuth2Session(hass, restored_entry, SchoolSoftOAuth(hass, "nacka"))
    await restored.async_ensure_token_valid()
    assert aioclient_mock.call_count == 1
    assert "ROTATED_REFRESH" not in caplog.text


@pytest.mark.parametrize("status,exception", [(400, ConfigEntryAuthFailed), (500, SchoolSoftError)])
async def test_refresh_rejection_or_transient(hass, entry, provider, status, exception):
    provider.token_status = status
    oauth = SchoolSoftOAuth(hass, "nacka")
    before = deepcopy(entry.data["token"])
    with pytest.raises(exception):
        await oauth.async_refresh_token(before)
    assert entry.data["token"] == before


@pytest.mark.parametrize(
    "value",
    [
        {},
        {"access_token": "a", "refresh_token": "r", "expires": 0},
        {"access_token": "a", "refresh_token": "r", "expires_in": True},
    ],
)
def test_invalid_token_shapes(value):
    with pytest.raises(SchemaError):
        normalize_token(value)


def test_refresh_can_retain_refresh_token():
    result = normalize_token(
        {"access_token": "new", "expires": "300"}, {"refresh_token": "existing"}
    )
    assert result["refresh_token"] == "existing"


def test_jwt_expiry_is_only_a_scheduling_hint():
    token = jwt.encode(
        {"exp": time.time() + 600, "sub": "not-trusted-for-identity"},
        "synthetic-test-signing-key-with-adequate-length",
        algorithm="HS256",
    )
    result = normalize_token({"access_token": token, "refresh_token": "SYNTHETIC_REFRESH"})
    assert 598 <= result["expires_in"] <= 600
    assert set(result) == {"access_token", "refresh_token", "expires_in", "expires_at"}
