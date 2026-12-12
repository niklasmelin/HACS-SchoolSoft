# Local validation — 8 December 2026

Environment: Linux, Python 3.14.4, Home Assistant Core 2026.12.1,
`pytest-homeassistant==2026.12.1`, pytest 9.2.0, Ruff 0.17.6.
The framework environment is `.venv-ha`; the original CLI uses `.venv`.

| Check | Result | What it establishes |
| --- | --- | --- |
| Official HA framework suite | **73 passed**, 91% combined statement/branch coverage for 0.1.3 | Real loader, guarded signed-state callback, config entries, registries, platforms, calendar/actions, persistence, lifecycle, setup diagnostics, duplicate callback protection, and real HTTP token-header/session cleanup regressions. |
| Extracted ZIP installation | **6 passed** | Runtime is self-contained and loads from a fresh directory without the checkout's integration code. |
| Standalone MVP regressions | **47 passed** | Original demo behavior remains intact. |
| Ruff lint and formatting | Passed; 24 Python files formatted | Static issues and formatting checked for integration, tests, and scripts. |
| `pip check` in HA environment | Passed | Installed pinned HA/test dependencies have no declared conflicts. |
| Official hassfest, Core tag 2026.12.1 | **1 integration, 0 invalid integrations** | All applicable validator plugins run, including manifest, translations, config flow, dependencies, services, and brand image checks. |
| Git remote and identity | Verified | Origin is the supplied repository; author name/email come from `.git/config`. Global identity was not changed. |
| GitHub Actions checkout | User-reported failure before tests | Repository uses SHA-256; workflow v4 checkout initialized SHA-1. All source checkout steps now use v6.1.0; a fresh hosted run is required. |
| HACS remote repository validation | **User-reported failure: topics and license** | The HACS action was not run locally. Local HA tests and hassfest do not validate GitHub repository topics or license recognition. |

The framework suite covers two students/one school, duplicate names and account
prevention, native signed-state rejection, PKCE parameters, invalid or expired
flows, required public SSL URL, multiple common schools, identity mismatch,
same-account reauthentication, refresh serialization, replacement-token storage,
and native config-entry serialization/deserialization. A real loopback HTTP
server verifies separate concurrent student cookies and different student data;
its DNS is routed locally in the test. No test contacts SchoolSoft.

Recovery coverage includes setup retry, revoked credentials, bounded bearer
recovery, independent source failures, Retry-After request suppression/recovery,
student removal/addition, calendars with exclusive all-day ends and bounded
ranges, uncertain work dates, winter/summer offsets and rejected ambiguous times,
source week/year validation, next-class boundary updates without HTTP, diagnostic
redaction, session shutdown, and stable IDs across unload/reload.

Corrections made from observed framework failures included finishing an external
step before aborting, using current device relationships, accounting for HA's
runtime-data removal on unload, and marking timer callbacks for the event loop.
Hassfest also caught manifest key ordering; it was corrected. Test warnings come
from HA/aiohttp/backoff dependency deprecations, not failed tests.

## Reproduce

```bash
.venv-ha/bin/ruff check custom_components tests script
.venv-ha/bin/ruff format --check custom_components tests script
.venv-ha/bin/python -m pytest -q --cov=custom_components.schoolsoft --cov-report=term-missing
.venv-ha/bin/python script/test_package.py
.venv-ha/bin/python -m pip check
.venv/bin/python -m unittest discover -s demo -v
```

The hassfest run used the official Core **2026.12.1 source archive** outside this
repository. Its source-package `hassfest` and `script.hassfest` were placed on
`PYTHONPATH`, using the full Core checkout as `--core-path`, and this integration
as `--integration-path`. The validator additionally required `tqdm`. No validator
code was modified. Multiprocessing and local HTTP tests need loopback sockets.
The supplied CI workflow runs the official hassfest and HACS actions after push;
those remote action results have not been claimed as local results.

## Reported GitHub Actions failures

