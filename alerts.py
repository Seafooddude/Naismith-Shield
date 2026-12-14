"""Bluesky posts: the current holder every morning, and an evening post on days the shield changes hands.

Called by update.py after the site has been written. Never raises: a failed post is reported in the log and the
site update carries on.

Schedule (the workflow runs every 30 minutes from 17:00 to 07:59 UTC; times below are UTC hours in that window):
  morning post   every day, on the first run at or after BLUESKY_MORNING_HOUR_UTC (default 20: 9am New Zealand
                 summer time, 8am winter): who holds the shield, the next defence, the closest challengers
                 (plus how they got it, if the shield changed hands since the last post, and "on the line
                 right now" if the holder is mid-game)
  evening post   only if the shield changed hands since the last change post, on the first run at or after
                 BLUESKY_EVENING_HOUR_UTC (default 7: 8pm New Zealand summer time, 7pm winter, after the last US games)

Settings (environment variables; the workflow fills them from repository secrets, variables and run options):
  BLUESKY_HANDLE, BLUESKY_APP_PASSWORD   the bot account and an App Password (Settings > Privacy and security)
  BLUESKY_MORNING_HOUR_UTC, BLUESKY_EVENING_HOUR_UTC   change the two times (hours 17-23 or 0-7)
  BLUESKY_DAILY=off                      turn the morning post off (it is on by default)
  SITE_URL                               linked at the end of each post, if set
  SHIELD_ALERT_PREVIEW=1                 draw both posts into work/alerts/ and post nothing
  SHIELD_ALERT_POST_NOW=1                post the change post for the current holder now (a test; duplicates are
                                         still refused)
  SHIELD_DAILY_POST_NOW=1                post today's morning post now

Each change post is recorded in site/alerts.json, so a change is only ever posted once. On the first run with Bluesky
set up, the current reign is recorded without posting, so turning alerts on never posts old news. As a second guard,
the bot's recent posts are checked before posting.
"""
import datetime as dt
import json
import os
import re
import urllib.error
import urllib.request

BSKY = os.environ.get('SHIELD_BSKY_URL', 'https://bsky.social/xrpc/')   # override only for testing
MAX_AGE_DAYS = 2            # changes older than this when first noticed (after an outage) are recorded, not posted


def _fmt(iso):
    d = dt.date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%b')}"


def _plural(n, word):
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def compose(ctx):
    """Caption, image alt text and image lines for the current reign. ctx comes from update.py."""
    names, fran, cur, prev_reign, capture, ng, site = (ctx[k] for k in
                                                     ('names', 'fran', 'cur', 'prev_reign', 'capture', 'ng', 'site'))
    new_full = names[cur[2]]
    new_short = fran[cur[1]]['label'].split(' ')[-1] if fran[cur[1]]['id'] != 'Trailblazers' else 'Trail Blazers'
    old_full = names[prev_reign[2]] if prev_reign else None
    n = cur[0]
    if capture and old_full:
        score = f"{capture[8]}-{capture[7]}"
        d = prev_reign[5]
        held = f"a {d}-day reign" if d >= 1 else "a reign of less than a day"
        if prev_reign[6]:
            held += f" with {_plural(prev_reign[6], 'defence')}"
        lead = f"The {new_full} have the Naismith Shield! They beat the {old_full} {score} on {_fmt(cur[3])}, ending {held}."
        line2 = f"Beat the {old_full} {score}, {_fmt(cur[3])} {dt.date.fromisoformat(cur[3]).year}"
        line3 = f"Reign #{n:,}. The {old_full.split(' ')[-1]} held it {_plural(d, 'day')}."
        alt = (f"Naismith Shield alert in {new_full} colours: the {new_full} beat the {old_full} {score} "
               f"and take the shield. Reign number {n:,}.")
    else:
        lead = f"The {new_full} hold the Naismith Shield."
        line2, line3 = f"Since {_fmt(cur[3])}", f"Reign #{n:,}"
        alt = f"Naismith Shield alert in {new_full} colours: the {new_full} hold the shield. Reign number {n:,}."
    nxt = ''
    try:
        upcoming = ng and dt.datetime.fromisoformat(ng['utc'].replace('Z', '+00:00')) > dt.datetime.now(dt.timezone.utc)
    except (KeyError, TypeError, ValueError):
        upcoming = bool(ng) and not ng.get('pending')
    if upcoming:
        nxt = f" Next defence: {ng['away']} at {ng['home']}, {_fmt(ng['date'])}."
    tail = f" Reign #{n:,}."
    link = f"\n{site}" if site else ''
    tag = ' #NBA'
    text = lead + nxt + tail + tag + link
    if len(text) > 295:                       # Bluesky allows 300 characters
        text = lead + tail + tag + link
    if len(text) > 295:
        text = lead[:295 - len(tail + tag + link) - 1] + '…' + tail + tag + link
    return dict(text=text, alt=alt, title=new_full, line2=line2, line3=line3,
                colour=fran[cur[1]].get('color'), old_colour=fran[prev_reign[1]].get('color') if prev_reign else None,
                reign=n, short=new_short)


