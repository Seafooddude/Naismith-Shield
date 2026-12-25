"""Storylines for the Bluesky posts: one true, interesting fact about the latest result, worked out from results only.

No news feed, no AI and no odds: every sentence comes from the shield's own history (reigns.json, games.json) or this
season's NBA results. change() and daily() return (key, sentence) pairs, best first; alerts.py uses the best one that
has not been used in the last few posts and still fits.

Rows: reigns  0 n, 1 franchise, 2 name, 3 start, 4 end, 5 days, 6 defences, 7 startKind, 8 endKind (3 = vacated),
              9 startSeason, 10 endSeason, 11 wonFrom, and the team's name added as the last item
      games   0 date, 1 season, 2 kind (1 = playoffs), 3 holder, 4 opponent, 7 holder score, 8 opponent score,
              9 holder won, 10 reign n, 11 origin game, 12 holder's chance beforehand (per mille)
      results [date, winner, loser, winner score, loser score] for every game this season, oldest first
"""
import datetime as dt

WORDS = 'zero one two three four five six seven eight nine ten'.split()
RECENT = 4            # how many posts back a kind of story is held back to avoid repeats


def word(n):
    return WORDS[n] if 0 <= n <= 10 else f'{n:,}'


def nth(n):
    small = {1: 'first', 2: 'second', 3: 'third', 4: 'fourth', 5: 'fifth', 6: 'sixth', 7: 'seventh', 8: 'eighth', 9: 'ninth'}
    return small.get(n) or f"{n:,}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def short(full):
    return 'Trail Blazers' if full.endswith('Trail Blazers') else full.split(' (')[0].split(' ')[-1]


def poss(name):
    return name + ("'" if name.endswith('s') else "'s")


def _d(iso):
    return dt.date.fromisoformat(iso)


def month(iso):
    return _d(iso).strftime('%B %Y')


def day(iso):
    return f"{_d(iso).day} {_d(iso).strftime('%B')}"


def beat(margin):
    """The verb for a win, by how close it was."""
    return 'edged' if margin <= 3 else 'routed' if margin >= 25 else 'beat'


def streak(results, team):
    """Current run for a team this season: +5 is five wins in a row, -3 three losses."""
    n = 0
    for r in reversed(results):
        if team not in (r[1], r[2]):
            continue
        s = 1 if r[1] == team else -1
        if n and (n > 0) != (s > 0):
            break
        n += s
    return n


def pick(stories, used):
    """Best story whose kind was not used in the last few posts; a really big one may repeat."""
    recent = list(used or [])[-RECENT:]
    ranked = sorted(stories, key=lambda s: -(s[0] - (60 if s[1] in recent else 0)))
    return [(k, t) for _, k, t in ranked]


def _years(a, b):
    """Whole years from a to b."""
    a, b = _d(a), _d(b)
    return b.year - a.year - ((b.month, b.day) < (a.month, a.day))


def change(reigns, games, results, used=()):
    """Stories for a hand-over. The last reign is the new holder's; the last lost game is how they got it."""
    cur, prev = reigns[-1], reigns[-2]
    g = next(x for x in reversed(games) if x[9] == 0)
    if cur[11] is None or g[0] != cur[3] or g[4] != cur[1]:
        return []
    date, season, margin = g[0], g[1], g[8] - g[7]
    new, old = short(cur[-1]), short(prev[-1])
    out = []
    add = lambda score, key, text: out.append((score, key, text))
    mine = [r for r in reigns[:-1] if r[1] == cur[1]]
    this_season = [r for r in reigns if r[9] == season]
    lost = [x for x in games if x[1] == season and x[9] == 0]          # this season's hand-overs, this one included

    # how long they waited
    if not mine:
        add(100, 'wait', 'They have never held it before.')
    else:
        last = mine[-1][4]
        y = _years(last, date)
        if y >= 1:
            add(75 + min(20, 4 * y), 'wait', f"It's their first reign since {month(last)}.")
        elif len(reigns) > 2 and reigns[-3][1] == cur[1]:
            gap = (_d(date) - _d(last)).days
            add(85, 'back', f"The {old} took it from them only {word(gap)} day{'' if gap == 1 else 's'} earlier."
                if gap <= 10 else f"They have won it straight back from the {old}.")
        n = sum(r[1] == cur[1] for r in this_season)
        if n >= 3 and n > max((sum(r[1] == t for r in this_season) for t in {r[1] for r in this_season} - {cur[1]}), default=0):
            add(52, 'most', f"It's their {nth(n)} reign this season, more than any other team.")
        elif n == 2:
            add(50, 'most', "It's their second reign of the season already.")
        if (len(mine) + 1) % 50 == 0:
            add(88, 'round', f"It's the {len(mine) + 1:,}{_suffix(len(mine) + 1)} reign in the franchise's history.")
    if cur[0] % 250 == 0:
        add(82, 'number', f"It's reign number {cur[0]:,} since 1946.")

    # what they ended
    # (a reign carried in from last season counts too: it may have been the longer run)
    others = [r for r in reigns if season in (r[9], r[10]) and r is not prev and r is not cur]
    if prev[5] >= 60:
        add(81, 'ended', f"The {old} had held it since {month(prev[3]).split(' ')[0]}.")
    elif prev[6] >= 5 and others and prev[6] > max(r[6] for r in others):
        add(80, 'ended', f"It ends the season's longest run: {word(prev[6])} defences in a row for the {old}.")
    elif prev[6] >= 6:
        add(74, 'ended', f"It ends a run of {word(prev[6])} straight defences for the {old}.")
    k = 0
    for r in reversed(reigns[:-1]):
        if r[6] or r[8] == 3:
            break
        k += 1
    if k >= 4:
        add(46 + 5 * min(k, 8), 'potato', f"That's {word(k)} straight holders beaten at their first defence.")

    # the game itself
    if len(lost) >= 8:
        if g[12] >= 650 and g[12] >= max(x[12] for x in lost):
            add(79, 'upset', "On paper, it's the biggest upset of a holder this season.")
        if margin >= 20 and margin > max(x[8] - x[7] for x in lost[:-1]):
            add(77, 'rout', f"The {margin}-point margin is the season's biggest against a holder.")
    if g[12] >= 780:
        add(76, 'upset', f"On paper, the {old} were heavy favourites.")
    if margin == 1:
        add(70, 'close', 'One point decided it.')
    elif margin >= 25:
        add(64, 'rout', f"It wasn't close: they won by {margin}.")
    if date[5:] == '12-25':
        add(84, 'xmas', 'The shield changes hands on Christmas Day.')
    if g[2] == 1:
        add(58, 'playoffs', 'And it happened in the playoffs.')

    # form going in (this season's results)
    if results and results[-1][0] >= date:
        s = streak(results, cur[1])
        if s >= 5:
            add(54 + 3 * min(s, 10), 'form', f"That's {word(s)} wins in a row for the {new}.")
        before = [r for r in results if r[0] < date]
        b = streak(before, cur[1])
        if b <= -4:
            add(66 + 2 * min(-b, 10), 'form', f"They had lost {word(-b)} in a row going in.")
        b = streak(before, prev[1])
        if b >= 6:
            add(56 + 2 * min(b, 10), 'form', f"It ends a {word(b)}-game winning streak for the {old}.")
    return pick(out, used)


