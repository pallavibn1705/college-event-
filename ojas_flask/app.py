"""
OJAS FEST — Flask Backend
=========================
All API routes proxy to Supabase so the frontend HTML/CSS/JS
is unchanged.  The only difference is that pages are served by
Flask and the Supabase key is kept server-side.
"""

import os
import requests
from flask import (
    Flask, render_template, jsonify, request,
    send_from_directory, abort
)
from functools import wraps
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)

# ── Supabase config (loaded from .env) ──────────────────────
SUPABASE_URL = os.getenv("SUPABASE_URL", "https://hjqwidwtmsplrkluxqeq.supabase.co")
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "sb_publishable_mitBCd3eQzGzABea99pzlw_ce5f1m0P")

HEADERS = {
    "apikey": SUPABASE_KEY,
    "Authorization": f"Bearer {SUPABASE_KEY}",
    "Content-Type": "application/json",
    "Prefer": "return=representation",
}


# ── Helper: call Supabase REST ───────────────────────────────
def sb_get(table, params=None):
    url = f"{SUPABASE_URL}/rest/v1/{table}"
    r = requests.get(url, headers=HEADERS, params=params, timeout=10)
    r.raise_for_status()
    return r.json()


def sb_post(table, payload):
    url = f"{SUPABASE_URL}/rest/v1/{table}"
    r = requests.post(url, headers=HEADERS, json=payload, timeout=10)
    r.raise_for_status()
    return r.json()


def sb_patch(table, row_id, payload):
    """PATCH a single row. Uses the correct PK column for each table."""
    pk = {
        "events":       "event_id",
        "results":      "result_id",
        "participants": "participant_id",
        "participation":"participation_id",
        "departments":  "dept_id",
    }.get(table, "id")
    url = f"{SUPABASE_URL}/rest/v1/{table}"
    params = {pk: f"eq.{row_id}"}
    r = requests.patch(url, headers=HEADERS, params=params, json=payload, timeout=10)
    r.raise_for_status()
    return r.json()


def sb_delete(table, row_id):
    """DELETE a single row by primary key."""
    pk = {
        "events":       "event_id",
        "results":      "result_id",
        "participants": "participant_id",
        "participation":"participation_id",
        "departments":  "dept_id",
    }.get(table, "id")
    url = f"{SUPABASE_URL}/rest/v1/{table}"
    h = {**HEADERS, "Prefer": "return=minimal"}
    r = requests.delete(url, headers=h, params={pk: f"eq.{row_id}"}, timeout=10)
    r.raise_for_status()
    return True


def sb_count(table):
    """Return exact row count using Supabase count=exact."""
    h = {**HEADERS, "Prefer": "count=exact"}
    r = requests.get(
        f"{SUPABASE_URL}/rest/v1/{table}",
        headers=h,
        params={"select": "event_id" if table == "events" else "*", "limit": "1"},
        timeout=10
    )
    try:
        # Content-Range: 0-0/38  →  38
        return int(r.headers.get("Content-Range", "").split("/")[1])
    except Exception:
        return None


# ════════════════════════════════════════════════════════════
#  PAGE ROUTES
# ════════════════════════════════════════════════════════════

@app.route("/")
def home():
    return render_template("index.html")


@app.route("/management/")
@app.route("/management/index.html")
def management():
    return render_template("management/index.html")


@app.route("/students/")
@app.route("/students/index.html")
def students():
    return render_template("students/index.html")


@app.route("/coordinators/")
@app.route("/coordinators/index.html")
def coordinators():
    return render_template("coordinators/index.html")


# ════════════════════════════════════════════════════════════
#  API ROUTES  (all return JSON, called by the frontend JS)
# ════════════════════════════════════════════════════════════

# ── Stats (home hero + management) ─────────────────────────
@app.route("/api/stats")
def api_stats():
    ev_count  = sb_count("events")
    par_count = sb_count("participants")
    res_count = sb_count("results")
    return jsonify({
        "events":       ev_count,
        "participants": par_count,
        "results":      res_count,
    })


# ── Departments ─────────────────────────────────────────────
@app.route("/api/departments")
def api_departments():
    data = sb_get("departments", {"select": "*", "order": "dept_name.asc"})
    return jsonify(data)


# ── Events (with joined department name) ────────────────────
@app.route("/api/events")
def api_events():
    params = {
        "select": "*,departments(dept_name)",
        "order": "event_day.asc,event_time.asc",
    }
    # optional filters forwarded from query string
    day = request.args.get("event_day")
    cat = request.args.get("category")
    dept = request.args.get("dept_id")
    if day:
        params["event_day"] = f"eq.{day}"
    if cat:
        params["category"] = f"eq.{cat}"
    if dept:
        params["dept_id"] = f"eq.{dept}"
    data = sb_get("events", params)
    return jsonify(data)


@app.route("/api/events/<int:event_id>")
def api_event_detail(event_id):
    params = {"select": "*,departments(dept_name)", "event_id": f"eq.{event_id}"}
    data = sb_get("events", params)
    if not data:
        abort(404)
    return jsonify(data[0])


