"""Report presentation helpers: PDF chart time axis and the 'Generated' timestamp."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from app.services.report_pdf import _time_ticks
from app.services.reports import Report, format_generated


def _report(tz: str) -> Report:
    return Report(report_type="temperature", title="T", generated_at=datetime(2026, 3, 1, 12, 0, 5, tzinfo=UTC),
                  generated_by="qa", timezone=tz, filters={}, columns=[], rows=[], summary=[], notes=[])


def test_generated_shows_utc_once_for_utc_reports() -> None:
    assert format_generated(_report("UTC")) == "2026-03-01 12:00:05 (UTC)"


def test_generated_adds_utc_for_other_timezones() -> None:
    assert format_generated(_report("Asia/Kolkata")) == "2026-03-01 17:30:05 (Asia/Kolkata); 2026-03-01T12:00:05Z UTC"


def test_ticks_for_a_day_are_clock_hours_in_local_time() -> None:
    tz = ZoneInfo("Asia/Kolkata")  # UTC+05:30: ticks must land on local hour boundaries
    start = datetime(2026, 3, 1, 6, 10, tzinfo=UTC)
    ticks, fmt = _time_ticks(start.timestamp(), (start + timedelta(hours=24)).timestamp(), tz)
    assert fmt == "%H:%M" and 4 <= len(ticks) <= 9
    local = [datetime.fromtimestamp(t, tz) for t in ticks]
    assert all(t.minute == 0 and t.second == 0 for t in local)
    assert all(start.timestamp() <= t <= start.timestamp() + 86400 for t in ticks)


def test_ticks_for_short_and_long_periods() -> None:
    tz = ZoneInfo("UTC")
    start = datetime(2026, 3, 1, 18, 0, 25, tzinfo=UTC).timestamp()
    ticks, fmt = _time_ticks(start, start + 30 * 60, tz)
    assert fmt == "%H:%M" and all(t % 300 == 0 for t in ticks) and 4 <= len(ticks) <= 8
    ticks, fmt = _time_ticks(start, start + 30 * 86400, tz)
    assert fmt == "%Y-%m-%d" and all(t % 86400 == 0 for t in ticks) and len(ticks) <= 8
    ticks, fmt = _time_ticks(start, start + 90, tz)
    assert fmt == "%H:%M:%S" and all(t % 15 == 0 for t in ticks) and 4 <= len(ticks) <= 8
    ticks, fmt = _time_ticks(start, start + 3 * 86400, tz)
    assert fmt == "%m-%d %H:%M" and len(ticks) <= 8
