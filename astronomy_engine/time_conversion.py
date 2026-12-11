"""Local civil time -> UTC -> Julian Day (UT).

Historical time zone offsets come from the IANA database (stdlib ``zoneinfo``
plus the ``tzdata`` package on Windows).

A local wall-clock time can be invalid in two ways around an offset change:
it may not exist (clock jumped forward) or it may occur twice (clock set
back). Neither is resolved silently: a nonexistent time is rejected, and an
ambiguous time needs ``fold`` (0 = first occurrence, 1 = second).
"""
from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import swisseph as swe


class TimeConversionError(ValueError):
    def __init__(self, message: str, code: str = "invalid_time") -> None:
        super().__init__(message)
        self.code = code


def _zone(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise TimeConversionError(f"Unknown IANA time zone: {tz_name!r}", "unknown_timezone") from exc


def local_to_utc(local_naive: datetime, tz_name: str, fold: int | None = None) -> datetime:
    """Convert a naive local datetime in the IANA zone ``tz_name`` to UTC."""
    if local_naive.tzinfo is not None:
        raise TimeConversionError("local_naive must not carry tzinfo")
    if fold not in (None, 0, 1):
        raise TimeConversionError("fold must be 0, 1 or omitted")
    zone = _zone(tz_name)
    candidates = [local_naive.replace(tzinfo=zone, fold=f) for f in (0, 1)]
    # A candidate is real only if converting to UTC and back gives the same wall-clock time.
    valid = [c for c in candidates
             if c.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None) == local_naive]
    if not valid:
        raise TimeConversionError(
            f"{local_naive.isoformat(sep=' ')} did not exist in {tz_name}: the clock was moved "
            "forward across it", "nonexistent_local_time")
    ambiguous = len(valid) == 2 and valid[0].utcoffset() != valid[1].utcoffset()
    if ambiguous and fold is None:
        raise TimeConversionError(
            f"{local_naive.isoformat(sep=' ')} occurred twice in {tz_name} (clock set back). "
            "Specify fold: 0 for the first occurrence, 1 for the second", "ambiguous_local_time")
    chosen = candidates[fold] if ambiguous else valid[0]
    return chosen.astimezone(timezone.utc)


def local_to_utc_lenient(local_naive: datetime, tz_name: str) -> datetime:
    """Like ``local_to_utc`` but never fails on a skipped or repeated wall-clock time.

    Only for derived reference instants (such as "local midnight" as the start of a
    sunrise search), never for a time a person supplied.
    """
    return local_naive.replace(tzinfo=_zone(tz_name)).astimezone(timezone.utc)


def utc_offset_hours(local_naive: datetime, tz_name: str, fold: int | None = None) -> float:
    """UTC offset (hours) that applied at that local date/time in that zone."""
    utc = local_to_utc(local_naive, tz_name, fold)
    return (local_naive - utc.replace(tzinfo=None)).total_seconds() / 3600.0


def julian_day_ut(utc_dt: datetime) -> float:
    """Julian Day number (UT) for a timezone-aware datetime."""
    if utc_dt.tzinfo is None:
        raise TimeConversionError("utc_dt must be timezone-aware")
    u = utc_dt.astimezone(timezone.utc)
    hour = u.hour + u.minute / 60.0 + (u.second + u.microsecond / 1e6) / 3600.0
    return swe.julday(u.year, u.month, u.day, hour)

