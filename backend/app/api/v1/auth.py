from __future__ import annotations

import re
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.security import create_access_token, hash_password, verify_password
from app.models import Account, Company, CompanyMembership, Department, User
from app.schemas.auth import (
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserProfileResponse,
    UserProfileUpdate,
)
from app.services.demo_seed import DEMO_USER_EMAIL, seed_demo_environment

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "company"
    return f"{base[:80]}-{uuid.uuid4().hex[:6]}"


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    existing = db.scalars(select(User).where(User.email == email)).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists.")

    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        job_title=payload.job_title,
        is_active=True,
    )
    db.add(user)
    db.flush()

    company_name = (payload.company_name or f"{payload.full_name.strip()}'s Workspace").strip()
    company = Company(
        name=company_name,
        slug=_slugify(company_name),
        base_currency=payload.base_currency.upper(),
        fiscal_year_start_month=1,
        is_demo=False,
    )
    db.add(company)
    db.flush()

    db.add(CompanyMembership(company_id=company.id, user_id=user.id, role="owner"))
    for code, name in [("FIN", "Finance"), ("OPS", "Operations"), ("SLS", "Sales")]:
        db.add(Department(company_id=company.id, name=name, code=code))
    db.add(
        Account(
            company_id=company.id,
            code="1010",
            name=f"Primary Cash Account ({company.base_currency})",
            account_type="asset",
            sub_type="cash",
            currency=company.base_currency,
        )
    )
    db.commit()
    db.refresh(user)

    token = create_access_token(str(user.id), {"email": user.email})
    return TokenResponse(access_token=token, user=UserProfileResponse.model_validate(user))


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    user = db.scalars(select(User).where(User.email == email)).first()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User account is disabled.")

    token = create_access_token(str(user.id), {"email": user.email})
    return TokenResponse(access_token=token, user=UserProfileResponse.model_validate(user))


@router.post("/demo-login", response_model=TokenResponse)
def demo_login(db: Session = Depends(get_db)):
    """Explicit Demo Mode login: ensures demo dataset exists and returns a token for the demo user."""
    user, _, _ = seed_demo_environment(db)
    token = create_access_token(str(user.id), {"email": user.email, "demo": True})
    return TokenResponse(access_token=token, user=UserProfileResponse.model_validate(user))


@router.get("/me", response_model=UserProfileResponse)
def get_me(current_user: User = Depends(get_current_user)):
    return UserProfileResponse.model_validate(current_user)


@router.patch("/me", response_model=UserProfileResponse)
def update_me(
    payload: UserProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.full_name is not None:
        current_user.full_name = payload.full_name.strip()
    if payload.job_title is not None:
        current_user.job_title = payload.job_title.strip() or None
    db.commit()
    db.refresh(current_user)
    return UserProfileResponse.model_validate(current_user)
