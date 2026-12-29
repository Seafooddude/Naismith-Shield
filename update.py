#!/usr/bin/env python3
"""Fetch the latest NBA results, rebuild the lineal shield chain and write the site.

    python update.py [OUT_DIR]        (default OUT_DIR = site)

Standard library only. Needs outbound HTTPS to github.com, raw.githubusercontent.com and site.api.espn.com.
Cached downloads live in ./work so repeat runs only refetch the seasons that can still change.

Before anything is written to OUT_DIR the new build is sanity-checked (see check_build). If a check fails
the run stops with an error and the previous site is left untouched. Set SHIELD_FORCE=1 to publish anyway.
"""
import csv
import datetime as dt
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'site'))
WORK = os.path.join(HERE, 'work')
FORCE = os.environ.get('SHIELD_FORCE', '').strip() not in ('', '0')


def us_today():
    """Today's date in US Eastern time, which is how the source dates games (not the runner's or your clock)."""
    now = dt.datetime.now(dt.timezone.utc)
    try:
        from zoneinfo import ZoneInfo
        return now.astimezone(ZoneInfo('America/New_York')).date()
    except Exception:           # no tz database (some Windows installs): UTC-5 is close enough
        return (now - dt.timedelta(hours=5)).date()


TODAY = us_today()
# The season in progress, named by the year it ends in. A new season's file is required from November.
CUR_SEASON = TODAY.year + 1 if TODAY.month >= 11 else TODAY.year

ELO = 'https://raw.githubusercontent.com/fivethirtyeight/data/master/nba-elo/nbaallelo.csv'
ESPN = ('https://github.com/sportsdataverse/sportsdataverse-data/releases/download/'
        'espn_nba_schedules/nba_schedule_{year}.csv')
ELO_COLS = {'gameorder', 'game_id', 'lg_id', '_iscopy', 'year_id', 'date_game', 'is_playoffs', 'team_id', 'fran_id',
            'pts', 'opp_id', 'opp_fran', 'opp_pts', 'game_result'}
ESPN_COLS = {'id', 'game_id', 'date', 'game_date', 'season', 'season_type', 'status_type_completed', 'status_type_name',
             'home_name', 'away_name', 'home_display_name', 'away_display_name', 'home_score', 'away_score',
             'type_abbreviation'}


def check_csv(path, cols, min_rows):
    """Return None if the file looks like a complete CSV with the expected columns, else the reason."""
    try:
        with open(path, encoding='utf-8', newline='') as f:
            r = csv.DictReader(f)
            missing = cols - set(r.fieldnames or [])
            if missing:
                return f'missing columns {sorted(missing)}'
            n, row = 0, None
            for row in r:
                n += 1
            if n < min_rows:
                return f'only {n} rows'
            if row is not None and (None in row or any(v is None for v in row.values())):
                return 'last row is cut short'
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        return str(e)
    return None


def fetch(url, dest, cols, min_rows, optional=False):
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    err = None
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'nba-shield-updater'})
            with urllib.request.urlopen(req, timeout=120) as r, open(dest + '.part', 'wb') as f:
                shutil.copyfileobj(r, f)
            bad = check_csv(dest + '.part', cols, min_rows)
            if bad is None:
                os.replace(dest + '.part', dest)
                return True
            err = f'bad file ({bad})'
        except urllib.error.HTTPError as e:
            if e.code == 404 and optional:
                return False
            err = e
        except Exception as e:  # network hiccup
            err = e
        print(f'  attempt {attempt + 1} failed: {err}')
        time.sleep(3 * (attempt + 1))
    if os.path.exists(dest + '.part'):
        os.remove(dest + '.part')
    raise SystemExit(f'download failed: {url}: {err}')


# 1946-47 to 2014-15 never changes, so it is fetched once (and again if the cached copy is damaged).
elo = os.path.join(WORK, 'data', 'nbaallelo.csv')
if not os.path.exists(elo) or check_csv(elo, ELO_COLS, 120000):
    print('fetching 1946-2015 history')
    fetch(ELO, elo, ELO_COLS, 120000)

