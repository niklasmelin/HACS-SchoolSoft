# Local validation — 8 December 2026

Environment: Linux, Python 3.14.4, Home Assistant Core 2026.12.1,
`pytest-homeassistant==2026.12.1`, pytest 9.2.0, Ruff 0.17.6.
The framework environment is `.venv-ha`; the original CLI uses `.venv`.

| Check | Result | What it establishes |
| --- | --- | --- |
| Official HA framework suite | **49 passed**, 90% combined statement/branch coverage | Real loader, native callback, config entries, registries, platforms, calendar/actions, persistence, lifecycle; synthetic SchoolSoft service. |
| Extracted ZIP installation | **6 passed** | Runtime is self-contained and loads from a fresh directory without the checkout's integration code. |
| Standalone MVP regressions | **47 passed** | Original demo behavior remains intact. |
| Ruff lint and formatting | Passed; 22 Python files formatted | Static issues and formatting checked for integration, tests, and scripts. |
| `pip check` in HA environment | Passed | Installed pinned HA/test dependencies have no declared conflicts. |
| Official hassfest, Core tag 2026.12.1 | **1 integration, 0 invalid integrations** | All applicable validator plugins run, including manifest, translations, config flow, dependencies, services, and brand image checks. |
| Git remote and identity | Verified | Origin is the supplied repository; author name/email come from `.git/config`. Global identity was not changed. |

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
.venv/bin/python -m unittest -v test_demo
```

The hassfest run used the official Core **2026.12.1 source archive** outside this
repository. Its source-package `hassfest` and `script.hassfest` were placed on
`PYTHONPATH`, using the full Core checkout as `--core-path`, and this integration
as `--integration-path`. The validator additionally required `tqdm`. No validator
code was modified. Multiprocessing and local HTTP tests need loopback sockets.
The supplied CI workflow runs the official hassfest and HACS actions after push;
those remote action results have not been claimed as local results.

## Installation artifact

`dist/schoolsoft-0.1.0.zip` is built by `script/build.py`. It contains only
`custom_components/schoolsoft/` runtime files, translations, services, manifest,
and brand icon. The archive excludes the demo, tests, virtual environments,
caches, config-entry storage, and response captures. ZIP timestamps/order are
fixed for repeatability. `dist` is intentionally Git-ignored.

## Remaining acceptance and release gates

- Complete a real guardian login returning to the user's public HTTPS HA URL.
  The working live localhost demo does not establish SchoolSoft's HA redirect policy.
- Confirm real token renewal, replacement persistence, and operation after an HA
  restart; the tested storage reload uses synthetic credentials.
- Compare real per-student classes/work and shared lunch with SchoolSoft's UI;
  arbitrary future years and undocumented status meanings remain unproven.
- Push/publish when requested, choose a repository license, and validate HACS's
  remote repository checks (description, topics, issues, license, download).
  No GitHub push or release was performed by the agent.
- No production HA server was altered. The local package can be installed using
  [HOME_ASSISTANT.md](HOME_ASSISTANT.md).
