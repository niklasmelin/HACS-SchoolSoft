# SchoolSoft findings

## Current MVP and evidence status — 8 December 2026

The current objective is the smallest standalone Python demo for a **Nacka
guardian account**: retrieve today's classes and the next upcoming schedule
entry. See [README.md](README.md) for installation, operation, acceptance checks,
and limitations. `demo.py` implements browser login with PKCE and an in-memory
child-specific sessions. Each argument-free run now processes all students at
their unique common school and reads that school's weekly lunch menu once with
the guardian bearer token. General events, persistence, refresh, and Home
Assistant packaging are subsequent work.

Every run also attempts the parent assignment grid and announced-test feed for
each student. It preserves source types and date ranges, separates undated
entries, and does not infer a test date from an announcement's visibility period.
These reads require that student's successfully verified session. The response
is a single JSON document with names/IDs at the top level of student records,
shared lunch, and explicit partial errors. Home Assistant work remains deferred.

This section supersedes the older recommendation below to start with Blatzar's
mobile-app client. That client remains a historical reference, not the chosen
authentication foundation for this guardian MVP. The rest of the original
investigation is retained below for context.

### Source-confirmed protocol, not yet account-confirmed

Reviewed source revisions on 8 December 2026:

| Reference | Revision | Relevant finding |
| --- | --- | --- |
| [grimen/schoolsoft-agent](https://github.com/grimen/schoolsoft-agent/tree/97fc25724a60adf68b336d567d0f519ee7da506b) | `97fc25724a60adf68b336d567d0f519ee7da506b` | Guardian browser login uses `parent`, `vApp`, PKCE, and an authorization-code token exchange. Profile supplies child/school choices; token exchange supplies selected-child cookies; weekly lessons use `/rest-api/parent/calendar/lessons/week/{week}`. The author reports live observations from Täby, not Nacka. |
| [kolplattformen/skolplattformen](https://github.com/kolplattformen/skolplattformen/tree/0c2db8ff154c26d26d001a8f84e660dc0ecf9f94/libs/api-schoolsoft/lib) | `0c2db8ff154c26d26d001a8f84e660dc0ecf9f94` | Parent-header types expose `currentChildId` and `currentOrgId`; the demo checks both. General event-agenda evidence is limited and is outside this MVP. |
| [kanylbullen/schoolsoft-mcp](https://github.com/kanylbullen/schoolsoft-mcp/tree/f85ae102a74be3fa2a4ae2b59dc6f4e8fb36f9d2) | `f85ae102a74be3fa2a4ae2b59dc6f4e8fb36f9d2` | Independent Python client uses child-specific cookie context. Its synthetic weekly fixture includes `Rast` with `category=lesson`, so that category alone cannot safely exclude breaks. Fixtures do not prove Nacka compatibility. |
| [Blatzar/schoolsoft-api-app](https://github.com/Blatzar/schoolsoft-api-app/tree/c9b91baf1f297427b87e9a3a390899b67605052e) | `c9b91baf1f297427b87e9a3a390899b67605052e` | Historical app-key/student flow; guardian accounts explicitly untested in README. |
| [kanylbullen/ha-schoolsoft](https://github.com/kanylbullen/ha-schoolsoft/tree/5892a410ab25f00d80700ba71dabc1da69328ed1) | `5892a410ab25f00d80700ba71dabc1da69328ed1` | Guardian JSP username/password login and lunch HTML parsing; not evidence of full modern API access. |
| [packetverse/schoolsoft-api](https://github.com/packetverse/schoolsoft-api/tree/cde6687313fed5bc9466ea28bf1c1a0e0f0f064c) | `cde6687313fed5bc9466ea28bf1c1a0e0f0f064c` | Automates a particular SAML username/password flow; not selected for Nacka guardian BankID. |

Implementation follows the observed protocol using its own small Python code;
it does not import these projects. It uses its own user-agent string, preserves
server-issued cookies in a Requests session, verifies identity, and fails clearly
on schema or week/year mismatches. Those implementation checks may themselves
need adjustment after a private live comparison with Nacka's actual responses.

### Observed on Nacka, without authentication

During the source evaluation on 8 December 2026:

- The public [guardian login-method endpoint](https://sms.schoolsoft.se/nacka/rest-api/login/methods/?client_id=vApp&usertype=parent)
  returned SAML (`3`), app username/password (`4`), and optional SMS (`1`).
- The public [school directory](https://sms.schoolsoft.se/internal/rest-api/login/schoollist)
  listed several organizations under tenant `nacka`, including YBC (`26`) and
  Nacka gymnasium (`28`). The demo derives authorized IDs from the profile rather
  than hard-coding these public IDs.
- [Nacka's official guardian instructions](https://www.nacka.se/valfard-skola/nacka-gymnasium/for-vardnadshavare/allt-om-schoolsoft/)
  describe browser BankID login and **Åtkomst från app**. Public metadata and
  instructions do not establish that this demo's login is accepted.

### Authenticated Nacka observation — 8 December 2026

The user completed browser authentication and the demo exited successfully.
The following checks passed on the intended guardian account:

- Localhost authorization callback and code-to-token exchange.
- Guardian profile retrieval and selection of an authorized child/school.
- Token-to-cookie exchange, guardian role and organization verification, and
  selected-child verification through the parent header.
- Retrieval and parsing of the current week's lesson response, including dated
  start/end times, titles, rooms, teacher text, and numeric status/category fields.
- Display of today's entries and an upcoming entry on the following day.

Only this API result is confirmed. The user has not yet confirmed visual
agreement with SchoolSoft. Break/cancellation semantics, following-week fallback
against live data, and the week-only endpoint's behavior near New Year remain
unverified. Numeric statuses were preserved without interpreting them. No names,
student IDs, lesson content, tokens, or cookies are recorded in this evidence log.
The MVP reports the next returned entry without guessing status meanings.

### Authenticated lunch observation — 8 December 2026

A subsequent browser login and combined schedule/lunch run exited successfully.
The selected school's `GET /eva/api/v1/schools/{orgId}/lunchmenu/{week}` request
with `Authorization: Bearer ...` returned the current week's five weekdays.
The response matched the parser's `week`, `dayId`, and `dishes` fields; dishes had
text `mealType` and `description` values. Today's entry and the weekly list were
displayed. Alternatives were combined within one description labeled `Lunch`,
so separate main/vegetarian fields or a reliable automatic split are not proven.
No menu text, identifiers, or authentication data are stored here. Visual
comparison with SchoolSoft and year-boundary lunch behavior remain unverified.

### Authenticated assignment/test observation — 8 December 2026

A combined schedule/lunch/assignment run exited successfully after browser
authentication and selected-child verification. Both of these cookie-authenticated
GET requests returned arrays matching the implemented parsers:

- `/rest-api/parent/ps/subjectroom/assignments/grid/rows`
- `/rest-api/parent/calendar/subject_room/exam-schedule`

After omitting past date ranges, the grid returned four dated items: two `Prov`
and two `Inlämning` entries, with subject and teacher text plus status fields.
The announced-test feed returned matching titles and date ranges for those
items, including the submissions. No separate `Läxa` type was returned among
the upcoming rows; this does not prove that no homework exists elsewhere.
Some returned dates extended into the following calendar year. Both feeds agreed
on the dates for these items, but a general rule interpreting announcement dates
as actual test dates is not established by this sample. Visual comparison with
SchoolSoft, full assignment instructions, attachments, and feed completeness
remain unverified. Assignment titles, dates, teacher names, identifiers, and
authentication data have not been stored in this log or in test fixtures.

### Offline verification

Offline tests exercise synthetic callback, identity, HTTP, schedule, lunch, and
assignment/test behavior.
On 8 December 2026, all **47 multi-student JSON offline tests passed**, including lunch,
assignment/test requests, parser and independent failure tests, in a project virtual
environment using Python 3.14.4 and Requests 2.32.5. Dependency consistency,
Python compilation checks also passed. CLI flags (including help) are now rejected;
the tenant is configured with `SCHOOLSOFT_TENANT`, defaulting to `nacka`. Callback tests required
loopback-socket access; they did not contact SchoolSoft or open a real browser.
The declared Python 3.11 minimum has not been separately runtime-tested.
These checks do not prove live compatibility. Record future live outcomes here using
dates, stages, HTTP status, and sanitized schema observations only. Do not record
credentials, tokens, names, actual lesson content, or student identifiers.

### Multi-student JSON live observation — 8 December 2026

The argument-free JSON version completed a live guardian login and retrieved
all data sections without errors. The profile exposed one student at one school,
so this run verifies the JSON format and fresh student-session path, not live
two-student isolation. The response contained four classes today, a next-day
entry, four dated assignment items, four corresponding announcement items, and
five lunch days in one shared section. Two-student data separation, same-name
identity handling, common-school selection, distinct Requests cookie jars,
single lunch retrieval, and partial failures were validated with synthetic tests.
No Home Assistant implementation or persisted credentials were introduced.

---

## Earlier Home Assistant investigation (historical)

**Prepared:** 8 December 2026\
**Purpose:** Evaluate existing SchoolSoft API projects and propose a
local Home Assistant integration for schedules, school calendar events,
and lunch menus.

## Executive summary

The recommended direction is a **native Home Assistant custom
integration** that communicates directly with SchoolSoft through its
mobile-app API, provided that API is compatible with the intended
account type and school.

Use [Blatzar's
`schoolsoft-api-app`](https://github.com/Blatzar/schoolsoft-api-app) as
the primary reference for API authentication and data retrieval. Use
[kanylbullen's
`ha-schoolsoft`](https://github.com/kanylbullen/ha-schoolsoft) as a
reference for Home Assistant integration structure and entity
patterns---not as the complete implementation for the requested feature
set.

The proposed integration should expose three domains:

1.  **Schedule:** lessons, times, subjects, rooms, and teacher
    information.
2.  **Calendar:** school events, tests, and personal calendar entries.
3.  **Lunch:** daily and weekly lunch-menu information.

The API is undocumented/reverse-engineered, so endpoint behavior,
account compatibility, and response schemas must be validated against
the actual SchoolSoft environment before implementation.

## Existing projects

### 1. Blatzar --- `schoolsoft-api-app`

Repository: <https://github.com/Blatzar/schoolsoft-api-app>

This project is the more useful starting point for the SchoolSoft API
layer. The earlier review identified a mobile-app-style REST
authentication flow and endpoints for user information, lessons,
calendar entries, and lunch menus.

The flow described in the project review is:

1.  Authenticate with SchoolSoft and obtain an app key.
2.  Exchange the app key for an access token.
3.  Use the access token to call the data endpoints.
4.  Refresh or renew the token when required.

The earlier review recorded these endpoint patterns:

  ---------------------------------------------------------------------------------------------------------------------------
  Purpose                             Endpoint pattern
  ----------------------------------- ---------------------------------------------------------------------------------------
  Initial app login                   `/rest/app/login`

  Obtain access token                 `/rest/app/token`

  User information                    `/api/user/get`

  Student lessons                     `/api/lessons/student/{org_id}`

  Student calendar                    `/api/notices/student/{org_id}/{start}/{end}/calendar,schoolcalendar,privatecalendar`

  Student lunch menu                  `/api/lunchmenus/student/{org_id}`
  ---------------------------------------------------------------------------------------------------------------------------

These paths should be treated as **reported endpoint patterns, not a
guaranteed or stable API contract**. Confirm HTTP methods, headers,
required parameters, response formats, and current availability from the
repository and live tests before coding against them.

The earlier review also noted a token lifetime of approximately three
hours and a renewal margin of five minutes. Treat these as
implementation observations that need verification, not contractual
guarantees.

### 2. kanylbullen --- `ha-schoolsoft`

Repository: <https://github.com/kanylbullen/ha-schoolsoft>

This project is useful as a reference for packaging SchoolSoft
functionality as a Home Assistant integration.

The earlier review reported that it:

-   Uses the older SchoolSoft web/JSP login route.
-   Uses a parent-oriented user type (`usertype=2`).
-   Retrieves lunch information by parsing HTML.
-   Exposes a lunch-related calendar representation with artificial
    11:00--12:00 events.
-   Does not provide the requested full lesson schedule and general
    SchoolSoft event calendar functionality.

Consequently, it is not the preferred data-access foundation for the new
integration. Its Home Assistant configuration, entity, and packaging
patterns may still be useful.

**Important:** These details are based on the previous repository review
and should be checked against the current repository revision before
implementation.

## Key compatibility risk: account type

The most important unresolved issue is whether the mobile API supports
the account type that will be used.

The previous review identified a difference between the projects:

-   Blatzar's mobile API example was described as using a student
    account (`usertype=1`).
-   `ha-schoolsoft` was described as using a parent account
    (`usertype=2`).

The mobile API's compatibility with parent accounts was not established.
Do not assume that changing the user-type value is sufficient;
authentication and data endpoints may behave differently by account
type, school, or organization.

**First validation task:** test login and all three required data
endpoints using the actual intended account type. If the intended
account is a parent account, verify that explicitly before committing to
the mobile API approach.

## Proposed Home Assistant architecture

Build a native custom integration named `schoolsoft`. Avoid a separate
backend service or additional Docker container unless testing reveals
that Home Assistant cannot safely or reliably communicate with the API
directly.

Suggested data flow:

``` text
SchoolSoft mobile REST API
          |
          v
   SchoolSoft API client
   - authentication
   - token renewal
   - HTTP requests
   - response parsing
          |
          v
 Home Assistant DataUpdateCoordinator
   - refresh scheduling
   - cached data
   - error handling
          |
          v
   Home Assistant platforms
   - sensor
   - calendar
```

Use Home Assistant's shared asynchronous HTTP session rather than
blocking `requests` calls. Keep the API client independent of Home
Assistant where practical, so it can be tested separately.

### Suggested file layout

``` text
custom_components/
└── schoolsoft/
    ├── __init__.py
    ├── manifest.json
    ├── const.py
    ├── config_flow.py
    ├── coordinator.py
    ├── api.py
    ├── models.py
    ├── sensor.py
    ├── calendar.py
    ├── strings.json
    └── translations/
        └── en.json
```

The exact platform layout should follow the current Home Assistant
developer documentation and supported calendar entity APIs.

## Proposed entities

### Schedule

-   `calendar.schoolsoft_schedule` --- lessons as calendar events.
-   `sensor.schoolsoft_next_lesson` --- next upcoming lesson.
-   `sensor.schoolsoft_current_lesson` --- current lesson, when one is
    in progress.
-   `sensor.schoolsoft_lessons_today` --- number of lessons today.

Calendar event data should include the subject, start and end times,
room, teacher, and any useful lesson details returned by the API.

### School calendar

-   `calendar.schoolsoft_events` --- tests, school events, and personal
    calendar entries.
-   `sensor.schoolsoft_next_event` --- next upcoming event.
-   `sensor.schoolsoft_events_today` --- number of events today.

The reported calendar endpoint accepts categories named `calendar`,
`schoolcalendar`, and `privatecalendar`. Preserve the source category in
event attributes if the API provides it, rather than silently merging
different event types.

### Lunch

-   `sensor.schoolsoft_lunch_today`
-   `sensor.schoolsoft_lunch_monday`
-   `sensor.schoolsoft_lunch_tuesday`
-   `sensor.schoolsoft_lunch_wednesday`
-   `sensor.schoolsoft_lunch_thursday`
-   `sensor.schoolsoft_lunch_friday`

Expose the date, week, main dish, and vegetarian alternative where those
fields are actually supplied by SchoolSoft. Do not assume every school
provides the same menu fields.

A lunch calendar is not necessary for the initial implementation.
Sensors are a simpler and more useful representation unless a concrete
calendar use case emerges.

## Authentication and configuration

Use a Home Assistant UI config flow rather than requiring YAML
configuration.

The setup flow should collect the credentials and account details
actually required by the validated authentication process. If possible:

-   Store the app key or other renewable credential securely in the
    config entry.
-   Store the selected organization ID.
-   Avoid retaining the user's password after initial authentication
    unless the API requires it.
-   Support multiple organizations instead of blindly selecting the
    first organization.
-   Provide reauthentication handling when credentials or app keys
    become invalid.

Do not assume the first organization in an API response is always the
correct one. If multiple organizations are returned, let the user select
the appropriate organization during setup.

## Refresh strategy

Initial suggested polling intervals (to be tuned after observing API
behavior and rate limits):

  Data         Suggested interval
  ---------- --------------------
  Schedule             10 minutes
  Calendar             15 minutes
  Lunch                   6 hours

Use a shared API client and coordinator, with separate data refresh
schedules if necessary. Refresh the access token before its confirmed
expiry rather than obtaining a new token for every data request.

Additional behavior:

-   Request a rolling calendar window, initially around 30 days ahead.
-   Fetch enough schedule data to cover the current and following weeks.
-   Preserve the last successful data when SchoolSoft is temporarily
    unavailable.
-   Handle expired credentials, rate limiting, timeouts, malformed
    responses, and service outages.
-   Use bounded retry/backoff behavior.
-   Handle school-local time zones and daylight-saving transitions
    correctly.

## Implementation plan

### Stage 1 --- Validate the API

Create a small standalone Python test client based on the mobile API
project.

Verify, using the intended account:

1.  Authentication succeeds.
2.  The organization ID can be retrieved and selected.
3.  Lesson data is accessible and its schema is understood.
4.  Calendar data is accessible for each required category.
5.  Lunch data is accessible and its schema is understood.
6.  Token expiry and renewal behavior are understood.
7.  Parent/student account behavior is documented.

Save sanitized representative JSON responses as fixtures. Remove
credentials, tokens, student identifiers, and other personal information
before storing fixtures or sharing logs.

### Stage 2 --- Build the integration foundation

Implement the API client, config flow, coordinator, token handling,
diagnostics, and error handling.

### Stage 3 --- Add entities

Implement the schedule calendar, general calendar, and lunch sensors.
Add useful attributes and stable unique IDs.

### Stage 4 --- Test and package

Test authentication failures, token renewal, API outages, time-zone
handling, week boundaries, Home Assistant restarts, and missing/partial
data. Package the integration for HACS once its repository structure and
metadata meet HACS requirements.

## Risks and open questions

  -----------------------------------------------------------------------
  Issue                               Status / action
  ----------------------------------- -----------------------------------
  Mobile API is undocumented          Validate endpoints and schemas
                                      against live responses.

  Parent-account support              Unconfirmed; test first if using a
                                      parent account.

  Organization selection              Must support more than one
                                      organization.

  Token lifetime                      Previously reported as about three
                                      hours; verify.

  School-specific API behavior        Test against the target school.

  Calendar semantics                  Confirm event categories, date
                                      boundaries, and fields.

  Lunch-menu schema                   Confirm how weekly menus and
                                      alternatives are represented.

  API rate limits                     Unknown; use conservative polling
                                      and observe responses.
  -----------------------------------------------------------------------

## Recommended decision

Proceed with a **new native Home Assistant integration**:

-   Use `schoolsoft-api-app` as the API/authentication reference.
-   Use `ha-schoolsoft` as a reference for Home Assistant integration
    patterns.
-   Implement schedule, school calendar, and lunch as first-class data
    domains.
-   Keep the API client separate from Home Assistant platform code.
-   Make account-type compatibility the first proof-of-concept
    milestone.

Do not start by copying either repository wholesale. First establish a
working, tested API client for the intended SchoolSoft account and
school.

## Sources

### Projects

-   Blatzar, `schoolsoft-api-app`:
    <https://github.com/Blatzar/schoolsoft-api-app>
-   kanylbullen, `ha-schoolsoft`:
    <https://github.com/kanylbullen/ha-schoolsoft>

### Home Assistant developer documentation

-   Fetching data and `DataUpdateCoordinator`:
    <https://developers.home-assistant.io/docs/integration_fetching_data/>
-   Calendar entity:
    <https://developers.home-assistant.io/docs/core/entity/calendar/>
-   Config flow:
    <https://developers.home-assistant.io/docs/config_entries_config_flow/>
-   Integration manifest:
    <https://developers.home-assistant.io/docs/creating_integration_manifest/>

------------------------------------------------------------------------

*This document summarizes the findings and proposed design from the
repository discussion. Repository behavior and API details are
preliminary findings, not an independently verified specification of
SchoolSoft. Re-check the current source code and validate against the
target SchoolSoft instance before implementation.*