# 2015-16 onward. A season file is named by the year it ends in. Seasons that ended before this calendar year are
# final, so a good cached copy is kept. This year's and next year's files can still change, so they are refetched.
# A file is only allowed to be missing (404) if its season has not started yet.
for year in range(2016, TODAY.year + 2):
    dest = os.path.join(WORK, 'espn', f'nba_schedule_{year}.csv')
    stale = year >= TODAY.year
    min_rows = 1000 if year < CUR_SEASON else 1
    if os.path.exists(dest) and not stale and not check_csv(dest, ESPN_COLS, min_rows):
        continue
    print('fetching season file', year)
    ok = fetch(ESPN.format(year=year), dest, ESPN_COLS, min_rows, optional=year > CUR_SEASON)
    if not ok:
        print(' (not published yet, skipping)')
        if os.path.exists(dest):
            os.remove(dest)     # never mix in an old copy of a file that has since gone away

# ------------------------------------------------------------------ live results
# The season files are republished once a day. ESPN's public scoreboard has final scores within minutes, so for
# games that are due but still unplayed in the season file, the final score is taken from the scoreboard.
# The scoreboard is not an official, documented service: if it fails or changes shape, the run carries on with
# what it had (results fetched earlier are kept for LIVE_KEEP_DAYS) and the site simply catches up a day later.
SCOREBOARD = 'https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={d}&limit=100'
LIVE_COLS = ['id', 'game_date', 'home_name', 'away_name', 'home_score', 'away_score']
LIVE_KEEP_DAYS = 14
live_path = os.path.join(WORK, 'live', 'live_results.csv')


def scoreboard_finals(day):
    """Final scores for one US date from ESPN's scoreboard, as rows in LIVE_COLS order."""
    url = SCOREBOARD.format(d=day.strftime('%Y%m%d'))
    req = urllib.request.Request(url, headers={'User-Agent': 'nba-shield-updater'})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.load(r)
    rows = []
    for ev in data.get('events', []):
        st = ev.get('status', {}).get('type', {})
        if not st.get('completed') or not str(st.get('name', '')).startswith('STATUS_FINAL'):
            continue
        sides = {c.get('homeAway'): c for c in ev['competitions'][0]['competitors']}
        h, a = sides['home'], sides['away']
        hs, as_ = int(float(h['score'])), int(float(a['score']))
        if hs == as_ or hs <= 0 or as_ <= 0:
            continue                     # not a believable final; wait for the season file
        rows.append([str(ev['id']), day.isoformat(), h['team']['name'], a['team']['name'], hs, as_])
    return rows


def update_live():
    kept = {}
    if os.path.exists(live_path):
        try:
            with open(live_path, encoding='utf-8', newline='') as f:
                for x in csv.DictReader(f):
                    if dt.date.fromisoformat(x['game_date']) >= TODAY - dt.timedelta(days=LIVE_KEEP_DAYS):
                        kept[x['id']] = [x[c] for c in LIVE_COLS]
        except (OSError, ValueError, KeyError, csv.Error) as e:
            print('note: ignoring damaged live results file:', e)
            kept = {}
    # dates with games that are due but still unplayed in the season file
    due = set()
    # from opening night until November the games are already in next season's file
    for year in (CUR_SEASON, CUR_SEASON + 1):
        season_file = os.path.join(WORK, 'espn', f'nba_schedule_{year}.csv')
        if not os.path.exists(season_file):
            continue
        with open(season_file, encoding='utf-8', newline='') as f:
            for x in csv.DictReader(f):
                if x['status_type_completed'].lower() == 'true' or x['status_type_name'] != 'STATUS_SCHEDULED':
                    continue
                if not x['game_date']:
                    continue
                d = dt.date.fromisoformat(x['game_date'][:10])
                if TODAY - dt.timedelta(days=LIVE_KEEP_DAYS) <= d <= TODAY and (x['game_id'] or x['id']) not in kept:
                    due.add(d)
    new = 0
    for d in sorted(due):
        try:
            for row in scoreboard_finals(d):
                if row[0] not in kept:
                    new += 1
                kept[row[0]] = row
        except Exception as e:          # network trouble or a format change: keep going without it
            print(f'note: live scoreboard unavailable for {d}: {e}')
    os.makedirs(os.path.dirname(live_path), exist_ok=True)
    with open(live_path + '.tmp', 'w', encoding='utf-8', newline='') as f:
        w = csv.writer(f)
        w.writerow(LIVE_COLS)
        w.writerows(sorted(kept.values(), key=lambda r: (r[1], r[0])))
    os.replace(live_path + '.tmp', live_path)
    print(f'live scoreboard: checked {len(due)} day(s), {new} new final score(s), {len(kept)} kept')


