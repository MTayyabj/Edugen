"""Shared SQLAlchemy declarative base and model imports for Alembic discovery."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


from app.models import *  # noqa: E402,F401,F403
