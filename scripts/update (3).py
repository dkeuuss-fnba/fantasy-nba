import json, os, sys, operator, unicodedata, urllib.request, statistics as st, datetime as dt
from zoneinfo import ZoneInfo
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

# --- Matchs par équipe : reste de la semaine fantasy (lundi-dimanche) et semaine suivante ---
ALIAS = {"GSW": "GS", "NYK": "NY", "SAS": "SA", "NOP": "NO", "UTA": "UTAH", "WAS": "WSH", "PHO": "PHX"}
def norm(t):
    t = (t or "").upper()
    return ALIAS.get(t, t)

today = dt.datetime.now(ZoneInfo("America/New_York")).date()
monday = today - dt.timedelta(days=today.weekday())
this_end = monday + dt.timedelta(days=6)
next_end = monday + dt.timedelta(days=13)
print("AUJOURD'HUI (ET):", today, "| fin de semaine fantasy:", this_end, "| fin semaine suivante:", next_end)

g_now, g_next = {}, {}
nb_matchs = 0
for i in range((next_end - today).days + 1):
    d = today + dt.timedelta(days=i)
    try:
        url = ("https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
               f"?dates={d:%Y%m%d}")
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        data = json.load(urllib.request.urlopen(req, timeout=30))
        for ev in data.get("events", []):
            state = ((ev.get("status") or {}).get("type") or {}).get("state")
            if d == today and state != "pre":
                continue  # match déjà commencé ou terminé aujourd'hui
            nb_matchs += 1
            bucket = g_next if d > this_end else g_now
            for comp in ev.get("competitions", []):
                for c in comp.get("competitors", []):
                    ab = norm(c["team"]["abbreviation"])
                    bucket[ab] = bucket.get(ab, 0) + 1
    except Exception as ex:
        print("Calendrier indisponible pour", d, ":", ex)
print("CALENDRIER:", nb_matchs, "matchs | équipes sem. en cours:", len(g_now), "| sem. prochaine:", len(g_next))
have_cal = nb_matchs > 0

fas = lg.free_agents(size=cfg["pool_size"])
print("JOUEURS LIBRES RECUS:", len(fas))

rows = []
for p in fas:
    s15 = get_avg(p, "last_15") or get_avg(p, "last_30") or get_avg(p, "total")
    s7 = get_avg(p, "last_7")
    tot = get_avg(p, "total")
    if not s15 or operator.lt(s15.get("MIN") or 99, 8): continue
    team = getattr(p, "proTeam", "")
    rows.append({
        "name": p.name, "team": team, "pos": getattr(p, "position", ""),
        "injury": getattr(p, "injuryStatus", ""),
        "owned": round(getattr(p, "percent_owned", 0) or 0, 1),
        "change": round(getattr(p, "percent_change", 0) or 0, 1),
        "min": round(s15.get("MIN") or 0, 1),
        "minTrend": round((s7.get("MIN") or 0) - (tot.get("MIN") or s15.get("MIN") or 0), 1) if s7 else 0,
        "games": g_now.get(norm(team), 0) if have_cal else None,
        "gamesNext": g_next.get(norm(team), 0) if have_cal else None,
        "buzz": text.count(clean(p.name)),
        "rookie": p.name in cfg["rookies"],
        "stats": {c: round(s15.get(c) or 0, 2) for c in CATS},
        "_s": s15,
    })

print("JOUEURS RETENUS:", len(rows))
if not rows:
    print("Aucun joueur utilisable.")
    sys.exit(1)
print("EXEMPLE:", rows[0]["name"], rows[0]["team"], "-> reste semaine:", rows[0]["games"], "| semaine prochaine:", rows[0]["gamesNext"])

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

# --- Mon matchup en cours : état, matchs restants, projection, priorités automatiques ---
ALT = {"3PM": ["3PM", "3PTM", "3PT"], "TO": ["TO", "TOV"]}
def getc(stats, c):
    for k in ALT.get(c, [c]):
        v = (stats or {}).get(k)
        if v is not None:
            return v.get("value") if isinstance(v, dict) else v
    return None

def team_proj(team):
    tot = {c: 0.0 for c in CATS}
    games = 0
    for pl in getattr(team, "roster", []):
        slot = str(getattr(pl, "lineupSlot", "") or "")
        if slot in ("BE", "IR"):
            continue
        if getattr(pl, "injuryStatus", "") == "OUT":
            continue
        a = get_avg(pl, "last_15") or get_avg(pl, "total")
        n = g_now.get(norm(getattr(pl, "proTeam", "")), 0) if have_cal else 0
        games += n
        for c in CATS:
            if c not in ("FG%", "FT%"):
                tot[c] += (a.get(c) or 0) * n
    return tot, games

matchup = None
try:
    mp = lg.currentMatchupPeriod
    TID = cfg["team_id"]
    for b in lg.box_scores(matchup_period=mp):
        hid = getattr(b.home_team, "team_id", None)
        aid = getattr(b.away_team, "team_id", None) if b.away_team else None
        if TID not in (hid, aid):
            continue
        mine_home = (hid == TID)
        my_st = b.home_stats if mine_home else b.away_stats
        op_st = b.away_stats if mine_home else b.home_stats
        my_team = b.home_team if mine_home else b.away_team
        opp = b.away_team if mine_home else b.home_team
        print("MATCHUP: période", mp, "| clés stats:", list((my_st or {}).keys()))
        pm, gm = team_proj(my_team)
        po, go = team_proj(opp)
        print("MATCHS RESTANTS: moi", gm, "| adversaire", go)
        mc, auto = {}, {}
        for c in CATS:
            me, op = getc(my_st, c), getc(op_st, c)
            if me is None or op is None:
                continue
            if c in ("FG%", "FT%"):
                meP, opP = None, None
                fm, fo = me, op
                diff = fm - fo
                strong = abs(diff) > 0.03
            else:
                meP, opP = me + pm[c], op + po[c]
                diff = (opP - meP) if c == "TO" else (meP - opP)
                strong = abs(diff) > 0.15 * max(abs(opP), 1)
            if diff > 0:
                state = "win_big" if strong else "win_close"
            else:
                state = "lose_big" if strong else "lose_close"
            mc[c] = {"me": round(me, 3), "opp": round(op, 3),
                     "meP": None if meP is None else round(meP, 1),
                     "oppP": None if opP is None else round(opP, 1), "state": state}
            auto[c] = {"win_big": 0.5, "win_close": 2, "lose_close": 3, "lose_big": 0.5}[state]
        if mc:
            matchup = {"period": mp, "opponent": getattr(opp, "team_name", "Adversaire"),
                       "myTeam": getattr(my_team, "team_name", "Mon équipe"),
                       "myGames": gm, "oppGames": go, "cats": mc, "auto": auto}
        break
    print("MATCHUP lu:", bool(matchup))
except Exception as ex:
    print("Matchup indisponible:", ex)

now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
out = {"updated": now, "weekEnd": str(this_end), "cats": CATS, "matchup": matchup, "players": rows}
json.dump(out, open("docs/data.json", "w"), ensure_ascii=False)
print(len(rows), "joueurs écrits")
