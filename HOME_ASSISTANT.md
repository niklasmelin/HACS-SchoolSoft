# SchoolSoft HACS

## Scope and compatibility

This is a custom integration installed under `custom_components/schoolsoft`, not
a Supervisor add-on. It uses HA's Python process, HTTP callback, configuration
entries, devices, entities, calendars, and reauthentication flow. All runtime
files are inside the integration directory; `demo/demo.py` is not imported.

Current integration version: **0.1.5**.

Minimum and tested target: Home Assistant Core **2026.12.1**. Its Python
requirement is at least 3.14.2; local tests use Python 3.14.4 and the matching
official `pytest-homeassistant==2026.12.1` package. Earlier HA releases are not
supported. SchoolSoft protocol support remains unofficial, based on the working
guardian demo and the references in [architecture.md](architecture.md).

The initial version requires all authorized students to have a common school.
If several common schools exist, setup asks which school to use. It never picks
a student by name. Accounts whose students have no common school are rejected.

## Install

For a local installation before publication:

```bash
python3 script/build.py
```

Extract `dist/schoolsoft-0.1.5.zip` into the HA configuration directory. The
result must be `config/custom_components/schoolsoft/manifest.json`, not an extra
nested repository directory. Restart Home Assistant. No YAML credentials or
`configuration.yaml` integration section are required.

Once the repository content is pushed and accessible, add
`https://github.com/niklasmelin/HACS-SchoolSoft` in HACS as a custom repository
of type **Integration**, download SchoolSoft HACS, and restart HA. A custom repository
installation does not require inclusion in HACS's default catalogue. The CI
workflow includes hassfest and HACS checks; they only run remotely after push.
The owner selected **GPL-3.0-only**; see [LICENSE](LICENSE). The same license text
is bundled with the integration. Repository topics and hosted HACS validation
still need to be checked after pushing the changes.

## Browser authentication walkthrough

1. Configure your real HTTPS external Home Assistant URL (or Home Assistant Cloud
   URL). The integration chooses an external SSL URL through HA's network helper.
   SchoolSoft and the browser must be able to reach it. A reverse proxy must route
   `/api/schoolsoft/callback` to HA without an extra proxy login challenge.
2. In HA, open Settings → Devices & services → Add integration → **SchoolSoft HACS**.
   Enter the tenant slug, such as `nacka`, rather than the complete login URL.
3. Setup opens SchoolSoft's official guardian page in an external browser. Sign
   in there, including BankID when offered. No school password or BankID secret
   is entered into HA or this integration. Enable SchoolSoft app access if your
   school requires it.
4. The authorization URL contains a fresh PKCE S256 challenge, HA-signed state,
   and `https://YOUR-HA/api/schoolsoft/callback`. The verifier stays in the active
   setup flow's memory. Setup has a five-minute deadline; restart setup if it
   expires.
5. SchoolSoft should return an authorization code and state to HA. HA validates
   the signed state; the integration also checks its flow ID, redirect URI, and
   setup deadline. A SchoolSoft-specific guard accepts this return only at the
   browser-auth step. Duplicate callbacks cannot start a second code exchange;
   expired/removed flows get a friendly error instead of HTTP 500. The flow then
   exchanges code plus verifier for renewable credentials.
6. HA retrieves the guardian profile, resolves the common school, and verifies
   the first student session's guardian role, school, and selected child before
   saving the entry. During data updates every student gets an independently
   verified session. Failures never reuse another student's cookies.
7. Setup creates the account, school device, student devices, entities, and
   polling coordinator. Access denial later triggers HA's reconnect flow; sign
   in as the same guardian. Reauthentication preserves the configured school.

**Is public HTTPS sufficient?** It provides the necessary transport and
reachability. It does not prove that SchoolSoft accepts that application's
redirect URI or returns refreshable credentials. The automatic path is
implemented and tested against HA's actual callback with synthetic responses.
The tested live demo used localhost. The owner has now reported a browser return
to public HTTPS HA followed by a setup failure; this provides evidence of the
return path, not successful token/profile/session verification. There is no
manual-code fallback or hosted relay in this version.

## Diagnose setup after the browser returns

Since version 0.1.1 the generic post-login error is replaced with separate messages for
token exchange, unsupported token fields, a missing refresh token, guardian
profile retrieval, shared-school memberships, and student-session verification.
It does not change SchoolSoft's authentication protocol or relax identity checks.

