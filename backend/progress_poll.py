"""Ad-hoc sync-progress watcher, uses config.py for credentials -- run
`python progress_poll.py [cards_total] [comments_total]` while a sync is in
flight to print live percentages until the run finishes or errors."""

import sys
import time
import urllib.request
import json

from config import Config

HEADERS = {
    "apikey": Config.SUPABASE_SECRET_KEY,
    "Authorization": f"Bearer {Config.SUPABASE_SECRET_KEY}",
    "Prefer": "count=exact",
}
TOTAL_CARDS = int(sys.argv[1]) if len(sys.argv) > 1 else 1472
TOTAL_COMMENTS = int(sys.argv[2]) if len(sys.argv) > 2 else 5192


def count(table):
    req = urllib.request.Request(
        f"{Config.SUPABASE_URL}/rest/v1/{table}?select=id&limit=1",
        headers=HEADERS,
    )
    r = urllib.request.urlopen(req, timeout=10)
    cr = r.getheader("Content-Range")
    return int(cr.split("/")[-1])


def run_status():
    req = urllib.request.Request(
        f"{Config.SUPABASE_URL}/rest/v1/sync_runs?select=status,error,finished_at&order=id.desc&limit=1",
        headers=HEADERS,
    )
    r = urllib.request.urlopen(req, timeout=10)
    return json.load(r)[0]


while True:
    cards = count("cards")
    comments = count("comments")
    status = run_status()
    pct_cards = round(100 * cards / TOTAL_CARDS, 1)
    pct_comments = round(100 * comments / TOTAL_COMMENTS, 1)
    print(f"cards {cards}/{TOTAL_CARDS} ({pct_cards}%)  comments {comments}/{TOTAL_COMMENTS} ({pct_comments}%)  status={status['status']}", flush=True)
    if status["status"] != "running":
        print("DONE:", status)
        break
    time.sleep(20)
