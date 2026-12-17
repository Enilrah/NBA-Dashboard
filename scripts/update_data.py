"""Nightly data refresh for the NBA stats dashboard.
 
Pulls current-season stats from Basketball-Reference.com and rewrites:
  data/all_players.csv  per-game stats for every player (all 30 teams)
  data/league.csv       every team's record, splits, scoring and ratings
  data/games.csv        the Utah Jazz game log (season series, last-10 dots)
  data/schedule.csv     every game not yet played, with its start time (ET)
  data/meta.json        when the data was refreshed
 
It stays well under Sports Reference's limit of 20 requests a minute
(see https://www.sports-reference.com/bot-traffic.html) and makes
about 40 requests per run. If anything looks wrong it exits with an
error and leaves the existing data files untouched.
 
Usage:  python scripts/update_data.py [--season 2027]
"""
import argparse
import datetime as dt
import io
import json
import os
import re
import sys
import time
 
import pandas as pd
import requests
from bs4 import BeautifulSoup, Comment
 
BASE = "https://www.basketball-reference.com"
PAUSE = 4.0  # seconds between requests (about 15 a minute)
HEADERS = {"User-Agent": "nba-dashboard-nightly-refresh/1.0 (personal, non-commercial; 1 run/day)"}
DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
 
TEAMS = {
    "ATL": ("Atlanta Hawks", "East"), "BOS": ("Boston Celtics", "East"), "BRK": ("Brooklyn Nets", "East"),
    "CHO": ("Charlotte Hornets", "East"), "CHI": ("Chicago Bulls", "East"), "CLE": ("Cleveland Cavaliers", "East"),
    "DAL": ("Dallas Mavericks", "West"), "DEN": ("Denver Nuggets", "West"), "DET": ("Detroit Pistons", "East"),
    "GSW": ("Golden State Warriors", "West"), "HOU": ("Houston Rockets", "West"), "IND": ("Indiana Pacers", "East"),
    "LAC": ("Los Angeles Clippers", "West"), "LAL": ("Los Angeles Lakers", "West"), "MEM": ("Memphis Grizzlies", "West"),
    "MIA": ("Miami Heat", "East"), "MIL": ("Milwaukee Bucks", "East"), "MIN": ("Minnesota Timberwolves", "West"),
    "NOP": ("New Orleans Pelicans", "West"), "NYK": ("New York Knicks", "East"), "OKC": ("Oklahoma City Thunder", "West"),
    "ORL": ("Orlando Magic", "East"), "PHI": ("Philadelphia 76ers", "East"), "PHO": ("Phoenix Suns", "West"),
    "POR": ("Portland Trail Blazers", "West"), "SAC": ("Sacramento Kings", "West"), "SAS": ("San Antonio Spurs", "West"),
    "TOR": ("Toronto Raptors", "East"), "UTA": ("Utah Jazz", "West"), "WAS": ("Washington Wizards", "East"),
}
NAME_TO_CONF = {name: conf for name, conf in TEAMS.values()}
FOCUS_LOG_TEAM = "Utah Jazz"  # the team whose full game log is kept
MONTHS = ["october", "november", "december", "january", "february", "march", "april"]
 
session = requests.Session()
session.headers.update(HEADERS)
_last = [0.0]
 
 
def get(url, allow_404=False):
    wait = PAUSE - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    for attempt in range(3):
        r = session.get(url, timeout=30)
        _last[0] = time.time()
        if r.status_code == 404 and allow_404:
            return None
        if r.status_code == 429:
            raise SystemExit(f"Rate-limited by Basketball-Reference at {url}; stopping without changing data.")
        if r.ok:
            r.encoding = "utf-8"
            return r.text
        time.sleep(PAUSE * (attempt + 2))
    raise SystemExit(f"Could not fetch {url} (HTTP {r.status_code}); stopping without changing data.")
 
 
def soup_with_comments(html):
    """Basketball-Reference hides many tables inside HTML comments; unwrap them."""
    soup = BeautifulSoup(html, "lxml")
    for c in soup.find_all(string=lambda t: isinstance(t, Comment)):
        if "<table" in c:
            c.replace_with(BeautifulSoup(c, "lxml"))
    return soup
 
 
