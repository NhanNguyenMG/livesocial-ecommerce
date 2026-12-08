"""Pydantic v2 schemas for authentication, user profiles, and addresses."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    phone: str | None = Field(default=None, max_length=20)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower() if isinstance(value, str) else value


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower() if isinstance(value, str) else value


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    email: str
    phone: str | None
    avatar_url: str | None
    role: str
    status: str
    referral_code: str
    created_at: datetime


class AddressCreate(BaseModel):
    receiver_name: str = Field(min_length=2, max_length=120)
    receiver_phone: str = Field(min_length=8, max_length=20)
    country: str = Field(default="Vietnam", max_length=60)
    province: str = Field(min_length=2, max_length=100)
    district: str = Field(min_length=1, max_length=100)
    ward: str = Field(min_length=1, max_length=100)
    street_detail: str = Field(min_length=2, max_length=255)
    is_default: bool = False
    latitude: float | None = None
    longitude: float | None = None


class AddressOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    receiver_name: str
    receiver_phone: str
    country: str
    province: str
    district: str
    ward: str
    street_detail: str
    is_default: bool
    latitude: float | None
    longitude: float | None
