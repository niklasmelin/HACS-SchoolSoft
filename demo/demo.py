#!/usr/bin/env python3
"""Read all students' SchoolSoft data as JSON. No credentials are persisted."""

import base64
from dataclasses import asdict, dataclass, is_dataclass
from datetime import date, datetime, timedelta, timezone
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
import re
import secrets
import sys
import time
from urllib.parse import parse_qs, urlencode, urlsplit
import webbrowser
from zoneinfo import ZoneInfo

import requests


STOCKHOLM = ZoneInfo("Europe/Stockholm")
CALLBACK = "http://127.0.0.1:43117/callback"
HTTP_TIMEOUT = 20
LOGIN_TIMEOUT = 300


class DemoError(Exception):
    """An actionable error safe to print without upstream payloads or URLs."""


class ConfigurationError(DemoError):
    """The argument-free demo needs an unambiguous shared school."""


def text(value):
    """Keep remote text on one line and strip terminal control characters."""
    if not isinstance(value, str):
        return ""
    return " ".join("".join(c for c in value if c.isprintable() or c.isspace()).split())


def integer(value, field):
    if type(value) is not int:
        raise DemoError(f"Unexpected response: {field} must be an integer.")
    return value


@dataclass(frozen=True)
class Choice:
    user_id: int
    child_id: int
    org_id: int
    child_name: str
    school_name: str


@dataclass(frozen=True)
class Lesson:
    title: str
    start: datetime
    end: datetime
    room: str = ""
    teacher: str = ""
    description: str = ""
    source_status: str = ""


@dataclass(frozen=True)
class LunchDay:
    day: date
    dishes: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class WorkItem:
    title: str
    kind: str
    start: date | None
    end: date | None
    subject: str = ""
    teacher: str = ""
    status: str = ""


def auth_parameters(school):
    verifier = secrets.token_urlsafe(32)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode("ascii")).digest()
    ).rstrip(b"=").decode("ascii")
    state = secrets.token_urlsafe(32)
    query = urlencode({
        "client_id": "vApp", "redirect_uri": CALLBACK, "response_type": "code",
        "code_challenge": challenge, "code_challenge_method": "S256", "state": state,
    })
    return f"https://sms.schoolsoft.se/{school}/react/#/login/parent?{query}", verifier, state


def receive_code(auth_url, state, *, port=43117, timeout=LOGIN_TIMEOUT, opener=None):
    """Receive one matching callback; mismatched/stale requests cannot end login."""
    result = {}

    class Handler(BaseHTTPRequestHandler):
        # BaseHTTPRequestHandler otherwise logs the callback URL and secret code.
        def log_message(self, *_args):
            pass

        def reply(self, status, message):
            body = message.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                pass  # A closed browser tab must not discard a valid callback.

        def do_GET(self):
            parsed = urlsplit(self.path)
            if parsed.path != "/callback":
                self.reply(404, "Not found.")
                return
            query = parse_qs(parsed.query, keep_blank_values=True)
            states = query.get("state", [])
            if len(states) != 1 or not hmac.compare_digest(states[0].encode("utf-8"), state.encode("utf-8")):
                self.reply(400, "This callback does not belong to the current login.")
                return
            codes = query.get("code", [])
            if "error" in query or len(codes) != 1 or not codes[0]:
                result["error"] = "Login was cancelled or returned no authorization code. Run again."
                self.reply(400, result["error"])
                return
            result["code"] = codes[0]
            self.reply(200, "Login received. Return to the terminal to check the result.")

        def handle(self):
            # Bound a stalled local connection as well as the overall login wait.
            self.connection.settimeout(min(1.0, timeout))
            try:
                super().handle()
            except OSError:
                pass

    try:
        server = HTTPServer(("127.0.0.1", port), Handler)
    except OSError:
        raise DemoError("Cannot bind login callback port 43117. Close another demo instance and retry.") from None
    with server:
        server.timeout = min(0.5, timeout)
        deadline = time.monotonic() + timeout
        print("Sign in in your browser. Waiting up to five minutes for the login callback.", file=sys.stderr)
        print("If no browser opens, open this login link on this computer:\n" + auth_url, file=sys.stderr)
        try:
            (opener or webbrowser.open)(auth_url)
        except (OSError, webbrowser.Error):
            pass  # The printed link also supports systems without a browser opener.
        while not result and time.monotonic() < deadline:
            server.handle_request()
    if "error" in result:
        raise DemoError(result["error"])
    if "code" not in result:
        raise DemoError("Login timed out. Complete login on this computer, then run again.")
    return result["code"]


