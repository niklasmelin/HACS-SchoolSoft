"""SchoolSoft integration constants."""

from datetime import timedelta
from zoneinfo import ZoneInfo

DOMAIN = "schoolsoft"
VERSION = "0.1.4"
CALLBACK_PATH = "/api/schoolsoft/callback"
SCHOOL_TZ = ZoneInfo("Europe/Stockholm")
HTTP_TIMEOUT = 20
FLOW_TIMEOUT = 300
UPDATE_INTERVAL = timedelta(minutes=10)
WORK_INTERVAL = timedelta(minutes=20)
LUNCH_INTERVAL = timedelta(hours=6)
PROFILE_INTERVAL = timedelta(days=1)
MAX_CALENDAR_DAYS = 62
PLATFORMS = ["sensor", "calendar"]