# ── Create event (coordinators) ─────────────────────────────
@app.route("/api/events", methods=["POST"])
def api_create_event():
    payload = request.get_json()
    required = ["event_name"]
    for f in required:
        if not payload.get(f):
            return jsonify({"error": f"Missing field: {f}"}), 400
    result = sb_post("events", payload)
    return jsonify(result), 201


# ── Update event (coordinators) ─────────────────────────────
@app.route("/api/events/<int:event_id>", methods=["PATCH"])
def api_update_event(event_id):
    payload = request.get_json()
    result = sb_patch("events", event_id, payload)
    return jsonify(result)


# ── Delete event (coordinators) ─────────────────────────────
@app.route("/api/events/<int:event_id>", methods=["DELETE"])
def api_delete_event(event_id):
    errors = []

    # Step 1: delete related results manually (in case cascade isn't set)
    pk_res = "event_id"
    r1 = requests.delete(
        f"{SUPABASE_URL}/rest/v1/results",
        headers={**HEADERS, "Prefer": "return=minimal"},
        params={pk_res: f"eq.{event_id}"},
        timeout=10
    )
    if not r1.ok:
        errors.append(f"results delete: {r1.status_code} {r1.text}")

    # Step 2: delete related participation rows
    r2 = requests.delete(
        f"{SUPABASE_URL}/rest/v1/participation",
        headers={**HEADERS, "Prefer": "return=minimal"},
        params={"event_id": f"eq.{event_id}"},
        timeout=10
    )
    if not r2.ok:
        errors.append(f"participation delete: {r2.status_code} {r2.text}")

    # Step 3: delete the event itself
    r3 = requests.delete(
        f"{SUPABASE_URL}/rest/v1/events",
        headers={**HEADERS, "Prefer": "return=minimal"},
        params={"event_id": f"eq.{event_id}"},
        timeout=10
    )
    if not r3.ok:
        errors.append(f"event delete: {r3.status_code} {r3.text}")
        return jsonify({"error": "Delete failed", "details": errors}), 500

    return jsonify({"deleted": event_id, "warnings": errors}), 200


# ── Participants ─────────────────────────────────────────────
@app.route("/api/participants")
def api_participants():
    params = {"select": "*", "order": "name.asc"}
    name_q = request.args.get("name")
    if name_q:
        params["name"] = f"ilike.*{name_q}*"
    data = sb_get("participants", params)
    return jsonify(data)


# ── Participation (registrations) ───────────────────────────
@app.route("/api/participation")
def api_participation():
    params = {
        "select": "*,participants(name,mail_id),events(event_name)",
    }
    event_id = request.args.get("event_id")
    if event_id:
        params["event_id"] = f"eq.{event_id}"
    data = sb_get("participation", params)
    return jsonify(data)


# ── Results ──────────────────────────────────────────────────
@app.route("/api/results")
def api_results():
    params = {
        "select": "*,events(event_name)",
        "order": "event_id.asc,position.asc",
    }
    event_id = request.args.get("event_id")
    winner   = request.args.get("winner_name")
    if event_id:
        params["event_id"] = f"eq.{event_id}"
    if winner:
        params["winner_name"] = f"ilike.*{winner}*"
    data = sb_get("results", params)
    return jsonify(data)


# ── Create result (coordinators) ─────────────────────────────
@app.route("/api/results", methods=["POST"])
def api_create_result():
    payload = request.get_json()
    required = ["event_id", "winner_name", "position"]
    for f in required:
        if not payload.get(f):
            return jsonify({"error": f"Missing field: {f}"}), 400
    result = sb_post("results", payload)
    return jsonify(result), 201


# ── Update result (coordinators) ─────────────────────────────
@app.route("/api/results/<int:result_id>", methods=["PATCH"])
def api_update_result(result_id):
    payload = request.get_json()
    result = sb_patch("results", result_id, payload)
    return jsonify(result)


# ── Management analytics ─────────────────────────────────────
@app.route("/api/analytics/school-participation")
def api_school_participation():
    """Participants per school"""
    data = sb_get("participants", {"select": "school"})
    counts = {}
    for row in data:
        s = row.get("school") or "Unknown"
        counts[s] = counts.get(s, 0) + 1
    result = [{"school": k, "count": v} for k, v in sorted(counts.items(), key=lambda x: -x[1])]
    return jsonify(result)


@app.route("/api/analytics/medal-tally")
def api_medal_tally():
    """Gold/Silver/Bronze per school"""
    data = sb_get("results", {"select": "winner_school_name,position"})
    tally = {}
    for row in data:
        school = row.get("winner_school_name") or "Unknown"
        pos    = row.get("position", "")
        if school not in tally:
            tally[school] = {"school": school, "gold": 0, "silver": 0, "bronze": 0}
        if pos == "1st":
            tally[school]["gold"]   += 1
        elif pos == "2nd":
            tally[school]["silver"] += 1
        elif pos == "3rd":
            tally[school]["bronze"] += 1
    ranked = sorted(tally.values(), key=lambda x: (-x["gold"], -x["silver"], -x["bronze"]))
    return jsonify(ranked)


