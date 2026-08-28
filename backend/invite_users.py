"""One-off: invite the fixed team list to Basecamp Pulse via Supabase Auth.
Run with `python invite_users.py`. Each person gets an email with a
magic-link sign-in -- no password ever passes through us."""

import supabase_client as sb

EMAILS = [
    "prithvi@prodbrew.com",
    "pravin@prodbrew.com",
    "arun@prodbrew.com",
]

# Update once the frontend has a real deployed URL (Vercel, then the
# hekaoton.in domain) -- Supabase also requires that exact URL to be added
# to Authentication -> URL Configuration -> Redirect URLs in the dashboard,
# or the invite link will fail to redirect back into the app.
REDIRECT_TO = "http://localhost:3000/auth/callback"

if __name__ == "__main__":
    client = sb.get_client()
    for email in EMAILS:
        try:
            client.auth.admin.invite_user_by_email(email, {"redirect_to": REDIRECT_TO})
            print(f"invited: {email}")
        except Exception as e:
            print(f"FAILED for {email}: {e}")
