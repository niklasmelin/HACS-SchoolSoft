"""HA-native PKCE with SchoolSoft's fragment URL and nonstandard token parameters."""

import time

import jwt
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.config_entry_oauth2_flow import LocalOAuth2ImplementationWithPkce
from homeassistant.helpers.network import get_url
from yarl import URL

from .api import request, tenant_base
from .const import CALLBACK_PATH, DOMAIN
from .errors import AccessError, AuthenticationError, FailureReason, SchemaError


def normalize_token(data, previous=None):
    """Use provider expiry for scheduling, never JWT claims for account authorization."""
    if not isinstance(data, dict):
        raise SchemaError("Invalid token response", reason=FailureReason.INVALID_TOKEN_RESPONSE)
    access = data.get("access_token")
    refresh = data.get("refresh_token", (previous or {}).get("refresh_token"))
    if not isinstance(access, str) or not access:
        raise SchemaError(
            "SchoolSoft did not return an access token", reason=FailureReason.MISSING_ACCESS_TOKEN
        )
    if not isinstance(refresh, str) or not refresh:
        raise SchemaError(
            "SchoolSoft did not return a refresh token", reason=FailureReason.MISSING_REFRESH_TOKEN
        )
    expires = data.get("expires_in", data.get("expires"))
    try:
        if expires is None:
            # Unverified expiry is only a refresh scheduling hint; authenticated
            # profile/session reads establish identity independently over HTTPS.
            claims = jwt.decode(access, options={"verify_signature": False})
            expires = float(claims["exp"]) - time.time()
        expires = int(expires)
        if expires <= 0 or isinstance(data.get("expires_in", data.get("expires")), bool):
            raise ValueError
    except ValueError, TypeError, KeyError, OverflowError, jwt.PyJWTError:
        raise SchemaError(
            "SchoolSoft did not return usable token expiry",
            reason=FailureReason.INVALID_TOKEN_EXPIRY,
        ) from None
    return {
        "access_token": access,
        "refresh_token": refresh,
        "expires_in": expires,
        "expires_at": time.time() + expires,
    }


class SchoolSoftOAuth(LocalOAuth2ImplementationWithPkce):
    """Each setup flow owns its own implementation/verifier; refresh is per account."""

    def __init__(self, hass, tenant):
        self.tenant = tenant
        base = tenant_base(tenant)
        super().__init__(
            hass,
            DOMAIN,
            "vApp",
            base + "/react/#/login/parent",
            base + "/rest-api/login/token",
            code_verifier_length=43,
        )

    @property
    def name(self):
        return "SchoolSoft guardian"

    @property
    def redirect_uri(self):
        base = get_url(self.hass, require_ssl=True, allow_internal=False, prefer_cloud=True)
        return base.rstrip("/") + CALLBACK_PATH

    async def async_generate_authorize_url(self, flow_id):
        native = URL(await super().async_generate_authorize_url(flow_id))
        # HA builds/signs state; SchoolSoft's SPA expects the query AFTER '#'.
        return str(native.with_query(None).with_fragment("/login/parent?" + native.query_string))

    async def async_resolve_external_data(self, external_data):
        return await self.async_exchange(
            {
                "clientId": "vApp",
                "grantType": "code",
                "code": external_data["code"],
                "codeVerifier": self.code_verifier,
            }
        )

    async def async_exchange(self, params, previous=None):
        try:
            result = await request(
                async_get_clientsession(self.hass),
                self.token_url,
                method="POST",
                params=params,
                auth=True,
                # This endpoint uses query parameters and an empty body.
                # aiohttp otherwise inserts application/octet-stream, which
                # SchoolSoft rejects with HTTP 415.
                skip_auto_headers={"Content-Type"},
            )
        except AccessError:
            raise AuthenticationError("SchoolSoft rejected authorization credentials") from None
        return normalize_token(result, previous)

    async def _async_refresh_token(self, token):
        refresh = token.get("refresh_token")
        if not refresh:
            raise ConfigEntryAuthFailed("Reconnect SchoolSoft to renew credentials")
        try:
            return await self.async_exchange(
                {"clientId": "vApp", "grantType": "refresh_token", "refreshToken": refresh}, token
            )
        except AuthenticationError:
            raise ConfigEntryAuthFailed("SchoolSoft authorization has expired; reconnect") from None
