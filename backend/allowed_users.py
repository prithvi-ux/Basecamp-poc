"""Single source of truth for who may use this app -- the `allowed_users`
table in Supabase. Google OAuth alone (org-wide Internal app) isn't a
restriction by itself, so this is the actual gate."""

import supabase_client as sb


def is_allowed(email: str | None) -> bool:
    if not email:
        return False
    resp = sb.get_client().table("allowed_users").select("email").eq("email", email).execute()
    return len(resp.data) > 0
