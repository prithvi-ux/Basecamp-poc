import datetime
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

import basecamp_client as bc
import supabase_client as sb

DOCK_KANBAN_TOOL = "kanban_board"

# Comment-fetching is the bottleneck (one Basecamp GET per card, ~1500 of
# them). Basecamp's documented limit is 50 req/10s per IP; this many workers
# stays comfortably under that on average even without the per-request
# retry/backoff in basecamp_client.py, which handles any transient 429 anyway.
COMMENT_FETCH_WORKERS = 8
WRITE_BATCH_SIZE = 100


def _person_row(person: dict) -> dict:
    return {
        "id": person["id"],
        "name": person.get("name"),
        "email_address": person.get("email_address"),
        "title": person.get("title"),
        "avatar_url": person.get("avatar_url"),
        "company_name": (person.get("company") or {}).get("name"),
        "created_at": person.get("created_at"),
        "updated_at": person.get("updated_at"),
    }


def _project_row(project: dict) -> dict:
    return {
        "id": project["id"],
        "name": project.get("name"),
        "description": project.get("description"),
        "status": project.get("status"),
        "app_url": project.get("app_url"),
        "created_at": project.get("created_at"),
        "updated_at": project.get("updated_at"),
    }


def _card_row(card: dict, card_table_id: int, project_id: int, column_id: int) -> dict:
    creator = card.get("creator") or {}
    return {
        "id": card["id"],
        "card_table_id": card_table_id,
        "project_id": project_id,
        "column_id": column_id,
        "title": card.get("title"),
        "content": card.get("content"),
        "status": card.get("status"),
        "completed": bool(card.get("completed")),
        "due_on": card.get("due_on"),
        "position": card.get("position"),
        "app_url": card.get("app_url"),
        "creator_id": creator.get("id"),
        "created_at": card.get("created_at"),
        "updated_at": card.get("updated_at"),
    }


def _comment_row(comment: dict, card_id: int) -> dict:
    creator = comment.get("creator") or {}
    return {
        "id": comment["id"],
        "card_id": card_id,
        "author_id": creator.get("id"),
        "content": comment.get("content"),
        "created_at": comment.get("created_at"),
        "updated_at": comment.get("updated_at"),
    }


def _attachment_rows(items: list, *, card_id=None, comment_id=None, source: str) -> list:
    rows = []
    for a in items or []:
        rows.append({
            "card_id": card_id,
            "comment_id": comment_id,
            "source": source,
            "filename": a.get("filename"),
            "content_type": a.get("content_type"),
            "url": a.get("download_url") or a.get("url"),
            "byte_size": a.get("byte_size"),
        })
    return rows


def _time_entry_row(entry: dict) -> dict:
    parent = entry.get("parent") or {}
    person = entry.get("person") or {}
    card_id = parent["id"] if parent.get("type") == "Kanban::Card" else None
    return {
        "id": entry["id"],
        "project_id": (entry.get("bucket") or {}).get("id"),
        "card_id": card_id,
        "person_id": person.get("id"),
        "hours": float(entry["hours"]),
        "entry_date": entry.get("date"),
        "description": entry.get("description"),
        "created_at": entry.get("created_at"),
        "updated_at": entry.get("updated_at"),
    }


class PeopleCache:
    """Upserts a person the first time they're seen and remembers the id,
    so later rows can safely reference person_id without an FK violation --
    Basecamp embeds a full person object wherever one is referenced, so we
    never need a separate lookup call. Only ever touched from the main
    thread (never from the comment-fetch worker pool), so no lock needed."""

    def __init__(self):
        self._known: set[int] = set()

    def ensure(self, person: dict | None) -> None:
        if not person or person["id"] in self._known:
            return
        sb.upsert("people", [_person_row(person)])
        self._known.add(person["id"])

    def ensure_many(self, people: list[dict]) -> None:
        fresh = [p for p in people if p and p["id"] not in self._known]
        if not fresh:
            return
        sb.upsert("people", [_person_row(p) for p in fresh])
        self._known.update(p["id"] for p in fresh)

    def preload(self, people: list[dict]) -> None:
        sb.upsert("people", [_person_row(p) for p in people])
        self._known.update(p["id"] for p in people)


def sync_people(cache: PeopleCache) -> int:
    people = bc.get_people()
    cache.preload(people)
    return len(people)


