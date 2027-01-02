"""Shared pytest fixtures backed by isolated PostgreSQL test database."""

from collections.abc import Generator
import os

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import get_db
from app.main import app

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://postgres:123456@localhost:5432/techlive_test_db",
)

test_engine = create_engine(TEST_DATABASE_URL, pool_pre_ping=True, future=True)
TestSessionLocal = sessionmaker(
    bind=test_engine, autoflush=False, autocommit=False, expire_on_commit=False
)


@pytest.fixture(scope="function")
def db_session() -> Generator[Session, None, None]:
    """Provide a clean PostgreSQL session per test via truncation after each test."""
    session = TestSessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()
        with test_engine.begin() as conn:
            conn.execute(
                text(
                    "TRUNCATE TABLE "
                    "security_audit_logs, event_logs, referral_clicks, live_reminders, "
                    "live_metrics_per_minute, live_comments, live_session_products, live_sessions, "
                    "payments, order_items, orders, coupons, cart_items, carts, "
                    "product_reviews, product_images, products, warranty_policies, brands, "
                    "addresses, users RESTART IDENTITY CASCADE"
                )
            )


@pytest.fixture(scope="function")
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient wired to the isolated test DB session."""

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
