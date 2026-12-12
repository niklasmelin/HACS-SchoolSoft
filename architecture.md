# SchoolSoft architecture and API reference

**Last verified:** 8 December 2026, using a Nacka guardian account.\
**Implementations:** [demo.py](demo/demo.py) and [Home Assistant integration](custom_components/schoolsoft).\
**Operating instructions:** [README.md](README.md).\
**Investigation and live evidence log:** [Schoolsoft-findings.md](Schoolsoft-findings.md).

This document describes the application as implemented, the requests that worked,
and the limits of what those results establish. The endpoints are unofficial;
this is an observed protocol, not a SchoolSoft-supported API contract.

Sections 1–7 describe the original demo and its live protocol evidence. Section 8
documents the Home Assistant implementation, persistent authentication, and its
separate validation boundary. See [HOME_ASSISTANT.md](HOME_ASSISTANT.md) for setup.

All example identities, identifiers, lesson details, menu descriptions, assignment
titles, and dates below are **synthetic**. JSON examples reconstruct the relevant
field shapes from the parser, inspected references, and successful live reads;
they are **not verbatim captures or complete response schemas**. Extra fields may
be present. No actual token, cookie, authorization code, or family data is stored
in this document.

## 1. Components and authentication boundaries

The application is a one-shot Python CLI. It uses `requests.Session` for HTTPS
and cookies, and standard-library modules for PKCE, a local HTTP callback server,
browser launch, parsing, and time-zone handling. Its only external Python
dependency is Requests, pinned in [demo/requirements.txt](demo/requirements.txt).

From `demo/`, run `python demo.py` without arguments. The tenant comes from
`SCHOOLSOFT_TENANT`, defaulting to `nacka`. Every run reads every student's
personal data and one shared lunch menu. Stdout contains exactly one JSON
snapshot; login instructions and the authorization link are sent to stderr.

```mermaid
sequenceDiagram
    actor User
    participant Browser
    participant Demo as Python demo
    participant SchoolSoft
    User->>Demo: Start CLI
    Demo->>Demo: Bind localhost callback; generate PKCE and state
    Demo->>Browser: Open guardian authorization URL
    Browser->>SchoolSoft: User completes offered login method
    SchoolSoft-->>Browser: Redirect with authorization code and state
    Browser->>Demo: GET /callback?code=...&state=...
    Demo->>Demo: Validate state
    Demo->>SchoolSoft: Exchange code + verifier for access token
    Demo->>SchoolSoft: GET guardian profile (Bearer token)
    SchoolSoft-->>Demo: Authorized children and schools
    Demo->>Demo: Find unique common school; retain every student
    loop Each student, sequentially
        Demo->>Demo: Create fresh Requests session
        Demo->>SchoolSoft: Exchange token + student context for cookies
        Demo->>SchoolSoft: Verify role, organization, and selected student
        Demo->>SchoolSoft: Read lessons / assignments / announcements (cookies)
        Demo->>Demo: Retain named student record; close student session
    end
    Demo->>SchoolSoft: Read shared school's lunch menu once (Bearer token)
    Demo-->>User: Print one JSON snapshot with student and shared errors
    Demo->>Demo: Clear client token/cookies; close session and exit
```

There are two distinct API authentication channels:

| Channel | Credential | Used for | Selection context |
| --- | --- | --- | --- |
| Eva API | `Authorization: Bearer <access_token>` | Guardian profile and lunch | Profile supplies authorized children; lunch explicitly names the selected `orgId`. |
| Parent webview REST API | Server-issued cookies in the Requests cookie jar | Lessons, assignments, test announcements, session verification | Cookie session is established for a specific child and organization. |

A bearer token alone is not substituted for the selected-child cookie session.
The browser's existing cookies are not extracted or copied into Python. Python
obtains its own API cookies through the token-to-session exchange.

The guardian's bearer-token session and each student's cookie jar are separate
Requests sessions. Only the access token is reused. Student clients are closed
and their cookies/token references cleared after their reads; a failed child
verification cannot fall back to another student's session. Student identity is
keyed by ID, never by display name. This section describes the standalone demo;
Home Assistant's longer-lived sessions are described in section 8.

## 2. Authentication methods

### Implemented: guardian browser authorization with PKCE

The implemented flow follows the inspected [guardian OAuth reference][oauth] and
[token-to-cookie exchange][exchange]. Both stages subsequently worked against
the tested Nacka account.

