import fakeredis
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app import db as dbm
from app.main import create_app
from app.rag import InMemoryVectorStore


@pytest.fixture()
def redis():
    r = fakeredis.FakeRedis(decode_responses=True)
    yield r
    r.flushall()


@pytest.fixture()
def client(redis, monkeypatch):
    eng = dbm.make_engine("sqlite://")
    monkeypatch.setattr(dbm, "engine", eng)
    monkeypatch.setattr(dbm, "SessionLocal", sessionmaker(bind=eng, expire_on_commit=False))
    dbm.init_db(eng)
    app = create_app(redis=redis, store=InMemoryVectorStore())
    with TestClient(app) as c:
        yield c


def _signup(client, email, tenant="acme", password="supersecret1"):
    client.post("/v1/auth/register", json={"email": email, "password": password, "tenant_id": tenant})
    tok = client.post("/v1/auth/token", data={"username": email, "password": password}).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


@pytest.fixture()
def signup(client):
    return lambda email, tenant="acme": _signup(client, email, tenant)
