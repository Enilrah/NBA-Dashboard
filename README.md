# NBA team stats dashboard

A stand-alone web app version of the dashboard: pick any team and get team stats,
player profiles, league and conference comparisons, and matchups against any opponent.
It runs in any browser (phone included) and refreshes its numbers every night on its own.

## What's in here

| Path | What it is |
|---|---|
| `index.html` | The dashboard page |
| `runtime.js` | Loads the data files and draws the page |
| `data/` | The stats: `all_players.csv`, `league.csv`, `games.csv`, `meta.json` |
| `scripts/update_data.py` | Pulls fresh stats from Basketball-Reference.com |
| `.github/workflows/update-data.yml` | Runs that script every night and saves the new data |

## Put it online (about 10 minutes, free)

1. **Create a GitHub account** at github.com if you don't have one.
2. **Create a new repository**: click **+** (top right) → **New repository**. Name it, for example,
   `nba-dashboard`. Choose **Public** (free GitHub Pages sites need a public repository). Click **Create repository**.
3. **Upload the files**: on the new repository's page, click **uploading an existing file**, then drag in
   *everything inside this folder* (`index.html`, `runtime.js`, `README.md`, and the `data`, `scripts`
   and `.github` folders). Click **Commit changes**.
   - The `.github` folder is hidden on Mac and Windows. On a Mac press **Cmd + Shift + .** in Finder to show it;
     on Windows turn on **View → Hidden items**. If it won't drag in, create the file by hand: **Add file → Create new file**,
     name it `.github/workflows/update-data.yml`, and paste in the contents of that file.
4. **Turn on the website**: **Settings → Pages**. Under **Build and deployment**, set **Source** to
   **Deploy from a branch**, branch **main**, folder **/ (root)**, and **Save**.
   After a minute or two the page shows your link, like `https://YOUR-NAME.github.io/nba-dashboard/`.
5. **Let the nightly update save its data**: **Settings → Actions → General → Workflow permissions** →
   choose **Read and write permissions** → **Save**.
6. **Run the first refresh now** (optional): **Actions** tab → **Nightly stats refresh** → **Run workflow**.
   It takes about 3 minutes. A green check means new numbers are live; the date at the bottom of the
   dashboard shows when they were last refreshed.

Share the Pages link with anyone; no sign-in needed. On an iPhone, open it in Safari and use
**Share → Add to Home Screen** for an app-style icon.

## How the nightly refresh works

- Runs at about 3:20 a.m. Mountain time, after the night's games are final.
- Makes about 40 page requests to Basketball-Reference.com, spaced 4 seconds apart, well under
  their limit of 20 requests a minute (https://www.sports-reference.com/bot-traffic.html).
- Rebuilds every team's record, home/road, conference and last-10 records from the season's
  game results, plus team ratings and every roster's per-game stats.
- Checks the results (all 30 teams present, records add up, every team has a roster). If anything
  looks wrong, or the site's layout changes, it **stops without touching the existing data**, and
  the Actions tab shows a red X with the reason.
- A player traded mid-season is listed under the team he has played the most games for.

## Things to know

- **GitHub pauses scheduled runs** in a repository with no activity for 60 days. The nightly data
  commits count as activity during the season; in the off-season, you can re-enable the workflow
  from the Actions tab.
- **The season rolls over on its own**: from August on, the script pulls the next season.
- **Season series and the last-10 result dots** use the Utah Jazz game log. To keep a different
  team's log, change `FOCUS_LOG_TEAM` near the top of `scripts/update_data.py`.
- Stats come from Basketball-Reference.com. Please keep the refresh to once a day, and keep the
  source credit at the bottom of the page.