def _existing_comment_counts() -> Counter:
    """card_id -> how many comments we already have stored for it. Cheap:
    comments are ~5k rows total, one paginated column-only fetch."""
    rows = sb.fetch_all("comments", "card_id")
    return Counter(r["card_id"] for r in rows)


def _last_successful_sync_started_at() -> str | None:
    resp = (
        sb.get_client()
        .table("sync_runs")
        .select("started_at")
        .eq("status", "success")
        .order("started_at", desc=True)
        .limit(1)
        .execute()
    )
    return resp.data[0]["started_at"] if resp.data else None


def _time_entries_start_date(last_sync_started_at: str | None) -> str:
    if last_sync_started_at is None:
        return "2020-01-01"  # first run ever -- full backfill
    # Only the date portion is needed -- slicing it out sidesteps Postgres's
    # variable microsecond precision, which datetime.fromisoformat on
    # Python 3.10 can't parse (needs exactly 0, 3, or 6 fractional digits).
    last_date = datetime.date.fromisoformat(last_sync_started_at[:10])
    # 2-day overlap in case an entry got logged for a past date shortly
    # after the previous sync finished.
    return (last_date - datetime.timedelta(days=2)).isoformat()


def _sync_structure(cache: PeopleCache, existing_comment_counts: Counter) -> tuple[dict, list]:
    """Walks projects -> card tables -> columns -> cards, batch-writing
    everything except comments. Card metadata (title/status/assignees/etc.)
    always gets refreshed -- it's free, already returned by the column
    listing. Only decides which cards need a *comments* re-fetch (the
    actual expensive part, one Basecamp GET per card): a card whose
    Basecamp comment count matches what we already have stored is skipped
    entirely, since re-fetching would just return the same comments again.
    This degrades to a full first-time sync automatically, since nothing
    is stored yet to match against.

    Returns (counts, [(project_id, card) ...]) -- the second being only the
    cards that actually need their comments re-fetched, for the parallel
    comment-fetch phase that follows."""
    counts = {"projects": 0, "cards": 0, "cards_unchanged": 0, "description_attachments": 0}
    pending_cards: list[tuple[int, dict]] = []

    projects = bc.get_projects()
    sb.upsert("projects", [_project_row(p) for p in projects])
    counts["projects"] = len(projects)

    for project in projects:
        project_id = project["id"]
        kanban_docks = [d for d in project.get("dock", []) if d.get("name") == DOCK_KANBAN_TOOL]

        for dock_entry in kanban_docks:
            card_table_id = dock_entry["id"]
            sb.upsert("card_tables", [{
                "id": card_table_id,
                "project_id": project_id,
                "title": dock_entry.get("title"),
                "app_url": dock_entry.get("app_url"),
            }])

            board = bc.get_card_table(project_id, card_table_id)
            columns = board.get("lists", [])
            sb.upsert("card_columns", [{
                "id": c["id"],
                "card_table_id": card_table_id,
                "title": c.get("title"),
                "type": c.get("type"),
                "position": c.get("position"),
            } for c in columns])

            for column in columns:
                cards = bc.get_cards_in_column(column["cards_url"])
                if not cards:
                    continue

                for card in cards:
                    cache.ensure(card.get("creator"))
                cache.ensure_many([p for card in cards for p in card.get("assignees", [])])

                sb.upsert("cards", [
                    _card_row(card, card_table_id, project_id, column["id"]) for card in cards
                ])
                counts["cards"] += len(cards)

                card_ids = [card["id"] for card in cards]
                sb.get_client().table("card_assignees").delete().in_("card_id", card_ids).execute()
                assignee_rows = [
                    {"card_id": card["id"], "person_id": p["id"]}
                    for card in cards for p in card.get("assignees", [])
                ]
                sb.upsert("card_assignees", assignee_rows, key_columns=("card_id", "person_id"))

                desc_attachment_rows = []
                for card in cards:
                    desc_attachment_rows.extend(_attachment_rows(
                        card.get("description_attachments"), card_id=card["id"], source="description"
                    ))
                # attachments has no natural per-row id (Basecamp embeds them
                # inline, not as standalone records) -- upsert can't dedupe
                # a bigserial id we never set, so re-syncing would just pile
                # up duplicates forever. Delete this batch's card scope first,
                # then plain-insert the current set, same as card_assignees.
                sb.delete_where_in("attachments", "card_id", card_ids)
                sb.insert("attachments", desc_attachment_rows)
                counts["description_attachments"] += len(desc_attachment_rows)

                for card in cards:
                    basecamp_count = card.get("comments_count") or 0
                    stored_count = existing_comment_counts.get(card["id"], 0)
                    if basecamp_count == stored_count:
                        counts["cards_unchanged"] += 1
                        continue
                    pending_cards.append((project_id, card))

    return counts, pending_cards