@app.route("/api/analytics/events-per-school")
def api_events_per_school():
    """Number of events organised per school"""
    data = sb_get("events", {"select": "dept_id,departments(dept_name)"})
    counts = {}
    for row in data:
        name = (row.get("departments") or {}).get("dept_name", "Unknown")
        counts[name] = counts.get(name, 0) + 1
    result = [{"school": k, "count": v} for k, v in sorted(counts.items(), key=lambda x: -x[1])]
    return jsonify(result)


@app.route("/api/analytics/day-split")
def api_day_split():
    """Events on April 1 vs April 2"""
    data = sb_get("events", {"select": "event_day"})
    counts = {}
    for row in data:
        d = row.get("event_day") or "Unknown"
        counts[d] = counts.get(d, 0) + 1
    result = [{"day": k, "count": v} for k, v in sorted(counts.items())]
    return jsonify(result)


@app.route("/api/analytics/solo-group-split")
def api_solo_group_split():
    """Solo vs Group event split"""
    data = sb_get("events", {"select": "category"})
    counts = {}
    for row in data:
        c = row.get("category") or "Other"
        counts[c] = counts.get(c, 0) + 1
    result = [{"category": k, "count": v} for k, v in sorted(counts.items())]
    return jsonify(result)


@app.route("/api/analytics/top-events-by-registrations")
def api_top_events():
    """Top 10 events by participant count"""
    data = sb_get("participation", {"select": "event_id,events(event_name)"})
    counts = {}
    names  = {}
    for row in data:
        eid  = row.get("event_id")
        name = (row.get("events") or {}).get("event_name", f"Event {eid}")
        counts[eid] = counts.get(eid, 0) + 1
        names[eid]  = name
    ranked = sorted(counts.items(), key=lambda x: -x[1])[:10]
    result = [{"event": names[eid], "count": cnt} for eid, cnt in ranked]
    return jsonify(result)


@app.route("/api/analytics/medal-tally-clean")
def api_medal_tally_clean():
    """Gold/Silver/Bronze per school — splits combined school names so
       only the 6 canonical schools appear."""
    SIX = {
        "School of Arts, Humanities & Social Sciences",
        "School of Management Sciences",
        "School of Law, Governance & Public Policy",
        "School of Mathematics & Natural Sciences",
        "School of Biosciences",
        "School of Engineering",
    }
    data = sb_get("results", {"select": "winner_school_name,position"})
    tally = {s: {"school": s, "gold": 0, "silver": 0, "bronze": 0} for s in SIX}

    for row in data:
        raw = row.get("winner_school_name") or ""
        pos = row.get("position", "")
        # A result can be attributed to multiple schools (comma-separated)
        parts = [p.strip() for p in raw.split(",")]
        credited = [p for p in parts if p in SIX]
        if not credited:
            credited = list(SIX)[:1]   # fallback – shouldn't happen
        for school in credited:
            if pos == "1st":
                tally[school]["gold"]   += 1
            elif pos == "2nd":
                tally[school]["silver"] += 1
            elif pos == "3rd":
                tally[school]["bronze"] += 1

    ranked = sorted(tally.values(),
                    key=lambda x: (-x["gold"], -x["silver"], -x["bronze"]))
    return jsonify(ranked)


# ── Register student to event (coordinators) ─────────────────
@app.route("/api/register-student", methods=["POST"])
def api_register_student():
    payload = request.get_json()
    name   = (payload.get("name") or "").strip()
    mail   = (payload.get("mail_id") or "").strip().lower()
    phone  = (payload.get("phone_number") or "").strip() or None
    school = (payload.get("school") or "").strip() or None
    event_id = payload.get("event_id")

    if not name or not mail or not event_id:
        return jsonify({"error": "name, mail_id and event_id are required"}), 400

    # Upsert participant
    url_par = f"{SUPABASE_URL}/rest/v1/participants"
    h_upsert = {**HEADERS, "Prefer": "resolution=merge-duplicates,return=representation"}
    rp = requests.post(url_par, headers=h_upsert,
                       json={"name": name, "mail_id": mail,
                             "phone_number": phone, "school": school},
                       timeout=10)
    rp.raise_for_status()
    participant = rp.json()
    par_id = (participant[0] if isinstance(participant, list) else participant).get("participant_id")

    # Insert participation
    try:
        pr = requests.post(
            f"{SUPABASE_URL}/rest/v1/participation",
            headers=HEADERS,
            json={"participant_id": par_id, "event_id": int(event_id)},
            timeout=10
        )
        pr.raise_for_status()
    except requests.HTTPError as e:
        if pr.status_code == 409:
            return jsonify({"error": "Student already registered for this event"}), 409
        raise

    return jsonify({"ok": True, "participant_id": par_id}), 201
@app.route("/cu_logo.png")
def cu_logo():
    return send_from_directory(app.static_folder, "cu_logo.png")


# ════════════════════════════════════════════════════════════
if __name__ == "__main__":
    port = int(os.getenv("PORT", 5000))
    app.run(debug=os.getenv("FLASK_DEBUG", "false").lower() == "true",
            host="0.0.0.0", port=port)
