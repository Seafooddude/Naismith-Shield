#!/usr/bin/env python3
"""Fetch the latest NBA results, rebuild the lineal shield chain and write the site.

    python update.py [OUT_DIR]        (default OUT_DIR = site)

Standard library only. Needs outbound HTTPS to github.com and raw.githubusercontent.com.
Cached downloads live in ./work so repeat runs only refetch the seasons that can still change.
"""
import datetime as dt
import html
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'site'))
WORK = os.path.join(HERE, 'work')
TODAY = dt.date.today()

ELO = 'https://raw.githubusercontent.com/fivethirtyeight/data/master/nba-elo/nbaallelo.csv'
ESPN = ('https://github.com/sportsdataverse/sportsdataverse-data/releases/download/'
        'espn_nba_schedules/nba_schedule_{year}.csv')


def fetch(url, dest, optional=False):
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'nba-shield-updater'})
            with urllib.request.urlopen(req, timeout=120) as r, open(dest + '.part', 'wb') as f:
                shutil.copyfileobj(r, f)
            os.replace(dest + '.part', dest)
            return True
        except urllib.error.HTTPError as e:
            if e.code == 404 and optional:
                return False
            err = e
        except Exception as e:  # network hiccup
            err = e
        time.sleep(3 * (attempt + 1))
    raise SystemExit(f'download failed: {url}: {err}')


# 1946-47 to 2014-15 never changes, so it is fetched once.
elo = os.path.join(WORK, 'data', 'nbaallelo.csv')
if not os.path.exists(elo):
    print('fetching 1946-2015 history')
    fetch(ELO, elo)

# 2015-16 onward. A season file is named by the year it ends in. Seasons ending before this
# calendar year are final, so they are cached. This year's and next year's files can still change.
for year in range(2016, TODAY.year + 2):
    dest = os.path.join(WORK, 'espn', f'nba_schedule_{year}.csv')
    stale = year >= TODAY.year
    if os.path.exists(dest) and not stale:
        continue
    print('fetching season file', year)
    ok = fetch(ESPN.format(year=year), dest, optional=stale)
    if not ok:
        print(' (not published yet, skipping)')

build = os.path.join(WORK, 'build')
os.makedirs(build, exist_ok=True)
subprocess.run([sys.executable, '-I', os.path.join(HERE, 'build_chain.py'), os.path.join(WORK, 'data'),
                os.path.join(WORK, 'espn'), os.path.join(build, 'chain.json'), TODAY.isoformat()], check=True)

# ------------------------------------------------------------------ assemble the page
SITE_URL = os.environ.get('SITE_URL', '').strip().rstrip('/')   # e.g. https://naismith-shield.pages.dev
START_K = ['', 'playoffs', 'play-in', 'awarded']
END_K = ['', 'playoffs', 'play-in', 'vacated']


def esc(x):
    return html.escape(str(x), quote=True)


def fmt(iso):
    d = dt.date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%b')} {d.year}"


meta_raw = open(os.path.join(build, 'meta.json'), encoding='utf-8').read()
assert '</script' not in meta_raw
M = json.loads(meta_raw)
reigns = json.load(open(os.path.join(build, 'site', 'reigns.json'), encoding='utf-8'))
games = json.load(open(os.path.join(build, 'site', 'games.json'), encoding='utf-8'))
fran, names = M['fran'], M['names']
lab = lambda i: fran[i]['label']

# Pre-rendered headline content: crawlers and no-JavaScript visitors see this; the page script
# replaces it with identical markup on load.
cur = reigns[-1]
capture = next((g for g in reversed(games) if g[9] == 0), None)
now_html = f"<b>{esc(names[cur[2]])}</b> have held the shield since {fmt(cur[3])}."
more = ''
if capture and cur[11] is not None:
    n = cur[6]
    more = (f"They took it from the {esc(lab(cur[11]))}, {capture[8]}-{capture[7]}, and have defended it "
            f"{n} time{'' if n == 1 else 's'} since. ")


def reign_row(r):
    began = fmt(r[3]) + (f' <span class="k">{START_K[r[7]]}</span>' if r[7] else '')
    ended = (fmt(r[4]) + (f' <span class="k">{END_K[r[8]]}</span>' if r[8] else '')) if r[4] else '<b>holding</b>'
    won_from = '<span class="k">awarded</span>' if r[11] is None else esc(lab(r[11]))
    lost_to = '<span class="k">-</span>' if r[12] is None else esc(lab(r[12]))
    return (f'<tr class="{"cur" if r[13] else ""}"><td class="n">{r[0]}</td><td class="first">{esc(names[r[2]])}</td>'
            f'<td>{won_from}</td><td class="d">{began}</td><td class="d">{ended}</td><td>{lost_to}</td>'
            f'<td class="n">{r[6]}</td><td class="n">{r[5]}</td></tr>')