If the log says `token_exchange (reason=http_error, http_status=415)`, update to
0.1.2 or newer. Aiohttp automatically adds `Content-Type: application/octet-stream` to
empty POST requests, which the SchoolSoft token endpoint rejects. Version 0.1.2
suppresses that generated header specifically for code exchange and refresh;
the parameters remain in the query and the body remains empty. A live probe with
an invalid synthetic code reproduced 415 with that header and returned 404 when
it was omitted. The invalid code was never expected to authenticate.

Version 0.1.3 fixes a separate callback race: another return arriving while the
first token exchange is in progress could redeem the same code again, abort the
flow on HTTP 404, and cause `UnknownFlow` in the original request. A regression
test reproduced that exact HA stack trace. The new callback URL is
`/api/schoolsoft/callback`; HA's signed-state decoder and native callback
dispatcher are retained behind the integration's stage guard. The global HA
callback is not overridden. Old links from earlier versions cannot be reused.

It also fixes `await self.session.close()` warnings. HA 2026.12.1 blocks that
method on its managed sessions and emits a warning. Student cleanup now clears
cookies and uses `detach()` to dispose the student wrapper while leaving HA's
connector and other sessions usable. Both setup cleanup and unload are covered.

When upgrading an existing installation, replace the integration directory with
the new version (or update through HACS after the version is pushed), restart
Home Assistant, cancel unfinished SchoolSoft setup dialogs, then start a fresh
setup flow in one browser. Old browser links contain one-use
codes and flow state and cannot be reused after a restart or completed attempt.

If setup fails again, open Settings → System → Logs. The `schoolsoft` logger now
emits a line in this format:

```text
SchoolSoft setup failed at token_exchange (reason=missing_refresh_token, http_status=none)
```

This is a synthetic example, not the diagnosed cause of the owner's failure.
The stage is one of `token_exchange`, `guardian_profile`, `school_memberships`,
or `student_session`. The reason is a fixed code; HTTP status is numeric when
available. Connection failures, invalid JSON, missing token fields, missing
session cookies, guardian-role mismatch, and student identity mismatch have
distinct codes. These log entries omit exception messages, provider bodies,
URLs, callback codes/state, tokens, cookies, and student identifiers.

Share the specific translated setup message or that sanitized SchoolSoft log
line when troubleshooting. Do not copy the full callback URL or enable HTTP wire
logging. A blank callback page/window closing can be normal; inspect the original
HA setup dialog to find out whether the later API checks succeeded.

## Repeat setup or sign in again

If initial setup fails or expires, start Add integration → SchoolSoft HACS again and
use the new browser login link. Adding the same guardian twice is blocked.

When stored authorization is rejected, HA starts the integration's reauthentication
flow. Confirm reconnect and sign in as the same guardian; the configured tenant
and school are retained. This path updates the existing account instead of
creating duplicate entities.

Reloading the integration fetches data again with the stored credentials; it does
not start a browser login. This version has no manual reconfigure/options flow.
To start over voluntarily or change the tenant/account/school, remove the entry
and add SchoolSoft HACS again. Removing it can discard entity/device customizations.

## Credential lifecycle and storage

HA stores `tenant`, `guardian_id`, `org_id`, `auth_implementation`, and a `token`
mapping in the configuration entry. Token fields are `access_token`,
`refresh_token`, `expires_in`, and `expires_at`. Names and response bodies are not
placed in the configuration entry. Browser cookies are never extracted.

Standard config-entry persistence is ordinarily
`config/.storage/core.config_entries`. **This integration does not encrypt that
file at rest.** This is the storage model explicitly chosen for this project.
Restrict filesystem access, protect the HA host's disk, and protect backup files
and their encryption keys. Someone able to read an unprotected entry may be able
to impersonate the school account. Do not copy tokens into YAML, secrets files,
dashboard attributes, issue reports, or chat.

At runtime HA's `OAuth2Session` serializes normal refresh attempts per account.
The integration maps SchoolSoft's nonstandard refresh parameters and normalizes
expiry, retaining the existing refresh token only when the server omits a new
one. A returned replacement refresh token is saved through HA's config-entry
update mechanism. Student cookie sessions are invalidated after token changes.

HA schedules config-entry storage writes; a remote token rotation and the local
disk write are not an atomic transaction. A crash or restoring an older backup
can therefore require browser reauthentication. A local callback timeout or an
invalid code does not become a stored partial account.

