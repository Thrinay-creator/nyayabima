import io
import os
from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ["DATABASE_URL"] = "sqlite:///./test_nyayabima.db"
os.environ["STORAGE_BACKEND"] = "local"
os.environ["PRIVATE_STORAGE_DIR"] = str(BACKEND_DIR / "test_storage")
os.environ["RATE_LIMIT_PER_MINUTE"] = "1000"

from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def setup_test_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    db_file = Path("test_nyayabima.db")
    if db_file.exists():
        db_file.unlink()


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


def make_sample_pdf(lines: list[str]) -> bytes:
    """Generate a valid digital PDF in memory using ReportLab."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 780
    for line in lines:
        c.drawString(50, y, line)
        y -= 18
        if y < 60:
            c.showPage()
            y = 780
    c.save()
    return buf.getvalue()
