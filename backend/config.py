import os
from dotenv import load_dotenv

# The env file lives one directory up, as test.env (not the conventional
# .env name) -- load it explicitly instead of relying on load_dotenv()'s
# default discovery.
_ENV_PATH = os.path.join(os.path.dirname(__file__), "..", "test.env")
load_dotenv(_ENV_PATH)


class Config:
    BASECAMP_CLIENT_ID = os.environ["BASECAMP_CLIENT_ID"]
    BASECAMP_CLIENT_SECRET = os.environ["BASECAMP_CLIENT_SECRET"]
    BASECAMP_ACCOUNT_ID = os.environ["BASECAMP_ACCOUNT_ID"]
    BASECAMP_REDIRECT_URI = os.environ["BASECAMP_REDIRECT_URI"]
    BASECAMP_USER_AGENT = os.environ["BASECAMP_USER_AGENT"]

    SUPABASE_URL = os.environ["SUPABASE_URL"]
    SUPABASE_SECRET_KEY = os.environ["SUPABASE_SECRET_KEY"]
    SUPABASE_ANON_KEY = os.environ["SUPABASE_KEY"]

    FLASK_SECRET_KEY = os.environ.get("FLASK_SECRET_KEY", "dev-only-change-me")

    TOKEN_STORE_PATH = os.path.join(os.path.dirname(__file__), "token_store.json")
