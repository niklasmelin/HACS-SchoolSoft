"""Read-only student calendars with explicit source-date semantics."""

from datetime import datetime, time, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from .const import MAX_CALENDAR_DAYS, SCHOOL_TZ
from .entity import SchoolSoftEntity


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = entry.runtime_data
    added = set()

    def add_students():
        entities = []
        for student_id, data in coordinator.students.items():
            if student_id not in added and data.active:
                added.add(student_id)
                entities.extend(
                    SchoolSoftCalendar(coordinator, kind, student_id)
                    for kind in ("classes", "assignments")
                )
        if entities:
            async_add_entities(entities)

    add_students()
    entry.async_on_unload(coordinator.async_add_listener(add_students))


class SchoolSoftCalendar(SchoolSoftEntity, CalendarEntity):
    def _lesson_event(self, item):
        return CalendarEvent(
            start=item.start,
            end=item.end,
            summary=item.title,
            location=item.room or None,
            description="\n".join(
                part
                for part in (
                    item.description,
                    item.teacher,
                    item.source_status,
                    "Source schedule entry; numeric status/break semantics are not inferred.",
                )
                if part
            ),
            uid=f"{self.unique_id}:{item.uid}",
        )

    def _work_events(self):
        events = []
        for item in self.student.assignments:
            start = item.start or item.end
            end = item.end or item.start
            if start is None:
                continue
            events.append(
                CalendarEvent(
                    start=start,
                    end=end + timedelta(days=1),
                    summary=f"{item.kind}: {item.title}" if item.kind else item.title,
                    description="\n".join(
                        part
                        for part in (
                            item.subject,
                            item.teacher,
                            item.status,
                            "Source assignment date range, not a confirmed test date or deadline.",
                        )
                        if part
                    ),
                    uid=f"{self.unique_id}:{item.uid}",
                )
            )
        return sorted(events, key=lambda item: item.start)

    @property
    def event(self):
        now = dt_util.utcnow()
        if self.kind == "classes":
            events = [self._lesson_event(item) for item in self.student.lessons]
            return next((item for item in events if item.end > now), None)
        today = now.astimezone(SCHOOL_TZ).date()
        return next((item for item in self._work_events() if item.end > today), None)

    async def async_get_events(self, hass, start_date, end_date):
        if end_date <= start_date or end_date - start_date > timedelta(days=MAX_CALENDAR_DAYS):
            raise HomeAssistantError(
                "SchoolSoft calendar ranges must be positive and at most 62 days"
            )
        if not self.available:
            raise HomeAssistantError("SchoolSoft calendar source is unavailable")
        if self.kind == "classes":
            lessons = await self.coordinator.async_calendar_lessons(
                self.student_id, start_date, end_date
            )
            return [self._lesson_event(item) for item in lessons]
        return [
            item
            for item in self._work_events()
            if datetime.combine(item.start, time(), tzinfo=SCHOOL_TZ) < end_date
            and datetime.combine(item.end, time(), tzinfo=SCHOOL_TZ) > start_date
        ]
