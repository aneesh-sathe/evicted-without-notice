from datetime import UTC, datetime, timedelta

from evn.infra.idle import IdleWatch

START = datetime(2026, 11, 4, 12, 0, tzinfo=UTC)


def minutes(n: float) -> datetime:
    return START + timedelta(minutes=n)


def test_stops_once_idle_for_the_configured_window() -> None:
    watch = IdleWatch(idle_after=timedelta(minutes=10))

    assert not watch.should_stop(minutes(0), busy=False)
    assert not watch.should_stop(minutes(9), busy=False)
    assert watch.should_stop(minutes(10), busy=False)


def test_busy_sample_restarts_the_idle_clock() -> None:
    watch = IdleWatch(idle_after=timedelta(minutes=10))

    watch.should_stop(minutes(0), busy=False)
    watch.should_stop(minutes(8), busy=True)

    assert not watch.should_stop(minutes(15), busy=False)
    assert watch.should_stop(minutes(25), busy=False)


def test_reports_how_long_the_runtime_has_been_idle() -> None:
    watch = IdleWatch(idle_after=timedelta(minutes=10))

    watch.should_stop(minutes(0), busy=False)
    watch.should_stop(minutes(4), busy=False)

    assert watch.idle_for(minutes(4)) == timedelta(minutes=4)
