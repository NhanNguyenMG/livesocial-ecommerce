"""TDD tests for authentication, JWT HttpOnly cookie, 5-fail lockout, RBAC, and addresses."""

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import SecurityAuditLog, User


def test_register_hashes_password_and_generates_referral_code(
    client: TestClient, db_session: Session
) -> None:
    response = client.post(
        "/api/auth/register",
        json={
            "full_name": "Nguyen Van A",
            "email": "UserA@TechLive.vn",
            "password": "Password123!",
            "phone": "0901234567",
        },
    )
    assert response.status_code == 201
    data = response.json()
    assert data["email"] == "usera@techlive.vn"
    assert data["role"] == "CUSTOMER"
    assert data["referral_code"].startswith("REF-")

    user = db_session.scalar(select(User).where(User.email == "usera@techlive.vn"))
    assert user is not None
    assert user.password_hash != "Password123!"
    assert user.password_hash.startswith("$2b$12$")


def test_register_duplicate_email_case_insensitive_returns_409(
    client: TestClient,
) -> None:
    payload = {
        "full_name": "Nguyen Van B",
        "email": "dup@techlive.vn",
        "password": "Password123!",
    }
    assert client.post("/api/auth/register", json=payload).status_code == 201

    dup_response = client.post(
        "/api/auth/register",
        json={**payload, "email": "  DUP@TechLive.vn  "},
    )
    assert dup_response.status_code == 409


def test_login_sets_httponly_samesite_lax_jwt_cookie_and_me_succeeds(
    client: TestClient,
) -> None:
    client.post(
        "/api/auth/register",
        json={
            "full_name": "Tran Thi C",
            "email": "tranc@techlive.vn",
            "password": "Password123!",
        },
    )

    login_res = client.post(
        "/api/auth/login",
        json={"email": "tranc@techlive.vn", "password": "Password123!"},
    )
    assert login_res.status_code == 200
    set_cookie = login_res.headers.get("set-cookie", "").lower()
    assert "access_token=" in set_cookie
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie

    me_res = client.get("/api/auth/me")
    assert me_res.status_code == 200
    assert me_res.json()["email"] == "tranc@techlive.vn"


def test_five_failed_logins_locks_account_15_minutes_and_writes_audit_log(
    client: TestClient, db_session: Session
) -> None:
    client.post(
        "/api/auth/register",
        json={
            "full_name": "Le Van D",
            "email": "lockme@techlive.vn",
            "password": "Password123!",
        },
    )

    for attempt in range(4):
        res = client.post(
            "/api/auth/login",
            json={"email": "lockme@techlive.vn", "password": "WrongPassword!"},
        )
        assert res.status_code == 401, f"Attempt {attempt + 1} should return 401"

    fifth = client.post(
        "/api/auth/login",
        json={"email": "lockme@techlive.vn", "password": "WrongPassword!"},
    )
    assert fifth.status_code == 423

    # Even with the right password, login must remain blocked while locked
    sixth = client.post(
        "/api/auth/login",
        json={"email": "lockme@techlive.vn", "password": "Password123!"},
    )
    assert sixth.status_code == 423

    user = db_session.scalar(select(User).where(User.email == "lockme@techlive.vn"))
    assert user is not None
    assert user.failed_login_count >= 5
    assert user.locked_until is not None
    assert user.locked_until > datetime.now(timezone.utc)

    lock_logs = db_session.scalars(
        select(SecurityAuditLog).where(
            SecurityAuditLog.user_id == user.id,
            SecurityAuditLog.event_category == "ACCOUNT_LOCKED",
        )
    ).all()
    assert len(lock_logs) >= 1


def test_login_succeeds_and_resets_counter_after_lockout_expires(
    client: TestClient, db_session: Session
) -> None:
    client.post(
        "/api/auth/register",
        json={
            "full_name": "Pham Van E",
            "email": "recover@techlive.vn",
            "password": "Password123!",
        },
    )

    for _ in range(5):
        client.post(
            "/api/auth/login",
            json={"email": "recover@techlive.vn", "password": "WrongPassword!"},
        )

    user = db_session.scalar(select(User).where(User.email == "recover@techlive.vn"))
    assert user is not None
    user.locked_until = datetime.now(timezone.utc) - timedelta(minutes=1)
    db_session.commit()

    res = client.post(
        "/api/auth/login",
        json={"email": "recover@techlive.vn", "password": "Password123!"},
    )
    assert res.status_code == 200

    db_session.refresh(user)
    assert user.failed_login_count == 0
    assert user.locked_until is None


def test_require_roles_forbids_customer_on_admin_route_returns_403(
    client: TestClient, db_session: Session
) -> None:
    client.post(
        "/api/auth/register",
        json={
            "full_name": "Regular Customer",
            "email": "cust@techlive.vn",
            "password": "Password123!",
        },
    )
    client.post(
        "/api/auth/login",
        json={"email": "cust@techlive.vn", "password": "Password123!"},
    )

    forbidden = client.get("/api/auth/admin-check")
    assert forbidden.status_code == 403

    user = db_session.scalar(select(User).where(User.email == "cust@techlive.vn"))
    assert user is not None
    user.role = "ADMIN"
    db_session.commit()

    # Re-login to refresh JWT role claim
    client.post(
        "/api/auth/login",
        json={"email": "cust@techlive.vn", "password": "Password123!"},
    )
    allowed = client.get("/api/auth/admin-check")
    assert allowed.status_code == 200


def test_logout_clears_cookie_and_address_crud_persists_default(
    client: TestClient,
) -> None:
    client.post(
        "/api/auth/register",
        json={
            "full_name": "Address User",
            "email": "addr@techlive.vn",
            "password": "Password123!",
        },
    )
    client.post(
        "/api/auth/login",
        json={"email": "addr@techlive.vn", "password": "Password123!"},
    )

    add1 = client.post(
        "/api/auth/addresses",
        json={
            "receiver_name": "Address User",
            "receiver_phone": "0909111222",
            "province": "TP. Ho Chi Minh",
            "district": "Thu Duc",
            "ward": "Linh Chieu",
            "street_detail": "01 Vo Van Ngan",
            "is_default": True,
            "latitude": 10.8506,
            "longitude": 106.7719,
        },
    )
    assert add1.status_code == 201
    assert add1.json()["is_default"] is True

    add2 = client.post(
        "/api/auth/addresses",
        json={
            "receiver_name": "Address User",
            "receiver_phone": "0909333444",
            "province": "Ha Noi",
            "district": "Cau Giay",
            "ward": "Dich Vong",
            "street_detail": "123 Xuan Thuy",
            "is_default": True,
        },
    )
    assert add2.status_code == 201

    list_res = client.get("/api/auth/addresses")
    assert list_res.status_code == 200
    addresses = list_res.json()
    assert len(addresses) == 2
    assert sum(1 for a in addresses if a["is_default"]) == 1

    logout_res = client.post("/api/auth/logout")
    assert logout_res.status_code == 200
    assert client.get("/api/auth/me").status_code == 401