1. Bind `127.0.0.1:43117` before opening the browser.
2. Generate a random verifier and state using `secrets.token_urlsafe(32)`.
3. Derive the challenge as `BASE64URL(SHA256(verifier))`, without padding.
4. Open this URL, with query values URL-encoded after the React fragment route:

   ```text
   https://sms.schoolsoft.se/{tenant}/react/#/login/parent
     ?client_id=vApp
     &redirect_uri=http://127.0.0.1:43117/callback
     &response_type=code
     &code_challenge={challenge}
     &code_challenge_method=S256
     &state={state}
   ```

   The line breaks above are illustrative. In the actual URL the `?` immediately
   follows `parent`, after `#/login/parent`. The guardian route is `parent` and
   the client ID is `vApp`; student clients such as `eApp` are not used.

5. Let the user complete whichever identity method SchoolSoft offers in the
   browser. The demo does not automate BankID or receive the user's password.
6. Receive `GET /callback?code={code}&state={state}` locally. Only a callback with
   exactly one matching state and one nonempty code completes login. A matching
   callback with an error fails login; stale/mismatched callbacks are refused.
7. Exchange the code using the following request. Parameter names are deliberately
   different from the authorization URL: `clientId`, `grantType`, `codeVerifier`.

   ```http
   POST /{tenant}/rest-api/login/token?clientId=vApp&grantType=code&code={code}&codeVerifier={verifier}
   Accept: application/json
   ```

   These are query parameters on a POST with no application request body. They
   must not appear in error messages or HTTP debug logs. No client secret is sent.
   The code consumes a response object containing a nonempty `access_token`:

   ```json
   {
     "access_token": "REDACTED_EXAMPLE_TOKEN"
   }
   ```

   This is the consumed subset, not a claim that the server returns no other
   fields. The demo neither parses JWT claims nor measures token lifetime.

8. Use the access token to obtain the guardian profile. Intersect all students'
   school memberships and require exactly one common `orgId`; do not choose the
   first school or omit students. For each authorized student at that school,
   create a fresh Requests session, reuse the guardian token, and issue:

   ```http
   GET /{tenant}/eva-apps/auth/login/parent
   token: <access_token>
   userId: <guardian userId>
   orgId: <selected school orgId>
   childInFocus: <selected studentId>
   userOS: android
   language: sw
   redirecturl: https://sms.schoolsoft.se/{tenant}/react/#/parent/start
   ```

   Redirects are not followed. The client permits 200, 302, or 303 at this stage,
   but requires `JSESSIONID` and `hash` cookies in the response. Other cookies,
   including `usertype` when supplied, remain in the jar with their server-issued
   scope. It does not manufacture a missing role cookie.

9. Read `/rest-api/session`: require `userType.id == 2` and
   `organization.id == selected orgId`. Read `/rest-api/parent/header/parent`:
   require `currentChildId == selected studentId` and
   `currentOrgId == selected orgId`. Stop child-specific reads if these checks
   fail. These header fields were identified in the [SchoolSoft adapter types][header-types].

The callback timeout is five minutes; each Requests HTTP call uses a 20-second
connect/read timeout, rather than a total wall-clock budget. A login timeout
requires a new run and a fresh authorization URL/state. The
browser and callback listener must be on the same computer in the simple setup.

### Identity methods advertised by Nacka

The public method-discovery request returned these entries during evaluation:

| Source name | Value | Evidence and application behavior |
| --- | --- | --- |
| `SAML` | `3` | Advertised by Nacka; the browser handles any identity-provider redirects. |
| `App användarnamn / lösenord` | `4` | Advertised; the demo does not implement a separate password-post flow. |
| `Tvåfaktor sms (valfritt)` | `1` | Advertised; no direct SMS automation is implemented. |