The candidate's `Validate/demo` log failed in checkout, before Python or tests.
The requested 64-character commit ID is still the remote master tip, so this is
not evidence of an unpushed or deleted candidate. The repository has Git object
format `sha256`; checkout v4 initializes a SHA-1 repository. Checkout v6.0.3 added
object-format detection and SHA-256 fixes. The workflow now pins v6.1.0 for the
test, demo, and hassfest jobs. See the [official release notes](https://github.com/actions/checkout/releases/tag/v6.0.3).

The exact reported fetch was reproduced against GitHub in a disposable SHA-1
repository and failed with the same missing-ref error. Initializing a separate
disposable repository with `--object-format=sha256` fetched the exact candidate
successfully. No repository history or branch was changed by these probes.

After the workflow/category/license corrections, the official target-release
hassfest run again reported one integration and zero invalid integrations. All
six clean-directory installation tests passed, including a new assertion that
the ZIP contains the exact root GPLv3 license text. Ruff and workflow YAML
structure checks also passed. GitHub-hosted CI is not yet verified for these
uncommitted changes.

The supplied HACS log separately reports two failed checks: no repository topics
and no recognized open-source license. Its brand, information, issues, archived,
manifest, categories, description, and hacs.json checks completed. Missing
categories produced a warning; the manifest now supplies
`productivity_information.calendars_todos`.

Local framework tests and hassfest are not the HACS repository validator. HACS
checks metadata on GitHub in addition to integration files. Topics can be added
under the repository's About settings, for example `home-assistant`, `hacs`, and
`schoolsoft`. The owner subsequently selected GPLv3: the official text is now in
root and integration LICENSE files, with `GPL-3.0-only` declared in README.
These files must be pushed before GitHub/HACS can identify the license. The action
retains both checks. The available browser session was signed out of GitHub, so
the agent could not edit the repository's topics.
See [HACS repository/license checks](https://www.hacs.xyz/docs/publish/include/).

After pushing these workflow changes, trigger a new Validate run on the updated
branch. A rerun of an old event keeps its original SHA and workflow revision;
it does not test the newly edited workflow. A local fetch/package check does not
establish that a hosted run has passed.

## Playful icon update

The original book placeholder is replaced by a generated schoolhouse mascot
holding a homework notebook/pencil and school lunch tray. The exact prompt and
full-resolution RGBA master are retained under `assets`; the old placeholder is
archived there too. `script/make_icon.py` exports 256px `icon.png` and 512px
`icon@2x.png` without changing the generated artwork beyond resizing. Pillow is
already pinned by the HA development environment, so no dependency was added.

Both exports preserve a genuinely transparent alpha channel and were visually
reviewed at 256px, 64px, and 48px. Official hassfest again reported one integration
and zero invalid integrations. Ruff and all six clean-installation tests passed.
The rebuilt ZIP was checked to include both exact exports and exclude the source
artwork. The README displays the icon immediately before Standalone Python MVP.

## Post-login diagnostic patch 0.1.1

The owner reports Home Assistant Core 2026.12.1, a successful browser return from
SchoolSoft, a generic setup error, and no corresponding Core log entry. The
0.1.0 flow caught expected API/schema failures and returned `cannot_connect`
without logging the failed stage. The report narrows the failure to post-login
setup; it does not prove which provider request or response caused it.

Version 0.1.1 adds translated setup reasons and warning-level diagnostics with
fixed stage/reason codes and validated HTTP status only. Token exchange, token
normalization (including missing refresh token), guardian profile, shared school
memberships, and student-session verification are distinguished. Raw exception
messages, bodies, identifiers, callback state/codes, cookies, and token values
are excluded from the integration's new log lines. The callback credentials
supplied during troubleshooting were not replayed or copied into project files.

Fifteen additional tests cover failed HTTP requests, malformed/absent token
fields, membership and identity failures, retry after school selection, transport
error redaction, and suppression of arbitrary diagnostic text. A native callback
test includes the extra `redirect_uri` query field and confirms that a 200
callback response can precede a later token-exchange failure. These tests are
synthetic and are not a diagnosis of the owner's provider response.

The full suite passes **64 tests**, with **91% combined statement/branch
coverage**. All six extracted-ZIP installation tests, Ruff, translation checks,
and the official target-release hassfest validator pass. Manifest and code
versions both read `0.1.1`; the rebuilt ZIP uses that version. A fresh live
attempt is required to obtain the exact stage and reason and resolve the
underlying account/API problem. End-to-end live HA setup remains unverified.

## Token media-type fix 0.1.2

The next live attempt on 0.1.1 identified the failure as
`token_exchange (reason=http_error, http_status=415)`. The installed aiohttp
client inserts `Content-Type: application/octet-stream` when serializing an empty
POST. The original Requests demo leaves that header absent. Request mocks used
by the earlier login tests intercepted calls before real header serialization,
so they did not detect this difference.

Two controlled requests to Nacka's token endpoint used the same explicitly
invalid synthetic code/verifier. With the octet-stream header the server returned
415; with Content-Type absent it returned 404. No real code, refresh token,
account credential, or callback URL was used. This reproduces the media-type
rejection and does not establish a successful authenticated token exchange.

Version 0.1.2 uses a per-request `skip_auto_headers={"Content-Type"}` for token
exchange and refresh only. It preserves empty bodies, query parameters, shared
session defaults, and existing authentication checks. Two new real loopback HTTP
tests reproduce aiohttp's default 415 rejection, then accept the corrected code
and refresh requests while asserting the actual headers, body, and parameters.

The full suite passes **66 tests** with **91% combined statement/branch
coverage**. All six extracted-ZIP installation tests, Ruff, and the official
target-release hassfest validator pass. Both version declarations and the
rebuilt `schoolsoft-0.1.2.zip` were verified. A fresh live guardian setup and
subsequent real token renewal remain acceptance checks.

## Callback guard and session cleanup 0.1.3

The owner reported token exchange HTTP 404, an HA-managed session-close warning,
and `UnknownFlow` at HA's callback dispatch. One attempt reused a callback, but
the owner also reported the failure after closing browsers and repeating setup.
That report does not establish a single cause for every live failure.

A regression held the first token exchange open and sent a duplicate callback.
On the previous native route it invoked creation again, returned a synthetic 404
on the second code redemption, and reproduced the reported `UnknownFlow` at HA
line 569. Version 0.1.3 introduces `/api/schoolsoft/callback`, wrapping HA's signed
state decoder and callback dispatcher with integration ownership and auth-step
checks. The same test now completes setup with exactly one token exchange.
Missing/tampered state, foreign or removed flows, redirect mismatch, and flow
removal during dispatch are also covered. The new callback module has 100%
combined statement/branch coverage; SchoolSoft's live acceptance of the new path
remains unverified.

Inspection of the pinned HA helper showed that its managed session `close()`
wrapper warns and suppresses the call. The old cleanup therefore left the
student wrapper open; it did not demonstrate that HA's connector was closed.
A real HTTP regression failed on that old cleanup and passes with `detach()`:
student cookies are cleared, the wrapper is closed, no close warning is emitted,
and the other student, shared HA session, and connector stay usable. An actual
shared-session HTTP request succeeds after cleanup. Integration unload/reload
also verifies shared-session ownership.

All **73 framework tests**, **six extracted-ZIP installation tests**, Ruff, and
the official Core 2026.12.1 hassfest validator pass. Combined statement/branch
coverage remains **91%**. Both version declarations read `0.1.3`, and the rebuilt
ZIP includes the new callback module. Restart HA and start a fresh setup flow
after installing; links generated by earlier versions use the previous route.
A real login and refresh are still required before claiming live acceptance.

## Naming and repository layout — 0.1.4, 9 December 2026

The owner confirms the Home Assistant integration is now working. This is live
user-reported setup evidence for 0.1.3, superseding the earlier pending-login
notes; it does not establish long-term refresh or compatibility with all schools.

Version 0.1.4 changes the application display name to SchoolSoft HACS and moves
the standalone code, tests, requirements, and full documentation into demo/.
The integration domain, entry identifiers, and entity unique IDs remain intact.
All 73 HA tests, 47 demo tests discovered from demo/, six clean-install tests,
and Ruff pass. The installation ZIP was rebuilt with version 0.1.4.

## Installation artifact

`dist/schoolsoft-0.1.4.zip` is built by `script/build.py`. It contains only
`custom_components/schoolsoft/` runtime files, translations, services, manifest,
brand icon, and GPLv3 license text. The archive excludes the demo, tests, virtual environments,
caches, config-entry storage, and response captures. ZIP timestamps/order are
fixed for repeatability. `dist` is intentionally Git-ignored.

## Remaining acceptance and release gates

- Complete a real guardian login returning to the user's public HTTPS HA URL.
  The working live localhost demo does not establish SchoolSoft's HA redirect policy.
- Confirm real token renewal, replacement persistence, and operation after an HA
  restart; the tested storage reload uses synthetic credentials.
- Compare real per-student classes/work and shared lunch with SchoolSoft's UI;
  arbitrary future years and undocumented status meanings remain unproven.
- Verify the current hosted CI and HACS remote repository checks (description,
  topics, issues, license, download), and publish a release when requested.
  Earlier patches were pushed; the owner also authorized committing and pushing
  0.1.3 after validation. A push does not establish that hosted checks pass.
- No production HA server was altered. The local package can be installed using
  [HOME_ASSISTANT.md](HOME_ASSISTANT.md).