if os.environ.get('SHIELD_NO_LIVE', '').strip() in ('', '0'):
    update_live()
elif os.path.exists(live_path):
    os.remove(live_path)

build = os.path.join(WORK, 'build')
os.makedirs(build, exist_ok=True)
subprocess.run([sys.executable, '-I', os.path.join(HERE, 'build_chain.py'), os.path.join(WORK, 'data'),
                os.path.join(WORK, 'espn'), os.path.join(build, 'chain.json'), TODAY.isoformat(), live_path], check=True)

# ------------------------------------------------------------------ load and check the build
with open(os.path.join(build, 'meta.json'), encoding='utf-8') as f:
    M = json.load(f)
with open(os.path.join(build, 'site', 'reigns.json'), encoding='utf-8') as f:
    reigns = json.load(f)
with open(os.path.join(build, 'site', 'games.json'), encoding='utf-8') as f:
    games = json.load(f)
fran, names, meta = M['fran'], M['names'], M['meta']
status_path = os.path.join(OUT, 'status.json')


def check_build():
    """Return a list of reasons the new build looks broken (empty list = fine)."""
    bad = []
    knicks = next(i for i, f in enumerate(fran) if f['id'] == 'Knicks')
    if meta['firstGame'] != '1946-11-01' or reigns[0][1] != knicks:
        bad.append('the chain does not start with the Knicks on 1 Nov 1946')
    if meta['games538'] < 59000:
        bad.append(f"only {meta['games538']} games before 2015-16 (expected about 59,000)")
    espn_seasons = CUR_SEASON - 2016        # completed seasons in the ESPN files
    if meta['counts'].get('espn_games', 0) < 1000 * espn_seasons:
        bad.append(f"only {meta['counts'].get('espn_games', 0)} games since 2015-16")
    for a, b in zip(reigns, reigns[1:]):
        vacated = a[8] == 3
        if (not vacated and (a[4] != b[3] or a[12] != b[1])) or a[13] or b[0] != a[0] + 1:
            bad.append(f'reigns {a[0]} and {b[0]} do not join up')
            break
    if not reigns[-1][13] or len(reigns) != meta['reigns'] or len(games) != meta['titleGames']:
        bad.append('reign or game counts do not match')
    if meta.get('stalePending'):
        bad.append(f"{meta['stalePending']} games are 3+ days overdue with no result in the source "
                   f"(e.g. {meta['stalePendingExample']}): the upstream data looks stuck")
    last = dt.date.fromisoformat(meta['lastGame'])
    if last > TODAY:
        bad.append(f'last game {last} is in the future')
    if os.path.exists(status_path):
        try:
            with open(status_path, encoding='utf-8') as f:
                prev = json.load(f)
            if meta['totalGames'] < prev['totalGames'] - 20:
                bad.append(f"{meta['totalGames']} games, down from {prev['totalGames']} in the live site")
            if meta['titleGames'] < prev['titleGames'] - 20:
                bad.append(f"{meta['titleGames']} title games, down from {prev['titleGames']} in the live site")
            # live scores can put the live site a day or two ahead of the season files, so allow a little slack
            if dt.date.fromisoformat(meta['lastGame']) < dt.date.fromisoformat(prev['lastGame']) - dt.timedelta(days=3):
                bad.append(f"last game {meta['lastGame']} is older than the live site's {prev['lastGame']}")
        except (OSError, ValueError, KeyError) as e:
            print('note: could not read the previous status.json:', e)
    return bad


# ------------------------------------------------------------------ assemble the page
SITE_URL = os.environ.get('SITE_URL', '').strip().rstrip('/')   # e.g. https://naismith-shield.pages.dev
START_K = ['', 'playoffs', 'play-in', 'awarded']
END_K = ['', 'playoffs', 'play-in', 'vacated']


def esc(x):
    return html.escape(str(x), quote=True)


