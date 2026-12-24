"""A made-up calendar. While a day of a world is played, whatever the memory saves is dated on
that day, so that the dates the assistant sees agree with the day it is told it is.

Only the date is changed. The time of day stays the real one, so that the order of things holds.
"""
import threading
from contextlib import contextmanager
from datetime import datetime, timezone

import agent_memory.store
import leanagent.memories

_playing = threading.local()


def _moved(real):
    day = getattr(_playing, "day", None)
    return real if day is None else real.replace(year=day.year, month=day.month, day=day.day)


class _Datetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return _moved(super().now(tz))


def _now():
    return _moved(datetime.now(timezone.utc)).isoformat(timespec="seconds")


@contextmanager
def on(day):
    """Everything this thread saves in here is dated `day`."""
    agent_memory.store._now, leanagent.memories.datetime = _now, _Datetime
    before, _playing.day = getattr(_playing, "day", None), day
    try:
        yield
    finally:
        _playing.day = before
