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

# IPIP Big-Five Factor Markers, 50 items (Goldberg, 1992; ipip.ori.org, public domain), in the standard order
# and keying. Hinglish and Hindi wordings are our plain-language translations.
E, A, C, N, O = "Extraversion", "Agreeableness", "Conscientiousness", "Neuroticism", "Openness"
_L = [
    (E, False, "Am the life of the party.", "Mehfil ki jaan hota/hoti hoon.", "महफ़िल की जान होता/होती हूँ।"),
    (A, True, "Feel little concern for others.", "Doosron ki kam parwah karta/karti hoon.", "दूसरों की कम परवाह करता/करती हूँ।"),
    (C, False, "Am always prepared.", "Hamesha taiyaar rehta/rehti hoon.", "हमेशा तैयार रहता/रहती हूँ।"),
    (N, False, "Get stressed out easily.", "Jaldi tanaav mein aa jaata/jaati hoon.", "जल्दी तनाव में आ जाता/जाती हूँ।"),
    (O, False, "Have a rich vocabulary.", "Mere paas bahut shabd hain.", "मेरे पास बहुत शब्द हैं।"),
    (E, True, "Don't talk a lot.", "Zyada baat nahi karta/karti.", "ज़्यादा बात नहीं करता/करती।"),
    (A, False, "Am interested in people.", "Logon mein ruchi rakhta/rakhti hoon.", "लोगों में रुचि रखता/रखती हूँ।"),
    (C, True, "Leave my belongings around.", "Apna saamaan idhar-udhar chhod deta/deti hoon.", "अपना सामान इधर-उधर छोड़ देता/देती हूँ।"),
    (N, True, "Am relaxed most of the time.", "Zyadatar samay aaram se rehta/rehti hoon.", "ज़्यादातर समय आराम से रहता/रहती हूँ।"),
    (O, True, "Have difficulty understanding abstract ideas.", "Gehre ya kaalpanik vichar samajhne mein mushkil hoti hai.",
     "गहरे या काल्पनिक विचार समझने में मुश्किल होती है।"),
    (E, False, "Feel comfortable around people.", "Logon ke beech sahaj rehta/rehti hoon.", "लोगों के बीच सहज रहता/रहती हूँ।"),
    (A, True, "Insult people.", "Logon ka apmaan kar deta/deti hoon.", "लोगों का अपमान कर देता/देती हूँ।"),
    (C, False, "Pay attention to details.", "Chhoti-chhoti baaton par dhyan deta/deti hoon.", "छोटी-छोटी बातों पर ध्यान देता/देती हूँ।"),
    (N, False, "Worry about things.", "Baaton ki chinta karta/karti hoon.", "बातों की चिंता करता/करती हूँ।"),
    (O, False, "Have a vivid imagination.", "Meri kalpana bahut tez hai.", "मेरी कल्पना बहुत तेज़ है।"),
    (E, True, "Keep in the background.", "Peeche rehna pasand karta/karti hoon.", "पीछे रहना पसंद करता/करती हूँ।"),
    (A, False, "Sympathize with others' feelings.", "Doosron ki bhaavnaon ko samajhta/samajhti hoon.", "दूसरों की भावनाओं को समझता/समझती हूँ।"),
    (C, True, "Make a mess of things.", "Kaam bigaad deta/deti hoon.", "काम बिगाड़ देता/देती हूँ।"),
    (N, True, "Seldom feel blue.", "Kam hi udaas hota/hoti hoon.", "कम ही उदास होता/होती हूँ।"),
    (O, True, "Am not interested in abstract ideas.", "Kaalpanik vicharon mein ruchi nahi.", "काल्पनिक विचारों में रुचि नहीं।"),
    (E, False, "Start conversations.", "Baatcheet khud shuru karta/karti hoon.", "बातचीत ख़ुद शुरू करता/करती हूँ।"),
    (A, True, "Am not interested in other people's problems.", "Doosron ki pareshaniyon mein ruchi nahi.", "दूसरों की परेशानियों में रुचि नहीं।"),
    (C, False, "Get chores done right away.", "Kaam turant nipta deta/deti hoon.", "काम तुरंत निपटा देता/देती हूँ।"),
    (N, False, "Am easily disturbed.", "Jaldi pareshaan ho jaata/jaati hoon.", "जल्दी परेशान हो जाता/जाती हूँ।"),
    (O, False, "Have excellent ideas.", "Mere vichar bahut achhe hote hain.", "मेरे विचार बहुत अच्छे होते हैं।"),
    (E, True, "Have little to say.", "Kehne ko kam hota hai.", "कहने को कम होता है।"),
    (A, False, "Have a soft heart.", "Mera dil naram hai.", "मेरा दिल नरम है।"),
    (C, True, "Often forget to put things back in their proper place.", "Cheezein wapas jagah par rakhna bhool jaata/jaati hoon.",
     "चीज़ें वापस जगह पर रखना भूल जाता/जाती हूँ।"),
    (N, False, "Get upset easily.", "Jaldi naraaz ya dukhi ho jaata/jaati hoon.", "जल्दी नाराज़ या दुखी हो जाता/जाती हूँ।"),
    (O, True, "Do not have a good imagination.", "Meri kalpana achhi nahi hai.", "मेरी कल्पना अच्छी नहीं है।"),
    (E, False, "Talk to a lot of different people at parties.", "Dawat ya mele mein bahut logon se baat karta/karti hoon.",
     "दावत या मेले में बहुत लोगों से बात करता/करती हूँ।"),
    (A, True, "Am not really interested in others.", "Doosron mein zyada ruchi nahi rakhta/rakhti.", "दूसरों में ज़्यादा रुचि नहीं रखता/रखती।"),
    (C, False, "Like order.", "Vyavastha pasand hai.", "व्यवस्था पसंद है।"),
    (N, False, "Change my mood a lot.", "Mera mood baar-baar badalta hai.", "मेरा मूड बार-बार बदलता है।"),
    (O, False, "Am quick to understand things.", "Baatein jaldi samajh jaata/jaati hoon.", "बातें जल्दी समझ जाता/जाती हूँ।"),
    (E, True, "Don't like to draw attention to myself.", "Apni taraf dhyan kheenchna pasand nahi.", "अपनी तरफ़ ध्यान खींचना पसंद नहीं।"),
    (A, False, "Take time out for others.", "Doosron ke liye samay nikaalta/nikaalti hoon.", "दूसरों के लिए समय निकालता/निकालती हूँ।"),
    (C, True, "Shirk my duties.", "Apni zimmedaari se bachta/bachti hoon.", "अपनी ज़िम्मेदारी से बचता/बचती हूँ।"),
    (N, False, "Have frequent mood swings.", "Mann jaldi-jaldi badalta hai.", "मन जल्दी-जल्दी बदलता है।"),
    (O, False, "Use difficult words.", "Kathin shabd istemaal karta/karti hoon.", "कठिन शब्द इस्तेमाल करता/करती हूँ।"),
    (E, False, "Don't mind being the center of attention.", "Sabka dhyan mujh par ho to bura nahi lagta.", "सबका ध्यान मुझ पर हो तो बुरा नहीं लगता।"),
    (A, False, "Feel others' emotions.", "Doosron ki bhaavnayein mehsoos karta/karti hoon.", "दूसरों की भावनाएँ महसूस करता/करती हूँ।"),
    (C, False, "Follow a schedule.", "Samay-saarni ke hisaab se chalta/chalti hoon.", "समय-सारणी के हिसाब से चलता/चलती हूँ।"),
    (N, False, "Get irritated easily.", "Jaldi chidh jaata/jaati hoon.", "जल्दी चिढ़ जाता/जाती हूँ।"),
    (O, False, "Spend time reflecting on things.", "Baaton par sochne mein samay lagata/lagati hoon.", "बातों पर सोचने में समय लगाता/लगाती हूँ।"),
    (E, True, "Am quiet around strangers.", "Anjaan logon ke saamne chup rehta/rehti hoon.", "अनजान लोगों के सामने चुप रहता/रहती हूँ।"),
    (A, False, "Make people feel at ease.", "Logon ko sahaj mehsoos karaata/karaati hoon.", "लोगों को सहज महसूस कराता/कराती हूँ।"),
    (C, False, "Am exacting in my work.", "Apne kaam mein bahut sateek hoon.", "अपने काम में बहुत सटीक हूँ।"),
    (N, False, "Often feel blue.", "Aksar udaas rehta/rehti hoon.", "अक्सर उदास रहता/रहती हूँ।"),
    (O, False, "Am full of ideas.", "Vicharon se bhara/bhari hoon.", "विचारों से भरा/भरी हूँ।"),
]
ITEMS50 = [{"id": f"p{i + 1}", "trait": t, "reverse": r, "text": en, "text_hinglish": hg, "text_hi": hi}
           for i, (t, r, en, hg, hi) in enumerate(_L)]