def script_json(obj):
    """JSON that is safe inside a <script> element (no </script>, <!-- or & sequences can appear)."""
    return (json.dumps(obj, separators=(',', ':'), ensure_ascii=False)
            .replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')
            .replace('\u2028', '\\u2028').replace('\u2029', '\\u2029'))


def fmt(iso):
    d = dt.date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%b')} {d.year}"


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


lab = lambda i: fran[i]['label']


def tlink(f, text):
    return f'<a href="#team-{esc(fran[f]["id"])}">{esc(text)}</a>'


# Pre-rendered headline content: crawlers and no-JavaScript visitors see this; the page script
# replaces it with the same markup on load (plus the parts that depend on the visitor's clock).
cur = reigns[-1]
capture = next((g for g in reversed(games) if g[9] == 0), None)
team_reigns = sum(1 for r in reigns if r[1] == cur[1])
now_html = (f'<a href="#team-{esc(fran[cur[1]]["id"])}"><b>{esc(names[cur[2]])}</b></a> have held the shield since '
            f'{fmt(cur[3])}.')
stats_html = ''.join(f'<div><dt>{b}</dt><dd>{a}</dd></div>' for a, b in (
    *(((f'{cur[5]:,}', 'day' if cur[5] == 1 else 'days'), (f'{cur[6]:,}', 'defence' if cur[6] == 1 else 'defences'))
      if cur[5] or cur[6] else ()),               # a brand-new reign has nothing to count yet
    (f'#{cur[0]:,}', 'reign overall')))
more = ''
if capture and cur[11] is not None:
    n = cur[6]
    won_from = names[cur[14]] if cur[14] is not None else lab(cur[11])
    more = (f"Took it from the {esc(won_from)}, {capture[8]}-{capture[7]}. "
            f"{ordinal(team_reigns)} reign for the franchise.")
ng = meta.get('nextGame')
next_html, next_hidden = '', ' hidden'
if ng:
    what = f"{esc(ng['away'])} at {esc(ng['home'])}"
    next_hidden = ''
    try:
        started = dt.datetime.now(dt.timezone.utc) >= dt.datetime.fromisoformat(ng['utc'].replace('Z', '+00:00'))
    except (KeyError, TypeError, ValueError):
        started = ng['pending']
    next_html = (f"Awaiting the result of {what} on {fmt(ng['date'])}." if started
                 else f"Next defence: {what}, {fmt(ng['date'])}.")


with open(os.path.join(HERE, 'template.html'), encoding='utf-8') as f:
    template = f.read()
body_start = template.index('</style>') + len('</style>')
template_head, template_body = template[:body_start], template[body_start:]
# share pages need Pillow (for the images) and SITE_URL (link previews need absolute image addresses)
try:
    import cards
except ImportError:
    cards = None
SHARE = bool(SITE_URL and cards)
alts, vacancies = M['meta'].pop('alts', None), M['meta'].get('vacancies') or []      # told on the About page
M['meta']['share'] = SITE_URL + '/t/' if SHARE else None
subs = {'__META__': script_json(M), '__NOW__': now_html, '__NOWSTATS__': stats_html, '__NOWMORE__': more,
        '__NEXT__': next_html, '__NEXTHIDDEN__': next_hidden,
        '__ASOF__': f"Results through {fmt(meta['lastGame'])}"}
for token in subs:
    assert template_body.count(token) == 1, token
# one pass, so text inside one substituted value can never be mistaken for another token
template_body = re.sub('|'.join(subs), lambda m: subs[m.group(0)], template_body)

# Who built the site, for search engines (homepage and About page)
AUTHOR = {'@type': 'Person', '@id': 'https://tylerdunseath.com/#person', 'name': 'Tyler Dunseath',
          'url': 'https://tylerdunseath.com/',
          'sameAs': ['https://www.linkedin.com/in/tyler-dunseath', 'https://substack.com/@tylerdunseath',
                     'https://youtube.com/@dynamiteeconomics']}

holder_label = lab(cur[1])
desc = (f"The {holder_label} hold the Naismith Shield, the NBA's lineal title. "
        "Every reign since 1946, with every team and season.")
