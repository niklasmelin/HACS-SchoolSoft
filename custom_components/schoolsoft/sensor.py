"""Small native sensor states; never put the entire account snapshot in attributes."""

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.util import dt as dt_util

from .const import SCHOOL_TZ
from .entity import SchoolSoftEntity
from .models import group_work, json_data


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = entry.runtime_data
    added = set()
    async_add_entities(
        [SchoolSoftSensor(coordinator, "lunch_today"), SchoolSoftSensor(coordinator, "lunch_week")]
    )

    def add_students():
        entities = []
        for student_id, data in coordinator.students.items():
            if student_id not in added and data.active:
                added.add(student_id)
                entities.extend(
                    SchoolSoftSensor(coordinator, kind, student_id)
                    for kind in ("next_class", "classes_today", "next_work_date")
                )
        if entities:
            async_add_entities(entities)

    add_students()
    entry.async_on_unload(coordinator.async_add_listener(add_students))


class SchoolSoftSensor(SchoolSoftEntity, SensorEntity):
    def __init__(self, coordinator, kind, student_id=None):
        super().__init__(coordinator, kind, student_id)
        if kind == "next_class":
            self._attr_device_class = SensorDeviceClass.TIMESTAMP
        elif kind == "next_work_date":
            self._attr_device_class = SensorDeviceClass.DATE

    def _next_class(self):
        now = dt_util.utcnow()
        return next(
            (item for item in self.student.lessons if item.start.timestamp() > now.timestamp()),
            None,
        )

    def _next_work(self):
        today = dt_util.utcnow().astimezone(SCHOOL_TZ).date()
        items = group_work(self.student.assignments, today)["dated"]
        return min(items, key=lambda item: item.end or item.start, default=None)

    def _today_lunch(self):
        today = dt_util.utcnow().astimezone(SCHOOL_TZ).date()
        return next((day for day in self.coordinator.lunch if day["date"] == today), None)

    @property
    def native_value(self):
        today = dt_util.utcnow().astimezone(SCHOOL_TZ).date()
        if self.kind == "lunch_today":
            day = self._today_lunch()
            return (
                " / ".join(dish["description"] for dish in day["dishes"])[:255]
                if day and day["dishes"]
                else None
            )
        if self.kind == "lunch_week":
            monday = self.coordinator.lunch_monday
            return (
                f"{monday.isocalendar().year}-W{monday.isocalendar().week:02d}" if monday else None
            )
        if self.kind == "classes_today":
            return sum(item.start.date() == today for item in self.student.lessons)
        if self.kind == "next_work_date":
            item = self._next_work()
            return (item.end or item.start) if item else None
        item = self._next_class()
        return item.start if item else None

    @property
    def extra_state_attributes(self):
        if self.kind == "lunch_today":
            day = self._today_lunch()
            return json_data(day) if day else {}
        if self.kind == "lunch_week":
            return {"menu": json_data(self.coordinator.lunch)}
        if self.kind == "next_work_date":
            item = self._next_work()
            return (
                {**json_data(item), "date_semantics": "source_end_or_start_not_confirmed_deadline"}
                if item
                else {}
            )
        if self.kind == "next_class":
            item = self._next_class()
            return json_data(item) if item else {}
        return {}
