"""Offline tests; every identity and lesson here is synthetic."""

import base64
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, datetime, timedelta
import hashlib
from http.server import HTTPServer
import io
import json
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

import requests

import demo


MONDAY = date(2026, 12, 7)


def now(value="2026-12-08T09:00:00+01:00"):
    return demo.parse_time(value)


def row(title="Example subject", start="2026-12-08T09:40", end="2026-12-08T10:30", **extra):
    return {"name": title, "startDate": start, "endDate": end, **extra}


def response(data=None, status=200, content_type="application/json", cookies=()):
    result = requests.Response()
    result.status_code = status
    result.headers["Content-Type"] = content_type
    result._content = json.dumps(data).encode()
    for name in cookies:
        result.cookies.set(name, "synthetic-cookie")
    return result


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        self.lessons = demo.parse_lessons([
            row("Second"),
            row("First", "2026-12-08T08:30", "2026-12-08T09:20"),
            row("Tomorrow", "2026-12-09T08:00", "2026-12-09T08:45"),
        ], MONDAY)

    def test_before_during_between_and_after_classes(self):
        for clock, expected in [
            ("08:00", "First"), ("08:30", "Second"), ("09:00", "Second"),
            ("09:20", "Second"), ("09:30", "Second"),
            ("09:40", "Tomorrow"), ("10:30", "Tomorrow"), ("18:00", "Tomorrow"),
        ]:
            with self.subTest(clock=clock):
                today, upcoming = demo.select_lessons(self.lessons, now(f"2026-12-08T{clock}+01:00"))
                self.assertEqual([x.title for x in today], ["First", "Second"])
                self.assertEqual(upcoming.title, expected)

    def test_weekend_and_empty_schedule(self):
        self.assertEqual(demo.select_lessons(self.lessons, now("2026-12-12T10:00+01:00")), ([], None))
        self.assertEqual(demo.select_lessons([], now()), ([], None))

    def test_overlapping_lessons_are_preserved(self):
        overlapping = demo.parse_lessons([
            row("A"), row("B", "2026-12-08T09:45", "2026-12-08T10:15")
        ], MONDAY)
        today, upcoming = demo.select_lessons(overlapping, now())
        self.assertEqual(len(today), 2)
        self.assertEqual(upcoming.title, "A")

    def test_utc_today_uses_stockholm_date(self):
        lesson = demo.parse_lessons([row(start="2026-12-07T23:15Z", end="2026-12-07T23:45Z")], MONDAY)[0]
        self.assertEqual(lesson.start.date(), date(2026, 12, 8))
        self.assertEqual(demo.select_lessons([lesson], now("2026-12-07T23:00Z"))[0], [lesson])

    def test_current_week_only_when_it_has_an_upcoming_class(self):
        client = Mock()
        client.lessons.return_value = self.lessons
        result = demo.fetch_schedule(client, clock=lambda: now())
        client.lessons.assert_called_once_with(MONDAY)
        self.assertEqual(result[1].title, "Second")

    def test_next_week_fallback_crosses_iso_year(self):
        clock = now("2027-01-03T18:00+01:00")
        current_monday, next_monday = date(2026, 12, 28), date(2027, 1, 4)
        next_lesson = demo.parse_lessons([
            row(start="2027-01-04T08:00", end="2027-01-04T09:00")
        ], next_monday)
        client = Mock()
        client.lessons.side_effect = [[], next_lesson]
        today, upcoming, _, first, last = demo.fetch_schedule(client, clock=lambda: clock)
        self.assertEqual(today, [])
        self.assertEqual(upcoming, next_lesson[0])
        self.assertEqual((first, last), (current_monday, date(2027, 1, 10)))
        self.assertEqual(client.lessons.call_args_list, [unittest.mock.call(current_monday), unittest.mock.call(next_monday)])

    def test_no_upcoming_has_an_explicit_search_limit(self):
        client = Mock()
        client.lessons.return_value = []
        today, upcoming, _, first, last = demo.fetch_schedule(client, clock=lambda: now())
        self.assertEqual((today, upcoming), ([], None))
        self.assertEqual((first, last), (MONDAY, MONDAY + timedelta(days=13)))

    def test_clock_is_rechecked_after_network_io(self):
        client = Mock()
        client.lessons.return_value = self.lessons
        clock = Mock(side_effect=[now("2026-12-08T08:29+01:00"), now("2026-12-08T08:31+01:00")])
        self.assertEqual(demo.fetch_schedule(client, clock=clock)[1].title, "Second")

    def test_numeric_status_does_not_invent_cancellation_or_break_semantics(self):
        lessons = demo.parse_lessons([row("Rast", status=-1, category="lesson")], MONDAY)
        self.assertEqual(len(lessons), 1)
        self.assertIn("status=-1", lessons[0].source_status)
        self.assertIn("category=lesson", lessons[0].source_status)

    def test_invalid_shapes_and_dates_fail_instead_of_appearing_empty(self):
        for payload in [
            {}, None, [None], [row(name=None)], [row(start="2026-12-08")],
            [row(start="2026-12-08T11:00")], [row(room=123)],
            [row(start="2025-12-08T09:40", end="2025-12-08T10:30")],
        ]:
            with self.subTest(payload=payload):
                with self.assertRaises(demo.DemoError):
                    demo.parse_lessons(payload, MONDAY)

    def test_dst_offsets_and_invalid_local_times(self):
        self.assertEqual(demo.parse_time("2026-03-30T08:00").utcoffset(), timedelta(hours=2))
        self.assertEqual(demo.parse_time("2026-12-08 08:00:00.000").utcoffset(), timedelta(hours=1))
        for invalid in ["2026-03-29T02:30", "2026-10-25T02:30", "2026-02-30T08:00"]:
            with self.subTest(invalid=invalid), self.assertRaises(demo.DemoError):
                demo.parse_time(invalid)
        self.assertEqual(demo.parse_time("2026-10-25T02:30+02:00").utcoffset(), timedelta(hours=2))


