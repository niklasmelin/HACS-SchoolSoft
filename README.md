# SchoolSoft for Home Assistant

HACS custom integration for SchoolSoft guardian accounts, targeting Home Assistant
Core **2026.12.1**. Each student gets two calendars and three sensors. Lunch is
shared once per school. The original Python proof of concept is retained below.

Current version: **0.1.3**. This patch guards duplicate/expired login callbacks
and correctly detaches student HTTP sessions from HA's shared connection pool.
It retains the 415 fix and credential-free setup diagnostics. See
[setup troubleshooting](HOME_ASSISTANT.md#diagnose-setup-after-the-browser-returns).

- [Installation, entities, browser login, and credential storage](HOME_ASSISTANT.md)
- [Development plan and acceptance gates](development-plan.md)
- [Protocol architecture and attributed source examples](architecture.md)
- [User and implementation decisions](decisions.md)

The integration uses Home Assistant's external browser callback and native token
storage. Local framework tests and simulated HTTP providers exercise the code;
the existing live SchoolSoft evidence belongs to the standalone demo. **Live
Home Assistant post-login setup and production token renewal remain acceptance
checks.** A browser return to public HTTPS HA has been reported, followed by a
setup error; the exact failing API stage is still unconfirmed.
See [validation.md](validation.md) for the
separate local and GitHub Actions results.

For a local install, run `python3 script/build.py`, extract the resulting ZIP into
your HA configuration directory, restart HA, then add **SchoolSoft** under
Settings → Devices & services. Read the authentication requirements in
[HOME_ASSISTANT.md](HOME_ASSISTANT.md) first.

<img src="custom_components/schoolsoft/brand/icon@2x.png" alt="Smiling schoolhouse with a homework notebook and school lunch" width="160">

## Standalone Python MVP

A single-file Python application for a **guardian account**, initially targeting
Nacka (`https://sms.schoolsoft.se/nacka/`). Sign in once in your browser and get
one JSON document containing every student's classes, next class, assignments,
and test announcements, plus the shared school's lunch menu. All sections are
always requested; there are no command-line options or student-selection prompts.

Each student record has its own top-level `student_id` and `student_name`. Each
student gets a fresh, independently verified cookie session. Names are display
labels; students with identical names remain distinct by ID.

See [architecture.md](architecture.md) for authentication flows, endpoint and
response-format documentation, anonymized examples, and attributed references.

**Status:** implemented, tested offline with synthetic data, and successfully
run against a Nacka guardian account on 8 December 2026. Browser authorization,
guardian profile retrieval, child/school verification, and weekly lesson reads
succeeded. Today's entries and a next-day upcoming entry were displayed. Visual
agreement with SchoolSoft and break/cancellation handling remain to be checked.
A subsequent authenticated run also retrieved all five weekdays of the current
week's lunch menu, including today's entry. This result does not establish
compatibility with every account or school.
Another authenticated run successfully read both the assignment grid and
announced-test feed, returning dated tests and submissions. Visual agreement
with the SchoolSoft UI remains a separate acceptance check.

## Install and run

Requires Python 3.11 or newer, an installed `Europe/Stockholm` time-zone database,
and a browser on the **same computer** as the script. The commands below are for
Linux/macOS; the time-zone database is normally provided by the operating system.

From this directory:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python demo.py
```

The tenant is read from the nonsecret `SCHOOLSOFT_TENANT` environment variable,
defaulting to `nacka`. It must be a slug, not a URL. Old flags (including
`--school`, `--lunch`, and `--assignments`) are rejected with a JSON configuration
error and exit code 2.

1. The application opens SchoolSoft's guardian login page. If it does not open,
   copy the displayed login link into a browser on this computer.
2. Complete SchoolSoft's login, including BankID if prompted. Enter credentials
   only on the official login page. No password is entered into the script.
3. The browser returns to `http://127.0.0.1:43117/callback`. Return to the terminal;
   a callback alone does not mean the subsequent API calls have succeeded.
4. The demo finds the unique school shared by all students in the guardian
   profile. If there is no unique common school, it returns an explicit error
   rather than guessing or sharing the wrong lunch menu.
5. It reads students sequentially and fetches lunch once. Standard output contains
   one JSON document; login instructions and the authorization link go to stderr.
   The application exits; run it again for a new snapshot.

[Nacka's guardian instructions](https://www.nacka.se/valfard-skola/nacka-gymnasium/for-vardnadshavare/allt-om-schoolsoft/)
describe BankID login and enabling **Åtkomst från app** under **Min profil**.
Check that setting if app access is refused. Do not send passwords, callback URLs,
cookies, tokens, or identifiable lesson responses in chat or bug reports.

Example output (synthetic identities, successful empty results):

```json
{
  "generated_at": "2026-12-08T16:30:00+01:00",
  "school": {"school_id": 300001, "school_name": "Example school"},
  "students": [
    {
      "student_id": 200001,
      "student_name": "Example Student One",
      "schedule": {
        "classes_today": [],
        "next_class": null,
        "searched_from": "2026-12-07",
        "searched_to": "2026-12-20"
      },
      "assignments": {"dated": [], "uncertain": []},
      "announced_tests": {"dated": [], "uncertain": []},
      "errors": {}
    },
    {
      "student_id": 200002,
      "student_name": "Example Student Two",
      "schedule": {
        "classes_today": [],
        "next_class": null,
        "searched_from": "2026-12-07",
        "searched_to": "2026-12-20"
      },
      "assignments": {"dated": [], "uncertain": []},
      "announced_tests": {"dated": [], "uncertain": []},
      "errors": {}
    }
  ],
  "lunch": {"today": null, "week": []},
  "errors": {}
}
```

`generated_at` is the response completion time in Stockholm. `Lesson` fields in
the schedule are `title`, `start`, `end`, `room`, `teacher`, `description`, and
`source_status`. `WorkItem` fields are `title`, `kind`, `start`, `end`, `subject`,
`teacher`, and `status`. Dates/timestamps use ISO strings. Each lunch day has
`date` and `dishes`; dishes have `meal_type` and `description`.

`null` on an entire data section plus an error means that section failed. Empty
lists without errors are successful empty reads. `schedule.next_class` can be
`null` when nothing was found within the searched weeks; `lunch.today` can be
`null` when today's menu was not returned. A failed child session leaves all
three personal sections `null` and adds `students[i].errors.session`. A failed
individual read is recorded under `schedule`, `assignments`, or `announced_tests`
in that student's `errors`; shared failures appear in root `errors`.

The root `errors.cancelled` marks an interrupted snapshot, whose remaining
student records may not have been attempted. Exit codes: `0` for complete
success, `1` for handled read/authentication failures, `2` for invalid configuration
or arguments, and `130` for cancellation. Partial results are retained.

## What “next class” means in this MVP

- “Today” and all displayed times use `Europe/Stockholm`, regardless of the
  computer's configured time zone.
- Today's entries have a start date of today and are sorted chronologically.
  An ongoing class is shown in today's list but is not the next class.
- The next entry has the earliest start time **strictly after now**. Overlapping
  entries are retained. The next week is requested only if the current week has
  no upcoming entry. If neither week contains one, the searched dates are shown;
  holidays can mean the real next class is outside this search.
- The API may include breaks/lunch in its lesson rows. Break and cancellation
  classifications have **not** been validated for Nacka. The demo preserves rows,
  descriptions, and supplied status/category fields rather than guessing which
  ones to omit. Numeric status codes may refer to other concepts, such as
  attendance. **Until verified, “next class” is a candidate schedule entry and
  may be a break or cancelled entry.**
- The week endpoint takes a week number without a year. Returned dates must
  belong to the requested week **and year**; otherwise the application stops.
  An empty response cannot establish whether the server selected the right year.
- Unexpected response formats produce an error, never a false empty schedule.
  Offset-free timestamps are interpreted as Stockholm time. Ambiguous or
  nonexistent local times during a daylight-saving transition are rejected.

## Shared lunch menu

Every run calls `GET /eva/api/v1/schools/{orgId}/lunchmenu/{week}` once with the
bearer access token and the common school ID from the guardian profile. Root
`lunch` contains today's menu and all returned days of the current ISO week. The API's
`mealType` labels are preserved; numeric labels are not guessed to mean vegetarian
or any other dish type. On the tested Nacka response, alternatives were combined
in a single description under `mealType=Lunch`; the demo does not invent a split.
Empty menus are distinguished from failed requests.
If one of schedule/lunch fails, the other is still attempted; a failed section
makes the command exit with status 1.

Dates are inferred from the current ISO week-year and `dayId` (Monday = 1). The
response has no explicit year, so year-boundary correctness still needs a live
comparison. Live lunch compatibility is recorded in `Schoolsoft-findings.md`.

There is no general event calendar, background polling, token refresh, session
persistence, or Home Assistant integration in this MVP.

## Homework and tests for each student

Every run reads two cookie-authenticated endpoints for each student, after
verifying that student's identity and organization:

- `GET /rest-api/parent/ps/subjectroom/assignments/grid/rows`
- `GET /rest-api/parent/calendar/subject_room/exam-schedule`

The assignment grid supplies summary titles, source type labels (for example
homework, tests, or other assignment types), subjects, date ranges, and available
teacher/status text. The demo retains every type; it does not guess whether a
task is incomplete from a status label. Entries ending before today are omitted;
entries with uncertain dates are grouped separately. It requests all rows returned
by the feed, rather than restricting retrieval to this week's start-page teaser.
It does not fetch assignment detail bodies or attachments.

The announced-test feed is returned separately. Source observations indicate
that its start/end dates can be **announcement visibility dates**, not the actual
test dates. Titles and type labels are preserved; the demo does not invent an
exam date or call an assignment's end date a confirmed deadline. The JSON uses
neutral `start`/`end` fields. Compare with
SchoolSoft before relying on these dates. The same item may appear in both feeds.
The tested announced-test response also contained submissions (`Inlämning`), so
the endpoint's name is not treated as a guarantee that every row is a test.
Feed failures are reported independently, and an empty response is not proof
that there are no homework tasks/tests elsewhere in SchoolSoft.

## First live acceptance check

With your own guardian account, run the command and privately compare with
SchoolSoft's web/app view:

1. Are all students listed under the correct name/ID and common school? The demo
   checks the guardian role, organization, and selected student in each session.
2. Do today's entries match their titles, times, rooms, and available teachers?
3. Does the next entry match the next actual class? Check specifically whether
   breaks, lunch slots, cancelled lessons, or changed times appear.
4. After the last class/weekend, does the following week's first entry match?

Record only pass/fail, stage, HTTP status, and nonidentifying schema observations
in `Schoolsoft-findings.md`. Do not paste family data into tracked files. A
successful HTTP response is not enough: empty schedules and change/break handling
need visual comparison. Generalize classification rules only after observing
their meaning on this account.

## Troubleshooting

| Message/symptom | Action |
| --- | --- |
| Callback port unavailable | Close another demo instance or free local port 43117. |
| Login times out | Complete login within five minutes and use a browser on the same computer. Remote/SSH browser setups need matching loopback forwarding and are outside the simple setup. |
| Callback is refused | Use the link from the current run; old tabs have a different state. |
| No access token or session cookies | The proposed app flow was not accepted. Note the failing stage; Nacka compatibility is not yet established. |
| HTTP 401/403 | Run again to sign in, check guardian access and **Åtkomst från app**. Persistent refusal needs protocol investigation. |
| Child/school verification failed | Stop and investigate the session; the demo will not display potentially wrong-child data. |
| HTTP 429 or 5xx | Wait before retrying. The demo does not repeatedly retry login or refresh tokens. |
| Unexpected JSON/schema/week | Note the stage and privately inspect your own SchoolSoft requests before changing the parser; do not interpret this as no lessons. |
| `ZoneInfoNotFoundError` | Install your operating system's time-zone data (for example `tzdata` on Linux). |

Sessions and credentials are not written to disk by the script. Your normal
browser may retain its own SchoolSoft login. The login URL sent to stderr by the script
contains temporary PKCE/state parameters but no token or authorization code.
Authentication HTTP redirects are not automatically followed, and callback access
logs are suppressed so codes are not logged. Errors omit upstream bodies and
secret-bearing URLs. The JSON contains personal school data; treat it as private
and do not commit real response files. No output file is created by the script.

## Offline tests

```bash
.venv/bin/python -m unittest -v
```

Tests use only synthetic identities and schedules. Callback tests open temporary
loopback ports and simulate a browser; no test contacts SchoolSoft or opens a real
browser. They cover PKCE/state, cancellation/timeouts, account selection and
identity mismatches, request construction, error redaction, malformed responses,
today/next selection, overlapping classes, and week/year/time-zone boundaries.
Lunch tests cover bearer authentication, selected school/week, multiple dishes,
empty/malformed menus, ISO week-year dates, and independent section failures.
Assignment/test tests cover endpoint construction, verified-child prerequisites,
date filtering, undated entries, malformed responses, preserved source labels,
independent feed failures, and the distinction between visibility and test dates.
Multi-student tests verify separate Requests sessions/cookie jars, distinct data
for each student, same-name identities, shared-school resolution, one lunch
request, partial failures, cleanup, and a single valid JSON stdout document.

## Protocol references

The protocol is unofficial. Reading source establishes what another client sends,
not whether those requests work for this account today.

- [Guardian API observations and caveats](https://github.com/grimen/schoolsoft-agent/blob/97fc25724a60adf68b336d567d0f519ee7da506b/docs/reference/schoolsoft-api.md)
- [PKCE and token exchange](https://github.com/grimen/schoolsoft-agent/blob/97fc25724a60adf68b336d567d0f519ee7da506b/src/providers/schoolsoft/auth/oauth.ts)
- [Guardian profile and authorized children](https://github.com/grimen/schoolsoft-agent/blob/97fc25724a60adf68b336d567d0f519ee7da506b/src/providers/schoolsoft/portal/domain/parent.ts)
- [Token-to-child-session exchange](https://github.com/grimen/schoolsoft-agent/blob/97fc25724a60adf68b336d567d0f519ee7da506b/src/providers/schoolsoft/auth/session-exchange.ts)
- [Weekly lesson request](https://github.com/grimen/schoolsoft-agent/blob/97fc25724a60adf68b336d567d0f519ee7da506b/src/providers/schoolsoft/portal/api/webview-api.ts)
- [Lunch request](https://github.com/grimen/schoolsoft-agent/blob/97fc25724a60adf68b336d567d0f519ee7da506b/src/providers/schoolsoft/portal/api/eva-api.ts)
- [Lunch response fields](https://github.com/grimen/schoolsoft-agent/blob/97fc25724a60adf68b336d567d0f519ee7da506b/src/providers/schoolsoft/portal/domain/lunch.ts)
- [Assignment grid and announced-test paths/parsers](https://github.com/kanylbullen/schoolsoft-mcp/blob/f85ae102a74be3fa2a4ae2b59dc6f4e8fb36f9d2/src/schoolsoft_mcp/parsers/subjectrooms.py)
- [Homework retrieval and announced-test date caveats](https://github.com/kanylbullen/schoolsoft-mcp/blob/f85ae102a74be3fa2a4ae2b59dc6f4e8fb36f9d2/src/schoolsoft_mcp/server.py)
- [Parent-header identity fields](https://github.com/kolplattformen/skolplattformen/blob/0c2db8ff154c26d26d001a8f84e660dc0ecf9f94/libs/api-schoolsoft/lib/types.ts)

See [Schoolsoft-findings.md](Schoolsoft-findings.md) for the evidence log and the
earlier Home Assistant investigation. Explicit token-refresh tests remain a later
milestone for the standalone demo; the HA integration has synthetic refresh tests.

## License

Copyright (C) 2026 Niklas Melin.

This project is licensed under the **GNU General Public License, version 3 only**
(SPDX: `GPL-3.0-only`). See [LICENSE](LICENSE). A copy is also included in the
integration directory and installation ZIP.