def choices_from_profile(profile):
    if not isinstance(profile, dict) or not isinstance(profile.get("children"), list):
        raise DemoError("Unexpected guardian profile: expected a children list.")
    user_id = integer(profile.get("userId"), "guardian userId")
    choices = []
    for child in profile["children"]:
        if not isinstance(child, dict) or not isinstance(child.get("schools"), list):
            raise DemoError("Unexpected guardian profile: expected child school choices.")
        child_id = integer(child.get("studentId"), "studentId")
        if not child["schools"]:
            raise ConfigurationError("A student has no authorized school; cannot determine a shared school.")
        name = text(f"{text(child.get('firstName'))} {text(child.get('lastName'))}")
        for school in child["schools"]:
            if not isinstance(school, dict):
                raise DemoError("Unexpected guardian profile: expected a school object.")
            org_id = integer(school.get("orgId"), "orgId")
            choice = Choice(user_id, child_id, org_id, name or "Unnamed child",
                            text(school.get("name")) or "Unnamed school")
            if not any((c.child_id, c.org_id) == (child_id, org_id) for c in choices):
                choices.append(choice)
    if not choices:
        raise DemoError("The guardian profile contains no child/school choices for this account.")
    return choices


def students_from_profile(profile):
    """Choose the unique common school and retain every student, without prompts."""
    by_student = {}
    for choice in choices_from_profile(profile):
        by_student.setdefault(choice.child_id, {})[choice.org_id] = choice
    common = set.intersection(*(set(schools) for schools in by_student.values()))
    if len(common) != 1:
        raise ConfigurationError("Expected exactly one school shared by all students; the profile is ambiguous or has no common school.")
    org_id = common.pop()
    return [schools[org_id] for schools in by_student.values()]


class Client:
    def __init__(self, school):
        self.base = f"https://sms.schoolsoft.se/{school}"
        self.http = requests.Session()
        self.http.headers.update({"Accept": "application/json", "User-Agent": "SchoolSoft-Python-Demo/0.1"})
        self.token = None

    def close(self):
        self.token = None
        self.http.cookies.clear()
        self.http.close()

    def request(self, method, path, stage, *, redirects=(), **kwargs):
        try:
            response = self.http.request(method, self.base + path, timeout=HTTP_TIMEOUT,
                                         allow_redirects=False, **kwargs)
        except requests.RequestException:
            raise DemoError(f"{stage}: connection failed or timed out. Check your connection and retry.") from None
        status = response.status_code
        if status == 200 or status in redirects:
            return response
        if status in (401, 403):
            detail = "Access refused. Run again to sign in; check guardian access and app access."
        elif status == 429:
            detail = "Too many requests. Wait before trying again."
        elif status >= 500:
            detail = "SchoolSoft is temporarily unavailable. Try again later."
        elif 300 <= status < 400:
            detail = "Unexpected redirect, possibly to login. Run again to sign in."
        else:
            detail = "The account or endpoint may not support this request."
        raise DemoError(f"{stage}: HTTP {status}. {detail}")

    def json(self, method, path, stage, **kwargs):
        response = self.request(method, path, stage, **kwargs)
        if "json" not in response.headers.get("Content-Type", "").lower():
            raise DemoError(f"{stage}: expected JSON, possibly received a login page.")
        try:
            return response.json()
        except ValueError:
            raise DemoError(f"{stage}: received malformed JSON.") from None

    def authenticate(self, code, verifier):
        data = self.json("POST", "/rest-api/login/token", "Token exchange", params={
            "clientId": "vApp", "grantType": "code", "code": code, "codeVerifier": verifier,
        })
        if not isinstance(data, dict) or not isinstance(data.get("access_token"), str) or not data["access_token"]:
            raise DemoError("Token exchange: no access token returned.")
        self.token = data["access_token"]

    def profile(self):
        return self.json("GET", "/eva/api/v1/parent", "Guardian profile",
                         headers={"Authorization": f"Bearer {self.token}"})

    def establish_session(self, choice):
        self.http.cookies.clear()
        response = self.request("GET", "/eva-apps/auth/login/parent", "Child session exchange",
                                redirects=(302, 303), headers={
            "token": self.token, "userId": str(choice.user_id), "orgId": str(choice.org_id),
            "childInFocus": str(choice.child_id), "userOS": "android", "language": "sw",
            "redirecturl": self.base + "/react/#/parent/start",
        })
        if not {"JSESSIONID", "hash"}.issubset({c.name for c in response.cookies}):
            raise DemoError("Child session exchange: SchoolSoft did not issue the required cookies.")
        session = self.json("GET", "/rest-api/session", "Session verification")
        if not isinstance(session, dict):
            raise DemoError("Session verification: unexpected response.")
        organization, user_type = session.get("organization"), session.get("userType")
        if (not isinstance(organization, dict) or organization.get("id") != choice.org_id
                or not isinstance(user_type, dict) or user_type.get("id") != 2):
            raise DemoError("Session verification: selected school or guardian role does not match.")
        header = self.json("GET", "/rest-api/parent/header/parent", "Selected child verification")
        if (not isinstance(header, dict) or header.get("currentChildId") != choice.child_id
                or header.get("currentOrgId") != choice.org_id):
            raise DemoError("Selected child verification failed. Refusing to show a different child's schedule.")

    def lessons(self, monday):
        week = monday.isocalendar().week
        data = self.json("GET", f"/rest-api/parent/calendar/lessons/week/{week}", "Weekly lessons")
        return parse_lessons(data, monday)


    def lunch(self, org_id, monday):
        week = monday.isocalendar().week
        data = self.json("GET", f"/eva/api/v1/schools/{org_id}/lunchmenu/{week}", "Weekly lunch",
                         headers={"Authorization": f"Bearer {self.token}"})
        return parse_lunch(data, monday)


    def assignments(self):
        data = self.json("GET", "/rest-api/parent/ps/subjectroom/assignments/grid/rows", "Assignment grid")
        return parse_work(data)

    def exams(self):
        data = self.json("GET", "/rest-api/parent/calendar/subject_room/exam-schedule", "Announced tests")
        return parse_work(data, exams=True)


