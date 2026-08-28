import threading
import time

import requests

from config import Config
import token_store

LAUNCHPAD = "https://launchpad.37signals.com"
API_BASE = f"https://3.basecampapi.com/{Config.BASECAMP_ACCOUNT_ID}"

# Every outbound call passes this -- a network stall would otherwise hang
# a sync run indefinitely instead of raising, leaving sync_runs stuck at
# "running" with no error ever recorded.
REQUEST_TIMEOUT = 30

# Basecamp's documented limit: 50 requests / 10s per IP, enforced dynamically.
# Their docs explicitly ask integrators to bake in 429/5xx retry-with-backoff.
_MAX_RETRY_ATTEMPTS = 6

_refresh_lock = threading.Lock()


def authorize_url() -> str:
    return (
        f"{LAUNCHPAD}/authorization/new"
        f"?type=web_server"
        f"&client_id={Config.BASECAMP_CLIENT_ID}"
        f"&redirect_uri={Config.BASECAMP_REDIRECT_URI}"
    )


def _request(method: str, url: str, **kwargs) -> requests.Response:
    kwargs.setdefault("timeout", REQUEST_TIMEOUT)
    last_resp = None
    for attempt in range(_MAX_RETRY_ATTEMPTS):
        resp = requests.request(method, url, **kwargs)
        last_resp = resp
        if resp.status_code == 429:
            wait = float(resp.headers.get("Retry-After", 2 ** attempt))
            time.sleep(wait)
            continue
        if resp.status_code >= 500:
            time.sleep(2 ** attempt)
            continue
        return resp
    last_resp.raise_for_status()
    return last_resp


def exchange_code_for_token(code: str) -> dict:
    resp = _request(
        "POST",
        f"{LAUNCHPAD}/authorization/token",
        params={
            "type": "web_server",
            "client_id": Config.BASECAMP_CLIENT_ID,
            "redirect_uri": Config.BASECAMP_REDIRECT_URI,
            "client_secret": Config.BASECAMP_CLIENT_SECRET,
            "code": code,
        },
    )
    resp.raise_for_status()
    token = resp.json()
    token_store.save_token(token)
    return token


def _refresh(refresh_token: str) -> dict:
    resp = _request(
        "POST",
        f"{LAUNCHPAD}/authorization/token",
        params={
            "type": "refresh",
            "refresh_token": refresh_token,
            "client_id": Config.BASECAMP_CLIENT_ID,
            "client_secret": Config.BASECAMP_CLIENT_SECRET,
        },
    )
    resp.raise_for_status()
    token = resp.json()
    token_store.save_token(token)
    return token


def get_valid_access_token() -> str:
    token = token_store.load_token()
    if token is None:
        raise RuntimeError(
            "No stored Basecamp token -- visit /auth/basecamp/login first."
        )
    if token_store.is_expired(token):
        # Multiple worker threads can race into an expired token at once;
        # only the first should actually refresh, the rest just re-read.
        with _refresh_lock:
            token = token_store.load_token()
            if token_store.is_expired(token):
                token = _refresh(token["refresh_token"])
    return token["access_token"]


def _headers() -> dict:
    return {
        "Authorization": f"Bearer {get_valid_access_token()}",
        "User-Agent": Config.BASECAMP_USER_AGENT,
    }


def _get_all_pages(url: str, params: dict | None = None) -> list:
    """Follow the Link:...rel="next" header until exhausted."""
    results = []
    next_url = url
    next_params = params
    while next_url:
        resp = _request("GET", next_url, headers=_headers(), params=next_params)
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, list):
            results.extend(data)
        else:
            return data
        next_url = resp.links.get("next", {}).get("url")
        next_params = None  # already baked into next_url
    return results


def get_projects() -> list:
    return _get_all_pages(f"{API_BASE}/projects.json")


def get_project(project_id: int) -> dict:
    resp = _request("GET", f"{API_BASE}/projects/{project_id}.json", headers=_headers())
    resp.raise_for_status()
    return resp.json()


def get_card_table(project_id: int, card_table_id: int) -> dict:
    resp = _request(
        "GET",
        f"{API_BASE}/buckets/{project_id}/card_tables/{card_table_id}.json",
        headers=_headers(),
    )
    resp.raise_for_status()
    return resp.json()


def get_cards_in_column(cards_url: str) -> list:
    """cards_url comes from a column object's own `cards_url` field."""
    return _get_all_pages(cards_url)


def get_comments(project_id: int, card_id: int) -> list:
    return _get_all_pages(f"{API_BASE}/buckets/{project_id}/recordings/{card_id}/comments.json")


def get_people() -> list:
    resp = _request("GET", f"{API_BASE}/people.json", headers=_headers())
    resp.raise_for_status()
    return resp.json()


def get_timesheet_report(start_date: str | None = None, end_date: str | None = None) -> list:
    """Account-wide timesheet entries. Not paginated per Basecamp docs.
    Without a date range, Basecamp defaults to the last month only."""
    params = {}
    if start_date and end_date:
        params = {"start_date": start_date, "end_date": end_date}
    resp = _request("GET", f"{API_BASE}/reports/timesheet.json", headers=_headers(), params=params)
    resp.raise_for_status()
    return resp.json()
