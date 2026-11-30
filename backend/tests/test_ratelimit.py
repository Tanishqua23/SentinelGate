import fakeredis
from app.ratelimit import SlidingWindowLimiter


def test_allows_up_to_limit_then_blocks():
    lim = SlidingWindowLimiter(fakeredis.FakeRedis(), limit=3, window_seconds=10)
    results = [lim.check("t1", now=100.0 + i) for i in range(4)]
    assert [r.allowed for r in results] == [True, True, True, False]
    assert results[2].remaining == 0
    assert results[3].retry_after >= 1


def test_window_slides():
    lim = SlidingWindowLimiter(fakeredis.FakeRedis(), limit=2, window_seconds=10)
    assert lim.check("t", now=100).allowed
    assert lim.check("t", now=105).allowed
    assert not lim.check("t", now=106).allowed
    assert lim.check("t", now=111).allowed  # first hit (t=100) has aged out


def test_rejected_requests_do_not_consume_quota():
    lim = SlidingWindowLimiter(fakeredis.FakeRedis(), limit=1, window_seconds=10)
    assert lim.check("t", now=100).allowed
    for i in range(5):
        assert not lim.check("t", now=101 + i).allowed
    assert lim.check("t", now=111).allowed


def test_tenants_are_isolated():
    lim = SlidingWindowLimiter(fakeredis.FakeRedis(), limit=1, window_seconds=10)
    assert lim.check("a", now=100).allowed
    assert not lim.check("a", now=101).allowed
    assert lim.check("b", now=101).allowed


def test_api_returns_429_with_retry_after(client, signup, monkeypatch):
    h = signup("a@acme.io")
    client.app.state.limiter.limit = 2
    codes = [client.post("/v1/chat", json={"prompt": f"hello {i}"}, headers=h).status_code for i in range(3)]
    assert codes == [200, 200, 429]
    r = client.post("/v1/chat", json={"prompt": "again"}, headers=h)
    assert r.status_code == 429 and "retry-after" in r.headers
    assert client.app.state.metrics.summary()["rate_limited"] >= 1