def work_date(value):
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise DemoError("Unexpected assignment/test date format.")
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return date.fromisoformat(value)
        return parse_time(value).date()
    except (ValueError, DemoError):
        raise DemoError("Unexpected assignment/test date: invalid ISO date or time.") from None


def parse_work(data, *, exams=False):
    if not isinstance(data, list):
        raise DemoError("Unexpected assignments/tests response: expected a list.")
    items = []
    for row in data:
        if not isinstance(row, dict) or not text(row.get("name" if exams else "title")):
            raise DemoError("Unexpected assignment/test: missing title.")
        start, end = work_date(row.get("startDate")), work_date(row.get("endDate"))
        if start is not None and end is not None and end < start:
            raise DemoError("Unexpected assignment/test: end date precedes start date.")
        kind = row.get("typeName" if exams else "assignmentType")
        if kind is not None and type(kind) not in (str, int):
            raise DemoError("Unexpected assignment/test type.")
        subjects = row.get("subjects")
        if subjects is None:
            subject = ""
        elif isinstance(subjects, str):
            subject = text(subjects)
        elif isinstance(subjects, list) and all(isinstance(s, dict) and isinstance(s.get("name"), str) for s in subjects):
            subject = ", ".join(text(s["name"]) for s in subjects)
        else:
            raise DemoError("Unexpected assignment subjects format.")
        for field in ("teacher", "status", "submissionStatus"):
            if row.get(field) is not None and not isinstance(row[field], str):
                raise DemoError(f"Unexpected assignment/test {field} format.")
        status = "; ".join(text(row.get(field)) for field in ("status", "submissionStatus") if text(row.get(field)))
        items.append(WorkItem(text(row["name" if exams else "title"]), text(str(kind)) if kind is not None else "",
                              start, end, subject, text(row.get("teacher")), status))
    return sorted(items, key=lambda item: (item.end or item.start or date.max, item.title))


def group_work(items, today):
    # Announcements may have visibility windows. Neither startDate nor endDate
    # is labelled as the actual test date or a confirmed homework deadline here.
    current, uncertain = [], []
    for item in items:
        if item.end is not None:
            if item.end >= today:
                current.append(item)
        elif item.start is not None and item.start >= today:
            current.append(item)
        else:
            uncertain.append(item)
    return {"dated": current, "uncertain": uncertain}


