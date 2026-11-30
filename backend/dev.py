import fakeredis, uvicorn
from app.main import create_app

app = create_app(redis=fakeredis.FakeRedis(decode_responses=True))
uvicorn.run(app, host="127.0.0.1", port=8000)