def _call(method, body=None, token=None, raw=None, ctype='application/json', get=False):
    url = BSKY + method
    data = None
    if raw is not None:
        data = raw
    elif body is not None and not get:
        data = json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method='GET' if get else 'POST')
    req.add_header('User-Agent', 'naismith-shield-alerts')
    if data is not None:
        req.add_header('Content-Type', ctype)
    if token:
        req.add_header('Authorization', 'Bearer ' + token)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        detail = e.read()[:300].decode('utf-8', 'replace')
        raise RuntimeError(f'Bluesky {method} failed: HTTP {e.code} {detail}') from None


def _facets(text):
    """Clickable links and hashtags. Bluesky counts positions in UTF-8 bytes."""
    out, b = [], text.encode('utf-8')
    for m in re.finditer(r'https?://\S+', text):
        s, e = len(text[:m.start()].encode()), len(text[:m.end()].encode())
        out.append({'index': {'byteStart': s, 'byteEnd': e},
                    'features': [{'$type': 'app.bsky.richtext.facet#link', 'uri': m.group(0)}]})
    for m in re.finditer(r'(?<!\w)#([A-Za-z][A-Za-z0-9]*)', text):
        s, e = len(text[:m.start()].encode()), len(text[:m.end()].encode())
        out.append({'index': {'byteStart': s, 'byteEnd': e},
                    'features': [{'$type': 'app.bsky.richtext.facet#tag', 'tag': m.group(1)}]})
    assert all(f['index']['byteEnd'] <= len(b) for f in out)
    return out


def post_bluesky(handle, password, post, image_path):
    s = _call('com.atproto.server.createSession', {'identifier': handle, 'password': password})
    token, did = s['accessJwt'], s['did']
    # second duplicate guard: has the bot already posted this reign?
    try:
        feed = _call(f'app.bsky.feed.getAuthorFeed?actor={did}&limit=15', token=token, get=True)
        marker = post.get('marker') or f"Reign #{post['reign']:,}."
        for item in feed.get('feed', []):
            if marker in item.get('post', {}).get('record', {}).get('text', ''):
                return 'already posted'
    except RuntimeError as e:
        print('note: could not check recent Bluesky posts:', e)
    with open(image_path, 'rb') as f:
        blob = _call('com.atproto.repo.uploadBlob', token=token, raw=f.read(), ctype='image/png')['blob']
    record = {
        '$type': 'app.bsky.feed.post', 'text': post['text'], 'langs': ['en'],
        'createdAt': dt.datetime.now(dt.timezone.utc).isoformat().replace('+00:00', 'Z'),
        'facets': _facets(post['text']),
        'embed': {'$type': 'app.bsky.embed.images',
                  'images': [{'alt': post['alt'], 'image': blob, 'aspectRatio': {'width': 1200, 'height': 675}}]},
    }
    r = _call('com.atproto.repo.createRecord', {'repo': did, 'collection': 'app.bsky.feed.post', 'record': record},
              token=token)
    return 'posted ' + r.get('uri', '')


