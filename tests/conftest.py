import os
from pathlib import Path
from tempfile import TemporaryDirectory

_test_database_directory = TemporaryDirectory(prefix="trading-backend-tests-")
_test_database_path = Path(_test_database_directory.name, "test.db").as_posix()
os.environ["DATABASE_URL"] = f"sqlite+pysqlite:///{_test_database_path}"

os.environ.setdefault(
    "JWT_SECRET_KEY",
    "test-secret-key-that-is-at-least-32-characters-long",
)


def pytest_sessionfinish(session, exitstatus) -> None:
    from app.core.database import engine

    engine.dispose()
    _test_database_directory.cleanup()