[Nacka's official instructions][nacka] describe guardian BankID login and enabling
**Åtkomst från app**. Successful browser authorization is verified here; the demo
does not record which identity method the user selected. A separate direct
BankID API flow has not been tested or implemented.

### Alternatives researched but not implemented here

| Method | Reference request pattern | Assessment |
| --- | --- | --- |
| Legacy mobile app key | `POST /{tenant}/rest/app/login` with form fields `identification`, `verification`, `logintype=4`, `usertype=1`; then `GET /{tenant}/rest/app/token` with `appkey` and mobile app headers | [Blatzar's mobile client][legacy-mobile] supplied the original API hypothesis. It uses student authentication; its README explicitly says guardian accounts were untested. This flow was not used for the successful Nacka reads. |
| JSP password login | `POST /{tenant}/jsp/Login.jsp` with `action=login`, `usertype=2`, `ssusername`, `sspassword`; then cookie-authenticated pages | Implemented by [kanylbullen's Home Assistant client][legacy-ha] for guardian lunch scraping. It is not the selected login method. |
| Scripted SAML password submission | Follow SAML redirects and submit a particular identity provider's login form | Found in [packetverse's Python client][packetverse]; not exercised here and not evidence for guardian BankID compatibility. |
| Token refresh | `POST /{tenant}/rest-api/login/token?clientId=vApp&grantType=refresh_token&refreshToken={token}` | Implemented in the [guardian OAuth reference][oauth]. Not implemented or tested by this demo; rotation and unattended lifetime remain unverified. |

## 3. Endpoint catalogue

Host: `https://sms.schoolsoft.se`. Unless shown otherwise, paths below are
relative to `/{tenant}`, currently `/nacka`. A tenant is a school group or
municipality slug, not an individual child's school. The selected school has a
separate `orgId`.

All application HTTP requests use `Accept: application/json` and
`User-Agent: SchoolSoft-Python-Demo/0.1`. The cookie exchange consumes headers
and cookies rather than JSON. Automatic HTTP redirects are disabled throughout.

| Method | Path | Credential/context | Result and verification |
| --- | --- | --- | --- |
| GET | `/rest-api/login/methods/?client_id=vApp&usertype=parent` | Public | Method metadata; observed on Nacka during research, not requested by the CLI. |
| GET | `/internal/rest-api/login/schoollist` **at host root** | Public | School directory with `name`, `orgId`, `evaUrl`; observed during research, not requested by the CLI. |
| POST | `/rest-api/login/token` | Authorization code + PKCE verifier in query | Access token; live verified. |
| GET | `/eva/api/v1/parent` | Bearer token | Guardian and authorized child/school choices; live verified. |
| GET | `/eva-apps/auth/login/parent` | `token` and selected-context headers | Response cookies; live verified. |
| GET | `/rest-api/session` | Cookies | Role and organization; live verified. |
| GET | `/rest-api/parent/header/parent` | Cookies | Selected child and organization; live verified. |
| GET | `/rest-api/parent/calendar/lessons/week/{week}` | Selected-child cookies | Lesson array; current-week read live verified. |
| GET | `/eva/api/v1/schools/{orgId}/lunchmenu/{week}` | Guardian bearer token; explicit common school | Shared lunch array; current-week read live verified. Requested once. |
| GET | `/rest-api/parent/ps/subjectroom/assignments/grid/rows` | Selected-child cookies | Assignment summaries; live verified. Requested per student. |
| GET | `/rest-api/parent/calendar/subject_room/exam-schedule` | Selected-child cookies | Announcement summaries, including submissions; live verified. Requested per student. |

The modern [Eva][eva] and [webview][webview] clients supplied the profile,
lunch, and weekly-lesson request examples. The newer Python client's
[subject-room paths and parsers][subjectrooms] supplied the assignment-grid and
announced-test requests. Working behavior on Nacka was established by this
project's subsequent live runs, not inferred solely from those references.

No arbitrary API explorer, data-changing school operation, attachment download,
general calendar agenda, or assignment-detail request is implemented.

## 4. Response formats and anonymized examples

The following are relevant **wire-format subsets**. They illustrate the fields
this application consumes, rather than a complete export of an account.

### Guardian profile and selected context

`GET /eva/api/v1/parent` supplies the guardian's integer `userId`, a `children`
array, each child's integer `studentId`, and a `schools` array containing integer
`orgId` values. Names are display labels, not identifiers. Duplicate child/school
combinations are collapsed, but different students with the same name remain
separate. All students at their unique common school are processed automatically.
No common school, more than one common school, or a student without school
membership produces a JSON configuration error; no student-selection prompt is
shown.

```json
{
  "userId": 100001,
  "firstName": "Example",
  "lastName": "Guardian",
  "children": [
    {
      "studentId": 200001,
      "firstName": "Example",
      "lastName": "Student",
      "schools": [
        {"orgId": 300001, "name": "Example school"}
      ]
    }
  ]
}
```

`GET /rest-api/session`, after establishing cookies:

```json
{
  "organization": {"id": 300001},
  "userType": {"id": 2}
}
```

`GET /rest-api/parent/header/parent`:

```json
{
  "currentChildId": 200001,
  "currentOrgId": 300001
}
```

These IDs agree deliberately. The integer role ID `2` is the guardian role
checked by the implementation. Successful live execution verified these checks;
the actual identifiers are not documented.

### Weekly lessons

The response is a bare array. `name`, `startDate`, and `endDate` are required by
the parser. `room`, `teacher`, and `description` may be missing or null. Status and
category fields are preserved as descriptive source metadata.

```json
[
  {
    "name": "EXAMPLE_SUBJECT",
    "startDate": "2026-12-08T10:00",
    "endDate": "2026-12-08T10:45",
    "room": "Example room",
    "teacher": "Example Teacher",
    "description": "Example lesson details",
    "status": 2,
    "category": "lesson"
  }
]
```

On the live account, rows contained course-code-like titles, start/end timestamps,
room text, teacher text, numeric status, and `category=lesson`. Numeric status
values are not interpreted as cancellation or attendance rules. Reference
examples show that even a break can carry `category=lesson`, so that category
alone is insufficient to identify an actual class.

### Weekly lunch menu

The response is a bare array of days. Each row has an integer `week`, an integer
`dayId` (1 = Monday through 7 = Sunday), and a `dishes` array. The parser accepts
text or numeric `mealType` labels, or a missing/null label; `description` must be
text. Multiple rows for the same day are combined without discarding dishes.

```json
[
  {
    "week": 50,
    "dayId": 2,
    "dishes": [
      {
        "mealType": "Lunch",
        "description": "Example main dish Example alternative dish"
      }
    ]
  }
]
```

The live response supplied five weekdays, and alternatives were combined in a
single description under `mealType=Lunch`. The application preserves that text;
it does not invent a separate vegetarian field or interpret numeric meal types.
The row contains no explicit year, so a calendar date is inferred from the
requested current ISO week-year and `dayId`.

### Assignment grid: homework, tests, and submissions

The response is a bare array. `title` is required. `assignmentType` may be text or
an integer (not interpreted); dates and the remaining displayed fields are
optional. `subjects` may be text or an array of objects with text `name` values.

```json
[
  {
    "title": "Example science assessment",
    "assignmentType": "Prov",
    "subjects": [{"name": "Example science subject"}],
    "startDate": "2026-12-11",
    "endDate": "2026-12-11",
    "teacher": "Example Teacher",
    "status": "ONGOING",
    "submissionStatus": "NO_STATUS"
  },
  {
    "title": "Example written submission",
    "assignmentType": "Inlämning",
    "subjects": [{"name": "Example language subject"}],
    "startDate": "2026-12-18",
    "endDate": "2026-12-18",
    "teacher": "Example Teacher",
    "status": "ONGOING",
    "submissionStatus": "NO_STATUS"
  }
]
```

The successful live read returned two upcoming `Prov` entries and two
`Inlämning` entries, with subject/teacher text and the status labels shown above.
No separate `Läxa` item appeared in the upcoming rows. This does not establish
that the account has no homework in other views or assignment instructions.
The application preserves status strings without treating them as proof that a
task is completed, incomplete, submitted, or overdue.

### Announced-test feed

The response is also a bare array, but titles use `name` and kinds use
`typeName`. It is kept separate from the assignment grid.

```json
[
  {
    "name": "Example science assessment",
    "typeName": "Prov",
    "startDate": "2026-12-11",
    "endDate": "2026-12-11"
  },
  {
    "name": "Example written submission",
    "typeName": "Inlämning",
    "startDate": "2026-12-18",
    "endDate": "2026-12-18"
  }
]
```

The live feed returned the same four upcoming titles/date ranges as the grid,
including submissions. Its name is not a guarantee that every item is a test.
The [reference implementation's observations][homework] warn that these dates
can be announcement visibility bounds. Agreement in this sample does not prove
a general actual-test-date rule. The CLI labels these bounds as visibility dates
and does not infer a test date or confirmed homework deadline from them.

### Internal models

| Model | Mapping and use |
| --- | --- |
| `Choice` | Guardian `userId`, child `studentId`, school `orgId`, and display names. This is the selected authorization context. |
| `Lesson` | Title plus aware Stockholm `datetime` start/end values, optional text, and a string preserving source statuses. |
| `LunchDay` | Inferred calendar `date` plus ordered `(mealType, description)` string pairs. |
| `WorkItem` | Title, source kind, optional start/end `date`, subject, teacher, and joined source status text. Shared by assignments and announcements, with separate displays. |

These Python models are internal representations, not SchoolSoft wire schemas.
There is no persisted database. The application serializes one response to
stdout; it does not create an output file automatically.

### Application JSON response

The JSON response is this project's output contract, distinct from the upstream
wire examples above. A two-student synthetic envelope is in [README.md](README.md).

| Location | Content |
| --- | --- |
| `generated_at` | ISO timestamp in Stockholm, assigned when the snapshot finishes. |
| `school` | `school_id` and `school_name` for the unique common school; `null` before resolution. |
| `students[]` | One record per ID, with `student_id` and **`student_name` at the record's top level**, plus `schedule`, `assignments`, `announced_tests`, and `errors`. |
| `students[].schedule` | `classes_today` (Lesson array), `next_class` (Lesson or null), `searched_from`, and `searched_to`. Dates/timestamps are ISO strings. |
| `students[].assignments` | WorkItem arrays named `dated` and `uncertain`, using the existing current/upcoming selection rules. |
| `students[].announced_tests` | Separate `dated` and `uncertain` WorkItem arrays. `start`/`end` are neutral source bounds, not asserted test dates. |
| `lunch` | Shared `today` (day object or null) and `week` (array). Day objects have `date` and `dishes`; each dish has `meal_type` and `description`. |
| `students[].errors` | Section failures keyed by `schedule`, `assignments`, or `announced_tests`. A `session` error leaves all three personal sections null without reading them. |
| `errors` | Root/shared failures: `configuration`, `authentication`, `lunch`, or `cancelled`. |

A failed data section is `null` with an error; a successful empty read contains
empty lists. `next_class=null` can mean no upcoming entry in the searched weeks,
and `lunch.today=null` can mean no menu for today, without an error. Empty optional
text fields remain strings, including `""`; optional WorkItem dates remain null.
Generated records include students even when their session fails. A root
`cancelled` error marks an interrupted snapshot, so later student records may
not have been attempted. JSON uses UTF-8 characters without ASCII escaping and
never includes authentication material.

## 5. Selection, dates, and failure behavior

- All “today” and “now” calculations use `Europe/Stockholm`.
- Lesson timestamps accept ISO-style date-times with `T` or space, optional
  seconds/fractions, and either no offset, `Z`, or a numeric offset. Offset-free
  values are Stockholm wall-clock times. Ambiguous/nonexistent local times at a
  daylight-saving transition are rejected rather than guessed.
- Today's entries have a start date equal to today. The next entry has the
  earliest start time **strictly after now**, even if another lesson is underway.
  Overlapping entries are retained.
- The current week's lessons are requested first; the following week is fetched
  only if there is no upcoming entry. No result means no upcoming entry was
  returned within the displayed searched period, not that none exists later.
- The lesson endpoint has no year argument. Every returned lesson start must
  belong to the requested ISO week/year. An empty response cannot establish
  correct server-side year selection. Live following-week and New Year behavior
  remain unverified.
- Assignment/test dates accept a date-only value or supported date-time, or
  missing/null/empty values. A date-time is converted to Stockholm before taking
  its date; time-of-day precision is not displayed for work items.
- Work items with an end date before today are omitted. An end date of today or
  later is retained. Items without an end but with a future/today start are
  retained; undated items and past-start/no-end items are shown as uncertain.
  Both feeds are preserved independently rather than deduplicated by title.
- “Upcoming” means this filtering of the feed's returned date ranges. There is
  no claim of complete cross-view coverage or of fetching detailed instructions.
- JSON content types, required field shapes, and date ordering are checked.
  Malformed or unexpected responses fail explicitly instead of becoming empty
  lists. Empty valid arrays remain distinguishable from errors.
- HTTP 401/403, 429, 5xx, unexpected redirects, and connection failures produce
  stage-specific errors without upstream response bodies or secret URLs.
- If schedule setup/read fails, lunch can still use the bearer-token path.
  Assignments/announcements require successful child-session verification, but
  can run after a lesson-read failure. Each requested feed is attempted
  independently once its authentication prerequisites hold.
- Exit status is `0` for successful reads, `1` for a handled section failure,
  `2` for invalid configuration/arguments, and `130` for user cancellation/EOF.
  Handled failures/cancellation still produce one JSON document. There are no automatic network
  retries, refreshes, or background polls.

## 6. Running and verification status

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r demo/requirements.txt
.venv/bin/python demo/demo.py
.venv/bin/python -m unittest discover -s demo -v
```

The application and login browser run on the same computer. Tokens/cookies remain
in the Python process only and are cleared from the client at exit. The browser
may retain its own session. The JSON contains personal school content and should
be treated as private. Callback request logging is suppressed; the login
URL sent to stderr contains temporary PKCE/state parameters but no token or
authorization code. Full HTTP debug logging must remain disabled.

On 8 December 2026, all **47 offline tests passed** for the multi-student JSON version using Python 3.14.4 and Requests
2.32.5. Tests use synthetic data, mock upstream requests, and simulate callbacks
on temporary loopback ports; they do not contact SchoolSoft or open a browser.
The declared Python 3.11 minimum has not been separately runtime-tested.
Tests additionally cover two students with different results, same-name students,
isolated Requests cookie jars, common-school resolution, one lunch request,
partial failures, and machine-readable stdout. A live run of the JSON version
succeeded with one student visible in the account; live two-student isolation
has not been demonstrated.

| Capability | Evidence as of 8 December 2026 |
| --- | --- |
| Browser callback, token/profile exchange, child-specific cookies and identity verification | Successful authenticated Nacka runs. |
| Today's lessons and a next-day upcoming entry | Retrieved and displayed live; visual schedule comparison and break/cancellation semantics remain pending. |
| Today's lunch and current weekly menu | Retrieved and displayed live; observed combined-dish text, not structured vegetarian separation. |
| Assignment grid and announcement feed | Retrieved and displayed live; four upcoming items agreed between feeds. Visual comparison, detailed instructions, and completeness remain pending. |
| Refresh, session persistence, arbitrary future week/year support, general calendar events, attachment reads | Not implemented or not live verified by this demo. |

## 7. Source attribution

These are pinned protocol references, not runtime dependencies. The Python demo
is this project's implementation of the observed requests. The following projects
provided the concrete examples that led to working reads:

| Source and pinned revision | Contribution |
| --- | --- |
| [grimen/schoolsoft-agent][guardian-project], `97fc25724a60adf68b336d567d0f519ee7da506b` | Guardian `parent`/`vApp` authorization and PKCE parameters, token exchange, profile schema, child-context exchange headers, Eva lunch, and cookie-authenticated weekly lessons. Its reference reported testing with a Täby guardian account; this project subsequently verified the implemented subset on Nacka. See [OAuth][oauth], [exchange][exchange], [profile parser][profile], [Eva requests][eva], [webview requests][webview], [lesson parser][lessons], and [lunch parser][lunch]. |
| [kanylbullen/schoolsoft-mcp][python-project], `f85ae102a74be3fa2a4ae2b59dc6f4e8fb36f9d2` | Concrete assignment-grid and announced-test paths, response-field examples, type labels, and the warning about announcement dates. See [subject-room paths/parsers][subjectrooms] and [homework/test retrieval][homework]. |
| [kolplattformen/skolplattformen SchoolSoft adapter][adapter], `0c2db8ff154c26d26d001a8f84e660dc0ecf9f94` | Parent-header identity fields used to verify child/school selection; additional evidence for distinct calendar feeds. See [header types][header-types]. |
| [Nacka kommun guardian instructions][nacka] | Official user-facing BankID and app-access setup instructions; not an API specification. |

Earlier evaluated references were [Blatzar's mobile app client][legacy-mobile]
(`c9b91baf1f297427b87e9a3a390899b67605052e`),
[kanylbullen's Home Assistant lunch integration][legacy-ha]
(`5892a410ab25f00d80700ba71dabc1da69328ed1`), and
[packetverse's Python client][packetverse]
(`cde6687313fed5bc9466ea28bf1c1a0e0f0f064c`). Their older login approaches
were researched but were not the authentication basis for the successful demo.

[oauth]: https://github.com/grimen/schoolsoft-agent/blob/97fc25724a60adf68b336d567d0f519ee7da506b/src/providers/schoolsoft/auth/oauth.ts
[exchange]: https://github.com/grimen/schoolsoft-agent/blob/97fc25724a60adf68b336d567d0f519ee7da506b/src/providers/schoolsoft/auth/session-exchange.ts
[guardian-project]: https://github.com/grimen/schoolsoft-agent/tree/97fc25724a60adf68b336d567d0f519ee7da506b
[profile]: https://github.com/grimen/schoolsoft-agent/blob/97fc25724a60adf68b336d567d0f519ee7da506b/src/providers/schoolsoft/portal/domain/parent.ts
[eva]: https://github.com/grimen/schoolsoft-agent/blob/97fc25724a60adf68b336d567d0f519ee7da506b/src/providers/schoolsoft/portal/api/eva-api.ts
[webview]: https://github.com/grimen/schoolsoft-agent/blob/97fc25724a60adf68b336d567d0f519ee7da506b/src/providers/schoolsoft/portal/api/webview-api.ts
[lessons]: https://github.com/grimen/schoolsoft-agent/blob/97fc25724a60adf68b336d567d0f519ee7da506b/src/providers/schoolsoft/portal/domain/lessons.ts
[lunch]: https://github.com/grimen/schoolsoft-agent/blob/97fc25724a60adf68b336d567d0f519ee7da506b/src/providers/schoolsoft/portal/domain/lunch.ts
[python-project]: https://github.com/kanylbullen/schoolsoft-mcp/tree/f85ae102a74be3fa2a4ae2b59dc6f4e8fb36f9d2
[subjectrooms]: https://github.com/kanylbullen/schoolsoft-mcp/blob/f85ae102a74be3fa2a4ae2b59dc6f4e8fb36f9d2/src/schoolsoft_mcp/parsers/subjectrooms.py
[homework]: https://github.com/kanylbullen/schoolsoft-mcp/blob/f85ae102a74be3fa2a4ae2b59dc6f4e8fb36f9d2/src/schoolsoft_mcp/server.py
[adapter]: https://github.com/kolplattformen/skolplattformen/tree/0c2db8ff154c26d26d001a8f84e660dc0ecf9f94/libs/api-schoolsoft/lib
[header-types]: https://github.com/kolplattformen/skolplattformen/blob/0c2db8ff154c26d26d001a8f84e660dc0ecf9f94/libs/api-schoolsoft/lib/types.ts
[nacka]: https://www.nacka.se/valfard-skola/nacka-gymnasium/for-vardnadshavare/allt-om-schoolsoft/
[legacy-mobile]: https://github.com/Blatzar/schoolsoft-api-app/blob/c9b91baf1f297427b87e9a3a390899b67605052e/schoolsoft_api/schoolsoft_api.py
[legacy-ha]: https://github.com/kanylbullen/ha-schoolsoft/blob/5892a410ab25f00d80700ba71dabc1da69328ed1/custom_components/schoolsoft/api.py
[packetverse]: https://github.com/packetverse/schoolsoft-api/blob/cde6687313fed5bc9466ea28bf1c1a0e0f0f064c/schoolsoft/api.py

## 8. Home Assistant implementation

Runtime code lives under `custom_components/schoolsoft`; the CLI remains an
independent proof of concept. HA 2026.12.1 supplies the async HTTP clients, native
OAuth/config-entry helpers, coordinator, device/entity registries, calendars,
schema validation, and persistence. The integration uses no external runtime
requirements and performs no blocking Requests calls.

| Module | Responsibility |
| --- | --- |
| `config_flow.py` | Tenant input, browser external step, callback checks, school selection, verified initial account, duplicate prevention, same-account reauth. |
| `callback.py` | SchoolSoft-specific public callback route, HA signed-state validation, integration/stage guard, duplicate and removed-flow handling. |
| `oauth.py` | SchoolSoft fragment-route PKCE adapter, expiry normalization, refresh mapping and native token persistence compatibility. |
| `api.py` | Async HTTP boundaries, safe errors, request-specific bearer headers, isolated verified student sessions. |
| `models.py` | Strict synthetic-tested memberships, dates, source lesson/work/lunch formats and JSON conversion. |
| `coordinator.py` | Per-account refresh/session recovery, source health, polling/cache/rate limits, dynamic students, local boundary updates. |
| `entity.py`, `sensor.py`, `calendar.py` | Stable account/student/school identifiers, device relationships, source availability, read-only entities. |
| `__init__.py`, `diagnostics.py` | Setup/unload, cached snapshot response action, content-free operational diagnostics. |

### HTTPS login and renewable tokens

```mermaid
sequenceDiagram
    actor Guardian
    participant Browser
    participant HA as Home Assistant
    participant SchoolSoft
    Guardian->>HA: Add SchoolSoft (tenant)
    HA->>HA: Fresh PKCE verifier and HA-signed state
    HA-->>Browser: External authorization URL
    Browser->>SchoolSoft: Guardian sign-in / BankID
    SchoolSoft-->>Browser: Code + state redirect (live acceptance pending)
    Browser->>HA: HTTPS /api/schoolsoft/callback
    HA->>HA: Verify signed state, flow, URI, lifetime
    HA->>SchoolSoft: Exchange code + verifier
    HA->>SchoolSoft: Profile + first student verification
    HA->>HA: Save config entry through native storage
    loop Coordinator update
        HA->>SchoolSoft: Renew expired token if needed
        HA->>HA: Persist replacement token; invalidate old student sessions
        HA->>SchoolSoft: Verified isolated student reads + shared lunch
    end
```

The protocol endpoints from section 3 are unchanged. The callback changes from
localhost to the external HA HTTPS origin plus `/api/schoolsoft/callback` in
0.1.3. Earlier versions used HA's unguarded `/auth/external/callback`. The
additional renewal request, based on the pinned [OAuth reference][oauth], is:

```http
POST /{tenant}/rest-api/login/token?clientId=vApp&grantType=refresh_token&refreshToken=<refresh_token>
Accept: application/json
```

The token POST body is empty. Since 0.1.2, the adapter uses aiohttp's
`skip_auto_headers={"Content-Type"}` for token requests so it does not invent an
`application/octet-stream` media type. Parameters remain in the URL query, as
in the demo and pinned OAuth reference. Normal data reads retain the usual
client defaults; this is a per-request override on the shared HA session.

Observed/reference token shapes use `access_token`, `refresh_token`, and `expires`
(seconds). The adapter also accepts `expires_in`; if expiry is omitted it reads
JWT `exp` only as a refresh scheduling hint. A synthetic normalized HA entry is:

```json
{
  "tenant": "nacka",
  "guardian_id": 100001,
  "org_id": 300001,
  "auth_implementation": "schoolsoft",
  "token": {
    "access_token": "SYNTHETIC_ACCESS",
    "refresh_token": "SYNTHETIC_REFRESH",
    "expires_in": 3600,
    "expires_at": 1796713200
  }
}
```

This example documents field shape; the timestamp and credentials are synthetic.
Native config-entry storage is not encrypted at rest by the integration. A token
rotation and HA's delayed disk write are not one atomic transaction. See the
[credential lifecycle walkthrough](HOME_ASSISTANT.md#credential-lifecycle-and-storage)
for host/backup protection, reconnection, and logging considerations.

### Data presentation and validation

The snapshot retains the demo's `students` records with top-level student names
and one shared `lunch` object; typed models add stable event `uid` fields. The
snapshot action returns cached data, including the independent announcement
feed. Calendars use source schedule entries and assignment date ranges; they do
not assert confirmed test dates or infer opaque numeric cancellation codes.
Each student has five entities; the school has two shared lunch entities.

Tests run against the actual pinned HA loader, callbacks, registries, platforms,
storage serializer/deserializer, and service machinery. Upstream data is
synthetic, including a real local HTTP service for concurrent cookie isolation.
An extracted installation archive is tested in a fresh directory without the
development checkout's integration files. See [validation.md](validation.md).

The local result is not live verification that SchoolSoft accepts an arbitrary
HA redirect, refreshes the tested account, or matches all UI status semantics.
Those remain the final [acceptance gates](development-plan.md#7-live-acceptance-on-the-users-https-ha).

### Post-login diagnostics in 0.1.1

The owner reported a live return to HTTPS HA followed by the generic 0.1.0 setup
error, on Core 2026.12.1. The error alone does not distinguish token exchange,
token normalization, profile retrieval, shared-school parsing, or the verified
student cookie session. The callback URL and credentials are not retained in
this evidence record.

Version 0.1.1 labels the four setup stages `token_exchange`, `guardian_profile`,
`school_memberships`, and `student_session`. `SchoolSoftError` carries an optional
fixed `FailureReason` enum and a validated HTTP status for diagnostics. Setup
logs only those fields and the stage; it never logs the exception text or
provider payload. Separate UI messages cover missing renewable credentials and
malformed token data. Unknown diagnostic inputs fall back to a generic code.
The protocol, signed-state callback validation, PKCE, refresh requirement, and
guardian/student verification remain enforced. The new messages expose the
failing stage for a fresh live attempt; they do not establish its cause in advance.

### Callback and session cleanup fixes in 0.1.3

A duplicate callback arriving at HA's generic endpoint after the flow advanced
to `creation` could invoke that step again. A controlled test held the original
exchange open, sent a second callback, and returned synthetic HTTP 404 for the
second code redemption. The duplicate aborted the flow; completing the original
request reproduced `data_entry_flow.UnknownFlow` at the reported HA line 569.

The integration now registers `/api/schoolsoft/callback`. It decodes signed
state with the pinned HA helper, verifies the active flow belongs to SchoolSoft,
and dispatches to HA's callback handler only while that flow is in `auth`.
Further returns after the flow advances leave its state alone. Missing/invalid
state, foreign flows, and removed flows fail cleanly; an `UnknownFlow` raised
during dispatch is converted to an expired-login response. PKCE, expected
redirect matching, and the five-minute lifetime remain enforced by the flow.
The shared/global HA callback is not patched or replaced. Tests use synthetic
callbacks; acceptance of the new public path still needs a fresh live login.

Student HTTP sessions come from HA's factory and share a connector owned by HA.
Its 2026.12.1 `close()` wrapper warns and suppresses the call, so the former
cleanup did not dispose the wrapper. `detach()` now marks only that student
session closed and clears its cookies; HA retains ownership of its connector.
A real HTTP regression verifies another student and the shared HA session stay
usable, including an actual request after cleanup. HA's automatic shutdown/unload
cleanup remains a fallback.

Framework references: [HA OAuth helper at 2026.12.1](https://github.com/home-assistant/core/blob/2026.12.1/homeassistant/helpers/config_entry_oauth2_flow.py),
[official HA test package](https://github.com/home-assistant/core/tree/2026.12.1/packages/pytest-homeassistant),
[config flows](https://contributors.home-assistant.io/core/integrations/config-flow/),
[HACS structure and brand requirements](https://www.hacs.xyz/docs/publish/integration/).
These complement the attributed working SchoolSoft examples in section 7.