def _sync_comments(cache: PeopleCache, pending_cards: list) -> dict:
    """Parallel phase: one Basecamp GET per card (the real bottleneck),
    bounded by a thread pool. Basecamp calls happen on worker threads;
    every Supabase write and cache.ensure happens back on the main thread
    as results complete, so there's no concurrent-write concern."""
    counts = {"comments": 0, "comment_attachments": 0}
    comment_buffer: list[dict] = []
    attachment_buffer: list[dict] = []
    comment_ids_in_buffer: list[int] = []

    def flush():
        if not comment_ids_in_buffer:
            return
        sb.upsert("comments", comment_buffer[:])
        # Same reasoning as the description-attachments batch above: delete
        # this batch's comment scope, then plain-insert -- keeps a re-sync
        # from duplicating rows that have no natural id of their own.
        sb.delete_where_in("attachments", "comment_id", comment_ids_in_buffer[:])
        sb.insert("attachments", attachment_buffer[:])
        comment_buffer.clear()
        attachment_buffer.clear()
        comment_ids_in_buffer.clear()

    with ThreadPoolExecutor(max_workers=COMMENT_FETCH_WORKERS) as pool:
        futures = {
            pool.submit(bc.get_comments, project_id, card["id"]): card["id"]
            for project_id, card in pending_cards
        }
        for future in as_completed(futures):
            card_id = futures[future]
            comments = future.result()

            cache.ensure_many([c.get("creator") for c in comments])
            for comment in comments:
                comment_buffer.append(_comment_row(comment, card_id))
                comment_ids_in_buffer.append(comment["id"])
                new_attachments = _attachment_rows(
                    comment.get("content_attachments"), comment_id=comment["id"], source="comment"
                )
                attachment_buffer.extend(new_attachments)
                counts["comment_attachments"] += len(new_attachments)
            counts["comments"] += len(comments)

            if len(comment_buffer) >= WRITE_BATCH_SIZE:
                flush()

    flush()
    return counts


def sync_time_entries(cache: PeopleCache, start_date: str | None = None, end_date: str | None = None) -> int:
    if start_date is None:
        start_date = "2020-01-01"
    if end_date is None:
        end_date = datetime.date.today().isoformat()
    entries = bc.get_timesheet_report(start_date, end_date)
    cache.ensure_many([e.get("person") for e in entries])
    sb.upsert("time_entries", [_time_entry_row(e) for e in entries])
    return len(entries)


def run_full_sync() -> dict:
    run = sb.get_client().table("sync_runs").insert({"status": "running"}).execute()
    run_id = run.data[0]["id"]

    try:
        # Captured before any writes this run makes, so it reflects the
        # *previous* run's start -- the window this sync needs to cover.
        last_sync_started_at = _last_successful_sync_started_at()

        cache = PeopleCache()
        people_count = sync_people(cache)
        existing_comment_counts = _existing_comment_counts()
        structure_counts, pending_cards = _sync_structure(cache, existing_comment_counts)
        comment_counts = _sync_comments(cache, pending_cards)
        time_entries_count = sync_time_entries(
            cache, start_date=_time_entries_start_date(last_sync_started_at)
        )

        summary = {
            "projects_synced": structure_counts["projects"],
            "cards_synced": structure_counts["cards"],
            "cards_unchanged": structure_counts["cards_unchanged"],
            "comments_synced": comment_counts["comments"],
            "people_synced": people_count,
            "time_entries_synced": time_entries_count,
        }
        sb.get_client().table("sync_runs").update({
            "finished_at": datetime.datetime.utcnow().isoformat(),
            "status": "success",
            "projects_synced": summary["projects_synced"],
            "cards_synced": summary["cards_synced"],
            "comments_synced": summary["comments_synced"],
            "time_entries_synced": summary["time_entries_synced"],
        }).eq("id", run_id).execute()
        return summary
    except Exception as e:
        sb.get_client().table("sync_runs").update({
            "finished_at": datetime.datetime.utcnow().isoformat(),
            "status": "error",
            "error": str(e),
        }).eq("id", run_id).execute()
        raise