def daily(reigns, games, results, today, opponent=None, next_date=None, next_text='', used=()):
    """Stories for the morning post. opponent: (franchise, short name) of the next defence."""
    cur = reigns[-1]
    iso = today.isoformat()
    out = []
    add = lambda score, key, text: out.append((score, key, text))
    season = games[-1][1]
    name = short(cur[-1])
    d = cur[6]
    others = [r for r in reigns[:-1] if season in (r[9], r[10])]
    best = max((r[6] for r in others), default=0)
    if best >= 3 and len(others) >= 5:
        if d > best:
            add(72, 'long', "No one has defended it more often in one reign this season.")
        elif d == best:
            add(74, 'long', "One more defence would be the longest run of the season.")
        elif d == best - 1:
            add(70, 'long', "One more defence would match the longest run of the season.")
    mine = [r for r in reigns[:-1] if r[1] == cur[1]]
    if d >= 4 and mine:
        since = next((r for r in reversed(mine) if r[6] >= d), None)
        if since and _years(since[3], iso) >= 1:
            add(73, 'best', f"It's their best run since {month(since[3])}.")
        elif not since:
            add(90, 'best', "It's the best run in the franchise's history.")
    if opponent:
        f, opp = opponent
        if next_date and next_date[5:] == '12-25':
            add(82, 'xmas', 'The shield is on the line on Christmas Day.')
        if cur[11] == f and not d:
            add(76, 'rematch', f"It's a rematch: they took it from the {opp}.")
        held = [r for r in reigns if r[1] == f]
        if not held:
            add(86, 'oppwait', f"The {opp} have never held it.")
        elif _years(held[-1][4], iso) >= 2:
            add(68, 'oppwait', f"The {opp} last held it in {month(held[-1][4])}.")
        s = streak(results, f)
        if s >= 4:
            add(60 + 2 * min(s, 10), 'oppform', f"The {opp} come in on {word(s)} straight wins.")
        elif s <= -5:
            add(57 + min(-s, 10), 'oppform', f"The {opp} have lost {word(-s)} in a row.")
    s = streak(results, cur[1])
    if s >= 5:
        add(56 + 2 * min(s, 10), 'form', f"The {name} have won {word(s)} in a row.")
    # quiet days: this date in shield history, preferring round anniversaries
    past = [r for r in reigns[:-1] if r[3][5:] == iso[5:] and r[3] < iso and r[11] is not None]
    if past:
        r = max(past, key=lambda r: ((_d(iso).year - _d(r[3]).year) % 10 == 0, (_d(iso).year - _d(r[3]).year) % 5 == 0, r[6]))
        g = next((g for g in games if g[0] == r[3] and not g[9]), None)
        if g:
            add(44, 'history', f"On this day in {r[3][:4]}, the {short(r[-1])} beat the {short(reigns[r[0] - 2][-1])} "
                               f"{g[8]}-{g[7]} to take the shield.")
    if opponent:
        met = [g for g in games if {g[3], g[4]} == {cur[1], opponent[0]}]
        won = sum((g[3] if g[9] else g[4]) == cur[1] for g in met)
        if len(met) >= 5:
            add(43, 'met', f"The {name} are {won}-{len(met) - won} against the {opponent[1]} with the shield on the line.")
    if next_text:
        add(42, 'soonest', next_text)
    if mine:
        add(40, 'count', f"It's their {len(mine) + 1:,}{_suffix(len(mine) + 1)} reign since 1946.")
    days = {}
    for r in reigns:
        days[r[1]] = days.get(r[1], 0) + r[5]
    place = 1 + sum(v > days[cur[1]] for v in days.values())
    add(41, 'days', f"All told, the {name} have held it for {days[cur[1]]:,} days, {nth(place) if place < 10 else f'{place}{_suffix(place)}'} "
                    f"of {len(days)} franchises.")
    return pick(out, used)


def _suffix(n):
    return 'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')


def last_defence(games, cur, today):
    """The holder's win in the last US day or so, for the morning post: (margin, opponent name index, scores, date)."""
    g = games[-1]
    if g[10] == cur[0] and g[9] and not g[11] and (today - _d(g[0])).days <= 1:
        return g
    return None