seo = [
    '<meta charset="utf-8">',
    '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">',
    f'<meta name="description" content="{esc(desc)}">',
    '<meta name="author" content="Tyler Dunseath">',
    '<meta name="theme-color" content="#0F1E3A">',
    '<link rel="icon" href="/favicon.svg" type="image/svg+xml">',
    '<link rel="icon" href="/favicon.ico" sizes="48x48">',
    '<link rel="apple-touch-icon" href="/apple-touch-icon.png">',
    '<meta property="og:type" content="website">',
    '<meta property="og:site_name" content="Naismith Shield">',
    '<meta property="og:title" content="Naismith Shield: the NBA\'s lineal title since 1946">',
    f'<meta property="og:description" content="{esc(desc)}">',
]
if SITE_URL:
    seo += [
        f'<link rel="canonical" href="{esc(SITE_URL)}/">',
        f'<meta property="og:url" content="{esc(SITE_URL)}/">',
        f'<meta property="og:image" content="{esc(SITE_URL)}/og-image.png">',
        '<meta property="og:image:width" content="1200">',
        '<meta property="og:image:height" content="630">',
        '<meta property="og:image:alt" content="Naismith Shield: the NBA\'s lineal title">',
        '<meta name="twitter:card" content="summary_large_image">',
        f'<meta name="twitter:image" content="{esc(SITE_URL)}/og-image.png">',
        '<script type="application/ld+json">' + script_json({
            '@context': 'https://schema.org', '@type': 'WebSite', 'name': 'Naismith Shield',
            'url': SITE_URL + '/', 'description': desc, 'creator': AUTHOR}) + '</script>',
    ]
verify = os.environ.get('GOOGLE_VERIFICATION', '').strip()     # token from Google Search Console
if verify:
    seo.append(f'<meta name="google-site-verification" content="{esc(verify)}">')
reset = '<style>html{color-scheme:light}body{margin:0}[hidden]{display:none!important}img{max-width:100%}</style>'
page = ('<!doctype html>\n<html lang="en">\n<head>\n' + '\n'.join(seo) + '\n' + reset + '\n' + template_head
        + '\n</head>\n<body>' + template_body + '\n</body>\n</html>\n')

# ------------------------------------------------------------------ write the site
os.makedirs(OUT, exist_ok=True)


