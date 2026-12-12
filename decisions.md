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
| U13 | User | Fix the unfinished Dependabot configuration. | Follow-up after candidate commit `1040fe1`; use the previously discussed minimal pip setup. | Configured locally under `.github/dependabot.yml`; GitHub execution requires the default-branch push. |
| U14 | User | License the project under GNU GPLv3. | Explicit choice while addressing the HACS license failure. | Official GPLv3 text added to the repository and integration; SPDX `GPL-3.0-only` declared in README. |
| U15 | User | Give the integration a fun icon combining school, homework, and lunch; reference it in README directly before the Standalone Python MVP section. | Explicit artwork request and follow-up placement instruction after the HACS candidate. | Playful schoolhouse mascot created with a notebook/pencil and lunch tray; HA exports prepared and README placement applied. |
| U16 | User | Bump the integration version for changes from now on. | Explicit reminder after the icon commit; earlier changes had retained 0.1.0. | Recorded in AGENTS.md; keep manifest and code versions synchronized and rebuild versioned artifacts for future integration changes. |
| A01 | Agent | Use modern guardian PKCE (`parent`, `vApp`) instead of the historical student app-key client. | [Pinned protocol evidence](architecture.md); modern flow worked in demo. | Validated for localhost; supersedes initial historical recommendation. |
| A02 | Agent | Use a separate verified cookie session per student; one token manager per guardian. | Prevent wrong-student data after cookie/session changes. | Validated in HA, including concurrent real HTTP requests to a synthetic loopback provider. |
| A03 | Agent | Keep all installed runtime code self-contained under the integration; do not invoke the demo. | HACS only distributes the integration directory. | Accepted implementation choice. |
| A04 | Agent | Use aiohttp and HA helpers, coordinator caches, source-level errors, and boundary timers. | Avoid blocking HA and cross-source failure propagation. | Validated: source isolation, Retry-After, dynamic memberships, cleanup, and local boundary updates. |
| A05 | Agent | Use the official matching `pytest-homeassistant` package, not the broken community predecessor. | [Official test package](https://github.com/home-assistant/core/tree/2026.12.1/packages/pytest-homeassistant). | Initial candidate: 49 tests/90% coverage. Versions 0.1.1, 0.1.2, and 0.1.3: 64, 66, and 73 tests respectively, with 91% combined statement/branch coverage; six extracted-ZIP installation tests pass. |
| A06 | Agent | Preserve source date/status semantics; do not infer actual test dates, opaque cancellation codes, or completed work. Exclude only explicit boolean cancellation fields. | Assignment and announcement ranges can have different meanings; numeric statuses remain visible. | Implemented and tested; live UI comparison pending. |
| A07 | Agent | Automatic HTTPS callback is the first-release path; no manual-code fallback or hosted relay is silently added. | User's public HTTPS setup. | Original native endpoint superseded by the guarded SchoolSoft callback in 0.1.3 (A22); live end-to-end acceptance pending. |
| A08 | Agent | Use native OAuth/config-entry persistence, with no custom encryption key stored beside its ciphertext. | U07; HA persistence does not promise atomic rotation across the remote server and disk. | Mocked refresh serialization, rotation, storage save and deserialization pass; live renewal/restart pending. |
| A09 | Agent | Defaults: lessons 10 min, work 20 min, lunch 6 h; force refresh at week boundaries. | Conservative initial polling; tune only from evidence. | Implementation choice, subject to operational evidence. |
| A10 | Agent | Preserve the CLI and its 47 tests as a separate regression baseline. | Avoid changing the working MVP's dependencies/output. | All 47 tests still pass. |
| A11 | Agent | Calendar assignments use source date ranges with exclusive HA all-day ends; keep the announcement feed in snapshots. | Avoid duplicate tests and invented actual test dates/deadlines. | Verified through the HA calendar action and entity methods. |
| A12 | Agent | Use stable account/student IDs, a shared school device, English/Swedish text, and count-only diagnostics. | Names can collide; diagnostics must exclude family content and secrets. | Verified by registry and export tests. |
| A13 | Agent | Build a reproducible runtime-only ZIP and an original neutral book icon; retain source attribution. | HACS distributes the integration directory; development files must not be required. | Clean-directory installation tests and local hassfest pass. |
| A14 | Agent | Do not choose an open-source license or publish a release as part of local implementation. | Repository owner controls licensing/publication. | License decision superseded by explicit U14; publication still requires its own instruction. |
| A15 | Agent | Run weekly pip update checks and group `homeassistant` with `pytest-homeassistant` in version-update PRs. | [Dependabot configuration reference](https://docs.github.com/en/code-security/reference/supply-chain-security/dependabot-options-reference); the test package must match HA. CI remains the compatibility check. | YAML structure validated locally; no dependency versions changed and no hosted Dependabot run claimed. |
| A16 | Agent | Use checkout `v6.1.0` in every validation job that checks out the source. | The repository uses SHA-256 object IDs; the reported job used v4's SHA-1 initialization. The remote still advertises candidate `1040fe1`. [Checkout v6.0.3 introduced the SHA-256 fixes](https://github.com/actions/checkout/releases/tag/v6.0.3). | Exact reported failure reproduced with a fresh SHA-1 repository; exact-commit fetch succeeds with SHA-256. Workflow corrected locally; hosted run still required. |
| A17 | Agent | Classify the integration as `productivity_information.calendars_todos`; keep HACS topics/license checks enabled. | The HA target release's local-calendar integration uses this category. User-supplied HACS logs confirm missing topics/license, independently of local framework/hassfest success. | Category warning addressed; U14 addresses licensing locally; remote topics and hosted validation remain. |
| A18 | Agent | Interpret GPLv3 as `GPL-3.0-only`, and bundle the verbatim license with each installed integration. | Do not assume permission for later GPL versions. HACS/ZIP distribution installs the integration directory, so root-only licensing would omit the text from that artifact. | Canonical GNU text copied identically to both LICENSE files; package validation checks the included copy. |
| A19 | Agent | Keep the generated transparent icon master and exact prompt under `assets`; export standard 256px and 512px brand PNGs. Preserve the old placeholder separately and make `script/make_icon.py` reproduce the new exports. | Original artwork uses no official logos; a single mascot keeps the three requested themes together. | Replaces the neutral placeholder in HA and README; source artwork stays outside the install ZIP. |
| A20 | Agent | Diagnose post-login setup by explicit stage and fixed reason codes, without logging exception text, URLs, credentials, or provider data. Keep mandatory refresh tokens and existing identity checks. Bump integration to 0.1.1 under U16. | Owner reports a public HTTPS return followed by the old generic error on HA 2026.12.1. | The subsequent 0.1.1 attempt identified token exchange HTTP 415, leading to A21. |
| A21 | Agent | Suppress aiohttp's generated Content-Type only for empty token POSTs; keep code/refresh parameters in the query. Bump to 0.1.2. | Owner's 415 report; installed aiohttp code adds application/octet-stream. Controlled live requests with an invalid synthetic code returned 415 with that header and 404 without it. The working Requests demo omits Content-Type. | Exact request-header cause reproduced; real HTTP regressions cover code exchange and refresh. Full live guardian authentication still requires a fresh attempt. |
| A22 | Agent | Use a SchoolSoft-only callback at `/api/schoolsoft/callback`, retaining HA signed-state validation/dispatch and existing PKCE checks, while guarding flow ownership and the auth step. Bump to 0.1.3. | A duplicate callback during an in-flight exchange reproduced HTTP 404 followed by the reported `UnknownFlow` stack trace. The owner also reports failure after repeating setup, so the exact live triggering sequence is not proven. | Duplicate redemption prevented in regression tests; removed/invalid/foreign flows handled cleanly. All 73 framework tests, six clean-install tests, and official hassfest pass; live login still requires verification. |
| A23 | Agent | Detach HA-created student sessions instead of calling close; retain HA's automatic lifecycle cleanup. | The target release's helper wraps close to warn without executing it. A real HTTP regression failed before the change and passes with detach. | Student cookies/wrapper are disposed; the other student, shared HA session, and connector remain usable. This corrects the earlier assumption that HA actually closed its connector. |

## Updates — 9 December 2026

| ID | Owner | Decision | Evidence / reason | Status |
| --- | --- | --- | --- | --- |
| U17 | User | Confirm the Home Assistant version is working. | User reports successful operation after 0.1.3. | Live setup reported successful; long-term renewal and broader school compatibility are separate checks. |
| U18 | User | Name the application SchoolSoft HACS to distinguish it from the official application. | Requested identity for the Home Assistant integration. | HACS/HA metadata, translated setup titles, OAuth display name, and newly created entry titles updated. Domain and unique IDs preserved; existing entry titles are retained. |
| U19 | User | Move the demo to demo/ and prioritize integration users in the root README. | Demo is secondary to the working integration. | Code, tests, and requirements moved; full demo documentation is in demo/README.md. CI and Dependabot paths updated. |
| A24 | Agent | Bump to 0.1.4 and use the conventional demo/README.md filename for the requested demo documentation. | Repository versioning policy and discoverable documentation. | Installation archive rebuilt; 73 HA tests, 47 relocated demo tests, and six clean-install tests pass. |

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
