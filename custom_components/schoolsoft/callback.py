"""SchoolSoft callback guard around Home Assistant's signed OAuth callback."""

import jwt
from aiohttp import web
from homeassistant.components import http
from homeassistant.data_entry_flow import UnknownFlow
from homeassistant.helpers.config_entry_oauth2_flow import OAuth2AuthorizeCallbackView, _decode_jwt

from .const import CALLBACK_PATH, DOMAIN


class SchoolSoftCallbackView(OAuth2AuthorizeCallbackView):
    """Accept a callback only while this integration is awaiting browser auth."""

    url = CALLBACK_PATH
    name = "api:schoolsoft:callback"

    async def get(self, request):
        hass = request.app[http.KEY_HASS]
        encoded = request.query.get("state")
        try:
            state = _decode_jwt(hass, encoded) if encoded else None
        except (jwt.PyJWTError, TypeError, ValueError):
            state = None
        if not isinstance(state, dict) or not isinstance(state.get("flow_id"), str):
            return self._expired()
        try:
            flow = hass.config_entries.flow.async_get(state["flow_id"])
        except UnknownFlow:
            return self._expired()
        if flow["handler"] != DOMAIN:
            return self._expired()
        if flow.get("step_id") != "auth":
            # A duplicate can arrive while HA is exchanging the one-use code.
            # Never dispatch it to the flow's newer creation/school step.
            return web.Response(
                text="SchoolSoft sign-in was already received. Return to the original Home Assistant setup dialog."
            )
        try:
            return await super().get(request)
        except UnknownFlow:
            # A cancelled/removed flow is an expired login, not an HTTP 500.
            return self._expired()

    @staticmethod
    def _expired():
        return web.Response(
            status=400,
            text="This SchoolSoft login is invalid or expired. Start a new SchoolSoft setup in Home Assistant and sign in again.",
        )