class LunchTests(unittest.TestCase):
    def test_weekday_dates_dishes_and_labels_are_preserved(self):
        menu = demo.parse_lunch([
            {"week": 50, "dayId": 2, "dishes": [
                {"mealType": "Lunch", "description": "Example main dish"},
                {"mealType": 2, "description": "Example alternative"},
            ]},
            {"week": 50, "dayId": 1, "dishes": []},
            {"week": 50, "dayId": 2, "dishes": [{"description": "Additional dish"}]},
        ], MONDAY)
        self.assertEqual([entry.day for entry in menu], [MONDAY, MONDAY + timedelta(days=1)])
        self.assertEqual(menu[1].dishes, (("Lunch", "Example main dish"), ("2", "Example alternative"), ("", "Additional dish")))
        result = json.loads(json.dumps(demo.lunch_result(menu, date(2026, 12, 8)), default=demo.json_value))
        self.assertEqual(result["today"]["date"], "2026-12-08")
        self.assertEqual(result["today"]["dishes"][0], {"meal_type": "Lunch", "description": "Example main dish"})
        self.assertEqual(result["today"]["dishes"][1]["meal_type"], "2")  # No guessed meaning.

    def test_empty_menu_is_distinct_from_malformed_response(self):
        self.assertEqual(demo.parse_lunch([], MONDAY), [])
        self.assertEqual(demo.lunch_result([], date(2026, 12, 8)), {"today": None, "week": []})

    def test_malformed_days_and_wrong_weeks_are_errors(self):
        good = {"week": 50, "dayId": 2, "dishes": []}
        for data in [None, {}, [None], [{**good, "week": 49}], [{**good, "dayId": 8}],
                     [{**good, "dayId": True}], [{**good, "dishes": None}],
                     [{**good, "dishes": [{"description": 42}]}],
                     [{**good, "dishes": [{"description": "x", "mealType": {}}]}]]:
            with self.subTest(data=data), self.assertRaises(demo.DemoError):
                demo.parse_lunch(data, MONDAY)

    def test_iso_week_year_and_weekend_without_menu(self):
        monday = date(2026, 12, 28)
        menu = demo.parse_lunch([{"week": 53, "dayId": 5, "dishes": []}], monday)
        self.assertEqual(menu[0].day, date(2027, 1, 1))
        result = demo.lunch_result(menu, date(2027, 1, 3))
        self.assertEqual(result["week"][0]["date"], date(2027, 1, 1))
        self.assertIsNone(result["today"])


