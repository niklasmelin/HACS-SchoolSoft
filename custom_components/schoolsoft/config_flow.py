"""Native external browser setup and same-account reauthentication."""

import logging
import time

import probatio as vol
from homeassistant import config_entries
from homeassistant.data_entry_flow import AbortFlow
from homeassistant.helpers.config_entry_oauth2_flow import AbstractOAuth2FlowHandler
from homeassistant.setup import async_setup_component

from .api import SchoolSoftClient, tenant_base
from .const import DOMAIN, FLOW_TIMEOUT
from .errors import (
    AuthenticationError,
    FailureReason,
    SchemaError,
    SchoolSelectionRequired,
    SchoolSoftError,
)
from .models import parse_profile
from .oauth import SchoolSoftOAuth

_LOGGER = logging.getLogger(__name__)


class ConfigFlow(AbstractOAuth2FlowHandler, domain=DOMAIN):
    """Use HA's signed-state callback; no password form or localhost server."""

    DOMAIN = DOMAIN
    VERSION = 1

    def __init__(self):
        super().__init__()
        self.tenant = "nacka"
        self._started = None
        self._profile = None
        self._token = None
        self._schools = {}
        self._auth_abort_reason = None
        self._setup_stage = None

    @property
    def logger(self):
        return _LOGGER

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                tenant_base(user_input.get("tenant"))
            except SchemaError:
                errors["base"] = "invalid_tenant"
            else:
                self.tenant = user_input["tenant"]
                self.flow_impl = SchoolSoftOAuth(self.hass, self.tenant)
                self._started = time.monotonic()
                await async_setup_component(self.hass, "auth", {})
                return await self.async_step_auth()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required("tenant", default=self.tenant): str,
                }
            ),
            errors=errors,
        )

    async def async_generate_authorize_url(self):
        return await self.flow_impl.async_generate_authorize_url(self.flow_id)

    async def async_step_auth(self, user_input=None):
        if self._started is None or time.monotonic() - self._started >= FLOW_TIMEOUT:
            return self._finish_external_error("oauth_timeout", user_input)
        if user_input is not None:
            state = user_input.get("state")
            if (
                not isinstance(state, dict)
                or state.get("flow_id") != self.flow_id
                or state.get("redirect_uri") != self.flow_impl.redirect_uri
            ):
                return self._finish_external_error("invalid_state", user_input)
            if "error" in user_input:
                return self._finish_external_error("oauth_failed", user_input)
        return await super().async_step_auth(user_input)

    def _finish_external_error(self, reason, user_input):
        if user_input is None:
            return self.async_abort(reason=reason)
        self._auth_abort_reason = reason
        self.flow_impl.code_verifier = ""
        return self.async_external_step_done(next_step_id="auth_error")

    async def async_step_auth_error(self, user_input=None):
        return self.async_abort(reason=self._auth_abort_reason or "invalid_state")

    async def async_step_creation(self, user_input=None):
        if self._started is None or time.monotonic() - self._started >= FLOW_TIMEOUT:
            return self.async_abort(reason="oauth_timeout")
        data = self.external_data
        if not isinstance(data, dict) or not isinstance(data.get("code"), str) or not data["code"]:
            return self.async_abort(reason="invalid_state")
        try:
            self._setup_stage = "token_exchange"
            self._token = await self.flow_impl.async_resolve_external_data(data)
            self.external_data = None
            self.flow_impl.code_verifier = ""
            api = SchoolSoftClient(self.hass, self.tenant)
            self._setup_stage = "guardian_profile"
            self._profile = await api.async_profile(self._token["access_token"])
            try:
                self._setup_stage = "school_memberships"
                org_id = (
                    self._get_reauth_entry().data["org_id"]
                    if self.source == config_entries.SOURCE_REAUTH
                    else None
                )
                choices = parse_profile(self._profile, org_id)
            except SchoolSelectionRequired as error:
                self._schools = error.schools
                return await self.async_step_school()
            return await self._async_finish(choices)
        except SchoolSoftError as error:
            return self.async_abort(reason=self._setup_failure_reason(error))

    def _setup_failure_reason(self, error):
        """Log fixed diagnostic codes, never an exception/body/URL or credentials."""
        _LOGGER.warning(
            "SchoolSoft setup failed at %s (reason=%s, http_status=%s)",
            self._setup_stage,
            error.reason.value,
            error.http_status if error.http_status is not None else "none",
        )
        if isinstance(error, AuthenticationError):
            return "invalid_auth"
        if self._setup_stage == "token_exchange":
            if error.reason is FailureReason.MISSING_REFRESH_TOKEN:
                return "missing_refresh_token"
            if error.reason in {
                FailureReason.INVALID_TOKEN_RESPONSE,
                FailureReason.MISSING_ACCESS_TOKEN,
                FailureReason.INVALID_TOKEN_EXPIRY,
            }:
                return "invalid_token_response"
            return "token_exchange_failed"
        return {
            "guardian_profile": "guardian_profile_failed",
            "school_memberships": "school_memberships_failed",
            "student_session": "student_session_failed",
        }.get(self._setup_stage, "cannot_connect")

    async def async_step_school(self, user_input=None):
        errors = {}
        if user_input is not None:
            selected = str(user_input.get("org_id"))
            if selected not in self._schools:
                errors["base"] = "invalid_school"
            else:
                try:
                    self._setup_stage = "school_memberships"
                    return await self._async_finish(parse_profile(self._profile, int(selected)))
                except SchoolSoftError as error:
                    errors["base"] = self._setup_failure_reason(error)
        return self.async_show_form(
            step_id="school",
            data_schema=vol.Schema(
                {
                    vol.Required("org_id"): vol.In(self._schools),
                }
            ),
            errors=errors,
        )

    async def _async_finish(self, choices):
        if time.monotonic() - self._started >= FLOW_TIMEOUT:
            return self.async_abort(reason="oauth_timeout")
        first = choices[0]
        unique_id = f"{self.tenant}:{first.user_id}"
        reauth = self.source == config_entries.SOURCE_REAUTH
        try:
            await self.async_set_unique_id(unique_id)
            if reauth:
                self._abort_if_unique_id_mismatch()
            else:
                self._abort_if_unique_id_configured()
        except AbortFlow:
            self._clear_sensitive()
            raise
        api = SchoolSoftClient(self.hass, self.tenant)
        student = api.student(first)
        try:
            self._setup_stage = "student_session"
            await student.async_open(self._token["access_token"])
        finally:
            await student.async_close()
        data = {
            "tenant": self.tenant,
            "guardian_id": first.user_id,
            "org_id": first.org_id,
            "token": self._token,
            "auth_implementation": DOMAIN,
        }
        self._token = None
        self._profile = None
        if reauth:
            return self.async_update_reload_and_abort(self._get_reauth_entry(), data_updates=data)
        return self.async_create_entry(title=f"SchoolSoft — {first.school_name}", data=data)

    async def async_step_reauth(self, entry_data):
        self.tenant = entry_data["tenant"]
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        if user_input is not None:
            return await self.async_step_user({"tenant": self.tenant})
        return self.async_show_form(step_id="reauth_confirm")

    def _clear_sensitive(self):
        if self.flow_impl is not None:
            self.flow_impl.code_verifier = ""
        self._token = None
        self._profile = None
        self.external_data = None

    def async_abort(self, *, reason, **kwargs):
        self._clear_sensitive()
        return super().async_abort(reason=reason, **kwargs)
