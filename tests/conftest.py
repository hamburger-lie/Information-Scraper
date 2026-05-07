import os

os.environ["DATABASE_URL"] = "sqlite:///./test.db"
os.environ["SCRAPFLY_FETCH_VIDEO_META"] = "true"

from app.core.database import Base, engine


def pytest_runtest_setup():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
