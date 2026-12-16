"""Pure parsing and selection; examples/fixtures must contain synthetic data only."""

import hashlib
import re
from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import date, datetime, timedelta

from .const import SCHOOL_TZ
from .errors import SchemaError, SchoolMembershipRevoked, SchoolSelectionRequired


def text(value):
    if not isinstance(value, str):
        return ""
    return " ".join("".join(c for c in value if c.isprintable() or c.isspace()).split())


def integer(value):
    if type(value) is not int:
        raise SchemaError("Expected an integer identifier")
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
    uid: str = ""


@dataclass(frozen=True)
class WorkItem:
    title: str
    kind: str
    start: date | None
    end: date | None
    subject: str = ""
    teacher: str = ""
    status: str = ""
    uid: str = ""


@dataclass
class StudentData:
    choice: Choice
    lessons: list[Lesson] = field(default_factory=list)
    assignments: list[WorkItem] = field(default_factory=list)
    exams: list[WorkItem] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)
    updated: dict[str, datetime] = field(default_factory=dict)
    searched_from: date | None = None
    searched_to: date | None = None
    active: bool = True


def parse_profile(data, org_id=None):
    if not isinstance(data, dict) or not isinstance(data.get("children"), list):
        raise SchemaError("Invalid guardian profile")
    user_id = integer(data.get("userId"))
    students = {}
    school_names = {}
    for child in data["children"]:
        if not isinstance(child, dict) or not isinstance(child.get("schools"), list):
            raise SchemaError("Invalid child/school memberships")
        child_id = integer(child.get("studentId"))
        memberships = students.setdefault(child_id, {})
        for school in child["schools"]:
            if not isinstance(school, dict):
                raise SchemaError("Invalid school membership")
            school_id = integer(school.get("orgId"))
            name = text(f"{text(child.get('firstName'))} {text(child.get('lastName'))}")
            school_names[school_id] = text(school.get("name")) or "SchoolSoft school"
            memberships[school_id] = Choice(
                user_id, child_id, school_id, name or "Unnamed student", school_names[school_id]
            )
    if not students:
        if org_id is not None:
            raise SchoolMembershipRevoked("No authorized students at the configured school")
        raise SchemaError("No authorized students")
    common = set.intersection(*(set(schools) for schools in students.values()))
    if not common:
        if org_id is not None:
            raise SchoolMembershipRevoked("The configured school is no longer shared")
        raise SchemaError("The students have no common school")
    if org_id is None:
        if len(common) != 1:
            raise SchoolSelectionRequired({str(key): school_names[key] for key in sorted(common)})
        org_id = next(iter(common))
    if org_id not in common:
        raise SchoolMembershipRevoked("The configured school is no longer shared")
    return [memberships[org_id] for memberships in students.values()]


def parse_time(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?", value
    ):
        raise SchemaError("Unsupported date-time")
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            first = parsed.replace(tzinfo=SCHOOL_TZ, fold=0)
            if first.utcoffset() != parsed.replace(tzinfo=SCHOOL_TZ, fold=1).utcoffset():
                raise SchemaError("Ambiguous or nonexistent Stockholm time")
            parsed = first
        return parsed.astimezone(SCHOOL_TZ)
    except ValueError:
        raise SchemaError("Invalid date-time") from None


def parse_date(value):
    if value is None or value == "":
        return None
    try:
        if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return date.fromisoformat(value)
        return parse_time(value).date()
    except ValueError:
        raise SchemaError("Invalid date") from None


def uid(row, title, start, key):
    identity = row.get(key)
    if type(identity) not in (str, int):
        identity = hashlib.sha256(f"{title}|{start}".encode()).hexdigest()[:20]
    return f"{identity}@{start}"


