import json, os, statistics as st, datetime as dt
import feedparser
from espn_api.basketball import League

cfg = json.load(open("config.json"))
Y = cfg["season"]
CATS = ["FG%", "FT%", "3PM", "REB", "AST", "STL", "BLK", "TO", "PTS"]

lg = League(league_id=cfg["league_id"], year=Y,
            espn_s2=os.environ.get("ESPN_S2") or None,
            swid=os.environ.get("SWID") or None)

def avg(p, k):
    return (p.stats.get(f"{Y}_{k}") or {}).get("avg") or {}

# --- Buzz des experts (mentions dans les flux RSS) ---
text = ""
for url in cfg["rss"]:
    try:
        for e in feedparser.parse(url).entries[:60]:
            text += (e.get("title", "") + " " + e.get("summary", "")).lower() + " "
    except Exception as ex:
        print("RSS ignoré:", url, ex)

rows = []
for p in lg.free_agents(size=cfg["pool_size"]):
    s15, s7, tot = avg(p, "last_15"), avg(p, "last_7"), avg(p, "total")
    if (s15.get("MIN") or 0) < 10:
        continue
    games = None
    try:
        today = dt.date.today()
        games = sum(1 for g in p.schedule.values()
                    if 0 <= (g["date"].date() - today).days < 7)
    except Exception:
        pass
        rows.append({
        "name": p.name, "team": getattr(p, "proTeam", ""), "pos": getattr(p, "position", ""),
        "injury": getattr(p, "injuryStatus", ""), "owned": round(getattr(p, "percent_owned", 0) or 0, 1),
        "change": round(getattr(p, "percent_change", 0) or 0, 1),
        "min": round(s15.get("MIN") or 0, 1),
        "minTrend": round((s7.get("MIN") or 0) - (tot.get("MIN") or s15.get("MIN") or 0), 1),
        "games": games,
        "buzz": text.count(p.name.lower()),
        "rookie": p.name in cfg["rookies"],
        "stats": {c: round(s15.get(c) or 0, 2) for c in CATS},
        "_s": s15,
    })

# --- Valeurs brutes par catégorie ---
def raw(r, c):
    s = r["_s"]
    if c in ("FG%", "FT%"):
        m, a = ("FGM", "FGA") if c == "FG%" else ("FTM", "FTA")
        if s.get(a):
            return (s.get(m) or 0) - r["_lg"][c] * s[a]   # impact pondéré par le volume
        return s.get(c) or 0
    return s.get(c) or 0

for c in ("FG%", "FT%"):
    m, a = ("FGM", "FGA") if c == "FG%" else ("FTM", "FTA")
    tm = sum(r["_s"].get(m) or 0 for r in rows); ta = sum(r["_s"].get(a) or 0 for r in rows)
    for r in rows:
        r.setdefault("_lg", {})[c] = tm / ta if ta else 0

for c in CATS:
    vals = [raw(r, c) for r in rows]
    mu, sd = st.mean(vals), (st.pstdev(vals) or 1)
    for r in rows:
        z = (raw(r, c) - mu) / sd
        r.setdefault("z", {})[c] = round(-z if c == "TO" else z, 2)

for r in rows:
    del r["_s"], r["_lg"]

out = {"updated": dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"), "cats": CATS, "players": rows}
json.dump(out, open("docs/data.json", "w"), ensure_ascii=False)
print(len(rows), "joueurs écrits")
