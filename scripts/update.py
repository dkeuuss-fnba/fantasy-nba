import json, os, sys, statistics as st, datetime as dt
import feedparser
from espn_api.basketball import League

cfg = json.load(open("config.json"))
Y = cfg["season"]
CATS = ["FG%", "FT%", "3PM", "REB", "AST", "STL", "BLK", "TO", "PTS"]

lg = League(league_id=cfg["league_id"], year=Y,
            espn_s2=os.environ.get("ESPN_S2") or None,
            swid=os.environ.get("SWID") or None)

def get_avg(p, suffix):
    # cherche une période de stats (ex: last_15), quelle que soit l'année dans le nom
    for k, v in (p.stats or {}).items():
        if str(k).endswith(suffix) and isinstance(v, dict) and v.get("avg"):
            return v["avg"]
    return {}

# --- Buzz des experts (mentions dans les flux RSS) ---
text = ""
for url in cfg["rss"]:
    try:
        for e in feedparser.parse(url).entries[:60]:
            text += (e.get("title", "") + " " + e.get("summary", "")).lower() + " "
    except Exception as ex:
        print("RSS ignoré:", url, ex)

fas = lg.free_agents(size=cfg["pool_size"])
print("JOUEURS LIBRES RECUS:", len(fas))
if fas:
    p0 = fas[0]
    print("EXEMPLE:", p0.name, "| cles stats:", list((p0.stats or {}).keys()))
    for k, v in (p0.stats or {}).items():
        print("  ", k, "->", list((v.get("avg") or {}).keys())[:20] if isinstance(v, dict) else v)

rows = []
for p in fas:
    s15 = get_avg(p, "last_15") or get_avg(p, "last_30") or get_avg(p, "total")
    s7 = get_avg(p, "last_7")
    tot = get_avg(p, "total")
    if not s15:
        continue
    if (s15.get("MIN") or 99) < 8:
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
        "injury": getattr(p, "injuryStatus", ""),
        "owned": round(getattr(p, "percent_owned", 0) or 0, 1),
        "change": round(getattr(p, "percent_change", 0) or 0, 1),
        "min": round(s15.get("MIN") or 0, 1),
        "minTrend": round((s7.get("MIN") or 0) - (tot.get("MIN") or s15.get("MIN") or 0), 1) if s7 else 0,
        "games": games,
        "buzz": text.count(p.name.lower()),
        "rookie": p.name in cfg["rookies"],
        "stats": {c: round(s15.get(c) or 0, 2) for c in CATS},
        "_s": s15,
    })

print("JOUEURS RETENUS:", len(rows))
if not rows:
    print("Aucun joueur utilisable : voir les cles de stats ci-dessus.")
    sys.exit(1)

def raw(r, c):
    s = r["_s"]
    if c in ("FG%", "FT%"):
        m, a = ("FGM", "FGA") if c == "FG%" else ("FTM", "FTA")
        if s.get(a):
            return (s.get(m) or 0) - r["_lg"][c] * s[a]
        return s.get(c) or 0
    return s.get(c) or 0

for c in ("FG%", "FT%"):
    m, a = ("FGM", "FGA") if c == "FG%" else ("FTM", "FTA")
    tm = sum(r["_s"].get(m) or 0 for r in rows)
    ta = sum(r["_s"].get(a) or 0 for r in rows)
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
