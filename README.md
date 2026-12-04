# Naismith Shield: auto-updating site

GitHub rebuilds the shield chain from the latest results every day. Cloudflare Pages hosts the result.

## What it does

- `update.py` downloads the results, runs `build_chain.py`, and writes `site/` (`index.html`, `reigns.json`, `games.json`).
- 1946-47 to 2014-15 comes from FiveThirtyEight's game history. 2015-16 onward comes from the ESPN schedule files that sportsdataverse republishes daily on GitHub. No API keys are needed.
- Standard library Python only. To try it locally run `python update.py`, then serve `site/` with any local web server (for example `python -m http.server` inside `site/`), because the page loads its data files with fetch.

## Setup

1. Create a new GitHub repository and push this folder to its `main` branch.
2. On GitHub, open the Actions tab and run "Update shield site" once with "Run workflow". It builds the site and commits it to a `site/` folder in the repository. After that it runs by itself every day at 20:00 UTC and commits only when something changed.
3. In Cloudflare, go to Workers and Pages, create a Pages project, and connect it to that repository with these settings:
   - Production branch: `main`
   - Framework preset: None
   - Build command: leave empty
   - Build output directory: `site`
4. Every daily commit triggers a Cloudflare deploy, so the live site updates without you doing anything.

If the repository is private, Cloudflare asks you to authorise its GitHub app for it during step 3.

## Things to know

- The results source trails real games by up to about a day, so the site shows games through yesterday (US time).
- The rules are in the docstring at the top of `build_chain.py`. One judgement call: if a folded franchise ends up holding the shield, it is vacated and awarded to that season's champion. This has happened once, in 1947.
- If a download fails after several retries, the run stops with an error and the previous site stays live. The build does not check the source for gaps, so if a game is missing upstream it is missing here too.
- GitHub pauses scheduled workflows after 60 days with no repository activity. The daily commits count as activity, but if you ever see the schedule stop, press "Run workflow" once to wake it.
