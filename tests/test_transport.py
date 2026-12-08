"""Real local HTTP server proves cookie isolation beyond request mocks."""

import asyncio
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock

from aiohttp import web

from custom_components.schoolsoft.api import SchoolSoftClient
from custom_components.schoolsoft.models import parse_profile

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
