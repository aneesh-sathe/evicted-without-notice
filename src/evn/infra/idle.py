"""Decides when an idle GPU runtime should be stopped."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta


@dataclass
class IdleWatch:
    """Tracks consecutive idle samples; any busy sample restarts the clock."""

    idle_after: timedelta
    _idle_since: datetime | None = field(default=None, init=False)

    def should_stop(self, now: datetime, busy: bool) -> bool:
        if busy:
            self._idle_since = None
            return False
        if self._idle_since is None:
            self._idle_since = now
        return now - self._idle_since >= self.idle_after

    def idle_for(self, now: datetime) -> timedelta:
        return timedelta(0) if self._idle_since is None else now - self._idle_since