def write(name, text):
    """Write via a temporary file so a crash never leaves a half-written file in the site."""
    path = os.path.join(OUT, name)
    with open(path + '.tmp', 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    os.replace(path + '.tmp', path)


for name in ('reigns.json', 'games.json'):
    shutil.copy(os.path.join(build, 'site', name), os.path.join(OUT, name + '.tmp'))
    os.replace(os.path.join(OUT, name + '.tmp'), os.path.join(OUT, name))
write('index.html', page)
assets = os.path.join(HERE, 'assets')
for name in os.listdir(assets):
    shutil.copy(os.path.join(assets, name), os.path.join(OUT, name))

# ------------------------------------------------------------------ About page
def headshot():
    """assets/tyler-dunseath.jpg (or .png, .webp) as a web-sized image, or '' if there is none."""
    name = next((n for n in ('tyler-dunseath.jpg', 'tyler-dunseath.jpeg', 'tyler-dunseath.png', 'tyler-dunseath.webp')
                 if os.path.exists(os.path.join(assets, n))), None)
    if not name:
        return '', None
    size = ''
    try:
        from PIL import Image, ImageOps
        im = ImageOps.exif_transpose(Image.open(os.path.join(assets, name)))
        icc = im.info.get('icc_profile')
        im.thumbnail((720, 720))
        im.save(os.path.join(OUT, name), icc_profile=icc)            # a phone photo can be several megabytes
        size = f' width="{im.width}" height="{im.height}"'
    except Exception as e:                                           # no Pillow, or not an image it can read
        print('note: headshot used as it is:', type(e).__name__, e)
    return f'<img src="/{name}" alt="Tyler Dunseath"{size}>', name


def make_about():
    with open(os.path.join(HERE, 'about.html'), encoding='utf-8') as f:
        body = re.sub(r'<!--.*?-->\s*', '', f.read(), flags=re.S)
    photo, photo_name = headshot()
    body = body.replace('__PHOTO__', photo)
    vacancy = starts = ''
    if vacancies:
        v = vacancies[0]
        vacancy = (f"<h3 id=\"vacancy\">The {v['date'][:4]} vacancy</h3>\n<p>The {esc(names[v['teamName']])} won the shield on "
                   f"{fmt(v['date'])} in their last game ever, then folded. A folded team cannot defend it, so the shield was "
                   f"vacated and went to the winner of that season's final game, the {esc(names[v['awardedName']])}, on "
                   f"{fmt(v['awardDate'])}. No other holder has ever folded with the shield.</p>")
    a = (alts or {}).get('starts') or []
    if a and a[-1]['merged'] == a[-1]['teams'] and a[-1]['slowest']:
        d = a[-1]['slowest'][1]
        starts = ('<h3 id="start">Does the starting point matter?</h3>\n<p>Barely. Hand the shield to any of the '
                  f"{a[-1]['teams']} teams on opening night this season and every one of those chains matches the real shield "
                  f"within {d} day{'' if d == 1 else 's'}.</p>")
    home = SITE_URL or 'https://naismithshield.com'
    badge = f'<a href="{home}/"><img src="{home}/badge.svg" alt="Naismith Shield holder" height="24"></a>'
    for token, value in (('__REIGNS__', f'{cur[0]:,}'), ('__GAMES__', f"{meta['titleGames']:,}"), ('__VACANCY__', vacancy),
                         ('__STARTS__', starts), ('__HOLDER__', esc(names[cur[2]])), ('__BADGE__', esc(badge))):
        body = body.replace(token, value)
    style = re.search(r'<style>.*</style>', template_head, re.S).group(0)
    style = re.sub(r'url\((["\']?)(?=[\w-]+\.woff2)', r'url(\1/', style)          # fonts live at the site root
    # the same header and footer as the main page, with their links pointing back to it
    part = lambda tag, cls: (re.search(rf'<{tag} class="{cls}">.*?</{tag}>', template, re.S).group(0)
                             .replace('href="#', 'href="/#').replace('<a href="/about/">About', '<a href="/about/" aria-current="page">About'))
    title = 'About Naismith Shield | Built by Tyler Dunseath'
    text = ("How the NBA's lineal title works, and who made the site that tracks it: Naismith Shield was built by "
            "Tyler Dunseath, an economics graduate based in Tauranga, New Zealand.")
    head = ['<meta charset="utf-8">', '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">',
            f'<title>{esc(title)}</title>', f'<meta name="description" content="{esc(text)}">',
            '<meta name="author" content="Tyler Dunseath">', '<meta name="theme-color" content="#0F1E3A">',
            '<link rel="icon" href="/favicon.svg" type="image/svg+xml">', '<link rel="icon" href="/favicon.ico" sizes="48x48">',
            '<link rel="apple-touch-icon" href="/apple-touch-icon.png">',
            '<meta property="og:type" content="website">', '<meta property="og:site_name" content="Naismith Shield">',
            f'<meta property="og:title" content="{esc(title)}">', f'<meta property="og:description" content="{esc(text)}">']
    if SITE_URL:
        url = SITE_URL + '/about/'
        person = dict(AUTHOR, **({'image': f'{SITE_URL}/{photo_name}'} if photo_name else {}))
        head += [f'<link rel="canonical" href="{esc(url)}">', f'<meta property="og:url" content="{esc(url)}">',
                 f'<meta property="og:image" content="{esc(SITE_URL)}/og-image.png">',
                 '<meta property="og:image:width" content="1200">', '<meta property="og:image:height" content="630">',
                 '<meta property="og:image:alt" content="Naismith Shield: the NBA\'s lineal title">',
                 '<meta name="twitter:card" content="summary_large_image">',
                 f'<meta name="twitter:image" content="{esc(SITE_URL)}/og-image.png">',
                 '<script type="application/ld+json">' + script_json({
                     '@context': 'https://schema.org', '@type': 'AboutPage', 'name': title, 'url': url, 'description': text,
                     'about': {'@type': 'WebSite', 'name': 'Naismith Shield', 'url': SITE_URL + '/', 'creator': {'@id': AUTHOR['@id']}},
                     'author': person}) + '</script>']
    css = ('<style>.about{padding-top:28px}.about h1{font:800 2.125rem/1.05 var(--display);text-transform:uppercase;margin:0 0 14px}'
           '.about h2{font-size:1.625rem;margin:40px 0 12px}.about h3{font-size:1.0625rem;margin:26px 0 6px}.about p{font-size:1rem}.about .about-lead{font-size:1.125rem}'
           '.about-me{display:flex;gap:24px;align-items:flex-start}'
           '.about-me img{width:160px;height:auto;border-radius:6px;flex:none}'
           '@media(max-width:640px){.about-me{flex-direction:column;gap:14px}}</style>')
    script = ("<script>(function(){var b=document.getElementById('menuBtn'),n=document.getElementById('mainNav');"
              "function set(o){b.setAttribute('aria-expanded',o?'true':'false');n.classList.toggle('open',o)}"
              "b.addEventListener('click',function(){var o=b.getAttribute('aria-expanded')!=='true';set(o);if(o)n.querySelector('a').focus()});"
              "document.addEventListener('keydown',function(e){if(e.key==='Escape'&&n.classList.contains('open')){set(false);b.focus()}})})()</script>")
    os.makedirs(os.path.join(OUT, 'about'), exist_ok=True)
    write(os.path.join('about', 'index.html'),
          '<!doctype html>\n<html lang="en">\n<head>\n' + '\n'.join(head) + '\n' + reset + '\n' + style + '\n' + css
          + '\n</head>\n<body>\n<a class="skip" href="#main">Skip to content</a>\n' + part('header', 'site-head')
          + '\n<main id="main" tabindex="-1"><div class="wrap page about">\n' + body + '</div></main>\n'
          + part('footer', 'foot').replace('>2026</span>', f'>{TODAY.year}</span>') + '\n' + script + '\n</body>\n</html>\n')


make_about()

# ------------------------------------------------------------------ badge and share images
def badge_svg():
    """A small 'current holder' badge other sites can embed: <img src=".../badge.svg">."""
    left, right = 'Naismith Shield', names[cur[2]]
    col = '#' + (fran[cur[1]].get('color') or '6B7689')
    lw, rw = 12 + 7 * len(left), 12 + 7 * len(right)
    rv = int(col[1:3], 16) * .299 + int(col[3:5], 16) * .587 + int(col[5:7], 16) * .114
    ink = '#141C2B' if rv > 160 else '#fff'
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{lw + rw}" height="24" role="img" aria-label="{esc(left)}: {esc(right)}">'
            f'<title>{esc(left)}: {esc(right)}</title><rect width="{lw}" height="24" rx="4" fill="#0F1E3A"/>'
            f'<rect x="{lw - 4}" width="{rw + 4}" height="24" rx="4" fill="{col}"/><rect x="{lw - 4}" width="4" height="24" fill="{col}"/>'
            f'<g font-family="Verdana,DejaVu Sans,sans-serif" font-size="12"><text x="{lw / 2}" y="16" fill="#E0B04A" text-anchor="middle">{esc(left)}</text>'
            f'<text x="{lw + rw / 2}" y="16" fill="{ink}" text-anchor="middle">{esc(right)}</text></g></svg>\n')