def parse_lunch(data, monday):
    if not isinstance(data, list):
        raise DemoError("Unexpected lunch menu: expected a list.")
    days = {}
    for row in data:
        if not isinstance(row, dict):
            raise DemoError("Unexpected lunch menu: expected a day object.")
        week = integer(row.get("week"), "lunch week")
        day_id = integer(row.get("dayId"), "lunch dayId")
        if week != monday.isocalendar().week or not 1 <= day_id <= 7:
            raise DemoError("Lunch menu returned an unexpected week or weekday.")
        dishes = row.get("dishes")
        if not isinstance(dishes, list):
            raise DemoError("Unexpected lunch menu: expected a dishes list.")
        day = monday + timedelta(days=day_id - 1)
        target = days.setdefault(day, [])
        for dish in dishes:
            if not isinstance(dish, dict) or not isinstance(dish.get("description"), str):
                raise DemoError("Unexpected lunch dish: expected a text description.")
            kind = dish.get("mealType")
            if kind is not None and type(kind) not in (str, int, float):
                raise DemoError("Unexpected lunch dish: invalid meal type.")
            target.append((text(str(kind)) if kind is not None else "", text(dish["description"])))
    return [LunchDay(day, tuple(dishes)) for day, dishes in sorted(days.items())]


def lunch_result(menu, today):
    week = [{"date": entry.day, "dishes": [
        {"meal_type": kind, "description": description} for kind, description in entry.dishes
    ]} for entry in menu]
    return {"today": next((entry for entry in week if entry["date"] == today), None), "week": week}


def parse_time(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?", value
    ):
        raise DemoError("Unexpected lesson date: expected an ISO date and time.")
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            # Refuse ambiguous/nonexistent local times rather than inventing an instant.
            first = parsed.replace(tzinfo=STOCKHOLM, fold=0)
            second = parsed.replace(tzinfo=STOCKHOLM, fold=1)
            if first.utcoffset() != second.utcoffset():
                raise DemoError("Lesson time is ambiguous or nonexistent during a daylight-saving transition.")
            parsed = first
        return parsed.astimezone(STOCKHOLM)
    except ValueError:
        raise DemoError("Unexpected lesson date: invalid date or time.") from None


def parse_lessons(data, monday):
    if not isinstance(data, list):
        raise DemoError("Unexpected weekly lessons: expected a list, not an empty schedule substitute.")
    lessons = []
    for row in data:
        if not isinstance(row, dict) or not text(row.get("name")):
            raise DemoError("Unexpected lesson: missing title.")
        start, end = parse_time(row.get("startDate")), parse_time(row.get("endDate"))
        if not monday <= start.date() < monday + timedelta(days=7):
            raise DemoError("Weekly lessons returned dates outside the requested week/year. Cannot trust this schedule.")
        if end.astimezone(timezone.utc) <= start.astimezone(timezone.utc):
            raise DemoError("Unexpected lesson: end time must be after start time.")
        for key in ("room", "teacher", "description"):
            if row.get(key) is not None and not isinstance(row[key], str):
                raise DemoError(f"Unexpected lesson: {key} must be text.")
        # Numeric status values and even category='lesson' can describe breaks.
        # Preserve these observations without guessing cancellation semantics.
        flags = []
        for key in ("status", "category", "cancelled", "canceled", "isCancelled", "isCanceled"):
            if key in row:
                value = row[key]
                if value is not None and type(value) not in (str, bool, int):
                    raise DemoError("Unexpected lesson status format.")
                flags.append(f"{key}={text(str(value))}")
        lessons.append(Lesson(text(row["name"]), start, end, text(row.get("room")),
                              text(row.get("teacher")), text(row.get("description")), ", ".join(flags)))
    return sorted(lessons, key=lambda lesson: lesson.start.timestamp())


def select_lessons(lessons, now):
    local_now = now.astimezone(STOCKHOLM)
    ordered = sorted(lessons, key=lambda lesson: lesson.start.timestamp())
    today = [lesson for lesson in ordered if lesson.start.date() == local_now.date()]
    upcoming = next((lesson for lesson in ordered if lesson.start.timestamp() > now.timestamp()), None)
    return today, upcoming


