from __future__ import annotations

import uuid
from dataclasses import dataclass

import jwt
from fastapi import Depends, Header, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_access_token
from app.models import Company, CompanyMembership, User

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class TenantContext:
    user: User
    company: Company
    membership: CompanyMembership


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = uuid.UUID(str(payload.get("sub")))
    except (jwt.PyJWTError, ValueError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive or no longer exists.",
        )
    return user


def get_tenant_context(
    company_id: uuid.UUID | None = Query(default=None),
    x_company_id: str | None = Header(default=None, alias="X-Company-Id"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TenantContext:
    """
    Strictly enforces multi-company tenant isolation.
    Resolves company_id from query param or X-Company-Id header and verifies
    an active CompanyMembership for the authenticated user.
    """
    resolved_id = company_id
    if resolved_id is None and x_company_id:
        try:
            resolved_id = uuid.UUID(x_company_id)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid X-Company-Id header format (expected UUID).",
            )

    if resolved_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A company context is required via X-Company-Id header or company_id query parameter.",
        )

    membership = db.scalars(
        select(CompanyMembership).where(
            and_(
                CompanyMembership.company_id == resolved_id,
                CompanyMembership.user_id == current_user.id,
            )
        )
    ).first()

    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: you do not have membership access to this company.",
        )

    company = db.get(Company, resolved_id)
    if company is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Company not found.",
        )

    return TenantContext(user=current_user, company=company, membership=membership)


def require_write_role(ctx: TenantContext = Depends(get_tenant_context)) -> TenantContext:
    if ctx.membership.role not in ("owner", "admin", "analyst"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions for write operations.",
        )
    return ctx


def require_admin_role(ctx: TenantContext = Depends(get_tenant_context)) -> TenantContext:
    if ctx.membership.role not in ("owner", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Owner or admin permissions are required for destructive data management or AI configuration.",
        )
    return ctx
