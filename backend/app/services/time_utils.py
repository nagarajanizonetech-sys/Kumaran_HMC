from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def ist_day_bounds_utc(day: date) -> tuple[datetime, datetime]:
    start_ist = datetime.combine(day, time.min, tzinfo=IST)
    end_ist = datetime.combine(day, time.max, tzinfo=IST)
    return start_ist.astimezone(UTC), end_ist.astimezone(UTC)


def today_ist() -> date:
    return datetime.now(IST).date()


def parse_ist_date(value: str) -> date:
    return date.fromisoformat(value[:10])