class AssignmentTests(unittest.TestCase):
    def test_assignment_fields_and_sorting(self):
        items = demo.parse_work([
            {"title": "Example later work", "assignmentType": "Läxa", "startDate": "2026-12-10", "endDate": "2027-01-04", "subjects": [{"name": "Example subject"}], "teacher": "Example Teacher", "status": "Published", "submissionStatus": "Not submitted"},
            {"title": "Example earlier test", "assignmentType": "Prov", "endDate": "2026-12-09T12:00:00+01:00", "subjects": "Example subject"},
        ])
        self.assertEqual(items[0].kind, "Prov")
        self.assertEqual(items[0].end, date(2026, 12, 9))
        self.assertEqual(items[1].subject, "Example subject")
        self.assertEqual(items[1].status, "Published; Not submitted")
        self.assertEqual(items[1].end, date(2027, 1, 4))

    def test_filtering_keeps_today_long_running_and_undated_work(self):
        items = demo.parse_work([
            {"title": "PAST", "endDate": "2026-12-07"},
            {"title": "TODAY", "endDate": "2026-12-08"},
            {"title": "ONGOING", "startDate": "2026-09-01", "endDate": "2027-01-01"},
            {"title": "UNDATED"},
            {"title": "UNCERTAIN", "startDate": "2026-12-01"},
        ])
        result = demo.group_work(items, date(2026, 12, 8))
        self.assertEqual([x.title for x in result["dated"]], ["TODAY", "ONGOING"])
        self.assertEqual({x.title for x in result["uncertain"]}, {"UNDATED", "UNCERTAIN"})

    def test_exam_dates_are_visibility_not_confirmed_test_dates(self):
        items = demo.parse_work([{"name": "Example announced test", "typeName": "Prov", "startDate": "2026-12-01", "endDate": "2026-12-31"}], exams=True)
        result = json.loads(json.dumps(demo.group_work(items, date(2026, 12, 8)), default=demo.json_value))
        self.assertEqual(result["dated"][0]["start"], "2026-12-01")
        self.assertEqual(result["dated"][0]["end"], "2026-12-31")
        self.assertNotIn("test_date", result["dated"][0])
        self.assertNotIn("due", result["dated"][0])

    def test_empty_and_malformed_feeds_are_distinct(self):
        self.assertEqual(demo.parse_work([]), [])
        for payload in [{}, None, [None], [{"title": "x", "endDate": "tomorrow"}],
                        [{"title": "x", "startDate": "2026-12-10", "endDate": "2026-12-08"}],
                        [{"title": "x", "subjects": ["unexpected"]}],
                        [{"title": "x", "assignmentType": {"unexpected": True}}]]:
            with self.subTest(payload=payload), self.assertRaises(demo.DemoError):
                demo.parse_work(payload)