def compose_daily(ctx, new_holder=False):
    """The once-a-day update: where the shield stands, whatever games are on.
    new_holder: the shield changed hands since the last morning post, so say how the holder got it."""
    names, fran, cur, ng, site, today = (ctx[k] for k in ('names', 'fran', 'cur', 'ng', 'site', 'today'))
    full = names[cur[2]]
    short = full.split(' ')[-1] if not full.endswith('Trail Blazers') else 'Trail Blazers'
    day = cur[5] + 1                                   # the day they took it is day 1
    defs = f"{_plural(cur[6], 'defence')} so far" if cur[6] else 'no defences yet'
    lead = f"Day {day} of the {full}' reign with the Naismith Shield, {defs}." if full.endswith('s') else \
           f"Day {day} of the {full} reign with the Naismith Shield, {defs}."
    how = ''
    prev, capture = ctx.get('prev_reign'), ctx.get('capture')
    if new_holder and prev and capture:
        how = f" They took it from the {names[prev[2]]}, {capture[8]}-{capture[7]}, since the last update."
    nxt, line2 = '', ''
    if ng:
        now = ctx.get('now') or dt.datetime.now(dt.timezone.utc)
        try:
            tip = dt.datetime.fromisoformat(ng['utc'].replace('Z', '+00:00'))
            started, live = tip <= now, tip <= now < tip + dt.timedelta(hours=3)
        except (KeyError, TypeError, ValueError):
            started, live = bool(ng.get('pending')), False
        when = 'tonight (US time)' if ng['date'] == today.isoformat() else f"on {_fmt(ng['date'])}"
        chance = f" {short} {round(ng['p'] / 10)}% to keep it." if ng.get('p') is not None else ''
        if live:
            nxt = f" The shield is on the line right now: {ng['away']} at {ng['home']}.{chance}"
            line2 = f"On the line right now: {ng['away']} at {ng['home']}"
        elif started:
            nxt = f" Waiting on the result of {ng['away']} at {ng['home']}."
            line2 = f"Awaiting {ng['away']} at {ng['home']}"
        else:
            nxt = f" Next defence {when}: {ng['away']} at {ng['home']}.{chance}"
            line2 = f"Next: {ng['away']} at {ng['home']}, {_fmt(ng['date'])}" + (f". {round(ng['p'] / 10)}% to keep it." if ng.get('p') is not None else '.')
    else:
        nxt = " No games until the next schedule is out."
        line2 = 'No games until the next schedule is out'
    chal = ''
    rs = [r for r in ctx.get('routes') or [] if r[1] <= 3][:3]
    if rs:
        chal = ' Closest challengers: ' + ', '.join(fran[r[0]]['label'].split(' ')[-1] for r in rs) + '.'
    tail = f" Reign #{cur[0]:,}, day {day}."
    link = f"\n{site}" if site else ''
    tag = ' #NBA'
    for parts in ((lead, how, nxt, chal), (lead, how, nxt), (lead, how), (lead,)):
        text = ''.join(parts) + tail + tag + link
        if len(text) <= 295:                  # Bluesky allows 300; the least important parts go first
            break
    line3 = f"{defs[0].upper() + defs[1:]}. Reign #{cur[0]:,}."
    if how:
        line3 = f"Took it from the {names[prev[2]].split(' ')[-1]} {capture[8]}-{capture[7]}. Reign #{cur[0]:,}."
    alt = f"Naismith Shield daily update in {full} colours: day {day} of the {full} reign. {line2}."
    return dict(text=text, alt=alt, title=full, line2=line2, line3=line3, colour=fran[cur[1]].get('color'),
                old_colour=None, reign=cur[0], marker=f"Reign #{cur[0]:,}, day {day}.",
                label=f"Day {day} with the shield")


def run(ctx):
    try:
        _run(ctx)
    except Exception as e:                     # alerts must never break the site update
        print('note: alerts skipped:', type(e).__name__, e)
        if os.environ.get('GITHUB_ACTIONS'):          # shows as a yellow warning on the run's page
            print(f'::warning title=Bluesky alert failed::{e}')


def _flag(name):
    return os.environ.get(name, '').strip() not in ('', '0')


