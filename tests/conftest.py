"""Test environment: keep tests off the live LINE credentials and database."""

import os

os.environ["LINE_CHANNEL_SECRET"] = "testsecret"
os.environ.setdefault("LINE_CHANNEL_ACCESS_TOKEN", "testtoken")
os.environ["DB_PATH"] = "data/test_e2e.db"
