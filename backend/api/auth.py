"""
JWT-based Basic Auth API
"""

from datetime import datetime, timedelta
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel

from config import get_settings
from api.jwt_utils import JWTError, encode_jwt, decode_jwt

settings = get_settings()
router = APIRouter()

try:
    from passlib.context import CryptContext  # type: ignore
except ImportError:
    class CryptContext:  # fallback for test/runtime environments without passlib
        def __init__(self, *args, **kwargs):
            pass

        def hash(self, plain: str) -> str:
            import hashlib

            digest = hashlib.sha256(plain.encode("utf-8")).hexdigest()
            return f"sha256${digest}"

        def verify(self, plain: str, hashed: str) -> bool:
            return self.hash(plain) == hashed


pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/token")

# ── POC user store (replace with DB in production) ─────────────────────────────
USERS_DB = {
    "admin": {
        "username": "admin",
        "full_name": "RAN Admin",
        "email": "admin@ran-dashboard.local",
        "hashed_password": pwd_context.hash("ranpassword123"),
        "role": "admin",
        "disabled": False,
    },
    "engineer": {
        "username": "engineer",
        "full_name": "Network Engineer",
        "email": "engineer@ran-dashboard.local",
        "hashed_password": pwd_context.hash("engineer123"),
        "role": "engineer",
        "disabled": False,
    },
    "viewer": {
        "username": "viewer",
        "full_name": "Dashboard Viewer",
        "email": "viewer@ran-dashboard.local",
        "hashed_password": pwd_context.hash("viewer123"),
        "role": "viewer",
        "disabled": False,
    },
}


class Token(BaseModel):
    access_token: str
    token_type: str
    role: str
    username: str


class TokenData(BaseModel):
    username: Optional[str] = None


class User(BaseModel):
    username: str
    full_name: str
    email: str
    role: str
    disabled: bool


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def get_user(username: str) -> Optional[dict]:
    return USERS_DB.get(username)


def authenticate_user(username: str, password: str) -> Optional[dict]:
    user = get_user(username)
    if not user or not verify_password(password, user["hashed_password"]):
        return None
    return user


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=15))
    to_encode.update({"exp": expire})
    return encode_jwt(to_encode, settings.secret_key, algorithm=settings.algorithm)


async def get_current_user(token: str = Depends(oauth2_scheme)) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_jwt(token, settings.secret_key, algorithms=[settings.algorithm])
        username: str = payload.get("sub")
        if username is None:
            raise credentials_exception
        token_data = TokenData(username=username)
    except JWTError:
        raise credentials_exception

    user = get_user(token_data.username)
    if user is None or user.get("disabled"):
        raise credentials_exception

    return User(**{k: v for k, v in user.items() if k != "hashed_password"})


@router.post("/token", response_model=Token)
async def login(form_data: OAuth2PasswordRequestForm = Depends()):
    user = authenticate_user(form_data.username, form_data.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    access_token = create_access_token(
        data={"sub": user["username"]},
        expires_delta=timedelta(minutes=settings.access_token_expire_minutes),
    )
    return Token(
        access_token=access_token,
        token_type="bearer",
        role=user["role"],
        username=user["username"],
    )


@router.get("/me", response_model=User)
async def read_current_user(current_user: User = Depends(get_current_user)):
    return current_user
