"""Operational counts only: no family content, identifiers, URLs, or credentials."""


async def async_get_config_entry_diagnostics(hass, entry):
    coordinator = getattr(entry, "runtime_data", None)
    if coordinator is None:
        return {"loaded": False}
    return {
        "loaded": True,
        "student_count": len(coordinator.students),
        "active_students": sum(item.active for item in coordinator.students.values()),
        "lunch_days": len(coordinator.lunch),
        "student_sources_with_errors": sum(
            len(item.errors) for item in coordinator.students.values()
        ),
        "shared_sources_with_errors": len(coordinator.errors),
        "last_update_success": coordinator.last_update_success,
    }
