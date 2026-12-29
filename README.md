# Naismith Shield: auto-updating site

GitHub rebuilds the shield chain from the latest results every 30 minutes during NBA game hours. Cloudflare serves the result.

## What it does

- `update.py` downloads the results, runs `build_chain.py`, checks the new chain looks sane, and writes `site/` (`index.html`, `reigns.json`, `games.json`, `status.json`).
- The page has five sections: the current holder with records and upsets, a sortable team table with a hand-over diagram, every reign (a zoomable timeline above a searchable list), every season, and an About page with the rules.
- Each franchise has a page (`#team-Celtics`) with its history and its fastest route to the shield. Each season has one too (`#season-2015-16`), with who held it and every reign.
- **Ratings:** Elo ratings from every game since 1946 (FiveThirtyEight's method: K 20, 100 points home advantage, a margin-of-victory multiplier, a quarter back to 1505 each new season) are used to rank the biggest upsets.
- **Sharing:** `badge.svg` shows the current holder for embedding elsewhere. With `SITE_URL` set and Pillow installed (the workflow installs it), each run also draws a live share image with the current holder, plus a share page and image for each franchise (`/t/Celtics.html`, `/cards/Celtics.png`). `cards.py` draws them, with the fonts and crest in `cardkit/`.
- 1946-47 to 2014-15 comes from FiveThirtyEight's game history. 2015-16 onward comes from the ESPN schedule files that sportsdataverse republishes daily on GitHub. Games those files have not caught up with yet are filled in from ESPN's public scoreboard, which has final scores within minutes. No API keys are needed.
- Standard library Python only, apart from Pillow for the share images (optional). To try it locally run `python update.py`, then serve `site/` with any local web server (for example `python -m http.server` inside `site/`), because the page loads its data files with fetch.

## Setup

1. Create a new GitHub repository and push this folder to its `main` branch.
2. On GitHub, open the Actions tab and run "Update shield site" once with "Run workflow". It builds the site and commits it to a `site/` folder in the repository. After that it runs by itself every 30 minutes from 17:00 to 08:00 UTC (about 6am to 9pm in New Zealand), which covers every NBA game, and commits only when something changed. If GitHub's own timer proves unreliable, see "The outside timer" below.
3. In Cloudflare, go to Workers and Pages, create a Pages project, and connect it to that repository with these settings:
   - Production branch: `main`
   - Framework preset: None
   - Build command: leave empty
   - Build output directory: `site`
4. Every commit triggers a Cloudflare deploy, so the live site updates without you doing anything.

If the repository is private, Cloudflare asks you to authorise its GitHub app for it during step 3.

The live site runs as a Cloudflare Worker at `naismithshield.com` (the older `naismith-shield.tjdunseath.workers.dev` still works) that serves the same `site/` folder; the steps are the same either way.

## The outside timer

GitHub's own schedule often starts late or not at all, so a free cron-job.org job also starts the workflow at 7 and 37 minutes past the hour, 17:00 to 07:59 UTC. It sends a POST to `https://api.github.com/repos/Seafooddude/Naismith-Shield/actions/workflows/update.yml/dispatches` with the body `{"ref":"main"}` and a GitHub token that is stored only at cron-job.org. A success is `204 No Content`.

When that token expires the job starts failing with `401`: create a new fine-grained token for this repository with "Actions: read and write", and paste it into the job's Authorization header. Turn on failure emails in the cron-job.org job so you hear about it.

## Make it searchable

The page already has a title, description, icons (a shield crest), a share image and a pre-rendered headline, so search engines can read it without running any code. Two more steps make it fully findable:

1. **Tell it its own address.** On GitHub open Settings, then Secrets and variables, then Actions, then the Variables tab, and add a repository variable named `SITE_URL` with your live address and no trailing slash (for example `https://naismithshield.com`). Run the workflow again. This switches on the canonical link, the share image for link previews, `sitemap.xml` and the sitemap line in `robots.txt`.
2. **Register with Google.** In Google Search Console add a "Domain" property for `naismithshield.com`, add the TXT record it gives you to the domain's DNS records in Cloudflare, and click Verify. Then open Sitemaps and submit `https://naismithshield.com/sitemap.xml`. (The `GOOGLE_VERIFICATION` variable is only needed for the "HTML tag" method.) Bing can import the same site from Search Console.

The About page is `about.html`, published at `/about/`. It covers how the shield works and who built the site, and old `#rules` links forward to it. To show a headshot on it, save the photo as `assets/tyler-dunseath.jpg`.

Expect days to a few weeks before the page shows up. The site is one page with tabs, so search engines index it as a single page, and a custom domain helps over time.

## Bluesky posts

The bot posts two kinds of update to Bluesky (`alerts.py`, images drawn by `cards.py`):

- **Every morning**, whatever games are on: who holds the shield, the day of the reign, defences so far, the next defence, and a storyline. It goes out on the first run after 20:00 UTC (9am New Zealand summer time, 8am winter). If the shield changed hands overnight (an early US game, for example), the morning post says who the new holder took it from; if the holder is playing at that moment, it says the shield is on the line right now. A morning post more than four hours late (after an outage) is skipped.
- **In the evening, only if the shield changed hands** since the last change post: the new holder, the score and the reign that ended, with an image in the new holder's colours. It goes out on the first run after 07:00 UTC (8pm New Zealand summer time, 7pm winter), after the last US games of the day. A change that only arrives later than that is posted the next evening, unless it is more than two days old.

To set it up:

1. Create the bot account at bsky.app, then in Bluesky open Settings, Privacy and security, App passwords, and add one.
2. In this repository open Settings, Secrets and variables, Actions, the **Secrets** tab, and add `BLUESKY_HANDLE` (for example `naismithshield.bsky.social`) and `BLUESKY_APP_PASSWORD`.
3. The next run records the current reign without a change post, so switching on never posts old news. The morning post starts the next morning.

Run options (Actions, "Run workflow"): "draw both posts ... without posting" attaches the two images and captions to the run as `bluesky-alert-preview` (bottom of the run's summary page); "post today's morning post now" and "post the change post for the current holder now" post straight away, for testing.

Optional repository **variables** (Variables tab): `BLUESKY_MORNING_HOUR_UTC` and `BLUESKY_EVENING_HOUR_UTC` change the times (use an hour from 17 to 23 or 0 to 7, when the workflow runs); `BLUESKY_DAILY` set to `off` stops the morning post; `BLUESKY_CHANGE_TIMING` set to `asap` posts a change as soon as the result is in (within about 30 minutes of the final buzzer, while US fans are still up) instead of in the evening.

**Storylines.** Each post carries one extra fact, chosen by `stories.py`: a long wait ending, a rout, an upset, a winning streak, a run of short reigns, a Christmas Day game, this date in shield history and so on. The most notable one wins, and a kind used in the last few posts is held back so they do not repeat. Every fact is worked out from results; there is no news feed, no AI and no odds figure. If the picker ever fails, the post goes out without a storyline.

Post images are 2000×1125: the change post shows the new holder, the score and the hand-over in both teams' colours; the morning post shows the day of the reign in the holder's colour and the next defence. Captions carry both teams' hashtags (#Heat #Bulls #NBA), weekday dates, and the site address when `SITE_URL` is set. The reign number sits in each image description, which is also how the bot recognises a post it has already made.

Posts are recorded in `site/alerts.json`, and the bot's recent posts are checked too, so nothing is posted twice. If that check or the posting fails (a wrong password, Bluesky down), nothing is posted, the site still updates, and the next run tries again. The first failure each day also marks the run as failed after the site is saved, so GitHub emails you. Delete the two secrets to switch posting off.

## Things to know

- The fastest route on each team page shows the fewest games with the shield on the line before it could hold the shield, using the rest of the season's schedule and assuming every result goes its way. It is worked out in `build_chain.py` (`fastest_routes`) on every run, and is empty between the end of the playoffs and the next schedule.

- The fonts (Big Shoulders and Public Sans, both under the SIL Open Font License) are served from `assets/` with the rest of the site, so the page makes no requests to other sites. The crest, icons and share image are in `assets/` too.

- Results normally appear within about an hour of the final buzzer (GitHub often starts scheduled runs a little late). If the result of a holder's game is not in yet, the chain stops just before that game and the page says it is awaiting that result; the next run picks it up.
- ESPN's scoreboard is public but not an official, documented service. If it fails or changes, the run carries on without it and the site catches up when the daily files do, about a day later. Set the environment variable `SHIELD_NO_LIVE=1` to build from the daily files only.
- Cost: GitHub Actions is free for public repositories, and the Cloudflare Pages free plan allows 500 deploys a month. Runs only commit when results change, which comes to roughly 150 to 250 deploys a month in the season. If you make the repository private, Actions minutes count against your plan's allowance.
- Before publishing, `update.py` checks the new build: the chain must start with the Knicks in 1946 and join up reign to reign, game counts must not drop below the live site's (`site/status.json`), and no game may be three or more days overdue without a result (a sign the source has stalled). If a check fails the run stops with an error, nothing is committed and the previous site stays live. GitHub emails you about the failed run. If you are sure the new data is right (say the source corrected a result), run the workflow by hand with "Publish even if the sanity check fails" ticked, or locally set `SHIELD_FORCE=1`.
- If a team is renamed, the build stops and says which name it does not know. Add it to `FRAN_LABEL` or `ESPN_FIX` in `build_chain.py`.
- The rules are in the docstring at the top of `build_chain.py`. One judgement call: if a folded franchise ends up holding the shield, it is vacated and awarded to that season's champion. This has happened once, in 1947.
- If a download fails after several retries, or a file arrives cut short, the run stops with an error and the previous site stays live. Damaged cached downloads are detected and fetched again. The build does not check the source for gaps, so if a game is missing upstream it is missing here too.
- GitHub pauses scheduled workflows after 60 days with no repository activity. The regular commits count as activity, but if you ever see the schedule stop, press "Run workflow" once to wake it.
