"""Shared student/school identity and source availability."""

from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN


class SchoolSoftEntity(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, kind, student_id=None):
        super().__init__(coordinator)
        self.kind = kind
        self.student_id = student_id
        self.account_key = coordinator.entry.unique_id
        scope = (
            f"student:{student_id}"
            if student_id is not None
            else f"school:{coordinator.entry.data['org_id']}"
        )
        self._attr_unique_id = f"{self.account_key}:{scope}:{kind}"
        self._attr_translation_key = kind

    @property
    def student(self):
        return self.coordinator.students.get(self.student_id)

    @property
    def device_info(self):
        school_identifier = (
            DOMAIN,
            f"{self.account_key}:school:{self.coordinator.entry.data['org_id']}",
        )
        if self.student_id is None:
            return DeviceInfo(
                identifiers={school_identifier},
                name=self.coordinator.school_name,
                entry_type=DeviceEntryType.SERVICE,
            )
        school = dr.async_get(self.coordinator.hass).async_get_device(
            identifiers={school_identifier}
        )
        return DeviceInfo(
            identifiers={(DOMAIN, f"{self.account_key}:student:{self.student_id}")},
            name=self.student.choice.child_name,
            via_device_id=school.id if school else None,
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def available(self):
        if not self.coordinator.last_update_success:
            return False
        if self.student_id is None:
            return (
                self.coordinator.lunch_updated is not None
                and "lunch" not in self.coordinator.errors
            )
        student = self.student
        source = "assignments" if self.kind in ("next_work_date", "assignments") else "schedule"
        return bool(
            student
            and student.active
            and source in student.updated
            and source not in student.errors
        )
