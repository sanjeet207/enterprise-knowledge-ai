from app.routers import auth
from app.services.ratelimit import SlidingWindow


def test_one_address_is_throttled_and_another_is_not(monkeypatch):
    limiter = SlidingWindow(3)
    monkeypatch.setattr(auth, "login_limiter", limiter)
    assert [auth.login_limiter.allow("1.2.3.4") for _ in range(4)] == [True, True, True, False]
    assert auth.login_limiter.allow("5.6.7.8")
