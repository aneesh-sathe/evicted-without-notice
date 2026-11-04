from datetime import UTC, datetime, timedelta

from evn.infra.colab import remote_exit_code, stop_when_idle

START = datetime(2026, 11, 4, 12, 0, tzinfo=UTC)


class FakeRuntime:
    """Busy for the first `busy_polls` probes, then idle; the clock advances one minute a poll."""

    def __init__(self, busy_polls: int) -> None:
        self.busy_polls = busy_polls
        self.polls = 0
        self.stopped = 0
        self.log: list[str] = []

    def probe(self) -> bool:
        self.polls += 1
        return self.polls <= self.busy_polls

    def now(self) -> datetime:
        return START + timedelta(minutes=self.polls)

    def stop(self) -> None:
        self.stopped += 1


def run(runtime: FakeRuntime, idle_minutes: int) -> None:
    stop_when_idle(
        session="evn-dev",
        idle_after=timedelta(minutes=idle_minutes),
        probe=runtime.probe,
        stop=runtime.stop,
        now=runtime.now,
        sleep=lambda: None,
        log=runtime.log.append,
    )


def test_idle_runtime_is_stopped_once_after_the_window() -> None:
    runtime = FakeRuntime(busy_polls=3)

    run(runtime, idle_minutes=5)

    assert runtime.stopped == 1
    assert runtime.polls == 3 + 6
    assert runtime.log[-1] == "evn-colab: session evn-dev idle for 0:05:00; stopping it"


def test_remote_exit_code_is_read_from_the_marker_line() -> None:
    output = "Resolved 120 packages\nEVN_EXIT=3\n"

    assert remote_exit_code(output) == 3


def test_missing_marker_counts_as_failure() -> None:
    assert remote_exit_code("Traceback (most recent call last):\n") == 1
