import json
import os
import time

from config import Config


def save_token(token_response: dict) -> None:
    """token_response is the raw dict from Launchpad's /authorization/token."""
    data = {
        "access_token": token_response["access_token"],
        "refresh_token": token_response["refresh_token"],
        "obtained_at": time.time(),
        "expires_in": token_response["expires_in"],
    }
    with open(Config.TOKEN_STORE_PATH, "w") as f:
        json.dump(data, f)


def load_token() -> dict | None:
    if not os.path.exists(Config.TOKEN_STORE_PATH):
        return None
    with open(Config.TOKEN_STORE_PATH) as f:
        return json.load(f)


def is_expired(token: dict, safety_margin_seconds: int = 300) -> bool:
    expiry = token["obtained_at"] + token["expires_in"]
    return time.time() > (expiry - safety_margin_seconds)
