import operator
import json, os, sys, unicodedata, urllib.request, statistics as st, datetime as dt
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
    if not s15:
        continue
        if operator.lt(s15.get("MIN") or 99, 8):
        continue
