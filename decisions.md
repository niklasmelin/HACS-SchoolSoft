# Decisions

Each decision records its owner, date, rationale, evidence, and status. User
requirements and agent implementation choices are distinguished. No credentials
or family data belong in this log. All dates below are 8 December 2026.

| ID | Owner | Decision and rationale | Evidence / alternatives | Status |
| --- | --- | --- | --- | --- |
| U01 | User | Prove SchoolSoft access with a small Python demo before Home Assistant work. | API compatibility was the major risk. | Validated: standalone MVP and 47 regressions; current repository baseline `2bbd98d`. |
| U02 | User | Use a Nacka guardian account and normal browser sign-in on the same computer for the demo. | User supplied the tenant and account type; no password was requested. | Validated for the demo. |
| U03 | User | Prioritize today's classes and the next class; subsequently include lunch, assignments, and tests. | Conversation; source date/status meanings must not be invented. | Validated API reads; visual comparison remains pending. |
| U04 | User | Support multiple students with different personal data and a shared school lunch. | Account profile is the source of authorized identities. | Synthetic two-student isolation validated in MVP. |
| U05 | User | Return named student records in JSON; fetch all data without CLI feature flags. | User reviewed the live JSON response. | Implemented in MVP. |
| U06 | User | Build a HACS custom integration with calendars, next-class/work sensors, and shared lunch sensors. | Selected full MVP option. | Implemented; 12 entities for two students verified in HA. |
| U07 | User | Use standard Home Assistant credential storage and protect the disk/backups. | Explicitly informed that config-entry storage is not encrypted at rest by the integration. | Accepted. |
| U08 | User | Use the existing public HTTPS/Cloud Home Assistant URL for the automatic authentication callback. | HTTPS supplies reachability; SchoolSoft acceptance still requires a live test. | Accepted; live HA callback pending. |
| U09 | User | Target Home Assistant Core 2026.12.1. | Available Python 3.14.4 satisfies its Python requirement. | Validated with the matching runtime and official test package. |
| U10 | User | Add GitHub repository and maintainer metadata later. | No remote originally configured. | Superseded by U12. |
| U11 | User | Record decisions by both user and agent in this file. | Explicit request. | Implemented. |
| U12 | User | Use `https://github.com/niklasmelin/HACS-SchoolSoft.git` as origin and repository-local author `Niklas Melin` / `niklasme@pm.me`. | Explicit follow-up during implementation; do not modify global Git configuration. | Configured locally; metadata updated. |
| A01 | Agent | Use modern guardian PKCE (`parent`, `vApp`) instead of the historical student app-key client. | [Pinned protocol evidence](architecture.md); modern flow worked in demo. | Validated for localhost; supersedes initial historical recommendation. |
| A02 | Agent | Use a separate verified cookie session per student; one token manager per guardian. | Prevent wrong-student data after cookie/session changes. | Validated in HA, including concurrent real HTTP requests to a synthetic loopback provider. |
| A03 | Agent | Keep all installed runtime code self-contained under the integration; do not invoke the demo. | HACS only distributes the integration directory. | Accepted implementation choice. |
| A04 | Agent | Use aiohttp and HA helpers, coordinator caches, source-level errors, and boundary timers. | Avoid blocking HA and cross-source failure propagation. | Validated: source isolation, Retry-After, dynamic memberships, cleanup, and local boundary updates. |
| A05 | Agent | Use the official matching `pytest-homeassistant` package, not the broken community predecessor. | [Official test package](https://github.com/home-assistant/core/tree/2026.12.1/packages/pytest-homeassistant). | 49 tests pass with 90% combined statement/branch coverage; six installation tests also pass from an extracted ZIP. |
| A06 | Agent | Preserve source date/status semantics; do not infer actual test dates, opaque cancellation codes, or completed work. Exclude only explicit boolean cancellation fields. | Assignment and announcement ranges can have different meanings; numeric statuses remain visible. | Implemented and tested; live UI comparison pending. |
| A07 | Agent | Automatic HTTPS callback is the first-release path; no manual-code fallback or hosted relay is silently added. | User's public HTTPS setup; SchoolSoft redirect policy remains unverified. | Implemented; native HA callback tested locally, live SchoolSoft acceptance pending. |
| A08 | Agent | Use native OAuth/config-entry persistence, with no custom encryption key stored beside its ciphertext. | U07; HA persistence does not promise atomic rotation across the remote server and disk. | Mocked refresh serialization, rotation, storage save and deserialization pass; live renewal/restart pending. |
| A09 | Agent | Defaults: lessons 10 min, work 20 min, lunch 6 h; force refresh at week boundaries. | Conservative initial polling; tune only from evidence. | Implementation choice, subject to operational evidence. |
| A10 | Agent | Preserve the CLI and its 47 tests as a separate regression baseline. | Avoid changing the working MVP's dependencies/output. | All 47 tests still pass. |
| A11 | Agent | Calendar assignments use source date ranges with exclusive HA all-day ends; keep the announcement feed in snapshots. | Avoid duplicate tests and invented actual test dates/deadlines. | Verified through the HA calendar action and entity methods. |
| A12 | Agent | Use stable account/student IDs, a shared school device, English/Swedish text, and count-only diagnostics. | Names can collide; diagnostics must exclude family content and secrets. | Verified by registry and export tests. |
| A13 | Agent | Build a reproducible runtime-only ZIP and an original neutral book icon; retain source attribution. | HACS distributes the integration directory; development files must not be required. | Clean-directory installation tests and local hassfest pass. |
| A14 | Agent | Do not choose an open-source license or publish a release as part of local implementation. | Repository owner controls licensing/publication. | HACS remote checks and publication metadata remain release gates. |

## Validation outcome

See [validation.md](validation.md) for commands, evidence, and remaining gates.
During framework validation, external-step abort transitions and event-loop
boundary callbacks were corrected. The current Git baseline changed during the
session; this log records the current baseline rather than relying on the earlier
MVP commit identifier. Origin and author configuration were verified to remain
repository-local. No global author configuration was changed.

## Validation and release boundary

Framework tests, package installation tests, and live account acceptance are
separate gates. Passing mocks must not be described as a live HTTPS callback or
refresh success. No GitHub publication, license selection, or live HA installation
is implied by local development. Update this log as decisions are validated or
superseded, retaining original user/agent attribution.
