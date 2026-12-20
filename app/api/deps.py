"""Shared API dependencies: database session, services and the signed-in user."""

from __future__ import annotations

from collections.abc import Callable, Iterator

from fastapi import Depends, HTTPException, Request, status
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import session_scope
from app.models import User
from app.services import Services, build_services

passwords = PasswordHash.recommended()


def get_db() -> Iterator[Session]:
    with session_scope() as session:
        yield session


def get_services(session: Session = Depends(get_db)) -> Services:
    return build_services(session)


def current_user(request: Request, session: Session = Depends(get_db)) -> User:
    user_id = request.session.get("user_id")
    user = session.get(User, user_id) if user_id else None
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "sign in first")
    return user


def require(role: str) -> Callable[..., User]:
    def check(user: User = Depends(current_user)) -> User:
        if role == "owner" and user.role != "owner":
            raise HTTPException(status.HTTP_403_FORBIDDEN, "owner only")
        return user

    return check


def authenticate(session: Session, username: str, password: str) -> User | None:
    user = session.execute(select(User).where(User.username == username)).scalar_one_or_none()
    if user is None or not passwords.verify(password, user.password_hash):
        return None
    return user
