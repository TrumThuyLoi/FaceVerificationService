"""Demo user persistence (PLAN 11.1)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import DemoUser
from app.demo.roles import DEMO_ADMIN_USERNAME, DEMO_ROLE_USER


class DemoUserRepository:
    """CRUD helpers for ``demo_users``."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_username(self, username: str) -> DemoUser | None:
        return self._session.scalar(select(DemoUser).where(DemoUser.username == username))

    def username_exists(self, username: str) -> bool:
        return self.get_by_username(username) is not None

    def create(
        self,
        *,
        username: str,
        password_hash: str,
        role: str = DEMO_ROLE_USER,
    ) -> DemoUser:
        user = DemoUser(username=username, password_hash=password_hash, role=role)
        self._session.add(user)
        try:
            self._session.flush()
        except IntegrityError as exc:
            self._session.rollback()
            raise DuplicateDemoUsernameError(username) from exc
        return user


class DuplicateDemoUsernameError(Exception):
    """Raised when registering a username that already exists."""

    def __init__(self, username: str) -> None:
        super().__init__(f"username already exists: {username}")
        self.username = username