SHORT_TEXT = {  # the ten-item form, translated
    "e1": ("Mehfil ki jaan hota/hoti hoon.", "महफ़िल की जान होता/होती हूँ।"),
    "e2": ("Zyada baat nahi karta/karti.", "ज़्यादा बात नहीं करता/करती।"),
    "a1": ("Doosron ki bhaavnaon ko samajhta/samajhti hoon.", "दूसरों की भावनाओं को समझता/समझती हूँ।"),
    "a2": ("Logon ka apmaan kar deta/deti hoon.", "लोगों का अपमान कर देता/देती हूँ।"),
    "c1": ("Hamesha taiyaar rehta/rehti hoon.", "हमेशा तैयार रहता/रहती हूँ।"),
    "c2": ("Apna saamaan idhar-udhar chhod deta/deti hoon.", "अपना सामान इधर-उधर छोड़ देता/देती हूँ।"),
    "n1": ("Jaldi tanaav mein aa jaata/jaati hoon.", "जल्दी तनाव में आ जाता/जाती हूँ।"),
    "n2": ("Zyadatar samay aaram se rehta/rehti hoon.", "ज़्यादातर समय आराम से रहता/रहती हूँ।"),
    "o1": ("Meri kalpana bahut tez hai.", "मेरी कल्पना बहुत तेज़ है।"),
    "o2": ("Kaalpanik vicharon mein ruchi nahi.", "काल्पनिक विचारों में रुचि नहीं।"),
}
for _i in ITEMS:
    _i["text_hinglish"], _i["text_hi"] = SHORT_TEXT[_i["id"]]
FORMS = {"10": ITEMS, "50": ITEMS50}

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


def items(form: str = "10", lang: str = "en") -> dict:
    src = FORMS[form]
    key = {"en": "text", "hinglish": "text_hinglish", "hi": "text_hi"}.get(lang, "text")
    return {"form": form, "items": [{"id": i["id"], "trait": i["trait"], "text": i[key], "text_en": i["text"]} for i in src],
            "scale": SCALE, "source": f"IPIP Big-Five Factor Markers (public domain), {len(src) // 5} items per trait",
            "boundary": BOUNDARY if form == "10" else BOUNDARY.replace("A ten-item", "A fifty-item")}


def score(answers: dict[str, int]) -> dict:
    form = ITEMS50 if any(k.startswith("p") for k in answers) else ITEMS
    missing = [i["id"] for i in form if i["id"] not in answers]
    if missing:
        raise invalid(f"Answer every item (missing: {', '.join(missing[:8])}{'…' if len(missing) > 8 else ''})", "answers")
    if set(answers) - {i["id"] for i in form}:
        raise invalid("Unknown item in answers", "answers")
    out = {}
    for t in TRAITS:
        vals = []
        for i in form:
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
