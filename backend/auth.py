"""Verifies the Supabase session token the Next.js frontend attaches as
`Authorization: Bearer <token>`. Without this, the login screen would only
be a UI gate -- anyone who found the Flask URL could call the report
endpoints directly with no auth at all. Validation is a live call to
Supabase's own /auth/v1/user, so a signed-out or revoked session is
rejected immediately without Flask needing to know GoTrue's signing key."""

from functools import wraps

import requests
from flask import jsonify, request

from config import Config


def _verify_token(token: str) -> dict | None:
    resp = requests.get(
        f"{Config.SUPABASE_URL}/auth/v1/user",
        headers={"apikey": Config.SUPABASE_ANON_KEY, "Authorization": f"Bearer {token}"},
        timeout=10,
    )
    if resp.status_code != 200:
        return None
    return resp.json()


def require_auth(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            return jsonify({"ok": False, "error": "missing bearer token"}), 401
        user = _verify_token(header.removeprefix("Bearer "))
        if user is None:
            return jsonify({"ok": False, "error": "invalid or expired session"}), 401
        return view(*args, **kwargs)

    return wrapped