class IdentityTests(unittest.TestCase):
    def profile(self):
        return {"userId": 10, "children": [
            {"studentId": 20, "firstName": "Example", "lastName": "Child", "schools": [
                {"orgId": 30, "name": "Example school"}, {"orgId": 31, "name": "Second school"}
            ]},
            {"studentId": 21, "firstName": "Other", "schools": [{"orgId": 30, "name": "Example school"}]},
        ]}

    def test_selection_is_per_child_and_school(self):
        choices = demo.choices_from_profile(self.profile())
        self.assertEqual(len(choices), 3)
        students = demo.students_from_profile(self.profile())
        self.assertEqual([(c.child_id, c.org_id) for c in students], [(20, 30), (21, 30)])

    def test_one_choice_is_automatic_and_duplicates_are_removed(self):
        profile = self.profile()
        profile["children"] = [profile["children"][0]]
        profile["children"][0]["schools"] = [profile["children"][0]["schools"][0]] * 2
        self.assertEqual(len(demo.students_from_profile(profile)), 1)

    def test_same_names_do_not_merge_students(self):
        profile = self.profile()
        profile["children"][1]["firstName"] = "Example"
        profile["children"][1]["lastName"] = "Child"
        students = demo.students_from_profile(profile)
        self.assertEqual([c.child_id for c in students], [20, 21])
        self.assertEqual(students[0].child_name, students[1].child_name)

    def test_missing_ambiguous_or_different_schools_are_configuration_errors(self):
        for variant in ("ambiguous", "different", "missing"):
            profile = self.profile()
            if variant == "ambiguous":
                profile["children"][1]["schools"].append({"orgId": 31})
            elif variant == "different":
                profile["children"][1]["schools"] = [{"orgId": 32}]
            else:
                profile["children"][1]["schools"] = []
            with self.subTest(variant=variant), self.assertRaises(demo.ConfigurationError):
                demo.students_from_profile(profile)

    def test_empty_or_malformed_profile_is_an_error(self):
        for data in [None, {}, {"userId": 10, "children": []}, {"userId": True, "children": []}]:
            with self.subTest(data=data), self.assertRaises(demo.DemoError):
                demo.choices_from_profile(data)


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.client = demo.Client("nacka")
        self.addCleanup(self.client.http.close)
        self.transport = patch.object(self.client.http, "request").start()
        self.addCleanup(patch.stopall)
        self.choice = demo.Choice(10, 20, 30, "Example Child", "Example school")

    def test_exact_token_exchange(self):
        self.transport.return_value = response({"access_token": "secret-token"})
        self.client.authenticate("secret-code", "secret-verifier")
        args, kwargs = self.transport.call_args
        self.assertEqual(args, ("POST", "https://sms.schoolsoft.se/nacka/rest-api/login/token"))
        self.assertEqual(kwargs["params"], {"clientId": "vApp", "grantType": "code", "code": "secret-code", "codeVerifier": "secret-verifier"})
        self.assertFalse(kwargs["allow_redirects"])
        self.assertEqual(kwargs["timeout"], 20)

    def test_guardian_bearer_is_not_added_as_a_global_header(self):
        self.client.token = "secret-token"
        self.transport.return_value = response({})
        self.client.profile()
        self.assertEqual(self.transport.call_args.kwargs["headers"], {"Authorization": "Bearer secret-token"})
        self.assertNotIn("Authorization", self.client.http.headers)

    def session_responses(self, child=20, org=30, role=2):
        return [response(status=303, cookies=["JSESSIONID", "hash", "usertype"]),
                response({"organization": {"id": org}, "userType": {"id": role}}),
                response({"currentChildId": child, "currentOrgId": org})]

    def test_child_session_headers_and_identity_verification(self):
        self.client.token = "secret-token"
        self.transport.side_effect = self.session_responses()
        self.client.establish_session(self.choice)
        call = self.transport.call_args_list[0]
        self.assertEqual(call.args[1], "https://sms.schoolsoft.se/nacka/eva-apps/auth/login/parent")
        self.assertEqual(call.kwargs["headers"], {
            "token": "secret-token", "userId": "10", "orgId": "30", "childInFocus": "20",
            "userOS": "android", "language": "sw", "redirecturl": "https://sms.schoolsoft.se/nacka/react/#/parent/start",
        })
        self.assertFalse(call.kwargs["allow_redirects"])

    def test_missing_cookies_or_wrong_child_school_role_are_rejected(self):
        for responses in [[response(status=303)], self.session_responses(child=21),
                          self.session_responses(org=31), self.session_responses(role=1)]:
            with self.subTest(responses=responses):
                self.transport.side_effect = responses
                with self.assertRaises(demo.DemoError):
                    self.client.establish_session(self.choice)

    def test_week_number_and_year_are_checked(self):
        self.transport.return_value = response([row(start="2027-01-04T08:00", end="2027-01-04T09:00")])
        self.client.lessons(date(2027, 1, 4))
        self.assertTrue(self.transport.call_args.args[1].endswith("/lessons/week/1"))
        with self.assertRaises(demo.DemoError):
            self.client.lessons(MONDAY)

    def test_lunch_request_uses_selected_school_and_bearer_token(self):
        self.client.token = "synthetic-token"
        self.transport.return_value = response([])
        self.assertEqual(self.client.lunch(30, MONDAY), [])
        args, kwargs = self.transport.call_args
        self.assertEqual(args, ("GET", "https://sms.schoolsoft.se/nacka/eva/api/v1/schools/30/lunchmenu/50"))
        self.assertEqual(kwargs["headers"], {"Authorization": "Bearer synthetic-token"})
        self.assertFalse(kwargs["allow_redirects"])

    def test_assignment_and_exam_requests_use_parent_cookie_endpoints(self):
        self.transport.return_value = response([])
        self.assertEqual(self.client.assignments(), [])
        self.assertEqual(self.client.exams(), [])
        paths = [call.args[1] for call in self.transport.call_args_list]
        self.assertEqual(paths, [
            "https://sms.schoolsoft.se/nacka/rest-api/parent/ps/subjectroom/assignments/grid/rows",
            "https://sms.schoolsoft.se/nacka/rest-api/parent/calendar/subject_room/exam-schedule",
        ])
        for call in self.transport.call_args_list:
            self.assertEqual(call.args[0], "GET")
            self.assertNotIn("headers", call.kwargs)  # Requests' cookie jar supplies the verified context.

    def test_http_and_connection_errors_do_not_leak_secrets(self):
        for status in (302, 401, 403, 404, 429, 500):
            with self.subTest(status=status):
                self.transport.return_value = response({"secret": "NEVER-PRINT"}, status=status)
                with self.assertRaises(demo.DemoError) as caught:
                    self.client.authenticate("NEVER-PRINT", "NEVER-PRINT")
                self.assertIn(str(status), str(caught.exception))
                self.assertNotIn("NEVER-PRINT", str(caught.exception))
        self.transport.side_effect = requests.ConnectionError("url?code=NEVER-PRINT")
        with self.assertRaises(demo.DemoError) as caught:
            self.client.authenticate("NEVER-PRINT", "NEVER-PRINT")
        self.assertNotIn("NEVER-PRINT", str(caught.exception))

    def test_html_malformed_json_and_missing_token_are_errors(self):
        malformed = response()
        malformed._content = b"not JSON"
        for value in [response(content_type="text/html"), malformed, response({})]:
            with self.subTest(value=value):
                self.transport.return_value = value
                with self.assertRaises(demo.DemoError):
                    self.client.authenticate("code", "verifier")


