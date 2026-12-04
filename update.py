#!/usr/bin/env python3
"""Fetch the latest NBA results, rebuild the lineal shield chain and write the site.

    python update.py [OUT_DIR]        (default OUT_DIR = site)

Standard library only. Needs outbound HTTPS to github.com and raw.githubusercontent.com.
Cached downloads live in ./work so repeat runs only refetch the seasons that can still change.
"""
import datetime as dt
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

meta = open(os.path.join(build, 'meta.json'), encoding='utf-8').read()
assert '</script' not in meta
page = open(os.path.join(HERE, 'template.html'), encoding='utf-8').read().replace('__META__', meta)
os.makedirs(OUT, exist_ok=True)
with open(os.path.join(OUT, 'index.html'), 'w', encoding='utf-8') as f:
    f.write(page)
for name in ('reigns.json', 'games.json'):
    shutil.copy(os.path.join(build, 'site', name), os.path.join(OUT, name))
print('site written to', OUT)
