"""Declarative base class shared by all ORM models."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Base ORM class for TechLive Store PostgreSQL tables."""