def table(soup, table_id, required=True):
    t = soup.find("table", id=table_id)
    if t is None:
        if required:
            raise SystemExit(f"Table '{table_id}' not found; the page layout may have changed.")
        return None
    df = pd.read_html(io.StringIO(str(t)))[0]
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [c[-1] for c in df.columns]
    return df
 
 
def clean_name(n):
    return re.sub(r"\s*\((TW|10)\)\s*$", "", str(n)).replace("*", "").strip()
 
 
def num(v):
    try:
        if v is None or (isinstance(v, float) and pd.isna(v)) or str(v).strip() in ("", "nan"):
            return None
        return float(v)
    except ValueError:
        return None
 
 
def fmt1(v):
    v = num(v)
    return "" if v is None else f"{v:.1f}"
 
 
def pct100(v):
    v = num(v)
    return "" if v is None else f"{v * 100:.1f}"
 
 
# ---------------------------------------------------------------- games
def parse_start(v):
    """'7:30p' -> '19:30'; anything else -> ''."""
    m = re.match(r"^\s*(\d{1,2}):(\d{2})\s*([ap])", str(v), re.I)
    if not m:
        return ""
    h = int(m.group(1)) % 12 + (12 if m.group(3).lower() == "p" else 0)
    return f"{h:02d}:{m.group(2)}"
 
 
def fetch_games(season):
    rows, upcoming = [], []
    for m in MONTHS:
        html = get(f"{BASE}/leagues/NBA_{season}_games-{m}.html", allow_404=True)
        if html is None:
            continue
        df = table(soup_with_comments(html), "schedule", required=False)
        if df is None:
            continue
        cols = list(df.columns)
        # columns: Date, Start (ET), Visitor/Neutral, PTS, Home/Neutral, PTS, ...
        vis_i = next(i for i, c in enumerate(cols) if str(c).startswith("Visitor"))
        home_i = next(i for i, c in enumerate(cols) if str(c).startswith("Home"))
        start_i = next((i for i, c in enumerate(cols) if str(c).startswith("Start")), None)
        for _, r in df.iterrows():
            if str(r.iloc[0]) == "Date":
                continue
            date = pd.to_datetime(str(r.iloc[0]), errors="coerce")
            if pd.isna(date):
                continue
            vp, hp = num(r.iloc[vis_i + 1]), num(r.iloc[home_i + 1])
            if vp is None or hp is None:
                if any("postpon" in str(v).lower() for v in r.values):
                    continue  # postponed and not yet given a new date
                away, home = str(r.iloc[vis_i]).strip(), str(r.iloc[home_i]).strip()
                if away in NAME_TO_CONF and home in NAME_TO_CONF:
                    upcoming.append({"Date": date.date().isoformat(),
                                     "StartET": parse_start(r.iloc[start_i]) if start_i is not None else "",
                                     "Away": away, "Home": home})
                continue
            rows.append({"date": date.date(), "away": str(r.iloc[vis_i]).strip(), "home": str(r.iloc[home_i]).strip(),
                         "ap": int(vp), "hp": int(hp)})
    rows.sort(key=lambda g: g["date"])
    upcoming.sort(key=lambda g: (g["Date"], g["StartET"]))
    return rows, upcoming
 
 
def splits_from_games(games):
    out = {name: {"W": 0, "L": 0, "HomeW": 0, "HomeL": 0, "AwayW": 0, "AwayL": 0, "ConfW": 0, "ConfL": 0, "log": []}
           for name, _ in TEAMS.values()}
    for g in games:
        for team, opp, tp, op, home in ((g["home"], g["away"], g["hp"], g["ap"], True), (g["away"], g["home"], g["ap"], g["hp"], False)):
            if team not in out:
                raise SystemExit(f"Unknown team name in schedule: {team}")
            s = out[team]
            won = tp > op
            s["W" if won else "L"] += 1
            s[("HomeW" if won else "HomeL") if home else ("AwayW" if won else "AwayL")] += 1
            if NAME_TO_CONF.get(opp) == NAME_TO_CONF.get(team):
                s["ConfW" if won else "ConfL"] += 1
            s["log"].append((g["date"], home, opp, "W" if won else "L", tp, op))
    for s in out.values():
        last = s["log"][-10:]
        s["L10W"] = sum(1 for x in last if x[3] == "W")
        s["L10L"] = sum(1 for x in last if x[3] == "L")
    return out
 
 
