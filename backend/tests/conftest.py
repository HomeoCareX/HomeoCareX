import os
import tempfile

# Point the app at a throwaway SQLite DB before any app module is imported, and
# keep the background cron out of the tests (jobs are driven explicitly).
os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(tempfile.mkdtemp(), 'test.db')}"
os.environ["SCHEDULER_ENABLED"] = "false"
# The suite must never reach the network. Without a key the AI layer returns its
# labelled mock output, which is exactly the offline path we want to exercise.
os.environ["GROQ_API_KEY"] = ""

import pytest
from fastapi.testclient import TestClient

from app.ratelimit import RateLimiter
RateLimiter.check = lambda self, request: None



@pytest.fixture()
def client():
    # A fresh schema per test: the engine is bound at import time, so isolation
    # comes from dropping and recreating rather than from a new DB file. Tests
    # reuse the same phone numbers, which are only unique *per clinic* — without
    # this, the second test's clinic would collide with the first test's.
    from app.database import Base, engine
    from app.main import app
    from app.ratelimit import reset_all

    reset_all()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as c:
        yield c

