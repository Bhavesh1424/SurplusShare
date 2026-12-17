from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))


def now_ist():
    """Return current Asia/Kolkata wall-clock time as naive datetime for MySQL DATETIME."""
    return datetime.now(IST).replace(tzinfo=None, microsecond=0)


def parse_local_datetime(raw_value):
    """Parse HTML datetime-local string ('YYYY-MM-DDTHH:MM' or with seconds) into naive datetime."""
    if not raw_value:
        return None
    text = raw_value.strip()
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def to_ist_iso(dt):
    """Format a naive IST datetime into an explicit +05:30 ISO-8601 string for browser timers."""
    if dt is None:
        return ""
    if isinstance(dt, str):
        parsed = parse_local_datetime(dt)
        if parsed is None:
            return dt
        dt = parsed
    return dt.strftime("%Y-%m-%dT%H:%M:%S+05:30")


def to_input_value(dt):
    """Format a naive datetime for HTML <input type='datetime-local'>."""
    if dt is None:
        return ""
    if isinstance(dt, str):
        parsed = parse_local_datetime(dt)
        if parsed is None:
            return ""
        dt = parsed
    return dt.strftime("%Y-%m-%dT%H:%M")