class CallbackTests(unittest.TestCase):
    def test_pkce_matches_challenge_and_is_random(self):
        url, verifier, state = demo.auth_parameters("nacka")
        query = parse_qs(urlsplit(url).fragment.split("?", 1)[1])
        digest = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        self.assertEqual(query["code_challenge"], [digest])
        self.assertEqual(query["state"], [state])
        self.assertEqual(query["client_id"], ["vApp"])
        self.assertIn("#/login/parent?", url)
        self.assertNotEqual(demo.auth_parameters("nacka")[1:], (verifier, state))

    def run_callback(self, queries):
        real_server = HTTPServer
        thread_errors = []
        statuses = []
        threads = []

        def server_factory(address, handler):
            server = real_server((address[0], 0), handler)
            self.port = server.server_address[1]
            return server

        def opener(_url):
            def browser():
                try:
                    # Ignore proxy environment variables for these loopback-only tests.
                    with requests.Session() as session:
                        session.trust_env = False
                        for query in queries:
                            result = session.get(f"http://127.0.0.1:{self.port}{query}", timeout=2)
                            statuses.append(result.status_code)
                except Exception as error:
                    thread_errors.append(error)
            thread = threading.Thread(target=browser)
            threads.append(thread)
            thread.start()

        output, errors = io.StringIO(), io.StringIO()
        try:
            with patch.object(demo, "HTTPServer", side_effect=server_factory), redirect_stdout(output), redirect_stderr(errors):
                result = demo.receive_code("https://example.invalid/login", "correct-state", timeout=2, opener=opener)
            self.assertEqual(output.getvalue(), "")  # Browser instructions belong only on stderr.
            return result, statuses, output.getvalue() + errors.getvalue()
        finally:
            for thread in threads:
                thread.join(timeout=3)
            self.assertEqual(thread_errors, [])

    def test_stale_callback_and_wrong_paths_do_not_end_login_or_log_codes(self):
        result, statuses, output = self.run_callback([
            "/favicon.ico", "/callback?state=wrong&code=SECRET",
            "/callback?state=%C3%A5&code=SECRET",
            "/callback?state=correct-state&state=duplicate&code=SECRET",
            "/callback?state=correct-state&code=SECRET",
        ])
        self.assertEqual(result, "SECRET")
        self.assertEqual(statuses, [404, 400, 400, 400, 200])
        self.assertNotIn("SECRET", output)

    def test_cancellation_and_missing_code_are_errors(self):
        for query in ("/callback?state=correct-state&error=access_denied",
                      "/callback?state=correct-state", "/callback?state=correct-state&code=a&code=b"):
            with self.subTest(query=query), self.assertRaisesRegex(demo.DemoError, "cancelled|no authorization code"):
                self.run_callback([query])

    def test_timeout_and_port_conflict(self):
        with patch.object(demo, "HTTPServer", side_effect=OSError("address in use")):
            with self.assertRaisesRegex(demo.DemoError, "Cannot bind"):
                demo.receive_code("unused", "state")
        with HTTPServer(("127.0.0.1", 0), demo.BaseHTTPRequestHandler) as server:
            unused_port = server.server_address[1]
        with redirect_stderr(io.StringIO()), self.assertRaisesRegex(demo.DemoError, "timed out"):
            demo.receive_code("unused", "state", port=unused_port, timeout=0.01, opener=lambda _: None)


