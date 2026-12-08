# Home Assistant development and validation plan

Target: Core 2026.12.1, guardian access, HACS custom integration. Decisions are
attributed in [decisions.md](decisions.md). The implementation preserves the
standalone MVP as a protocol regression baseline. This plan separates code
verification from live SchoolSoft acceptance.

## 1. Establish the compatibility boundary

- Pin the HA runtime and official test package to the same release; use an
  isolated Python 3.14 environment. Import the installed framework and inspect
  its OAuth, calendar, coordinator, device, storage, and config-flow APIs.
- Catalogue the exact working demo endpoints and parameter names. Preserve the
  upstream reference revisions and synthetic payload examples in architecture.md.
- Keep production runtime requirements empty: use aiohttp, JWT handling, schemas,
  and helpers supplied by the targeted HA release. Do not execute or import the CLI.
- Give HACS a single integration directory, version, maintainer, documentation,
  issue tracker, minimum HA version, and local original brand icon.

Gate: modules import under the pinned runtime; metadata and installed contents
are checked. A compatible Python version does not prove API correctness.

## 2. Implement account authentication and durable renewal

- Validate the tenant as a slug and construct only SchoolSoft HTTPS endpoints.
- Use HA's external flow and signed-state callback at the configured public HTTPS
  or Cloud URL. Generate a separate PKCE verifier per setup attempt; place the
  authorization parameters after SchoolSoft's React fragment route.
- As of 0.1.3, use `/api/schoolsoft/callback` with a SchoolSoft stage guard around
  HA's signed-state decoder and callback dispatcher. Duplicate returns must not
  dispatch into the creation step or redeem a one-use code twice.
- Enforce a five-minute setup lifetime, flow ID and callback URI checks; reject
  tampering, cancellation, stale callbacks, missing code, and identity mismatch.
- Map `clientId`, `grantType`, `codeVerifier`, and `refreshToken` to SchoolSoft's
  token endpoint. Normalize expiry from provider fields or the JWT expiry hint;
  never authorize the user from an unverified JWT claim.
- Require a refresh token at initial setup. Read the authenticated profile and
  verify the first student's school, guardian role, and focus before creating the
  account. Ask for school selection only when multiple common schools exist.
- Store tokens exclusively in HA's standard config entry. Explain plaintext
  storage, protected backups, delayed persistence, rotation/crash limitations,
  revocation, and same-account browser reauthentication.
- Use HA's per-account refresh lock, save replacement tokens, and invalidate
  student sessions when the access token changes. Preserve school during reauth.

Gate: actual native callback handler tested locally with valid and tampered
signed state; token errors cannot leak provider bodies, codes, or tokens. Rotation
is serialized and written through the real HA storage serializer. Live public
redirect acceptance and SchoolSoft refresh behavior are separate final gates.

## 3. Port the protocol to asynchronous transport

- Use HA-managed clients with request timeouts and redirects disabled.
- Use request-specific bearer headers for profile/lunch; never put bearer tokens
  in shared default headers. Give each student a separate owned cookie jar.
- Reproduce token-to-cookie exchange headers and require both observed cookies.
  Verify session organization, guardian role, and selected child before reading
  any lessons or work. Close sessions on unload or membership removal.
- Parse responses strictly into typed lesson/work/membership models. Distinguish
  a successful empty response from an invalid page or unsupported schema.
- Preserve teacher/room/source labels and uncertain dates. Interpret only
  explicit boolean cancellation fields; keep opaque numeric statuses visible.
- Retry session access once, validate bearer identity before account-wide
  failure, respect Retry-After, and omit upstream bodies/secret URLs from errors.

Gate: a real local HTTP provider returns different data based on student cookies
under concurrent access. Verify distinct results, no bearer header propagation,
and cleanup. Mocked status/schema failures exercise safe error paths.

## 4. Coordinate updates and caches

- One coordinator and account lock own profile, students, sessions, cache, source
  timestamps/errors, token manager, retry deadline, and boundary timer.
- Initial setup requires a usable profile and at least one successful data source.
  Transient setup failures use HA's retry mechanism; rejected credentials trigger
  reconnect. A partial data outage does not make all domains unavailable.
- Poll current/next week's classes every 10 minutes, work every 20 minutes,
  lunch every 6 hours, and memberships daily. Refresh lunch when week changes.
- Retain last successful data internally while exposing source failures as null
  in snapshots and unavailable on the relevant entities.
- Handle new students dynamically, and mark removed students unavailable without
  reusing cached authorization. Never confuse same-name students.
- Cache calendar weeks for 10 minutes, bound cache age, reject reversed or >62-day
  requests, and verify returned lesson week/year. Compute in Europe/Stockholm.
- Recalculate next class and today's counts at midnight and lesson boundaries
  without postponing the network poll. Cancel timers and close sessions on unload.

Gate: partial failure, membership changes, rate limiting, retry, boundary changes,
and repeated unload/reload behavior are checked through the HA framework.

## 5. Expose read-only HA entities and actions

- Create a shared school device and one device per student; stable IDs derive
  from tenant/guardian and authorized IDs, never student names.
- Add classes and assignments calendars for each student. Convert inclusive
  source work dates to exclusive HA all-day end dates. Calendar reads must fail
  explicitly when their source is unavailable.
- Add per-student next-class timestamp, today's-entry count, and next-work-date
  sensors. Add school-shared lunch today/week sensors. Keep states within HA limits.
- Retain the separate announced-test feed in `schoolsoft.get_snapshot`; do not
  duplicate it into assignments or assert that visibility dates are test dates.
- Provide English and Swedish names/setup strings, a response-only snapshot
  action supporting account selection, and diagnostics with operational counts.

Gate: real platform setup creates 12 entities and three devices for two students;
calendar/action calls return typed/serialized data, with no credentials in exports.

## 6. Package, regress, and run CI

- Build an archive from runtime-file allowlists, excluding CLI, virtualenvs,
  local HA storage, response captures, caches, and tests.
- Extract into a fresh temporary directory and run real HA integration tests from
  that directory, without importing the development checkout's runtime files.
- Run Ruff checks, the official framework suite, coverage reporting, package
  installation tests, and all 47 standalone regression tests in separate environments.
- Include GitHub workflows for tests, hassfest, and HACS validation. Record actual
  results and limitations in a validation report; fix observed failures and rerun
  only the affected scope before the final suite.
- Preserve local Git author configuration and the supplied origin. Publishing,
  releases, license selection, and installation on the user's server are separate.

## 7. Live acceptance on the user's HTTPS HA

1. Install the tested ZIP, restart HA, and complete the external guardian flow.
2. Confirm SchoolSoft accepts the public HA redirect and that profile/session
   verification succeeds; do not infer acceptance from the existence of SSL.
3. Compare each student's current classes, next class, work, and shared lunch
   against SchoolSoft. Investigate unknown statuses before inventing filters.
4. Allow the real token to renew, confirm replacement persistence and continued
   student access, then restart HA and verify continued access.
5. Exercise reconnect after authorization revocation and check logs/diagnostics
   without sharing secrets or family content.

Only this gate can establish live HA callback and renewable account compatibility.
