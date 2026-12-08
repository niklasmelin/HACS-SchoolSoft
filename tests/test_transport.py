"""Real local HTTP server proves cookie isolation beyond request mocks."""

import asyncio
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiohttp import web
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.schoolsoft.api import SchoolSoftClient
from custom_components.schoolsoft.models import parse_profile
from custom_components.schoolsoft.oauth import SchoolSoftOAuth

from .conftest import PROFILE


async def test_real_cookie_isolation(hass, aiohttp_server, monkeypatch, socket_enabled):
    seen = []

    async def upstream(request):
        path = request.path
        if path == "/eva-apps/auth/login/parent":
            child = request.headers["childInFocus"]
            response = web.json_response({})
            response.set_cookie("JSESSIONID", child)
            response.set_cookie("hash", "synthetic-hash")
            return response
        child = int(request.cookies["JSESSIONID"])
        seen.append((path, child, request.headers.get("Authorization")))
        if path == "/rest-api/session":
            return web.json_response({"organization": {"id": 300001}, "userType": {"id": 2}})
        if path.endswith("header/parent"):
            return web.json_response({"currentChildId": child, "currentOrgId": 300001})
        return web.json_response(
            [
                {
                    "name": f"Student {child} lesson",
                    "startDate": "2026-12-08T09:00:00",
                    "endDate": "2026-12-08T10:00:00",
                }
            ]
        )

    app = web.Application()
    app.router.add_route("*", "/{tail:.*}", upstream)
    server = await aiohttp_server(app)
    # A hostname lets the production strict cookie jar accept local test cookies.
    base = str(server.make_url("").with_host("localhost")).rstrip("/")
    # Avoid DNS/mDNS and the framework's shared mocked resolver. Only route this
    # test hostname to its loopback server; exercise real HTTP and cookie jars.
    monkeypatch.setattr(
        "homeassistant.helpers.aiohttp_client._async_make_resolver",
        lambda _: SimpleNamespace(
            resolve=AsyncMock(
                return_value=[
                    {
                        "hostname": "localhost",
                        "host": "127.0.0.1",
                        "port": server.port,
                        "family": 2,
                        "proto": 0,
                        "flags": 0,
                    }
                ]
            ),
            real_close=AsyncMock(),
            close=AsyncMock(),
        ),
    )
    monkeypatch.setattr("custom_components.schoolsoft.api.tenant_base", lambda _: base)
    api = SchoolSoftClient(hass, "nacka")
    clients = [api.student(choice) for choice in parse_profile(PROFILE)]
    try:
        await asyncio.gather(*(client.async_open("SYNTHETIC_ACCESS") for client in clients))
        lessons = await asyncio.gather(
            *(client.async_lessons(date(2026, 12, 7)) for client in clients)
        )
        assert lessons[0][0].title == "Student 200001 lesson"
        assert lessons[1][0].title == "Student 200002 lesson"
        assert not list(api.session.cookie_jar)
        assert all(authorization is None for _, _, authorization in seen)
    finally:
        await asyncio.gather(*(client.async_close() for client in clients))


@pytest.mark.parametrize("grant", ["code", "refresh_token"])
async def test_real_token_posts_omit_automatic_content_type(
    hass, aiohttp_server, socket_enabled, grant
):
    """Exercise aiohttp's actual header generation, which request mocks bypass."""
    seen = []

    async def token_endpoint(request):
        seen.append((dict(request.headers), dict(request.query), await request.read()))
        if "Content-Type" in request.headers:
            return web.json_response({"error": "unsupported_media_type"}, status=415)
        return web.json_response(
            {
                "access_token": "SYNTHETIC_ACCESS",
                "refresh_token": "ROTATED_REFRESH",
                "expires": 3600,
            }
        )

    app = web.Application()
    app.router.add_post("/rest-api/login/token", token_endpoint)
    server = await aiohttp_server(app)
    url = str(server.make_url("/rest-api/login/token"))
    session = async_get_clientsession(hass)
    # The unmodified empty POST reproduces the rejected wire format.
    async with session.post(url, params={"clientId": "vApp", "grantType": grant}) as response:
        assert response.status == 415
    assert seen[0][0]["Content-Type"] == "application/octet-stream"

    oauth = SchoolSoftOAuth(hass, "nacka")
    oauth.token_url = url
    verifier = oauth.code_verifier
    if grant == "code":
        token = await oauth.async_resolve_external_data({"code": "SYNTHETIC_CODE"})
        expected = {
            "clientId": "vApp",
            "grantType": grant,
            "code": "SYNTHETIC_CODE",
            "codeVerifier": verifier,
        }
    else:
        token = await oauth.async_refresh_token({"refresh_token": "SYNTHETIC_REFRESH"})
        expected = {"clientId": "vApp", "grantType": grant, "refreshToken": "SYNTHETIC_REFRESH"}

    assert token["access_token"] == "SYNTHETIC_ACCESS"
    assert token["refresh_token"] == "ROTATED_REFRESH"
    headers, query, body = seen[1]
    assert "Content-Type" not in headers
    assert headers["Accept"] == "application/json"
    assert headers["Content-Length"] == "0"
    assert body == b""
    assert query == expected
    assert "Content-Type" not in session.headers  # Shared HA defaults are unchanged.


async def test_student_cleanup_preserves_shared_ha_connections(
    hass, aiohttp_server, socket_enabled, caplog
):
    """Disposing one student must not break token/profile reads or other integrations."""
    app = web.Application()

    async def health(request):
        return web.json_response({"ok": True})

    app.router.add_get("/health", health)
    server = await aiohttp_server(app)
    shared = async_get_clientsession(hass)
    connector = shared.connector
    api = SchoolSoftClient(hass, "nacka")
    students = [api.student(choice) for choice in parse_profile(PROFILE)]
    for student in students:
        assert student.session.connector is connector
        student.session.cookie_jar.update_cookies({"JSESSIONID": "SYNTHETIC_SESSION"})
    try:
        await students[0].async_close()
        await students[0].async_close()  # Cleanup is safe when repeated.
        assert students[0].session.closed
        assert not list(students[0].session.cookie_jar)
        assert not students[1].session.closed
        assert not shared.closed
        assert not connector.closed
        async with shared.get(server.make_url("/health")) as response:
            assert response.status == 200
            assert await response.json() == {"ok": True}
    finally:
        await asyncio.gather(*(student.async_close() for student in students))
    assert not shared.closed and not connector.closed
    assert "closes the Home Assistant aiohttp session" not in caplog.text