class FrozenDateTime(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 12, 8, 9, 0, tzinfo=demo.STOCKHOLM).astimezone(tz)


class MainTests(unittest.TestCase):
    def setUp(self):
        self.guardian = Mock()
        self.guardian.token = "synthetic-token"
        self.guardian.profile.return_value = IdentityTests().profile()
        self.guardian.lunch.return_value = demo.parse_lunch([
            {"week": 50, "dayId": 2, "dishes": [{"mealType": "Lunch", "description": "Example lunch"}]}
        ], MONDAY)
        self.children = [Mock(), Mock()]
        for index, child in enumerate(self.children):
            child.assignments.return_value = demo.parse_work([
                {"title": f"Work for student {index}", "endDate": "2026-12-11"}
            ])
            child.exams.return_value = demo.parse_work([
                {"name": f"Test for student {index}", "typeName": "Prov", "endDate": "2026-12-12"}
            ], exams=True)
        self.schedule_data = []
        for index in range(2):
            lessons = demo.parse_lessons([row(f"Subject for student {index}")], MONDAY)
            self.schedule_data.append((lessons, lessons[0], now(), MONDAY, MONDAY + timedelta(days=6)))

    def run_demo(self, argv=None, *, login_error=None, environment=None):
        output, diagnostics = io.StringIO(), io.StringIO()
        with patch.object(demo, "Client", side_effect=[self.guardian, *self.children]) as factory, \
                patch.object(demo, "receive_code", return_value="synthetic-code", side_effect=login_error), \
                patch.object(demo, "fetch_schedule", side_effect=self.schedule_data) as schedules, \
                patch.object(demo, "datetime", FrozenDateTime), \
                patch.dict(demo.os.environ, environment or {"SCHOOLSOFT_TENANT": "nacka"}), \
                redirect_stdout(output), redirect_stderr(diagnostics):
            code = demo.main([] if argv is None else argv)
        result = json.loads(output.getvalue())  # Also rejects extra documents/terminal chatter.
        self.assertNotIn("synthetic-code", output.getvalue())
        self.assertNotIn("synthetic-token", output.getvalue())
        return code, result, factory, schedules

    def test_all_students_all_sections_and_one_shared_lunch(self):
        code, result, factory, schedules = self.run_demo()
        self.assertEqual(code, 0)
        self.assertEqual(factory.call_count, 3)  # Guardian plus one fresh client per student.
        self.assertEqual(result["school"], {"school_id": 30, "school_name": "Example school"})
        self.assertEqual([x["student_id"] for x in result["students"]], [20, 21])
        self.assertEqual([x["student_name"] for x in result["students"]], ["Example Child", "Other"])
        for index, child in enumerate(self.children):
            record = result["students"][index]
            self.assertEqual(record["schedule"]["next_class"]["title"], f"Subject for student {index}")
            self.assertEqual(record["schedule"]["next_class"]["start"], "2026-12-08T09:40:00+01:00")
            self.assertEqual(record["assignments"]["dated"][0]["title"], f"Work for student {index}")
            self.assertEqual(record["announced_tests"]["dated"][0]["title"], f"Test for student {index}")
            self.assertEqual(record["errors"], {})
            self.assertIs(schedules.call_args_list[index].args[0], child)
            child.establish_session.assert_called_once()
            child.assignments.assert_called_once()
            child.exams.assert_called_once()
            child.close.assert_called_once()
        self.guardian.authenticate.assert_called_once()
        self.guardian.lunch.assert_called_once_with(30, MONDAY)
        self.guardian.close.assert_called_once()
        self.assertEqual(result["lunch"]["today"]["dishes"][0]["description"], "Example lunch")
        self.assertEqual(result["errors"], {})

    def test_one_students_failed_session_cannot_leak_anothers_data(self):
        self.children[0].establish_session.side_effect = demo.DemoError("Wrong student session")
        code, result, _, schedules = self.run_demo()
        self.assertEqual(code, 1)
        first, second = result["students"]
        self.assertIsNone(first["schedule"])
        self.assertIsNone(first["assignments"])
        self.assertIsNone(first["announced_tests"])
        self.assertIn("session", first["errors"])
        self.children[0].assignments.assert_not_called()
        self.children[0].exams.assert_not_called()
        self.assertEqual(schedules.call_count, 1)
        self.assertIs(schedules.call_args.args[0], self.children[1])
        self.assertEqual(second["student_id"], 21)
        self.assertEqual(second["assignments"]["dated"][0]["title"], "Work for student 1")
        self.assertIsNotNone(result["lunch"])

    def test_section_errors_do_not_hide_other_students_or_feeds(self):
        self.children[0].assignments.side_effect = demo.DemoError("Assignment grid: HTTP 403")
        self.guardian.lunch.side_effect = demo.DemoError("Weekly lunch: HTTP 500")
        code, result, _, _ = self.run_demo()
        self.assertEqual(code, 1)
        self.assertIsNone(result["students"][0]["assignments"])
        self.assertIn("assignments", result["students"][0]["errors"])
        self.assertIsNotNone(result["students"][0]["announced_tests"])
        self.assertEqual(result["students"][1]["errors"], {})
        self.assertIsNone(result["lunch"])
        self.assertIn("lunch", result["errors"])

    def test_schedule_failure_still_attempts_each_students_work_and_shared_lunch(self):
        self.schedule_data[0] = demo.DemoError("Weekly lessons: HTTP 500")
        code, result, _, _ = self.run_demo()
        self.assertEqual(code, 1)
        self.assertIsNone(result["students"][0]["schedule"])
        self.assertIn("schedule", result["students"][0]["errors"])
        self.assertIsNotNone(result["students"][0]["assignments"])
        self.assertIsNotNone(result["students"][0]["announced_tests"])
        self.assertIsNotNone(result["students"][1]["schedule"])
        self.assertIsNotNone(result["lunch"])

    def test_cancellation_keeps_named_records_and_closes_all_open_clients(self):
        self.children[0].assignments.side_effect = KeyboardInterrupt()
        code, result, factory, _ = self.run_demo()
        self.assertEqual(code, 130)
        self.assertIn("cancelled", result["errors"])
        self.assertEqual([x["student_id"] for x in result["students"]], [20, 21])
        self.assertIsNotNone(result["students"][0]["schedule"])
        self.assertIsNone(result["students"][1]["schedule"])
        self.assertEqual(factory.call_count, 2)
        self.children[0].close.assert_called_once()
        self.guardian.close.assert_called_once()

    def test_empty_success_is_not_a_failed_section(self):
        for child in self.children:
            child.assignments.return_value = []
            child.exams.return_value = []
        self.guardian.lunch.return_value = []
        self.schedule_data = [( [], None, now(), MONDAY, MONDAY + timedelta(days=13))] * 2
        code, result, _, _ = self.run_demo()
        self.assertEqual(code, 0)
        self.assertEqual(result["students"][0]["schedule"]["classes_today"], [])
        self.assertIsNone(result["students"][0]["schedule"]["next_class"])
        self.assertEqual(result["students"][0]["assignments"], {"dated": [], "uncertain": []})
        self.assertEqual(result["lunch"], {"today": None, "week": []})

    def test_login_errors_and_cancellation_still_produce_one_json_document(self):
        for error, expected_code, key in [(demo.DemoError("Login timed out"), 1, "authentication"),
                                          (KeyboardInterrupt(), 130, "cancelled"), (EOFError(), 130, "cancelled")]:
            with self.subTest(error=error):
                code, result, _, _ = self.run_demo(login_error=error)
                self.assertEqual(code, expected_code)
                self.assertIn(key, result["errors"])
                self.assertEqual(result["students"], [])
                self.assertIsNone(result["lunch"])

    def test_invalid_configuration_or_old_arguments_do_not_start_login(self):
        for argv, environment in [(["--lunch"], None), (["--help"], None),
                                  ([], {"SCHOOLSOFT_TENANT": "https://example.invalid"})]:
            with self.subTest(argv=argv, environment=environment):
                code, result, factory, _ = self.run_demo(argv, environment=environment)
                self.assertEqual(code, 2)
                self.assertIn("configuration", result["errors"])
                factory.assert_not_called()

    def test_ambiguous_school_stops_before_personal_reads(self):
        profile = self.guardian.profile.return_value
        profile["children"][1]["schools"].append({"orgId": 31})
        code, result, factory, schedules = self.run_demo()
        self.assertEqual(code, 2)
        self.assertIn("configuration", result["errors"])
        self.assertEqual(result["students"], [])
        self.assertEqual(factory.call_count, 1)
        schedules.assert_not_called()
        self.guardian.lunch.assert_not_called()


