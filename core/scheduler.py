# ============================================================
# core/scheduler.py — Time Parsing & Sleep Utilities
# ============================================================
# Shared helpers for anything that needs to wait until a
# specific time of day (the alarm, reminders, etc.).
#
# Functions:
#   parse_time_string("07:00")         → (7, 0)
#   next_daily_occurrence(now, "07:00") → datetime for next 07:00
#   sleep_until(target_datetime)        → blocks until that moment
# ============================================================
from __future__ import annotations

import time                        # for time.sleep()
from datetime import datetime, timedelta  # date/time math


def parse_time_string(value: str) -> tuple[int, int]:
    """
    Convert a "HH:MM" string into an (hour, minute) tuple.

    Parameters
    ----------
    value : str
        A 24-hour time string like "07:00" or "22:30".

    Returns
    -------
    tuple[int, int]
        (hour, minute) — e.g. (7, 0) or (22, 30).

    Raises
    ------
    ValueError
        If the string is not valid "HH:MM" 24-hour format.

    Example
    -------
    >>> parse_time_string("07:00")
    (7, 0)
    """
    try:
        # Split "07:00" on the colon → ["07", "00"]
        hour_text, minute_text = value.split(":", maxsplit=1)
        hour: int = int(hour_text)      # "07" → 7
        minute: int = int(minute_text)  # "00" → 0
    except ValueError as error:
        raise ValueError("Time must be in HH:MM 24-hour format.") from error

    # Validate ranges (0–23 for hours, 0–59 for minutes)
    if hour not in range(24) or minute not in range(60):
        raise ValueError("Time must be a valid 24-hour clock value.")

    return hour, minute


def next_daily_occurrence(now: datetime, time_string: str) -> datetime:
    """
    Calculate the next datetime that matches a given HH:MM time.

    If the time hasn't happened yet today, returns today at that time.
    If it already passed today, returns tomorrow at that time.

    Parameters
    ----------
    now : datetime
        The current date and time.
    time_string : str
        Target time in "HH:MM" format (e.g. "07:00").

    Returns
    -------
    datetime
        The next future occurrence of that time.

    Example
    -------
    >>> # If it's currently 06:00 on March 24
    >>> next_daily_occurrence(now, "07:00")
    datetime(2026, 3, 24, 7, 0, 0)  # today at 7am
    >>> # If it's currently 08:00 on March 24
    >>> next_daily_occurrence(now, "07:00")
    datetime(2026, 3, 25, 7, 0, 0)  # tomorrow at 7am
    """
    # Parse the target hour and minute
    hour, minute = parse_time_string(time_string)

    # Build a datetime for today at the target time
    scheduled: datetime = now.replace(
        hour=hour, minute=minute, second=0, microsecond=0,
    )

    # If that time already passed today, push it to tomorrow
    if scheduled <= now:
        scheduled += timedelta(days=1)

    return scheduled


def sleep_until(target: datetime, check_interval: float = 30.0) -> None:
    """
    Block (sleep) until the target datetime is reached.

    Instead of one giant sleep() call, this wakes up every
    `check_interval` seconds to re-check the clock.  This
    handles system clock changes and avoids sleeping too long.

    Parameters
    ----------
    target : datetime
        The moment to wait for.
    check_interval : float
        Maximum seconds to sleep between clock checks (default 30).

    Returns
    -------
    None
        Returns as soon as datetime.now() >= target.
    """
    while True:
        # How many seconds remain until the target?
        remaining: float = (target - datetime.now()).total_seconds()

        # If time's up (or past), stop waiting
        if remaining <= 0:
            return

        # Sleep the smaller of: time remaining vs check_interval.
        # This way we never overshoot by more than check_interval seconds.
        time.sleep(min(remaining, check_interval))
