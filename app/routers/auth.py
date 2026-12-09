"""Authentication and user address REST endpoints."""

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models import User
from app.schemas.auth import (
    AddressCreate,
    AddressOut,
    LoginRequest,
    RegisterRequest,
    UserOut,
)
from app.services import auth_service

router = APIRouter(prefix="/api/auth", tags=["Auth"])


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest, db: Session = Depends(get_db)
) -> User:
    return auth_service.register_user(db, payload)


@router.post("/login", response_model=UserOut)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> User:
    client_ip = request.client.host if request.client else "127.0.0.1"
    user, token = auth_service.authenticate_user(db, payload, client_ip)
    response.set_cookie(
        key=settings.cookie_name,
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
        max_age=settings.jwt_expire_minutes * 60,
    )
    return user


@router.post("/logout")
def logout(response: Response) -> dict[str, str]:
    response.delete_cookie(key=settings.cookie_name, path="/")
    return {"status": "logged_out"}


@router.get("/me", response_model=UserOut)
def read_me(current_user: User = Depends(get_current_user)) -> User:
    return current_user


@router.get("/admin-check")
def admin_check(
    admin_user: User = Depends(require_roles("ADMIN")),
) -> dict[str, str]:
    return {"status": "ok", "role": admin_user.role}


@router.get("/addresses", response_model=list[AddressOut])
def get_addresses(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list:
    return auth_service.list_addresses(db, current_user)


@router.post(
    "/addresses", response_model=AddressOut, status_code=status.HTTP_201_CREATED
)
def add_address(
    payload: AddressCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return auth_service.create_address(db, current_user, payload)
