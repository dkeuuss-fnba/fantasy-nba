import math, time, json, os, sys, operator, unicodedata, urllib.request, statistics as st, datetime as dt
from zoneinfo import ZoneInfo
import feedparser
from espn_api.basketball import League

try:
    sys.stdout.reconfigure(line_buffering=True)
except Exception:
    pass
cfg = json.load(open("config.json"))
Y = cfg["season"]
TID = cfg["team_id"]
CATS = ["FG%", "FT%", "3PM", "REB", "AST", "STL", "BLK", "TO", "PTS"]
PCT = ("FG%", "FT%")
DAYS = ["lun", "mar", "mer", "jeu", "ven", "sam", "dim"]

lg = League(league_id=cfg["league_id"], year=Y,
            espn_s2=os.environ.get("ESPN_S2") or None,
            swid=os.environ.get("SWID") or None)

def http_json(url, headers=None, timeout=30):
    h = {"User-Agent": "Mozilla/5.0"}
    h.update(headers or {})
    return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout))

def get_avg(p, suffix):
    for k, v in (p.stats or {}).items():
        if str(k).endswith(suffix) and isinstance(v, dict) and v.get("avg"):
            return v["avg"]
    return {}

def clean(s):
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).lower().replace("’", "'").strip()

ALIAS = {"GSW": "GS", "NYK": "NY", "SAS": "SA", "NOP": "NO", "UTA": "UTAH", "WAS": "WSH", "PHO": "PHX"}
def norm(t):
    t = (t or "").upper()
    return ALIAS.get(t, t)

CV = {"PTS": 0.38, "REB": 0.5, "AST": 0.55, "STL": 0.85, "BLK": 1.0, "3PM": 0.75, "TO": 0.6}
BL_KEYS = list(CATS) + ["MIN", "FGM", "FGA", "FTM", "FTA"]
def _num(x):
    try:
        return float(x)
    except Exception:
        return 0.0
def blend(p):
    try:
        parts = [(get_avg(p, k), w) for k, w in (("last_15", 0.45), ("total", 0.30), ("last_7", 0.25))]
        parts = [(a, w) for a, w in parts if isinstance(a, dict) and a]
        if not parts:
            return {}
        tw = sum(w for _, w in parts)
        return {k: sum(_num(a.get(k)) * w for a, w in parts) / tw for k in BL_KEYS}
    except Exception:
        return {}
def play_prob(p):
    stt = str(getattr(p, "injuryStatus", "") or "")
    if stt in ("OUT", "SUSPENSION", "INJURY_RESERVE"):
        return 0.0
    return 0.7 if stt == "DAY_TO_DAY" else 1.0
def Phi(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))

# ---------- Buzz (flux d'actualité) ----------
FEEDS = list(cfg["rss"]) + ["https://www.cbssports.com/rss/headlines/nba/", "https://sports.yahoo.com/nba/rss.xml"]
text = ""
for url in FEEDS:
    try:
        feed = feedparser.parse(url, agent="Mozilla/5.0")
        print("FLUX", url, "->", len(feed.entries), "articles")
        for e in feed.entries[:100]:
            text += clean(e.get("title", "") + " " + e.get("summary", "")) + " "
    except Exception as ex:
        print("FLUX ignoré:", url, ex)

# ---------- Calendrier : semaine fantasy (lundi-dimanche), jour par jour ----------
today = dt.datetime.now(ZoneInfo("America/New_York")).date()
monday = today - dt.timedelta(days=today.weekday())
this_end = monday + dt.timedelta(days=6)
next_end = monday + dt.timedelta(days=13)
print("AUJOURD'HUI (ET):", today, "| fin de semaine fantasy:", this_end)

g_now, g_next, played, sched = {}, {}, {}, {}
nb_matchs = 0
for i in range((next_end - monday).days + 1):
    d = monday + dt.timedelta(days=i)
    try:
        data = http_json("https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
                         f"?dates={d:%Y%m%d}")
        for ev in data.get("events", []):
            state = ((ev.get("status") or {}).get("type") or {}).get("state")
            started = (today > d) or (d == today and state != "pre")
            for comp in ev.get("competitions", []):
                for c in comp.get("competitors", []):
                    ab = norm(c["team"]["abbreviation"])
                    if started:
                        played[ab] = played.get(ab, 0) + 1
                    else:
                        nb_matchs += 1
                        sched.setdefault(ab, []).append(d)
                        bucket = g_next if d > this_end else g_now
                        bucket[ab] = bucket.get(ab, 0) + 1
    except Exception as ex:
        print("Calendrier indisponible pour", d, ":", ex)
