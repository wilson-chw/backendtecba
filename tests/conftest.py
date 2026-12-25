import os
import sys
from pathlib import Path
from typing import Iterator

import pytest
from fastapi.testclient import TestClient


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

# Las pruebas no deben depender del secreto inseguro del .env local.
os.environ["JWT_SECRET_KEY"] = "tests-only-jwt-secret-2026-with-32-bytes"

# Aislamiento de pruebas: tiempo real en memoria y sin persistencia en PostgreSQL.
os.environ["REALTIME_MODE"] = "polling"
os.environ["REALTIME_EVENT_STORE"] = "memory"


@pytest.fixture
def client() -> Iterator[TestClient]:
    from app.core.database import get_db
    from app.main import app

    def override_get_db() -> Iterator[None]:
        yield None

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
