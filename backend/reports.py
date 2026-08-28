"""Reports built on top of the synced Basecamp data.

resource_status_report(): mirrors the original screenshot -- Resource /
Project / Number of cards / Card Name (linked), grouped by assignee,
restricted to cards not yet completed. ETA is intentionally omitted
(dropped from scope earlier).

daily_work_report(): the executive "consolidated work done on day X"
report, in the same Resource/Project/Card shape, but sourced from real
logged hours (Basecamp's native Timesheet feature) rather than open-card
assignment -- it answers "who worked on what, and for how long" rather
than "who is currently assigned to what"."""

import datetime

import supabase_client as sb


def _fetch_all(table: str, select: str, *, completed: bool | None = None, eq: dict | None = None) -> list[dict]:
    # PostgREST default page size caps a single response; page through it
    # explicitly rather than assuming everything fits in one call.
    rows = []
    page_size = 1000
    offset = 0
    while True:
        query = sb.get_client().table(table).select(select)
        if completed is not None:
            query = query.eq("completed", completed)
        for col, val in (eq or {}).items():
            query = query.eq(col, val)
        resp = query.range(offset, offset + page_size - 1).execute()
        rows.extend(resp.data)
        if len(resp.data) < page_size:
            break
        offset += page_size
    return rows


def resource_status_report() -> list[dict]:
    people = {p["id"]: p["name"] for p in _fetch_all("people", "id,name")}
    projects = {p["id"]: p["name"] for p in _fetch_all("projects", "id,name")}
    columns = {c["id"]: c["title"] for c in _fetch_all("card_columns", "id,title")}

    active_cards = {
        c["id"]: c
        for c in _fetch_all(
            "cards", "id,title,app_url,project_id,column_id,updated_at", completed=False
        )
    }

    assignees = _fetch_all("card_assignees", "card_id,person_id")

    groups: dict[tuple, dict] = {}
    for row in assignees:
        card = active_cards.get(row["card_id"])
        if card is None:
            continue  # card is completed or was removed
        key = (row["person_id"], card["project_id"])
        if key not in groups:
            groups[key] = {
                "resource": people.get(row["person_id"], f"Person {row['person_id']}"),
                "project": projects.get(card["project_id"], f"Project {card['project_id']}"),
                "cards": [],
            }
        groups[key]["cards"].append({
            "title": card["title"],
            "url": card["app_url"],
            "status": columns.get(card["column_id"], "Unknown"),
            "updated_at": card["updated_at"],
        })

    report = []
    for group in groups.values():
        report.append({
            "resource": group["resource"],
            "project": group["project"],
            "number_of_cards": len(group["cards"]),
            "cards": group["cards"],
        })
    report.sort(key=lambda g: (g["resource"], g["project"]))
    return report


def daily_work_report(date_str: str | None = None) -> dict:
    if date_str is None:
        date_str = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()

    people = {p["id"]: p["name"] for p in _fetch_all("people", "id,name")}
    projects = {p["id"]: p["name"] for p in _fetch_all("projects", "id,name")}
    columns = {c["id"]: c["title"] for c in _fetch_all("card_columns", "id,title")}
    cards = {c["id"]: c for c in _fetch_all("cards", "id,title,app_url,column_id")}

    entries = _fetch_all(
        "time_entries",
        "id,project_id,card_id,person_id,hours,description",
        eq={"entry_date": date_str},
    )

    groups: dict[tuple, dict] = {}
    for entry in entries:
        key = (entry["person_id"], entry["project_id"])
        if key not in groups:
            groups[key] = {
                "resource": people.get(entry["person_id"], f"Person {entry['person_id']}"),
                "project": projects.get(entry["project_id"], f"Project {entry['project_id']}"),
                "cards": [],
                "total_hours": 0.0,
            }
        card = cards.get(entry["card_id"])
        groups[key]["cards"].append({
            "title": card["title"] if card else (entry.get("description") or "Project-level entry"),
            "url": card["app_url"] if card else None,
            "status": columns.get(card["column_id"], "Unknown") if card else None,
            "hours": entry["hours"],
        })
        groups[key]["total_hours"] += entry["hours"]

    report = []
    for group in groups.values():
        report.append({
            "resource": group["resource"],
            "project": group["project"],
            "number_of_cards": len(group["cards"]),
            "total_hours": round(group["total_hours"], 2),
            "cards": group["cards"],
        })
    report.sort(key=lambda g: (g["resource"], g["project"]))
    return {"date": date_str, "groups": report}