class SessionIsolationTests(unittest.TestCase):
    def test_real_clients_have_distinct_cookie_jars_and_are_cleaned_up(self):
        guardian = demo.Client("nacka")
        self.addCleanup(guardian.close)
        guardian.token = "synthetic-token"
        guardian.http.cookies.set("guardian-only", "keep")
        choices = demo.students_from_profile(IdentityTests().profile())
        seen_sessions = []
        seen_tokens = []

        def establish(client, choice):
            self.assertEqual(list(client.http.cookies), [])
            seen_sessions.append(client.http)
            seen_tokens.append(client.token)
            client.http.cookies.set("student-only", str(choice.child_id))

        def lessons(client, monday):
            student = client.http.cookies.get("student-only")
            return demo.parse_lessons([row(f"Class-{student}")], monday)

        def assignments(client):
            return demo.parse_work([{"title": f"Work-{client.http.cookies.get('student-only')}", "endDate": "2026-12-11"}])

        def exams(client):
            return demo.parse_work([{"name": f"Test-{client.http.cookies.get('student-only')}", "endDate": "2026-12-12"}], exams=True)

        snapshot = {}
        with patch.object(demo.Client, "establish_session", autospec=True, side_effect=establish), \
                patch.object(demo.Client, "lessons", autospec=True, side_effect=lessons), \
                patch.object(demo.Client, "assignments", autospec=True, side_effect=assignments), \
                patch.object(demo.Client, "exams", autospec=True, side_effect=exams), \
                patch.object(guardian, "lunch", return_value=[]) as lunch, \
                patch.object(demo, "datetime", FrozenDateTime):
            demo.collect_snapshot(guardian, "nacka", choices, snapshot)
        self.assertEqual(len(seen_sessions), 2)
        self.assertIsNot(seen_sessions[0], seen_sessions[1])
        self.assertIsNot(seen_sessions[0], guardian.http)
        self.assertEqual(seen_tokens, ["synthetic-token", "synthetic-token"])
        self.assertEqual([s["schedule"]["next_class"].title for s in snapshot["students"]], ["Class-20", "Class-21"])
        self.assertEqual([s["assignments"]["dated"][0].title for s in snapshot["students"]], ["Work-20", "Work-21"])
        self.assertEqual([s["announced_tests"]["dated"][0].title for s in snapshot["students"]], ["Test-20", "Test-21"])
        self.assertTrue(all(not session.cookies for session in seen_sessions))
        self.assertEqual(guardian.http.cookies.get("guardian-only"), "keep")
        lunch.assert_called_once_with(30, MONDAY)


if __name__ == "__main__":
    unittest.main()
