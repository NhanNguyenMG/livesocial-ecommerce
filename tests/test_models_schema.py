"""Schema verification tests ensuring all 21 tables and 8 indexes exist in PostgreSQL."""

from sqlalchemy import inspect

from tests.conftest import test_engine

EXPECTED_TABLES = {
    "users",
    "addresses",
    "brands",
    "warranty_policies",
    "products",
    "product_images",
    "product_reviews",
    "carts",
    "cart_items",
    "coupons",
    "orders",
    "order_items",
    "payments",
    "live_sessions",
    "live_session_products",
    "live_comments",
    "live_metrics_per_minute",
    "live_reminders",
    "referral_clicks",
    "event_logs",
    "security_audit_logs",
}

EXPECTED_INDEXES = {
    "products": {"ix_products_category_status"},
    "orders": {
        "ix_orders_created_source_status",
        "ix_orders_shipping_province",
        "ix_orders_utm_source",
    },
    "event_logs": {"ix_event_logs_type_created", "ix_event_logs_utm_source"},
    "live_metrics_per_minute": {"ix_live_metrics_session_minute"},
    "security_audit_logs": {"ix_security_audit_category_created"},
}


def test_all_21_tables_exist_in_postgres() -> None:
    """Verify Alembic migration created all 21 required PostgreSQL tables."""
    inspector = inspect(test_engine)
    existing = set(inspector.get_table_names())
    missing = EXPECTED_TABLES - existing
    assert not missing, f"Missing tables: {sorted(missing)}"
    assert len(EXPECTED_TABLES) == 21


def test_all_8_performance_indexes_exist() -> None:
    """Verify all 8 performance indexes from SPEC.md Section 3.2 exist."""
    inspector = inspect(test_engine)
    for table_name, expected_idx_names in EXPECTED_INDEXES.items():
        actual_idx_names = {idx["name"] for idx in inspector.get_indexes(table_name)}
        missing = expected_idx_names - actual_idx_names
        assert not missing, f"Table {table_name} missing indexes: {sorted(missing)}"
