import json, os, sys, operator, unicodedata, urllib.request, statistics as st, datetime as dt
import feedparser
from espn_api.basketball import League

cfg = json.load(open("config.json"))
Y = cfg["season"]
CATS = ["FG%", "FT%", "3PM", "REB", "AST", "STL", "BLK", "TO", "PTS"]

lg = League(league_id=cfg["league_id"], year=Y,
            espn_s2=os.environ.get("ESPN_S2") or None,
            swid=os.environ.get("SWID") or None)

def get_avg(p, suffix):
    for k, v in (p.stats or {}).items():
        if str(k).endswith(suffix) and isinstance(v, dict) and v.get("avg"):
            return v["avg"]
    return {}

def clean(s):
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).lower()

# --- Buzz des experts (mentions dans les flux d'actualité) ---
FEEDS = list(cfg["rss"]) + [
    "https://www.cbssports.com/rss/headlines/nba/",
    "https://sports.yahoo.com/nba/rss.xml",
]
text = ""
for url in FEEDS:
    try:
        feed = feedparser.parse(url, agent="Mozilla/5.0")
        print("FLUX", url, "->", len(feed.entries), "articles")
        for e in feed.entries[:100]:
            text += clean(e.get("title", "") + " " + e.get("summary", "")) + " "
    except Exception as ex:
        print("FLUX ignoré:", url, ex)

# --- Nombre de matchs par équipe sur les 7 prochains jours ---
ALIAS = {"GSW": "GS", "NYK": "NY", "SAS": "SA", "NOP": "NO", "UTA": "UTAH", "WAS": "WSH", "PHO": "PHX"}
def norm(t):
    t = (t or "").upper()
    return ALIAS.get(t, t)

team_games = {}
nb_matchs = 0
for i in range(7):
    d = dt.date.today() + dt.timedelta(days=i)
    try:
        url = ("https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
               f"?dates={d:%Y%m%d}")
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        data = json.load(urllib.request.urlopen(req, timeout=30))
        for ev in data.get("events", []):
            nb_matchs += 1
            for comp in ev.get("competitions", []):
                for c in comp.get("competitors", []):
                    ab = norm(c["team"]["abbreviation"])
                    team_games[ab] = team_games.get(ab, 0) + 1
    except Exception as ex:
        print("Calendrier indisponible pour", d, ":", ex)
print("CALENDRIER:", nb_matchs, "matchs,", len(team_games), "équipes:", sorted(team_games))

fas = lg.free_agents(size=cfg["pool_size"])
print("JOUEURS LIBRES RECUS:", len(fas))

rows = []
for p in fas:
    s15 = get_avg(p, "last_15") or get_avg(p, "last_30") or get_avg(p, "total")
    s7 = get_avg(p, "last_7")
    tot = get_avg(p, "total")
    if not s15 or operator.lt(s15.get("MIN") or 99, 8): continue
    team = getattr(p, "proTeam", "")
    games = team_games.get(norm(team)) if team_games else None
    rows.append({
        "name": p.name, "team": team, "pos": getattr(p, "position", ""),
        "injury": getattr(p, "injuryStatus", ""),
        "owned": round(getattr(p, "percent_owned", 0) or 0, 1),
        "change": round(getattr(p, "percent_change", 0) or 0, 1),
        "min": round(s15.get("MIN") or 0, 1),
        "minTrend": round((s7.get("MIN") or 0) - (tot.get("MIN") or s15.get("MIN") or 0), 1) if s7 else 0,
        "games": games,
        "buzz": text.count(clean(p.name)),
        "rookie": p.name in cfg["rookies"],
        "stats": {c: round(s15.get(c) or 0, 2) for c in CATS},
        "_s": s15,
    })

print("JOUEURS RETENUS:", len(rows))
if not rows:
    print("Aucun joueur utilisable.")
    sys.exit(1)
print("EXEMPLE équipe:", rows[0]["team"], "-> matchs:", rows[0]["games"])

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

now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
out = {"updated": now, "cats": CATS, "players": rows}
json.dump(out, open("docs/data.json", "w"), ensure_ascii=False)
print(len(rows), "joueurs écrits")
