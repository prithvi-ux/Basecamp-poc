from supabase import create_client, Client

from config import Config

_client: Client | None = None


def get_client() -> Client:
    global _client
    if _client is None:
        _client = create_client(Config.SUPABASE_URL, Config.SUPABASE_SECRET_KEY)
    return _client


def upsert(table: str, rows: list[dict], key_columns: tuple[str, ...] = ("id",)) -> None:
    """Postgres rejects ON CONFLICT DO UPDATE if a single INSERT contains two
    rows with the same key (error 21000) -- e.g. the same person showing up
    twice in one batch of comment authors. Dedupe by key first, keeping the
    last occurrence, since that matches upsert's own "last write wins" intent."""
    if not rows:
        return
    deduped: dict[tuple, dict] = {}
    for row in rows:
        deduped[tuple(row.get(k) for k in key_columns)] = row
    get_client().table(table).upsert(list(deduped.values()), on_conflict=",".join(key_columns)).execute()


def insert(table: str, rows: list[dict]) -> None:
    if not rows:
        return
    get_client().table(table).insert(rows).execute()


def delete_where_in(table: str, column: str, values: list) -> None:
    if not values:
        return
    get_client().table(table).delete().in_(column, values).execute()


def fetch_all(table: str, select: str, *, eq: dict | None = None) -> list[dict]:
    """PostgREST caps a single response's page size -- page through
    explicitly rather than assuming everything fits in one call."""
    rows = []
    page_size = 1000
    offset = 0
    while True:
        query = get_client().table(table).select(select)
        for col, val in (eq or {}).items():
            query = query.eq(col, val)
        resp = query.range(offset, offset + page_size - 1).execute()
        rows.extend(resp.data)
        if len(resp.data) < page_size:
            break
        offset += page_size
    return rows