have_cal = nb_matchs > 0
print("CALENDRIER: matchs à venir:", nb_matchs, "| équipes:", len(sched))

# ---------- Rookies automatiques ----------
rookie_names = set(clean(n) for n in cfg["rookies"])
auto_rk = 0
nba_teams = []
for tid in range(1, 31):
    try:
        data = http_json(f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/{tid}/roster")
        tm = data.get("team") or {}
        pls = []
        raw_ath = []
        for a in data.get("athletes", []):
            if isinstance(a, dict) and isinstance(a.get("items"), list):
                raw_ath.extend(a["items"])
            else:
                raw_ath.append(a)
        for a in raw_ath:
            if not isinstance(a, dict):
                continue
            exp = (a.get("experience") or {}).get("years")
            if exp == 0:
                rookie_names.add(clean(a.get("fullName", "")))
                auto_rk += 1
            pos = a.get("position")
            pls.append({"name": a.get("fullName", ""), "pos": (pos.get("abbreviation") if isinstance(pos, dict) else pos) or "",
                        "jersey": a.get("jersey", ""), "exp": exp, "id": a.get("id")})
        co = data.get("coach") or []
        coach = ""
        if co and isinstance(co[0], dict):
            coach = ((co[0].get("firstName") or "") + " " + (co[0].get("lastName") or "")).strip()
        nba_teams.append({"abbr": tm.get("abbreviation") or str(tid), "name": tm.get("displayName") or ("Équipe " + str(tid)),
                          "coach": coach, "players": [p for p in pls if p["name"]]})
    except Exception:
        pass
print("ROOKIES détectés automatiquement:", auto_rk)
print("CATALOGUE NBA:", len(nba_teams), "équipes,", sum(len(t["players"]) for t in nba_teams), "joueurs,", sum(1 for t in nba_teams if t["coach"]), "entraîneurs")

# ---------- Vrai % de détention et tendance ----------
own = {}
try:
    filt = {"players": {"filterStatus": {"value": ["FREEAGENT", "WAIVERS"]}, "limit": 300,
                        "sortPercOwned": {"sortPriority": 1, "sortAsc": False}}}
    hdr = {"X-Fantasy-Filter": json.dumps(filt)}
    s2, sw = os.environ.get("ESPN_S2"), os.environ.get("SWID")
    if s2 and sw:
        hdr["Cookie"] = f"espn_s2={s2}; SWID={sw}"
    data = http_json("https://lm-api-reads.fantasy.espn.com/apis/v3/games/fba/seasons/"
                     f"{Y}/segments/0/leagues/{cfg['league_id']}?view=kona_player_info", hdr)
    for e in data.get("players", []):
        pl = e.get("player") or {}
        o = pl.get("ownership") or {}
        own[clean(pl.get("fullName", ""))] = (o.get("percentOwned"), o.get("percentChange"))
    print("DETENTION lue pour", len(own), "joueurs")
except Exception as ex:
    print("Détention indisponible:", ex)

# ---------- Salaires (tous les rosters de la ligue) ----------
salary, all_sal, payroll, no_sal = {}, [], {}, []
OVR = {clean(k): v for k, v in (cfg.get("salary_overrides") or {}).items()}
SRC = cfg.get("salary_source", "auto")   # auto | waiver | bid | keeper | future
try:
    hdr2 = {}
    s2, sw = os.environ.get("ESPN_S2"), os.environ.get("SWID")
    if s2 and sw:
        hdr2["Cookie"] = f"espn_s2={s2}; SWID={sw}"
    data = http_json("https://lm-api-reads.fantasy.espn.com/apis/v3/games/fba/seasons/"
                     f"{Y}/segments/0/leagues/{cfg['league_id']}?view=mRoster&view=mDraftDetail&view=mSettings&view=mTeam", hdr2)
    id2name, owner_of, vals, raw_e = {}, {}, {}, {}
    shown = 0
    for t in data.get("teams", []):
        owner = t.get("name") or ((t.get("location") or "") + " " + (t.get("nickname") or "")).strip() or str(t.get("id"))
        for e in (t.get("roster") or {}).get("entries", []):
            pe = e.get("playerPoolEntry") or {}
            nm = clean((pe.get("player") or {}).get("fullName", ""))
            id2name[e.get("playerId")] = nm
            owner_of[nm] = owner
            raw_e[nm] = e
            vals[nm] = {"keeper": pe.get("keeperValue"), "future": pe.get("keeperValueFuture"), "bid": None, "wbid": None,
                        "label": (pe.get("player") or {}).get("fullName", nm)}
            if shown == 0:
                print("CHAMPS ENTREE:", sorted(e.keys()))
                print("CHAMPS PLAYERPOOLENTRY:", sorted(pe.keys()))
                shown = 1
    for pk in (data.get("draftDetail") or {}).get("picks", []):
        nm = id2name.get(pk.get("playerId"))
        if nm in vals and pk.get("bidAmount"):
            vals[nm]["bid"] = pk["bidAmount"]
    # prix payé lors d'un ajout par waiver (dernier ajout connu de chaque joueur)
    try:
        base = ("https://lm-api-reads.fantasy.espn.com/apis/v3/games/fba/seasons/"
                f"{Y}/segments/0/leagues/{cfg['league_id']}")
        txd = http_json(base + "?view=mTransactions2", hdr2)
        txs = txd.get("transactions", [])
        wb = {}
        for tr in sorted(txs, key=lambda x: x.get("proposedDate", 0)):
            if tr.get("status") not in (None, "EXECUTED"):
                continue
            for it in tr.get("items", []):
                if it.get("type") == "ADD" and tr.get("bidAmount") is not None:
                    wb[it.get("playerId")] = tr.get("bidAmount")
        for pid, amt in wb.items():
            nm = id2name.get(pid)
            if nm in vals:
                vals[nm]["wbid"] = amt
        print("TRANSACTIONS lues:", len(txs), "| joueurs avec enchère waiver:", sum(1 for v in vals.values() if v["wbid"] is not None))
        print("EXEMPLE TRANSACTION:", json.dumps(txs[0])[:400] if txs else None)
    except Exception as exc:
        print("Transactions indisponibles:", exc)
    def pick_salary(v):
        if SRC == "auto":
            for k in ("wbid", "bid", "keeper"):
                if v.get(k):
                    return v[k]
            return None
        return v.get({"waiver": "wbid"}.get(SRC, SRC))
    for nm, v in vals.items():
        chosen = OVR.get(nm) or pick_salary(v)
        if chosen:
            salary[nm] = chosen
        payroll[owner_of.get(nm, "?")] = payroll.get(owner_of.get(nm, "?"), 0) + (chosen or 0)
    for nm, v in OVR.items():
        salary[nm] = v
    no_sal = [{"player": vals[nm]["label"], "owner": owner_of.get(nm, "?")} for nm in vals if nm not in salary]
    print("JOUEURS SANS SALAIRE:", len(no_sal), [x["player"] for x in no_sal][:15])
    for x in no_sal[:2]:
        print("ENTREE BRUTE SANS SALAIRE:", json.dumps(raw_e.get(clean(x["player"])))[:900])
    all_sal = sorted(({"player": v["label"], "owner": owner_of.get(nm, "?"), "salary": v.get(SRC),
                       "keeper": v["keeper"], "bid": v["bid"], "future": v["future"], "waiver": v["wbid"]}
                      for nm, v in vals.items()), key=lambda x: -(x["salary"] or 0))[:200]
    print("SALAIRES (source retenue:", SRC + "):", len(salary), "joueurs")
    for x in all_sal[:6]:
        print("  ", x)
    print("REGLAGES DRAFT:", json.dumps((data.get("settings") or {}).get("draftSettings"))[:300])
except Exception as exc:
    print("Salaires indisponibles:", exc)

# ---------- Joueurs libres + blessés (opportunités) ----------
fas = lg.free_agents(size=cfg["pool_size"])
print("JOUEURS LIBRES RECUS:", len(fas))

out_by_team = {}
def register_out(pl):
    if getattr(pl, "injuryStatus", "") in ("OUT", "SUSPENSION"):
        a = get_avg(pl, "last_15") or get_avg(pl, "total")
        m = a.get("MIN") or 0
        if m >= 20:
            out_by_team.setdefault(norm(getattr(pl, "proTeam", "")), []).append(
                {"name": pl.name, "min": round(m, 1)})
for t in lg.teams:
    for pl in getattr(t, "roster", []):
        register_out(pl)
for pl in fas:
    register_out(pl)
print("EQUIPES AVEC TITULAIRE OUT:", len(out_by_team))

def make_row(p, with_dates=True):
    s15 = get_avg(p, "last_15") or get_avg(p, "last_30") or get_avg(p, "total")
    s7 = get_avg(p, "last_7")
    tot = get_avg(p, "total")
    if not s15:
        return None
    team = getattr(p, "proTeam", "")
    ab = norm(team)
    bl = blend(p)
    sch = sched.get(ab, [])
    now_d = [d for d in sch if this_end >= d]
    nxt_d = [d for d in sch if d > this_end]
    o = own.get(clean(p.name))
    owned = o[0] if o and o[0] is not None else (getattr(p, "percent_owned", 0) or 0)
    change = o[1] if o and o[1] is not None else (getattr(p, "percent_change", 0) or 0)
    outs = [x for x in out_by_team.get(ab, []) if x["name"] != p.name]
    return {
        "name": p.name, "team": team, "pos": getattr(p, "position", ""),
        "slot": str(getattr(p, "lineupSlot", "") or ""),
        "injury": getattr(p, "injuryStatus", ""),
        "owned": round(owned, 1), "change": round(change, 1),
        "min": round(s15.get("MIN") or 0, 1),
        "minTrend": round((s7.get("MIN") or 0) - (tot.get("MIN") or s15.get("MIN") or 0), 1) if s7 else 0,
        "games": len(now_d) if have_cal else None,
        "gamesNext": len(nxt_d) if have_cal else None,
        "days": " ".join(DAYS[d.weekday()] for d in now_d),
        "daysNext": " ".join(DAYS[d.weekday()] for d in nxt_d),
        "played": played.get(ab, 0) if have_cal else 0,
        "dates": [d.isoformat() for d in sch] if with_dates else None,
        "b2b": sum(1 for a, b in zip(sch, sch[1:]) if (b - a).days == 1),
        "buzz": text.count(clean(p.name)),
        "rookie": clean(p.name) in rookie_names,
        "salary": salary.get(clean(p.name)),
        "oppo": ["%s (%s min)" % (x["name"], x["min"]) for x in outs],
        "oppoMin": round(min(sum(x["min"] for x in outs), 60), 1),
        "stats": {c: round(s15.get(c) or 0, 2) for c in CATS},
        "vol": {k: round(s15.get(k) or 0, 2) for k in ("FGM", "FGA", "FTM", "FTA")},
        "proj": {c: round(bl.get(c) or s15.get(c) or 0, 2) for c in CATS}, "pp": play_prob(p),
        "_s": s15, "_t": tot,
    }

rows = []
for p in fas:
    r = make_row(p)
    if r is None or operator.lt(r["min"] or 99, 8):
        continue
    rows.append(r)
print("JOUEURS RETENUS:", len(rows))
if not rows:
    print("Aucun joueur utilisable.")
    sys.exit(1)
print("EXEMPLE:", rows[0]["name"], rows[0]["team"], "| jours:", rows[0]["days"], "|", rows[0]["daysNext"],
      "| rookie:", rows[0]["rookie"], "| détention:", rows[0]["owned"])

# ---------- Scores z (référence = pool des joueurs libres) ----------
LG = {}
for c in PCT:
    m, a = ("FGM", "FGA") if c == "FG%" else ("FTM", "FTA")
    tm = sum(r["_s"].get(m) or 0 for r in rows)
    ta = sum(r["_s"].get(a) or 0 for r in rows)
    LG[c] = tm / ta if ta else 0

def raw(s, c):
    if c in PCT:
        m, a = ("FGM", "FGA") if c == "FG%" else ("FTM", "FTA")
        if s.get(a):
            return (s.get(m) or 0) - LG[c] * s[a]
        return s.get(c) or 0
    return s.get(c) or 0

MU, SD = {}, {}
for c in CATS:
    vals = [raw(r["_s"], c) for r in rows]
    MU[c], SD[c] = st.mean(vals), (st.pstdev(vals) or 1)

def apply_z(r):
    r["z"] = {}
    for c in CATS:
        z = (raw(r["_s"], c) - MU[c]) / SD[c]
        r["z"][c] = round(-z if c == "TO" else z, 2)
    t = r.get("_t") or {}
    if t:
        sv = 0.0
        for c in CATS:
            zz = (raw(t, c) - MU[c]) / SD[c]
            sv += -zz if c == "TO" else zz
        r["sv"] = round(sv, 1)
        r["form"] = round(sum(r["z"].values()) - sv, 1)

for r in rows:
    apply_z(r)

# ---------- Mon roster (mêmes calculs, pour les suggestions ajout/drop) ----------
my_team_obj = None
for t in lg.teams:
    if getattr(t, "team_id", None) == TID:
        my_team_obj = t
roster_rows = []
if my_team_obj is not None:
    for pl in my_team_obj.roster:
        r = make_row(pl)
        if r is not None:
            apply_z(r)
            roster_rows.append(r)
print("MON ROSTER lu:", len(roster_rows), "joueurs")

# ---------- Rosters de toutes les équipes (pour les propositions de trades) ----------
all_rosters = []
for t in lg.teams:
    plist = []
    for pl in getattr(t, "roster", []):
        r = make_row(pl, False)
        if r is not None:
            apply_z(r)
            plist.append(r)
    all_rosters.append({"id": getattr(t, "team_id", None), "name": getattr(t, "team_name", "?"), "players": plist})
print("ROSTERS DE LA LIGUE:", len(all_rosters), "équipes,", sum(len(x["players"]) for x in all_rosters), "joueurs")

# ---------- Pr15 : classement sur 15 jours (estimé, + lecture du vrai Pr15 ESPN si possible) ----------
for grp in [rows] + [t["players"] for t in all_rosters]:
    pass
sumz = {}
for r in rows:
    sumz[r["name"]] = sum(r["z"].values())
for t in all_rosters:
    for r in t["players"]:
        sumz[r["name"]] = sum(r["z"].values())
order = sorted(sumz, key=lambda n: -sumz[n])
pr15 = {n: i + 1 for i, n in enumerate(order)}
pr_src = "estimé"
PR_KEY = cfg.get("pr15_key")
try:
    filt = {"players": {"limit": 700, "sortPercOwned": {"sortPriority": 1, "sortAsc": False}}}
    hdr3 = {"X-Fantasy-Filter": json.dumps(filt)}
    s2, sw = os.environ.get("ESPN_S2"), os.environ.get("SWID")
    if s2 and sw:
        hdr3["Cookie"] = f"espn_s2={s2}; SWID={sw}"
    data = http_json("https://lm-api-reads.fantasy.espn.com/apis/v3/games/fba/seasons/"
                     f"{Y}/segments/0/leagues/{cfg['league_id']}?view=kona_player_info", hdr3)
    off = {}
    for e in data.get("players", []):
        pl = e.get("player") or {}
        rt = pl.get("ratings") or {}
        if rt:
            off[clean(pl.get("fullName", ""))] = {k: (v or {}).get("totalRanking") for k, v in rt.items()}
    print("PR ESPN: ratings lus pour", len(off), "joueurs")
    print("EXEMPLES RATINGS ESPN:", list(off.items())[:6])
    if PR_KEY and off:
        n_ok = 0
        for n in list(pr15):
            v = (off.get(clean(n)) or {}).get(str(PR_KEY))
            if v:
                pr15[n] = v
                n_ok += 1
        pr_src = "ESPN"
        print("PR15 ESPN appliqué à", n_ok, "joueurs (clé", PR_KEY + ")")
except Exception as exc:
    print("Ratings ESPN indisponibles:", exc)
for r in rows + roster_rows:
    r["pr15"] = pr15.get(r["name"])
for t in all_rosters:
    for r in t["players"]:
        r["pr15"] = pr15.get(r["name"])

# ---------- Mon matchup : projection, matchs restants, priorités automatiques ----------
ALT = {"3PM": ["3PM", "3PTM", "3PT"], "TO": ["TO", "TOV"]}
def getc(stats, c):
    for k in ALT.get(c, [c]):
        v = (stats or {}).get(k)
        if v is not None:
            return v.get("value") if isinstance(v, dict) else v
    return None

def frac(x):
    return x / 100 if x is not None and x > 1.5 else x

def team_proj(team):
    tot = {c: 0.0 for c in CATS}
    var = {c: 0.0 for c in CATS}
    games = 0.0
    ex = {"FGM": 0.0, "FGA": 0.0, "FTM": 0.0, "FTA": 0.0}
    cur = {"FGA": 0.0, "FTA": 0.0}
    for pl in getattr(team, "roster", []):
        if str(getattr(pl, "lineupSlot", "") or "") in ("BE", "IR"):
            continue
        pp = play_prob(pl)
        if pp == 0:
            continue
        a = blend(pl) or get_avg(pl, "last_15") or get_avg(pl, "total")
        ab = norm(getattr(pl, "proTeam", ""))
        n_raw = g_now.get(ab, 0) if have_cal else 0
        n = n_raw * pp
        games += n
        for c in CATS:
            if c not in PCT:
                tot[c] += (a.get(c) or 0) * n
                var[c] += n * ((CV.get(c, 0.6) * (a.get(c) or 0)) ** 2)
        for k in ex:
            ex[k] += (a.get(k) or 0) * n
        for k in cur:
            cur[k] += (a.get(k) or 0) * played.get(ab, 0)
    return tot, games, ex, cur, var

def proj_pct(pct, att, ex, km, ka):
    den = att + ex[ka]
    if pct is None or den == 0:
        return None
    return (pct * att + ex[km]) / den

matchup = None
try:
    mp = lg.currentMatchupPeriod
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
        pm, gm, exm, curm, vm = team_proj(my_team)
        po, go, exo, curo, vo = team_proj(opp)
        print("MATCHS RESTANTS: moi", gm, "| adversaire", go)
        wk = {}
        try:
            lineup = b.home_lineup if mine_home else b.away_lineup
            for bp in lineup:
                pb = getattr(bp, "points_breakdown", None) or getattr(bp, "stats", None) or {}
                vals = {c: getc(pb, c) for c in CATS if c not in PCT}
                if any(v is not None for v in vals.values()):
                    wk[clean(bp.name)] = {c: v for c, v in vals.items() if v is not None}
            print("LINEUP: stats de la semaine lues pour", len(wk), "joueurs | exemple:", list(wk.items())[:1])
            if not wk and lineup:
                print("LINEUP: attributs d'un joueur:", [a for a in dir(lineup[0]) if not a.startswith("_")][:25])
        except Exception as exc2:
            print("Lineup indisponible:", exc2)
        for r in roster_rows:
            if clean(r["name"]) in wk:
                r["wk"] = wk[clean(r["name"])]
        mc, auto, probs = {}, {}, []
        for c in CATS:
            me, op = getc(my_st, c), getc(op_st, c)
            if me is None or op is None:
                continue
            ve = {}
            if c in PCT:
                me, op = frac(me), frac(op)
                km, ka = ("FGM", "FGA") if c == "FG%" else ("FTM", "FTA")
                att_m, att_o = curm[ka] + exm[ka], curo[ka] + exo[ka]
                if att_m > 0 and att_o > 0:
                    ve = {"meMade": round(me * curm[ka] + exm[km], 2), "meAtt": round(att_m, 2),
                          "opMade": round(op * curo[ka] + exo[km], 2), "opAtt": round(att_o, 2)}
                meP = proj_pct(me, curm[ka], exm, km, ka)
                opP = proj_pct(op, curo[ka], exo, km, ka)
                if meP is None or opP is None:
                    meP, opP, sd = me, op, 0.015
                else:
                    sdm = 1.3 * math.sqrt(max(meP * (1 - meP), 1e-9) * max(exm[ka], 0)) / att_m
                    sdo = 1.3 * math.sqrt(max(opP * (1 - opP), 1e-9) * max(exo[ka], 0)) / att_o
                    sd = math.sqrt(sdm * sdm + sdo * sdo)
                diff = meP - opP
            else:
                meP, opP = me + pm[c], op + po[c]
                diff = (opP - meP) if c == "TO" else (meP - opP)
                sd = 1.15 * math.sqrt(vm[c] + vo[c])
            if 1e-9 > sd:
                prob = 1.0 if diff > 0 else (0.5 if diff == 0 else 0.0)
            else:
                prob = Phi(diff / sd)
            state = "win_big" if prob >= 0.85 else "win_close" if prob >= 0.5 else "lose_close" if prob >= 0.15 else "lose_big"
            probs.append(prob)
            nd = 3 if c in PCT else 1
            mc[c] = {"me": round(me, 3), "opp": round(op, 3), "meP": round(meP, nd), "oppP": round(opP, nd),
                     "state": state, "p": round(prob, 3), **ve}
            auto[c] = round((0.5 + 2.5 * (1 - abs(2 * prob - 1))) * 2) / 2
        dist = [1.0]
        for p_ in probs:
            nxt_d = [0.0] * (len(dist) + 1)
            for i_, v_ in enumerate(dist):
                nxt_d[i_] += v_ * (1 - p_)
                nxt_d[i_ + 1] += v_ * p_
            dist = nxt_d
        win_prob = round(sum(dist[5:]), 3) if len(probs) == 9 else None
        if mc:
            matchup = {"period": mp, "opponent": getattr(opp, "team_name", "Adversaire"),
                       "myTeam": getattr(my_team, "team_name", "Mon équipe"),
                       "myGames": round(gm, 1), "oppGames": round(go, 1), "winProb": win_prob,
                       "expCats": round(sum(probs), 2), "cats": mc, "auto": auto}
        break
    print("MATCHUP lu:", bool(matchup))
except Exception as ex:
    print("Matchup indisponible:", ex)

# ---------- Classement par catégorie de toutes les équipes + prochains matchups ----------
league_stats, upcoming = None, []
try:
    cur = lg.currentMatchupPeriod
    periods = list(range(1, cur)) or [cur]
    sums, names = {}, {}
    for per in periods:
        for b in lg.box_scores(matchup_period=per):
            for team, stt in ((b.home_team, b.home_stats), (b.away_team, b.away_stats)):
                if not team or not stt:
                    continue
                names[team.team_id] = team.team_name
                for c in CATS:
                    v = getc(stt, c)
                    if v is None:
                        continue
                    if c in PCT:
                        v = frac(v)
                    sums.setdefault(team.team_id, {}).setdefault(c, []).append(v)
    avgs = {tid: {c: st.mean(vs) for c, vs in d.items()} for tid, d in sums.items()}
    ranks = {tid: {} for tid in avgs}
    for c in CATS:
        order = sorted(avgs, key=lambda t: avgs[t].get(c, 0), reverse=(c != "TO"))
        for i, tid in enumerate(order):
            ranks[tid][c] = i + 1
    league_stats = {"n": len(avgs), "weeks": len(periods), "me": TID,
                    "teams": [{"id": tid, "name": names.get(tid, str(tid)),
                               "avg": {c: round(v, 3) for c, v in avgs[tid].items()}, "rank": ranks[tid]}
                              for tid in avgs]}
    print("CLASSEMENT: équipes", len(avgs), "| semaines", len(periods))
    if my_team_obj is not None and TID in avgs:
        opps = list(getattr(my_team_obj, "schedule", []))
        for idx in range(cur, min(len(opps), cur + 4)):
            ot = opps[idx]
            if ot is None or getattr(ot, "team_id", None) not in avgs:
                continue
            mc2, wins = {}, 0
            for c in CATS:
                me_v, op_v = avgs[TID].get(c), avgs[ot.team_id].get(c)
                if me_v is None or op_v is None:
                    continue
                win = (me_v > op_v) if c != "TO" else (op_v > me_v)
                wins += 1 if win else 0
                mc2[c] = {"me": round(me_v, 3), "opp": round(op_v, 3), "win": win}
            upcoming.append({"period": idx + 1, "oppId": ot.team_id, "opponent": names.get(ot.team_id, "?"), "wins": wins, "cats": mc2})
        print("PROCHAINS MATCHUPS:", len(upcoming))
except Exception as exc:
    print("Classement indisponible:", exc)

# ---------- Calendrier des matchups lu directement chez ESPN (fiable même sans box score) ----------
try:
    hdr4 = {}
    s2, sw = os.environ.get("ESPN_S2"), os.environ.get("SWID")
    if s2 and sw:
        hdr4["Cookie"] = f"espn_s2={s2}; SWID={sw}"
    sd = http_json("https://lm-api-reads.fantasy.espn.com/apis/v3/games/fba/seasons/"
                   f"{Y}/segments/0/leagues/{cfg['league_id']}?view=mMatchupScore", hdr4)
    cur_raw = (sd.get("status") or {}).get("currentMatchupPeriod") or lg.currentMatchupPeriod
    tnames = {t.team_id: t.team_name for t in lg.teams}
    nxt = []
    for mt in sd.get("schedule", []):
        per = mt.get("matchupPeriodId")
        h_id = (mt.get("home") or {}).get("teamId")
        a_id = (mt.get("away") or {}).get("teamId")
        if per is None or cur_raw >= per or per > cur_raw + 4:
            continue
        if TID not in (h_id, a_id):
            continue
        opp_id = a_id if h_id == TID else h_id
        if opp_id is not None:
            nxt.append({"period": per, "oppId": opp_id, "opponent": tnames.get(opp_id, "?")})
    nxt.sort(key=lambda x: x["period"])
    print("CALENDRIER LIGUE:", len(sd.get("schedule", [])), "matchups | période courante", cur_raw, "| mes prochains adversaires:",
          [(n["period"], n["opponent"]) for n in nxt])
    if nxt:
        av = globals().get("avgs") or {}
        new_up = []
        for n in nxt:
            entry = dict(n, wins=None, cats={})
            if league_stats and TID in av and n["oppId"] in av:
                mc3, wins = {}, 0
                for c in CATS:
                    me_v, op_v = av[TID].get(c), av[n["oppId"]].get(c)
                    if me_v is None or op_v is None:
                        continue
                    win = (me_v > op_v) if c != "TO" else (op_v > me_v)
                    wins += 1 if win else 0
                    mc3[c] = {"me": round(me_v, 3), "opp": round(op_v, 3), "win": win}
                entry["wins"], entry["cats"] = wins, mc3
            new_up.append(entry)
        upcoming = new_up
except Exception as exc:
    print("Calendrier de ligue indisponible:", exc)

for r in rows + roster_rows + [p for t in all_rosters for p in t["players"]]:
    r.pop("_s", None)
    r.pop("_t", None)

# ---------- Historique des passages du robot (pour comparer plus tard) ----------
prev_hist = []
try:
    prev_hist = json.load(open("docs/data.json")).get("hist", [])
except Exception:
    pass
snap = {"t": int(time.time()),
        "fa": {r["name"]: [r.get("pr15"), r["owned"]] for r in rows},
        "out": sorted({r["name"] for r in rows if r["injury"] == "OUT"} |
                      {r["name"] for t in all_rosters for r in t["players"] if r["injury"] == "OUT"})}
hist = [x for x in prev_hist if snap["t"] - x["t"] > -1 and 172800 > snap["t"] - x["t"]]
if not hist or snap["t"] - hist[-1]["t"] > 3300:
    hist.append(snap)
print("HISTORIQUE:", len(hist), "instantanés")

now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
out = {"updated": now, "weekEnd": str(this_end), "today": str(today), "nextEnd": str(next_end), "cats": CATS, "matchup": matchup,
       "pr15Src": pr_src, "roster": roster_rows, "allRosters": all_rosters, "players": rows,
       "hist": hist, "nba": nba_teams, "noSalary": no_sal, "leagueStats": league_stats, "upcoming": upcoming, "untouchables": cfg.get("untouchables", []), "salaries": all_sal, "payroll": payroll}
json.dump(out, open("docs/data.json", "w"), ensure_ascii=False)
print(len(rows), "joueurs écrits |", len(roster_rows), "dans mon roster")