def fetch_schedule(client, clock=None):
    now = (clock or (lambda: datetime.now(STOCKHOLM)))()
    monday = now.astimezone(STOCKHOLM).date()
    monday -= timedelta(days=monday.weekday())
    lessons = client.lessons(monday)
    last_day = monday + timedelta(days=6)
    # Read the clock again after network IO, so a class that just started isn't 'next'.
    now = (clock or (lambda: datetime.now(STOCKHOLM)))()
    if now.astimezone(STOCKHOLM).date() > last_day:
        raise DemoError("The week changed while reading. Run again for the new week.")
    if select_lessons(lessons, now)[1] is None:
        lessons += client.lessons(monday + timedelta(days=7))
        last_day += timedelta(days=7)
        now = (clock or (lambda: datetime.now(STOCKHOLM)))()
    today, upcoming = select_lessons(lessons, now)
    return today, upcoming, now, monday, last_day


def collect_student(client, choice, result):
    """Populate only this student's record; a bad session cannot yield personal data."""
    try:
        client.establish_session(choice)
    except DemoError as error:
        result["errors"]["session"] = str(error)
        return
    try:
        today, upcoming, _, first_day, last_day = fetch_schedule(client)
        result["schedule"] = {"classes_today": today, "next_class": upcoming,
                              "searched_from": first_day, "searched_to": last_day}
    except DemoError as error:
        result["errors"]["schedule"] = str(error)
    for key, fetch in (("assignments", client.assignments), ("announced_tests", client.exams)):
        try:
            result[key] = group_work(fetch(), datetime.now(STOCKHOLM).date())
        except DemoError as error:
            result["errors"][key] = str(error)


def collect_snapshot(guardian, tenant, choices, snapshot):
    snapshot["school"] = {"school_id": choices[0].org_id, "school_name": choices[0].school_name}
    # Create all records first, retaining identities even if a later read is cancelled.
    snapshot["students"] = [{"student_id": choice.child_id, "student_name": choice.child_name,
                             "schedule": None, "assignments": None, "announced_tests": None,
                             "errors": {}} for choice in choices]
    for choice, result in zip(choices, snapshot["students"]):
        client = Client(tenant)
        client.token = guardian.token
        try:
            collect_student(client, choice, result)
        finally:
            client.close()
    try:
        today = datetime.now(STOCKHOLM).date()
        monday = today - timedelta(days=today.weekday())
        snapshot["lunch"] = lunch_result(guardian.lunch(choices[0].org_id, monday), today)
    except DemoError as error:
        snapshot["errors"]["lunch"] = str(error)


def json_value(value):
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    raise TypeError(f"Unsupported JSON value: {type(value).__name__}")


def main(argv=None):
    snapshot = {"generated_at": None, "school": None, "students": [], "lunch": None, "errors": {}}
    client = None
    exit_code = 0
    try:
        if (sys.argv[1:] if argv is None else argv):
            raise ConfigurationError("This demo takes no command-line arguments. Run: python demo.py")
        tenant = os.environ.get("SCHOOLSOFT_TENANT", "nacka")
        if not re.fullmatch(r"[A-Za-z0-9_-]+", tenant):
            raise ConfigurationError("SCHOOLSOFT_TENANT must be a tenant slug, such as nacka, not a URL.")
        client = Client(tenant)
        auth_url, verifier, state = auth_parameters(tenant)
        code = receive_code(auth_url, state)
        client.authenticate(code, verifier)
        choices = students_from_profile(client.profile())
        collect_snapshot(client, tenant, choices, snapshot)
        if snapshot["errors"] or any(student["errors"] for student in snapshot["students"]):
            exit_code = 1
    except ConfigurationError as error:
        snapshot["errors"]["configuration"] = str(error)
        exit_code = 2
    except DemoError as error:
        snapshot["errors"]["authentication"] = str(error)
        exit_code = 1
    except (KeyboardInterrupt, EOFError):
        snapshot["errors"]["cancelled"] = "Cancelled. No login session was saved."
        exit_code = 130
    finally:
        if client is not None:
            client.close()
        snapshot["generated_at"] = datetime.now(STOCKHOLM).isoformat()
        print(json.dumps(snapshot, ensure_ascii=False, indent=2, default=json_value, allow_nan=False))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
