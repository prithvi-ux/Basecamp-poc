from flask import Flask, redirect, request, jsonify
from flask_cors import CORS

from config import Config
import basecamp_client as bc
import sync_service
import reports
import supabase_client as sb
from auth import require_auth

app = Flask(__name__)
app.secret_key = Config.FLASK_SECRET_KEY
CORS(app)  # allow the Next.js frontend (different origin/port) to call this API


@app.get("/health")
def health():
    return jsonify({"ok": True})


@app.get("/auth/basecamp/login")
def basecamp_login():
    return redirect(bc.authorize_url())


@app.get("/auth/basecamp/callback")
def basecamp_callback():
    code = request.args.get("code")
    if not code:
        return jsonify({"ok": False, "error": "missing ?code from Basecamp"}), 400
    bc.exchange_code_for_token(code)
    return jsonify({"ok": True, "message": "Basecamp connected. You can close this tab."})


@app.post("/sync/run")
@require_auth
def sync_run():
    summary = sync_service.run_full_sync()
    return jsonify({"ok": True, "summary": summary})


@app.get("/sync/status")
@require_auth
def sync_status():
    resp = (
        sb.get_client()
        .table("sync_runs")
        .select("*")
        .order("id", desc=True)
        .limit(1)
        .execute()
    )
    latest = resp.data[0] if resp.data else None
    return jsonify({"ok": True, "latest": latest})


@app.get("/reports/resource-status")
@require_auth
def resource_status():
    return jsonify({"ok": True, "data": reports.resource_status_report()})


@app.get("/reports/daily-work")
@require_auth
def daily_work():
    date_str = request.args.get("date")
    result = reports.daily_work_report(date_str)
    return jsonify({"ok": True, "date": result["date"], "data": result["groups"]})


if __name__ == "__main__":
    # use_reloader=False: the reloader restarts the whole process on any
    # source edit, which silently kills an in-flight /sync/run instead of
    # raising -- it did exactly that mid-run once already.
    app.run(port=5000, debug=True, use_reloader=False)