def parse_lessons(data, monday):
    if not isinstance(data, list):
        raise SchemaError("Lessons must be an array")
    result = []
    for row in data:
        if not isinstance(row, dict) or not text(row.get("name")):
            raise SchemaError("Lesson title missing")
        start, end = parse_time(row.get("startDate")), parse_time(row.get("endDate"))
        if not monday <= start.date() < monday + timedelta(days=7):
            raise SchemaError("Lesson dates do not match requested week/year")
        if end.timestamp() <= start.timestamp():
            raise SchemaError("Lesson end precedes start")
        for key in ("room", "teacher", "description"):
            if row.get(key) is not None and not isinstance(row[key], str):
                raise SchemaError("Unsupported lesson text field")
        flags = []
        for key in ("status", "category", "cancelled", "canceled", "isCancelled", "isCanceled"):
            if key in row:
                if row[key] is not None and type(row[key]) not in (str, bool, int):
                    raise SchemaError("Unsupported lesson status")
                flags.append(f"{key}={text(str(row[key]))}")
        # Only explicit boolean cancellation fields are understood; numeric status is opaque.
        if any(
            row.get(key) is True for key in ("cancelled", "canceled", "isCancelled", "isCanceled")
        ):
            continue
        title = text(row["name"])
        result.append(
            Lesson(
                title,
                start,
                end,
                text(row.get("room")),
                text(row.get("teacher")),
                text(row.get("description")),
                ", ".join(flags),
                uid(row, title, start, "eventId"),
            )
        )
    return sorted(result, key=lambda item: item.start.timestamp())


def parse_work(data, exams=False):
    if not isinstance(data, list):
        raise SchemaError("Work must be an array")
    result = []
    for row in data:
        if not isinstance(row, dict) or not text(row.get("name" if exams else "title")):
            raise SchemaError("Work title missing")
        title = text(row["name" if exams else "title"])
        start, end = parse_date(row.get("startDate")), parse_date(row.get("endDate"))
        if start and end and end < start:
            raise SchemaError("Work end precedes start")
        kind = row.get("typeName" if exams else "assignmentType")
        if kind is not None and type(kind) not in (str, int):
            raise SchemaError("Unsupported work type")
        subjects = row.get("subjects")
        if subjects is None:
            subject = ""
        elif isinstance(subjects, str):
            subject = text(subjects)
        elif isinstance(subjects, list) and all(
            isinstance(s, dict) and isinstance(s.get("name"), str) for s in subjects
        ):
            subject = ", ".join(text(s["name"]) for s in subjects)
        else:
            raise SchemaError("Unsupported subject format")
        for key in ("teacher", "status", "submissionStatus"):
            if row.get(key) is not None and not isinstance(row[key], str):
                raise SchemaError("Unsupported work text field")
        status = "; ".join(
            text(row.get(key)) for key in ("status", "submissionStatus") if text(row.get(key))
        )
        result.append(
            WorkItem(
                title,
                text(str(kind)) if kind is not None else "",
                start,
                end,
                subject,
                text(row.get("teacher")),
                status,
                uid(row, title, start or end, "entityId" if exams else "assignmentId"),
            )
        )
    return sorted(result, key=lambda item: (item.end or item.start or date.max, item.title))


def group_work(items, today):
    dated, uncertain = [], []
    for item in items:
        if item.end is not None:
            if item.end >= today:
                dated.append(item)
        elif item.start is not None and item.start >= today:
            dated.append(item)
        else:
            uncertain.append(item)
    return {"dated": dated, "uncertain": uncertain}


def parse_lunch(data, monday):
    if not isinstance(data, list):
        raise SchemaError("Lunch must be an array")
    days = {}
    for row in data:
        if not isinstance(row, dict):
            raise SchemaError("Unsupported lunch day")
        week, day_id = integer(row.get("week")), integer(row.get("dayId"))
        if week != monday.isocalendar().week or not 1 <= day_id <= 7:
            raise SchemaError("Lunch week or weekday mismatch")
        if not isinstance(row.get("dishes"), list):
            raise SchemaError("Lunch dishes missing")
        target = days.setdefault(monday + timedelta(days=day_id - 1), [])
        for dish in row["dishes"]:
            if not isinstance(dish, dict) or not isinstance(dish.get("description"), str):
                raise SchemaError("Unsupported lunch dish")
            kind = dish.get("mealType")
            if kind is not None and type(kind) not in (str, int, float):
                raise SchemaError("Unsupported meal type")
            target.append(
                {
                    "meal_type": text(str(kind)) if kind is not None else "",
                    "description": text(dish["description"]),
                }
            )
    return [{"date": day, "dishes": dishes} for day, dishes in sorted(days.items())]


def json_data(value):
    """Convert typed data to JSON-compatible values without serializing runtime/auth objects."""
    if is_dataclass(value):
        return json_data(asdict(value))
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: json_data(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_data(item) for item in value]
    return value