write('badge.svg', badge_svg())

team_pages = []
share_dir, card_dir = os.path.join(OUT, 't'), os.path.join(OUT, 'cards')
if SHARE:
    os.makedirs(share_dir, exist_ok=True); os.makedirs(card_dir, exist_ok=True)
    days_s = f"{cur[5]:,} day{'' if cur[5] == 1 else 's'}"
    defs_s = f"{cur[6]:,} defence{'' if cur[6] == 1 else 's'}"
    main_lines = [f"Since {fmt(cur[3])}: {days_s}, {defs_s}"]
    if ng and not started:
        main_lines.append(f"Next defence: {ng['away']} at {ng['home']}, {fmt(ng['date'])}")
    cards.make_main(os.path.join(OUT, 'og-image.png'), names[cur[2]], fran[cur[1]].get('color'), main_lines)
    tstats = {}
    for r in reigns:
        t = tstats.setdefault(r[1], dict(reigns=0, days=0, last=None))
        t['reigns'] += 1; t['days'] += r[5]; t['last'] = r[4] or meta['generated']
    ranked = sorted(tstats, key=lambda f: -tstats[f]['days'])
    for f, fr in enumerate(fran):
        if fr['defunct'] or f not in tstats:
            continue
        t = tstats[f]
        holds = f == cur[1]
        headline = 'Holds the shield now' if holds else f"Last held it on {fmt(t['last'])}"
        stats = [(f"{t['reigns']:,}", 'reigns'), (f"{t['days']:,}", 'days with the shield'),
                 (ordinal(ranked.index(f) + 1), f'of {len(ranked)} for days held')]
        cards.make_team(os.path.join(card_dir, fr['id'] + '.png'), fr['label'], fr.get('color'), fr.get('alt'), headline, stats)
        title = f"{fr['label']} on the Naismith Shield"
        tdesc = (f"{fr['label']}: {t['reigns']:,} reigns and {t['days']:,} days with the NBA's lineal title. "
                 + ('They hold it now.' if holds else f"Last held it on {fmt(t['last'])}."))
        url = f"{SITE_URL}/#team-{fr['id']}"
        write(os.path.join('t', fr['id'] + '.html'),
              '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
              f'<title>{esc(title)}</title><meta name="description" content="{esc(tdesc)}">'
              f'<link rel="canonical" href="{esc(SITE_URL)}/t/{esc(fr["id"])}.html">'
              '<meta property="og:type" content="website"><meta property="og:site_name" content="Naismith Shield">'
              f'<meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(tdesc)}">'
              f'<meta property="og:url" content="{esc(SITE_URL)}/t/{esc(fr["id"])}.html">'
              f'<meta property="og:image" content="{esc(SITE_URL)}/cards/{esc(fr["id"])}.png">'
              '<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">'
              f'<meta name="twitter:card" content="summary_large_image"><meta name="twitter:image" content="{esc(SITE_URL)}/cards/{esc(fr["id"])}.png">'
              f'<meta http-equiv="refresh" content="0;url={esc(url)}">'
              f'<script>location.replace({script_json(url)})</script></head>'
              f'<body><p><a href="{esc(url)}">{esc(title)}</a></p></body></html>\n')
        team_pages.append(fr['id'])
    print('share images: main and', len(team_pages), 'teams')