recent = ('<thead><tr><th class="n">#</th><th>Holder</th><th>Won from</th><th>Began</th><th>Ended</th><th>Lost to</th>'
          '<th class="n">Def.</th><th class="n">Days</th></tr></thead><tbody>'
          + ''.join(reign_row(r) for r in reversed(reigns[-10:])) + '</tbody>')

template = open(os.path.join(HERE, 'template.html'), encoding='utf-8').read()
body_start = template.index('</style>') + len('</style>')
template_head, template_body = template[:body_start], template[body_start:]
for token, value in (('__META__', meta_raw), ('__NOW__', now_html), ('__NOWMORE__', more),
                     ('__RECENT__', recent), ('__ASOF__', f"Includes games through {fmt(M['meta']['lastGame'])}.")):
    assert token in template_body, token
    template_body = template_body.replace(token, value)

holder_label = lab(cur[1])
desc = (f"{holder_label} hold the Naismith Shield, the NBA's lineal title. "
        "Every reign since 1946, with team records and head-to-head.")
seo = [
    '<meta charset="utf-8">',
    '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">',
    f'<meta name="description" content="{esc(desc)}">',
    '<meta name="theme-color" content="#0B3C7A">',
    '<link rel="icon" href="/favicon.svg" type="image/svg+xml">',
    '<link rel="icon" href="/favicon.ico" sizes="48x48">',
    '<link rel="apple-touch-icon" href="/apple-touch-icon.png">',
    '<meta property="og:type" content="website">',
    '<meta property="og:site_name" content="Naismith Shield">',
    '<meta property="og:title" content="Naismith Shield">',
    f'<meta property="og:description" content="{esc(desc)}">',
]
if SITE_URL:
    seo += [
        f'<link rel="canonical" href="{esc(SITE_URL)}/">',
        f'<meta property="og:url" content="{esc(SITE_URL)}/">',
        f'<meta property="og:image" content="{esc(SITE_URL)}/og-image.png">',
        '<meta name="twitter:card" content="summary_large_image">',
        f'<meta name="twitter:image" content="{esc(SITE_URL)}/og-image.png">',
        '<script type="application/ld+json">' + json.dumps({
            '@context': 'https://schema.org', '@type': 'WebSite', 'name': 'Naismith Shield',
            'url': SITE_URL + '/', 'description': desc}) + '</script>',
    ]
verify = os.environ.get('GOOGLE_VERIFICATION', '').strip()     # token from Google Search Console
if verify:
    seo.append(f'<meta name="google-site-verification" content="{esc(verify)}">')
reset = '<style>html{color-scheme:light}body{margin:0}[hidden]{display:none!important}img{max-width:100%}</style>'
page = ('<!doctype html>\n<html lang="en">\n<head>\n' + '\n'.join(seo) + '\n' + reset + '\n' + template_head
        + '\n</head>\n<body>' + template_body + '\n</body>\n</html>\n')

os.makedirs(OUT, exist_ok=True)
with open(os.path.join(OUT, 'index.html'), 'w', encoding='utf-8') as f:
    f.write(page)
for name in ('reigns.json', 'games.json'):
    shutil.copy(os.path.join(build, 'site', name), os.path.join(OUT, name))
assets = os.path.join(HERE, 'assets')
for name in os.listdir(assets):
    shutil.copy(os.path.join(assets, name), os.path.join(OUT, name))

robots = 'User-agent: *\nAllow: /\n' + (f'Sitemap: {SITE_URL}/sitemap.xml\n' if SITE_URL else '')
open(os.path.join(OUT, 'robots.txt'), 'w').write(robots)
sitemap = os.path.join(OUT, 'sitemap.xml')
if SITE_URL:
    open(sitemap, 'w').write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                             f'  <url><loc>{esc(SITE_URL)}/</loc><lastmod>{TODAY.isoformat()}</lastmod></url>\n</urlset>\n')
elif os.path.exists(sitemap):
    os.remove(sitemap)
print('site written to', OUT, '(SITE_URL set)' if SITE_URL else '(no SITE_URL: canonical, share image and sitemap skipped)')