# ---------------------------------------------------------------- team ratings
def fetch_team_ratings(season):
    soup = soup_with_comments(get(f"{BASE}/leagues/NBA_{season}.html"))
    adv = table(soup, "advanced-team")
    pg = table(soup, "per_game-team")
    opp = table(soup, "per_game-opponent")
    res = {}
    for df, fields in ((adv, {"ORtg": "ORtg", "DRtg": "DRtg", "Pace": "Pace"}), (pg, {"PTS": "PTS"}), (opp, {"PTS": "OppPTS"})):
        for _, r in df.iterrows():
            name = clean_name(r.get("Team", ""))
            if name not in NAME_TO_CONF:
                continue
            for src, dst in fields.items():
                res.setdefault(name, {})[dst] = num(r.get(src))
    return res
 
 
# ---------------------------------------------------------------- players
PLAYER_COLS = ["Team", "No", "Player", "Pos", "Age", "G", "GS", "MP", "FG", "FGA", "FG_pct", "3P", "3PA", "3P_pct",
               "2P", "2PA", "2P_pct", "eFG_pct", "FT", "FTA", "FT_pct", "ORB", "DRB", "TRB", "AST", "STL", "BLK", "TOV", "PF", "PTS"]
PCTS = {"FG%": "FG_pct", "3P%": "3P_pct", "2P%": "2P_pct", "eFG%": "eFG_pct", "FT%": "FT_pct"}
 
 
def fetch_team_players(abbr, season):
    name, _ = TEAMS[abbr]
    soup = soup_with_comments(get(f"{BASE}/teams/{abbr}/{season}.html"))
    numbers = {}
    roster = table(soup, "roster", required=False)
    if roster is not None and "Player" in roster.columns:
        no_col = "No." if "No." in roster.columns else ("No" if "No" in roster.columns else None)
        for _, r in roster.iterrows():
            if no_col and pd.notna(r[no_col]):
                n = str(r[no_col]).strip()
                numbers[clean_name(r["Player"])] = n[:-2] if n.endswith(".0") else n
    pg = table(soup, "per_game_stats", required=False)
    if pg is None:
        pg = table(soup, "per_game")
    out = []
    for _, r in pg.iterrows():
        player = clean_name(r.get("Player", ""))
        if not player or player in ("Team Totals", "Player") or num(r.get("G")) is None:
            continue
        rec = {"Team": name, "No": numbers.get(player, ""), "Player": player, "Pos": str(r.get("Pos", "")).strip()}
        rec["Age"] = "" if num(r.get("Age")) is None else str(int(num(r.get("Age"))))
        rec["G"] = str(int(num(r.get("G"))))
        rec["GS"] = "" if num(r.get("GS")) is None else str(int(num(r.get("GS"))))
        for c in ["MP", "FG", "FGA", "3P", "3PA", "2P", "2PA", "FT", "FTA", "ORB", "DRB", "TRB", "AST", "STL", "BLK", "TOV", "PF", "PTS"]:
            rec[c] = fmt1(r.get(c))
        for src, dst in PCTS.items():
            rec[dst] = pct100(r.get(src))
        out.append(rec)
    return out
 
 
# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--season", type=int, default=None, help="season end year, e.g. 2027 for 2026-27")
    args = ap.parse_args()
    today = dt.date.today()
    season = args.season or (today.year + 1 if today.month >= 8 else today.year)
    print(f"Refreshing season {season - 1}-{str(season)[-2:]}")
 
    games, upcoming = fetch_games(season)
    if len(games) < 30:
        raise SystemExit(f"Only {len(games)} completed games found; stopping without changing data.")
    splits = splits_from_games(games)
    ratings = fetch_team_ratings(season)
 
    players = []
    for abbr in TEAMS:
        players.extend(fetch_team_players(abbr, season))
    # A player traded mid-season appears on each team's page; keep the team he has played most games for.
    best = {}
    for p in players:
        cur = best.get(p["Player"])
        if cur is None or int(p["G"]) > int(cur["G"]):
            best[p["Player"]] = p
    players = sorted(best.values(), key=lambda p: (p["Team"], -(num(p["MP"]) or 0)))
 
    # ---- checks before anything is written
    problems = []
    for name, conf in NAME_TO_CONF.items():
        s, r = splits[name], ratings.get(name, {})
        if s["HomeW"] + s["AwayW"] != s["W"] or s["HomeL"] + s["AwayL"] != s["L"]:
            problems.append(f"{name}: home/road don't add up")
        for k in ("ORtg", "DRtg", "Pace", "PTS", "OppPTS"):
            if r.get(k) is None:
                problems.append(f"{name}: missing {k}")
        n = sum(1 for p in players if p["Team"] == name)
        if n < 8:
            problems.append(f"{name}: only {n} players found")
    for name in NAME_TO_CONF:
        left = sum(1 for g in upcoming if name in (g["Away"], g["Home"]))
        played = splits[name]["W"] + splits[name]["L"]
        if played + left != 82:
            print(f"Note: {name} has {played} played + {left} scheduled = {played + left} games (expected 82)")
    if problems:
        raise SystemExit("Checks failed, data left unchanged:\n  " + "\n  ".join(problems[:20]))
 
    # ---- write (to temp files first, then swap in)
    def write_csv(fname, cols, rows):
        tmp = os.path.join(DATA, fname + ".tmp")
        pd.DataFrame(rows, columns=cols).to_csv(tmp, index=False)
        return tmp, os.path.join(DATA, fname)
 
    league_rows = []
    for abbr, (name, conf) in TEAMS.items():
        s, r = splits[name], ratings[name]
        league_rows.append({"Team": name, "Conf": conf, "W": s["W"], "L": s["L"], "HomeW": s["HomeW"], "HomeL": s["HomeL"],
                            "AwayW": s["AwayW"], "AwayL": s["AwayL"], "ConfW": s["ConfW"], "ConfL": s["ConfL"],
                            "L10W": s["L10W"], "L10L": s["L10L"], "PTS": fmt1(r["PTS"]), "OppPTS": fmt1(r["OppPTS"]),
                            "ORtg": fmt1(r["ORtg"]), "DRtg": fmt1(r["DRtg"]), "Pace": fmt1(r["Pace"])})
    log = splits[FOCUS_LOG_TEAM]["log"]
    game_rows = [{"G": i + 1, "Date": d.isoformat(), "Site": "Home" if home else "Away", "Opponent": opp,
                  "Result": res, "Tm": tp, "Opp": op} for i, (d, home, opp, res, tp, op) in enumerate(log)]
 
    swaps = [
        write_csv("league.csv", ["Team", "Conf", "W", "L", "HomeW", "HomeL", "AwayW", "AwayL", "ConfW", "ConfL", "L10W", "L10L",
                                 "PTS", "OppPTS", "ORtg", "DRtg", "Pace"], league_rows),
        write_csv("all_players.csv", PLAYER_COLS, players),
        write_csv("games.csv", ["G", "Date", "Site", "Opponent", "Result", "Tm", "Opp"], game_rows),
        write_csv("schedule.csv", ["Date", "StartET", "Away", "Home"], upcoming),
    ]
    for tmp, final in swaps:
        os.replace(tmp, final)
    with open(os.path.join(DATA, "meta.json"), "w") as fh:
        json.dump({"updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                   "source": "Basketball-Reference.com", "season": season, "games": len(games), "players": len(players)}, fh)
    print(f"Done: {len(games)} games, {len(players)} players, 30 teams.")
 
 
if __name__ == "__main__":
    main()
 
