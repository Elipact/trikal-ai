"""Big Five self-assessment (10 items) and if-then habit plans with daily reflections.

Items: ten items from the IPIP Big-Five Factor Markers (Goldberg, 1992; International Personality Item
Pool, public domain), two per trait, one keyed positively and one reversed. Two items per trait give
only a rough picture: there are no norms here, so no percentiles are claimed. Scores are the mean on
the 1-5 scale and the same mean as a share of the scale (0-100).

Habit planning uses implementation intentions ("If <cue>, then I will <action>"), a technique with
good research support for turning intentions into behaviour (Gollwitzer and Sheeran, 2006).

This is not a clinical test or a diagnosis. For distress or a mental-health concern, see a qualified
professional.
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import date, timedelta

from core import db
from core.errors import invalid, not_found

TRAITS = ["Openness", "Conscientiousness", "Extraversion", "Agreeableness", "Neuroticism"]
ITEMS = [
    {"id": "e1", "trait": "Extraversion", "text": "Am the life of the party.", "reverse": False},
    {"id": "e2", "trait": "Extraversion", "text": "Don't talk a lot.", "reverse": True},
    {"id": "a1", "trait": "Agreeableness", "text": "Sympathize with others' feelings.", "reverse": False},
    {"id": "a2", "trait": "Agreeableness", "text": "Insult people.", "reverse": True},
    {"id": "c1", "trait": "Conscientiousness", "text": "Am always prepared.", "reverse": False},
    {"id": "c2", "trait": "Conscientiousness", "text": "Leave my belongings around.", "reverse": True},
    {"id": "n1", "trait": "Neuroticism", "text": "Get stressed out easily.", "reverse": False},
    {"id": "n2", "trait": "Neuroticism", "text": "Am relaxed most of the time.", "reverse": True},
    {"id": "o1", "trait": "Openness", "text": "Have a vivid imagination.", "reverse": False},
    {"id": "o2", "trait": "Openness", "text": "Am not interested in abstract ideas.", "reverse": True},
]
SCALE = {1: "Very inaccurate", 2: "Moderately inaccurate", 3: "Neither accurate nor inaccurate",
         4: "Moderately accurate", 5: "Very accurate"}
DESCRIBES = {
    "Openness": "curiosity, imagination, interest in ideas and art",
    "Conscientiousness": "organisation, reliability, planning",
    "Extraversion": "sociability, talkativeness, seeking stimulation",
    "Agreeableness": "warmth, cooperation, consideration for others",
    "Neuroticism": "tendency to feel stress, worry and low mood (the opposite pole is emotional stability)",
}
HABIT_IDEAS = {
    "Openness": "If I finish dinner, then I will read five pages of something new.",
    "Conscientiousness": "If I sit down at my desk, then I will write the day's three tasks first.",
    "Extraversion": "If I have lunch, then I will message one friend.",
    "Agreeableness": "If someone disagrees with me, then I will repeat their point before answering.",
    "Neuroticism": "If I notice myself worrying, then I will take five slow breaths and write the worry down.",
}
BOUNDARY = ("A ten-item self-report gives a rough, momentary picture of broad traits. It is not a diagnosis and says nothing "
            "about worth or future. For persistent distress, please talk to a qualified mental-health professional.")


def items() -> dict:
    return {"items": [{k: v for k, v in i.items() if k != "reverse"} for i in ITEMS], "scale": SCALE,
            "source": "IPIP Big-Five Factor Markers (public domain), two items per trait", "boundary": BOUNDARY}


def score(answers: dict[str, int]) -> dict:
    missing = [i["id"] for i in ITEMS if i["id"] not in answers]
    if missing:
        raise invalid(f"Answer every item (missing: {', '.join(missing)})", "answers")
    if set(answers) - {i["id"] for i in ITEMS}:
        raise invalid("Unknown item in answers", "answers")
    out = {}
    for t in TRAITS:
        vals = []
        for i in ITEMS:
            if i["trait"] == t:
                a = answers[i["id"]]
                if not isinstance(a, int) or isinstance(a, bool) or not 1 <= a <= 5:
                    raise invalid("Each answer must be a whole number from 1 to 5", i["id"])
                vals.append(6 - a if i["reverse"] else a)
        mean = sum(vals) / len(vals)
        out[t] = {"mean": round(mean, 2), "percent_of_scale": round((mean - 1) / 4 * 100), "describes": DESCRIBES[t],
                  "habit_idea": HABIT_IDEAS[t]}
    return out


def save_result(conn: sqlite3.Connection, owner_id: str, answers: dict[str, int], label: str = "") -> dict:
    scores = score(answers)
    rid, ts = db.new_id(), db.now()
    conn.execute("INSERT INTO big_five_results(id,owner_id,label,answers_json,scores_json,created_at) VALUES(?,?,?,?,?,?)",
                 (rid, owner_id, " ".join(label.split())[:100], json.dumps(answers), json.dumps(scores), ts))
    db.audit(conn, owner_id, "psychology.big_five.save", "big_five_result", rid, {})
    return {"id": rid, "label": label, "scores": scores, "created_at": ts, "boundary": BOUNDARY}


def results(conn: sqlite3.Connection, owner_id: str) -> list[dict]:
    return [{"id": r["id"], "label": r["label"], "scores": json.loads(r["scores_json"]), "created_at": r["created_at"]}
            for r in db.rows(conn, "SELECT * FROM big_five_results WHERE owner_id=? ORDER BY created_at DESC LIMIT 50",
                             (owner_id,))]


def delete_result(conn: sqlite3.Connection, owner_id: str, rid: str) -> dict:
    if not conn.execute("DELETE FROM big_five_results WHERE id=? AND owner_id=?", (rid, owner_id)).rowcount:
        raise not_found("Result")
    return {"deleted": rid}


# ---- habits ------------------------------------------------------------------------------------------

def _text(v: str, field: str, limit: int = 200) -> str:
    t = " ".join((v or "").split())
    if not t:
        raise invalid(f"{field} is required", field)
    if len(t) > limit:
        raise invalid(f"{field} is longer than {limit} characters", field)
    return t


def _plan(conn, owner_id, pid) -> dict:
    row = db.one(conn, "SELECT * FROM habit_plans WHERE id=? AND owner_id=?", (pid, owner_id))
    if not row:
        raise not_found("Habit plan")
    return row


def _streak(days_done: set[str], today: date) -> int:
    n, d = 0, today
    if d.isoformat() not in days_done:
        d -= timedelta(days=1)
    while d.isoformat() in days_done:
        n, d = n + 1, d - timedelta(days=1)
    return n


def plans(conn: sqlite3.Connection, owner_id: str, today: date | None = None) -> list[dict]:
    today = today or date.today()
    out = []
    for p in db.rows(conn, "SELECT * FROM habit_plans WHERE owner_id=? ORDER BY active DESC, created_at DESC", (owner_id,)):
        logs = db.rows(conn, "SELECT day, done, reflection FROM habit_logs WHERE plan_id=? AND owner_id=? ORDER BY day DESC LIMIT 60",
                       (p["id"], owner_id))
        done = {r["day"] for r in logs if r["done"]}
        last30 = [r for r in logs if r["day"] >= (today - timedelta(days=29)).isoformat()]
        out.append({"id": p["id"], "cue": p["cue"], "action": p["action"], "area": p["area"], "active": bool(p["active"]),
                    "sentence": f"If {p['cue']}, then I will {p['action']}.", "created_at": p["created_at"],
                    "streak_days": _streak(done, today), "done_last_30_days": sum(1 for r in last30 if r["done"]),
                    "logged_last_30_days": len(last30), "logs": [dict(r) | {"done": bool(r["done"])} for r in logs[:14]]})
    return out


def add_plan(conn: sqlite3.Connection, owner_id: str, cue: str, action: str, area: str = "") -> dict:
    cue = re.sub(r"^(if|agar)\s+", "", _text(cue, "cue"), flags=re.I).rstrip(",")
    action = re.sub(r"^(then\s+)?(i\s+will|main)\s+", "", _text(action, "action"), flags=re.I).rstrip(".")
    if conn.execute("SELECT COUNT(*) FROM habit_plans WHERE owner_id=? AND active=1", (owner_id,)).fetchone()[0] >= 20:
        raise invalid("At most 20 active habit plans; pause one first", "cue")
    pid, ts = db.new_id(), db.now()
    conn.execute("INSERT INTO habit_plans(id,owner_id,cue,action,area,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                 (pid, owner_id, cue, action, " ".join((area or "").split())[:60], ts, ts))
    db.audit(conn, owner_id, "psychology.habit.add", "habit_plan", pid, {})
    return next(p for p in plans(conn, owner_id) if p["id"] == pid)


def update_plan(conn: sqlite3.Connection, owner_id: str, pid: str, active: bool | None) -> dict:
    _plan(conn, owner_id, pid)
    if active is not None:
        conn.execute("UPDATE habit_plans SET active=?, updated_at=? WHERE id=?", (int(active), db.now(), pid))
    return next(p for p in plans(conn, owner_id) if p["id"] == pid)


def delete_plan(conn: sqlite3.Connection, owner_id: str, pid: str) -> dict:
    _plan(conn, owner_id, pid)
    conn.execute("DELETE FROM habit_plans WHERE id=?", (pid,))
    return {"deleted": pid}


def log(conn: sqlite3.Connection, owner_id: str, pid: str, day: date, done: bool, reflection: str = "",
        today: date | None = None) -> dict:
    _plan(conn, owner_id, pid)
    today = today or date.today()
    if day > today or day < today - timedelta(days=60):
        raise invalid("The day must be today or within the last 60 days", "day")
    text = " ".join((reflection or "").split())
    if len(text) > 1000:
        raise invalid("The reflection is longer than 1000 characters", "reflection")
    conn.execute("INSERT INTO habit_logs(id,owner_id,plan_id,day,done,reflection,created_at) VALUES(?,?,?,?,?,?,?) "
                 "ON CONFLICT(plan_id, day) DO UPDATE SET done=excluded.done, reflection=excluded.reflection",
                 (db.new_id(), owner_id, pid, day.isoformat(), int(done), text, db.now()))
    return next(p for p in plans(conn, owner_id, today) if p["id"] == pid)