else:
    for d in (share_dir, card_dir):
        if os.path.isdir(d):
            shutil.rmtree(d)
    if SITE_URL and not cards:
        print('note: Pillow is not installed, so share images were skipped')

robots = 'User-agent: *\nAllow: /\n' + (f'Sitemap: {SITE_URL}/sitemap.xml\n' if SITE_URL else '')
write('robots.txt', robots)
sitemap = os.path.join(OUT, 'sitemap.xml')
if SITE_URL:
    write('sitemap.xml', '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                         f'  <url><loc>{esc(SITE_URL)}/</loc><lastmod>{TODAY.isoformat()}</lastmod></url>\n'
                         # the t/ share pages only forward people to the main page, so they are not listed
                         f'  <url><loc>{esc(SITE_URL)}/about/</loc></url>\n'
                         + '</urlset>\n')
elif os.path.exists(sitemap):
    os.remove(sitemap)
# small machine-readable summary: used by the next run's sanity check, handy for uptime monitors too
write('status.json', json.dumps(dict(generated=meta['generated'], lastGame=meta['lastGame'], totalGames=meta['totalGames'],
                                     titleGames=meta['titleGames'], reigns=meta['reigns'], holder=holder_label,
                                     holderSince=cur[3], nextGame=ng), indent=1) + '\n')
# ------------------------------------------------------------------ change alerts (Bluesky)
import alerts
try:
    with open(os.path.join(build, 'season_results.json'), encoding='utf-8') as f:
        season_results = json.load(f)
except (OSError, ValueError):
    season_results = []
alerts.run(dict(out=OUT, work=WORK, cards=cards, today=TODAY, names=names, fran=fran, cur=cur,
                prev_reign=reigns[-2] if len(reigns) > 1 else None, capture=capture, ng=ng, site=SITE_URL,
                routes=meta.get('routes') or [], reigns=reigns, games=games, results=season_results))

print('site written to', OUT, '(SITE_URL set)' if SITE_URL else '(no SITE_URL: canonical, share image and sitemap skipped)')
