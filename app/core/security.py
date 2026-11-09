import jwt
from datetime import datetime, timedelta, timezone
from pwdlib import PasswordHash
from .config import settings

_hasher = PasswordHash.recommended()

def hash_password(p: str) -> str:
    """Hash a password using the recommended hashing algorithm."""
    return _hasher.hash(p)

def verify_password(p: str, hashed: str) -> bool:
    """Verify a password against a hashed value."""
    return _hasher.verify(p, hashed)

def make_token(sub: str, purpose: str, minutes: int) -> str:
    """Create a JWT token with a subject, purpose, and expiration time."""
    now = datetime.now(timezone.utc)
    claims = {"sub": sub, "purpose": purpose, "iat": now,
              "exp": now + timedelta(minutes=minutes)}
    return jwt.encode(claims, settings.jwt_secret, algorithm="HS256")

def read_token(token: str, purpose: str) -> str:
    """Read a token and return the subject if valid, otherwise raise an error."""
    claims = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
    if claims.get("purpose") != purpose:
        raise jwt.InvalidTokenError("wrong token purpose")
    return claims["sub"]