HTTP 400/401/403/404 at the token endpoint requires reconnecting; network errors,
rate limiting, malformed data, and server failures remain retryable source or
setup failures. Resource 401/403 first gets bounded session/token recovery and
does not automatically revoke every student. Provider bodies and credential
URLs are omitted from integration errors. Diagnostics export only operational
counts. SchoolSoft requires token request parameters in its URL query: avoid
HTTP wire logging, and ensure your reverse proxy does not retain callback query
strings containing codes. School data in entity states/history remains personal
data even though authentication secrets are excluded.

## Entities and data

| Scope | Entity | Meaning |
| --- | --- | --- |
| Each student | Classes calendar | SchoolSoft source schedule entries; arbitrary positive queries up to 62 days, subject to provider week/year support. |
| Each student | Assignments calendar | Source assignment date ranges; all-day end dates are exclusive in HA. Includes test/homework labels from the assignment feed. |
| Each student | Next class | Timestamp of the next entry whose start is strictly in the future; title/room/teacher in attributes. |
| Each student | Classes today | Count of returned entries starting on the current Stockholm date. |
| Each student | Next work date | Earliest upcoming assignment end date, or start if no end exists; source date, not a confirmed deadline. |
| Shared school | Lunch today | Today's dishes, with a state limited to 255 characters and full dishes in attributes. |
| Shared school | Lunch week | ISO week label and the full week's menu in attributes. |

Unknown numeric schedule statuses are preserved without guessing whether they
mean a break or cancellation. Explicit boolean cancellation fields are excluded.
Undated work remains in the snapshot's `uncertain` group. Announced tests remain
a separate snapshot feed to avoid duplicating the assignment calendar. Their
visibility dates are not asserted to be actual test dates.

The administrator-only snapshot action returns all currently authorized students
and one lunch section:

```yaml
action: schoolsoft.get_snapshot
data: {}
response_variable: schoolsoft_data
```

Calls require an authenticated Home Assistant administrator; anonymous and
non-admin users are denied. Use `entry_id` when several guardian entries are
loaded. The response is cached;
it does not force an upstream poll. Source failure gives `null` plus an error,
distinct from a successful empty list. Corresponding entities become unavailable;
unrelated sources can remain available. Stable IDs use account/student/school IDs,
so two students with the same name remain separate.

A successful profile refresh that confirms the configured school no longer
authorizes any students closes their sessions and removes their cached student
data from snapshots. A temporary or malformed profile response is treated as an
uncertain refresh failure, not as confirmed revocation.

Classes are polled every 10 minutes for the current and following week,
assignments/announcements every 20 minutes, lunch every 6 hours (also when the
week changes), and memberships daily. Calendar browsing fetches missing weeks
using a ten-minute cache. Local midnight and lesson boundaries recalculate
states without requiring an extra HTTP request. A 429 response pauses requests
using numeric `Retry-After`, bounded to 1–3600 seconds, defaulting to 60 seconds.
Calendar endpoints accept only a week number: lesson dates are checked against
the requested week **and year**; mismatches fail rather than displaying another
year's classes. Lunch has no year in its observed shape; that limit remains.

## Local development and acceptance

```bash
python3.14 -m venv .venv-ha
.venv-ha/bin/python -m pip install -r requirements-ha-test.txt
.venv-ha/bin/ruff check custom_components tests script
.venv-ha/bin/ruff format --check custom_components tests script
.venv-ha/bin/python -m pytest --cov=custom_components.schoolsoft --cov-report=term-missing
.venv-ha/bin/python script/test_package.py
.venv/bin/python -m unittest discover -s demo -v
```

See [demo setup](demo/README.md) to create its separate environment.
Keep the demo's Requests dependencies separate from `.venv-ha`; its pinned Requests
version conflicts with HA's dependency pin. Tests use synthetic data only and
local HTTP servers, with no SchoolSoft connection or real login.

Before treating this as production-ready, install on the real HTTPS HA instance,
complete browser authorization, compare both students' classes/work with the
SchoolSoft UI, verify lunch, allow a real access token to renew, and restart HA
to verify persisted credentials. Capture only stage names and sanitized errors
when investigating failures. These live acceptance gates cannot be substituted
by mocked test results.

Framework references: [HA config flows](https://contributors.home-assistant.io/core/integrations/config-flow/),
[HA OAuth implementation for the target release](https://github.com/home-assistant/core/blob/2026.12.1/homeassistant/helpers/config_entry_oauth2_flow.py),
[official test package](https://github.com/home-assistant/core/tree/2026.12.1/packages/pytest-homeassistant),
[HACS integration requirements](https://www.hacs.xyz/docs/publish/integration/),
and [HACS validation action](https://www.hacs.xyz/docs/publish/action/).
