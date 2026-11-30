import pytest

from app.adapters.llm.rate_limiter import RateLimiter


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.slept: list[float] = []

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def test_calls_within_limit_do_not_wait() -> None:
    clock = FakeClock()
    limiter = RateLimiter(3, clock=clock.time, sleep=clock.sleep)
    for _ in range(3):
        limiter.acquire()
    assert clock.slept == []


def test_call_over_limit_waits_until_oldest_leaves_the_window() -> None:
    clock = FakeClock()
    limiter = RateLimiter(2, clock=clock.time, sleep=clock.sleep)
    limiter.acquire()
    clock.now += 10
    limiter.acquire()
    limiter.acquire()  # third call in the same minute
    assert clock.slept == [pytest.approx(50.0)]


def test_window_slides() -> None:
    clock = FakeClock()
    limiter = RateLimiter(1, clock=clock.time, sleep=clock.sleep)
    limiter.acquire()
    clock.now += 61
    limiter.acquire()
    assert clock.slept == []


@pytest.mark.parametrize("bad", [0, -5])
def test_non_positive_limit_is_rejected(bad: int) -> None:
    with pytest.raises(ValueError):
        RateLimiter(bad)