def _run(ctx):
    out, work, cards, today, cur = ctx['out'], ctx['work'], ctx['cards'], ctx['today'], ctx['cur']
    handle = os.environ.get('BLUESKY_HANDLE', '').strip().lstrip('@')
    password = os.environ.get('BLUESKY_APP_PASSWORD', '').strip()
    daily_on = os.environ.get('BLUESKY_DAILY', 'on').strip().lower() not in ('off', '0', 'no', 'false')
    def hour(name, default, *aliases):
        for n in (name,) + aliases:
            v = os.environ.get(n, '').strip()
            if v:
                try:
                    h = int(v)
                    if 0 <= h <= 23:
                        return h
                except ValueError:
                    pass
                print(f'note: {n}={v!r} is not an hour from 0 to 23; using {default}')
        return default
    morning_hour = hour('BLUESKY_MORNING_HOUR_UTC', 20, 'BLUESKY_DAILY_HOUR_UTC')
    evening_hour = hour('BLUESKY_EVENING_HOUR_UTC', 7)
    rec_path = os.path.join(out, 'alerts.json')
    try:
        with open(rec_path, encoding='utf-8') as f:
            rec = json.load(f)
    except (OSError, ValueError):
        rec = {}
    adir = os.path.join(work, 'alerts')
    os.makedirs(adir, exist_ok=True)
    change = compose(ctx)
    daily = compose_daily(ctx, new_holder=rec.get('daily_reign') not in (None, cur[0]) or
                          (_flag('SHIELD_ALERT_PREVIEW') and cur[5] <= 1))

    def draw(post, name):
        if not cards:
            raise RuntimeError('Pillow is not installed, so the alert image cannot be drawn')
        path = os.path.join(adir, name)
        cards.make_alert(path, post['title'], post['colour'], post['old_colour'], post['line2'], post['line3'],
                         **({'label': post['label']} if post.get('label') else {}))
        return path

    if _flag('SHIELD_ALERT_PREVIEW'):
        draw(change, 'change-alert.png')
        draw(daily, 'daily-update.png')
        with open(os.path.join(adir, 'captions.txt'), 'w', encoding='utf-8') as f:
            for title, p in (('EVENING POST (only on days the shield changes hands)', change),
                             ('MORNING POST (every day)', daily)):
                f.write(f"{title}, {len(p['text'])} characters:\n{p['text']}\n\nImage description: {p['alt']}\n\n")
        print(f"alert previews written to {adir}:\n{change['text']}\n---\n{daily['text']}")
        return
    if not (handle and password):
        return                                 # Bluesky not set up: nothing to do, nothing recorded
    changed = False

    # The run window starts at 17:00 UTC and ends at 07:59 UTC the next day. Hours are compared by their position in
    # that window, and each window counts as one "day" for the once-a-day posts.
    now = ctx.get('now') or dt.datetime.now(dt.timezone.utc)      # ctx['now'] only in tests
    pos = lambda hour: (hour - 17) % 24
    window_day = (now - dt.timedelta(hours=17)).date().isoformat()

    # 1. evening: the change post, only if the shield has changed hands since the last one
    last = rec.get('bluesky')
    post_now = _flag('SHIELD_ALERT_POST_NOW')
    if last is None and not post_now:
        rec['bluesky'] = cur[0]; changed = True
        rec.setdefault('daily_reign', cur[0])
        print(f'alerts: Bluesky set up; recorded reign #{cur[0]:,} without posting (only new changes are posted)')
    elif post_now or (cur[0] > (last or 0) and pos(now.hour) >= pos(evening_hour)):
        age = (today - dt.date.fromisoformat(cur[3])).days
        if age > MAX_AGE_DAYS and not post_now:
            print(f'alerts: reign #{cur[0]:,} began {age} days ago; recorded without posting')
        else:
            change['marker'] = f"Reign #{cur[0]:,}."
            print('alerts: Bluesky change post', post_bluesky(handle, password, change, draw(change, 'change-alert.png')))
            rec['daily_reign'] = cur[0]          # announced, so the next morning post need not explain it
        rec['bluesky'] = max(cur[0], last or 0); changed = True
    elif cur[0] > (last or 0):
        print(f'alerts: the shield has changed hands; the change post waits for {evening_hour:02d}:00 UTC')

    # 2. morning: who holds it, every day
    # (a morning post more than 4 hours late, after an outage, is skipped rather than posted in the afternoon)
    late = pos(now.hour) - pos(morning_hour)
    want = _flag('SHIELD_DAILY_POST_NOW') or (daily_on and 0 <= late <= 4 and pos(now.hour) < pos(evening_hour)
                                              and rec.get('daily') != window_day)
    if want:
        print('alerts: Bluesky morning post', post_bluesky(handle, password, daily, draw(daily, 'daily-update.png')))
        rec['daily'], rec['daily_reign'] = window_day, cur[0]; changed = True

    if changed:
        with open(rec_path + '.tmp', 'w', encoding='utf-8') as f:
            json.dump(rec, f)
        os.replace(rec_path + '.tmp', rec_path)
