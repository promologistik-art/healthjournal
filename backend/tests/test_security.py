from uuid import uuid4
import jwt
from app.config import Settings, get_settings
from pydantic import ValidationError
from app.security import create_access_token, hash_refresh_token

def test_refresh_token_hash_is_stable_and_one_way() -> None:
    token = "test-refresh-token-value"
    assert hash_refresh_token(token) == hash_refresh_token(token)
    assert hash_refresh_token(token) != token

def test_access_token_contains_account_device_and_session() -> None:
    account_id, device_id, session_id = uuid4(), uuid4(), uuid4()
    token = create_access_token(account_id, device_id, session_id)
    claims = jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"])
    assert claims["sub"] == str(account_id)
    assert claims["device_id"] == str(device_id)
    assert claims["session_id"] == str(session_id)
    assert claims["type"] == "access"


def test_jwt_secret_must_be_at_least_32_bytes() -> None:
    try:
        Settings(jwt_secret="too-short")
    except ValidationError:
        return
    raise AssertionError("Short JWT secrets must be rejected")
