#!/usr/bin/env python3
"""Build the NBA lineal title chain from game results.

Inputs:  DATA dir (nbaallelo.csv, FiveThirtyEight, 1946-47..2014-15, ABA rows ignored)
         ESPN dir (nba_schedule_YYYY.csv for 2016..2027, sportsdataverse)
         LIVE (optional) CSV of final scores from ESPN's live scoreboard: id, home_name, away_name, home_score,
              away_score. Fills in games the season file still lists as unplayed; the season file wins otherwise.
Usage:   build_chain.py DATA ESPN OUT.json TODAY(YYYY-MM-DD) [LIVE.csv]

Rules
  * The first game ever played (Knicks 68, Huskies 66, Nov 1 1946) makes the Knicks the first holder.
  * Whoever beats the holder takes the title. Every competitive game counts: regular season,
    play-in, playoffs, NBA Cup. Preseason, Summer League and All-Star exhibitions do not (and are not in the data).
  * If a defunct franchise wins its last-ever game while holding the title, the title is vacated and is
    awarded to that season's actual champion when the season's final game is played.

Data handling
  * Rows come from FiveThirtyEight up to 2014-15 and from ESPN from 2015-16, so the two never overlap.
  * Postponed and cancelled ESPN rows are ignored (the replayed game is a separate row).
  * If a holder's game has been played (or should have been) but its result is not in the data yet, the chain
    stops just before that game, so a later result can never be credited to the wrong holder. The game is
    reported as meta.pending and the next daily run picks it up.
  * A completed league game naming an unknown NBA team stops the build (a rename would otherwise silently drop
    games). Rows where both sides are unknown (All-Star, Rising Stars) are skipped.
"""
import csv, glob, re, json, sys, datetime as dt, os, collections

DATA, ESPN, OUT, TODAY = sys.argv[1], sys.argv[2], sys.argv[3], dt.date.fromisoformat(sys.argv[4])
LIVE_PATH = sys.argv[5] if len(sys.argv) > 5 else ''

FRAN_LABEL = {
 'Baltimore': 'Baltimore Bullets (1948-54)', 'Bombers': 'St. Louis Bombers', 'Bucks': 'Milwaukee Bucks',
 'Bulls': 'Chicago Bulls', 'Capitols': 'Washington Capitols', 'Cavaliers': 'Cleveland Cavaliers',
 'Celtics': 'Boston Celtics', 'Clippers': 'Los Angeles Clippers', 'Denver': 'Denver Nuggets (1949-50)',
 'Falcons': 'Detroit Falcons', 'Grizzlies': 'Memphis Grizzlies', 'Hawks': 'Atlanta Hawks',
 'Heat': 'Miami Heat', 'Hornets': 'Charlotte Hornets', 'Huskies': 'Toronto Huskies',
 'Ironmen': 'Pittsburgh Ironmen', 'Jazz': 'Utah Jazz', 'Jets': 'Indianapolis Jets',
 'Kings': 'Sacramento Kings', 'Knicks': 'New York Knicks', 'Lakers': 'Los Angeles Lakers',
 'Magic': 'Orlando Magic', 'Mavericks': 'Dallas Mavericks', 'Nets': 'Brooklyn Nets',
 'Nuggets': 'Denver Nuggets', 'Olympians': 'Indianapolis Olympians', 'Pacers': 'Indiana Pacers',
 'Packers': 'Anderson Packers', 'Pelicans': 'New Orleans Pelicans', 'Pistons': 'Detroit Pistons',
 'Raptors': 'Toronto Raptors', 'Rebels': 'Cleveland Rebels', 'Redskins': 'Sheboygan Red Skins',
 'Rockets': 'Houston Rockets', 'Sixers': 'Philadelphia 76ers', 'Spurs': 'San Antonio Spurs',
 'Stags': 'Chicago Stags', 'Steamrollers': 'Providence Steamrollers', 'Suns': 'Phoenix Suns',
 'Thunder': 'Oklahoma City Thunder', 'Timberwolves': 'Minnesota Timberwolves',
 'Trailblazers': 'Portland Trail Blazers', 'Warriors': 'Golden State Warriors',
 'Waterloo': 'Waterloo Hawks', 'Wizards': 'Washington Wizards',
}
DEFUNCT = {'Baltimore', 'Bombers', 'Capitols', 'Denver', 'Falcons', 'Huskies', 'Ironmen', 'Jets',
           'Olympians', 'Packers', 'Rebels', 'Redskins', 'Steamrollers', 'Stags', 'Waterloo'}
ERA = {
 'BLB': 'Baltimore Bullets', 'STB': 'St. Louis Bombers', 'WSC': 'Washington Capitols', 'BUF': 'Buffalo Braves',
 'SDC': 'San Diego Clippers', 'LAC': 'Los Angeles Clippers', 'DNN': 'Denver Nuggets', 'DTF': 'Detroit Falcons',
 'VAN': 'Vancouver Grizzlies', 'MEM': 'Memphis Grizzlies', 'ATL': 'Atlanta Hawks', 'MLH': 'Milwaukee Hawks',
 'STL': 'St. Louis Hawks', 'TRI': 'Tri-Cities Blackhawks', 'CHA': 'Charlotte Bobcats', 'CHO': 'Charlotte Hornets',
 'CHH': 'Charlotte Hornets', 'TRH': 'Toronto Huskies', 'PIT': 'Pittsburgh Ironmen', 'NOJ': 'New Orleans Jazz',
 'UTA': 'Utah Jazz', 'INJ': 'Indianapolis Jets', 'CIN': 'Cincinnati Royals', 'KCK': 'Kansas City Kings',
 'KCO': 'Kansas City-Omaha Kings', 'ROC': 'Rochester Royals', 'SAC': 'Sacramento Kings',
 'MNL': 'Minneapolis Lakers', 'LAL': 'Los Angeles Lakers', 'BRK': 'Brooklyn Nets', 'NJN': 'New Jersey Nets',
 'NYN': 'New York Nets', 'INO': 'Indianapolis Olympians', 'AND': 'Anderson Packers',
 'NOH': 'New Orleans Hornets', 'NOK': 'New Orleans/Oklahoma City Hornets', 'NOP': 'New Orleans Pelicans',
 'FTW': 'Fort Wayne Pistons', 'DET': 'Detroit Pistons', 'CLR': 'Cleveland Rebels', 'SHE': 'Sheboygan Red Skins',
 'SDR': 'San Diego Rockets', 'HOU': 'Houston Rockets', 'SYR': 'Syracuse Nationals', 'PHI': 'Philadelphia 76ers',
 'CHS': 'Chicago Stags', 'PRO': 'Providence Steamrollers', 'SEA': 'Seattle SuperSonics',
 'OKC': 'Oklahoma City Thunder', 'PHW': 'Philadelphia Warriors', 'SFW': 'San Francisco Warriors',
 'GSW': 'Golden State Warriors', 'WAT': 'Waterloo Hawks', 'BAL': 'Baltimore Bullets', 'CAP': 'Capital Bullets',
 'CHP': 'Chicago Packers', 'CHZ': 'Chicago Zephyrs', 'WAS': 'Washington Wizards', 'WSB': 'Washington Bullets',
 'BOS': 'Boston Celtics', 'NYK': 'New York Knicks', 'MIL': 'Milwaukee Bucks', 'CHI': 'Chicago Bulls',
 'CLE': 'Cleveland Cavaliers', 'MIA': 'Miami Heat', 'DAL': 'Dallas Mavericks', 'DEN': 'Denver Nuggets',
 'IND': 'Indiana Pacers', 'ORL': 'Orlando Magic', 'SAS': 'San Antonio Spurs', 'PHO': 'Phoenix Suns',
 'MIN': 'Minnesota Timberwolves', 'POR': 'Portland Trail Blazers', 'TOR': 'Toronto Raptors',
}
ESPN_FIX = {'Trail Blazers': 'Trailblazers', '76ers': 'Sixers'}
REG, PO, PI = 0, 1, 2          # game kinds
START_KIND = {0: 'reg', 1: 'po', 2: 'pi', 3: 'award'}


def d_us(s):
    m, d, y = s.split('/')
    return dt.date(int(y), int(m), int(d))


# ---------------------------------------------------------------- load games
games = []


def add(date, key, season, kind, wf, lf, wn, ln, ws, ls, home=None, gid=None):
    """home: the home franchise (None at a neutral site). gid: ESPN game id (2015-16 onward)."""
    games.append(dict(date=date, key=key, season=season, kind=kind, wf=wf, lf=lf, wn=wn, ln=ln, ws=ws, ls=ls,
                      home=home, gid=gid))


for x in csv.DictReader(open(os.path.join(DATA, 'nbaallelo.csv'), encoding='utf-8', newline='')):
    if x['_iscopy'] != '0' or x['lg_id'] != 'NBA' or int(x['year_id']) > 2015:
        continue
    f1, f2, t1, t2 = x['fran_id'], x['opp_fran'], x['team_id'], x['opp_id']
    if t1 == 'CHH': f1 = 'Hornets'          # 538 lumps the original Charlotte Hornets with the Pelicans;
    if t2 == 'CHH': f2 = 'Hornets'          # the NBA credits that history to today's Charlotte franchise.
    p1, p2 = int(x['pts']), int(x['opp_pts'])
    if x['game_result'] == 'W':
        wf, lf, wt, lt, ws, ls = f1, f2, t1, t2, p1, p2
    else:
        wf, lf, wt, lt, ws, ls = f2, f1, t2, t1, p2, p1
    date = d_us(x['date_game'])
    home = f1 if x['game_location'] == 'H' else f2 if x['game_location'] == 'A' else None
    add(date, (date.toordinal(), 0, '', int(x['gameorder'])), int(x['year_id']),
        PO if x['is_playoffs'] == '1' else REG, wf, lf, ERA[wt], ERA[lt], ws, ls, home)
n538 = len(games)

seen, cnt = set(), collections.Counter()
unfinished = collections.Counter()      # season -> games still to be played (yesterday or later)
pending = []                            # league games that are due (date <= TODAY) but have no final result yet
upcoming = []                           # league games not played yet, for the "next defence" line
NOT_PLAYED = {'STATUS_POSTPONED', 'STATUS_CANCELED', 'STATUS_CANCELLED', 'STATUS_FORFEIT'}
KINDS = {'2': REG, '3': PO, '5': PI}
espn_files = sorted(glob.glob(os.path.join(ESPN, 'nba_schedule_*.csv')))
LIVE = {}
if LIVE_PATH and os.path.exists(LIVE_PATH):
    for x in csv.DictReader(open(LIVE_PATH, encoding='utf-8', newline='')):
        LIVE[x['id']] = x
if not espn_files:
    raise SystemExit('no ESPN season files found in ' + ESPN)


COLOR = {}        # franchise -> (primary, alternate) hex colours, from the newest ESPN rows


def espn_team(x, side):
    return ESPN_FIX.get(x[side + '_name'], x[side + '_name'])


def espn_name(x, side):
    return x[side + '_display_name'].replace('LA Clippers', 'Los Angeles Clippers')


for pth in espn_files:
    if int(re.search(r'(\d{4})', os.path.basename(pth)).group(1)) < 2016:
        continue
    for x in csv.DictReader(open(pth, encoding='utf-8', newline='')):
        if not x['season'] or int(x['season']) < 2016 or not x['game_date']:
            continue
        gid = x['game_id'] or x['id']
        if gid in seen:
            continue
        seen.add(gid)
        date = dt.date.fromisoformat(x['game_date'][:10])
        hf, af = espn_team(x, 'home'), espn_team(x, 'away')
        known = (hf in FRAN_LABEL, af in FRAN_LABEL)
        for side, fr in (('home', hf), ('away', af)):
            if fr in FRAN_LABEL and x.get(side + '_color'):
                COLOR[fr] = (x[side + '_color'], x.get(side + '_alternate_color', ''))
        league = x['season_type'] in KINDS and all(known)
        if x['season_type'] in KINDS and any(known) and not all(known):
            # one real franchise against an unknown name: almost certainly a rename we do not know about
            raise SystemExit(f'unknown team name in {os.path.basename(pth)} game {gid}: {hf!r} v {af!r} '
                             '(add it to FRAN_LABEL / ESPN_FIX in build_chain.py)')
        lv = LIVE.get(gid)
        if (lv and x['status_type_completed'].lower() != 'true' and x['status_type_name'] not in NOT_PLAYED
                and lv['home_name'] == x['home_name'] and lv['away_name'] == x['away_name']):
            # the season file has not caught up with this game yet; use the final score from the live scoreboard
            x = dict(x, status_type_completed='true', status_type_name='STATUS_FINAL',
                     home_score=lv['home_score'], away_score=lv['away_score'])
            cnt['live_results'] += 1
        if x['status_type_completed'].lower() != 'true':
            if x['status_type_name'] in NOT_PLAYED:
                cnt['skipped_postponed'] += 1
                continue
            if date >= TODAY - dt.timedelta(days=1):
                unfinished[int(x['season'])] += 1
            if league:
                ev = dict(date=date, key=(date.toordinal(), 1, x['date'], int(gid)), season=int(x['season']),
                          kind=KINDS[x['season_type']], home=hf, away=af, hn=espn_name(x, 'home'),
                          an=espn_name(x, 'away'), utc=x['date'], cup=x['type_abbreviation'] == 'CC',
                          neutral=x.get('neutral_site', '').lower() == 'true')
                upcoming.append(ev)
                if date <= TODAY:
                    pending.append(ev)
            continue
        if x['season_type'] not in KINDS:
            cnt['skipped_season_type_' + x['season_type']] += 1
            continue
        if not league:
            cnt['skipped_nonleague:' + hf + ' v ' + af] += 1      # All-Star exhibitions etc.
            continue
        hn, an = espn_name(x, 'home'), espn_name(x, 'away')
        hs, as_ = int(float(x['home_score'])), int(float(x['away_score']))
        kind = KINDS[x['season_type']]
        key = (date.toordinal(), 1, x['date'], int(gid))
        home = None if x.get('neutral_site', '').lower() == 'true' else hf
        # winner comes from the scores (ESPN's winner flags are inconsistently cased / sometimes blank)
        if hs == as_:
            raise SystemExit(f'tied final score {x["game_date"]} {hf} {af} {hs}-{as_} (game {gid})')
        if hs > as_:
            add(date, key, int(x['season']), kind, hf, af, hn, an, hs, as_, home, gid)
        else:
            add(date, key, int(x['season']), kind, af, hf, an, hn, as_, hs, home, gid)
        cnt['espn_games'] += 1

games.sort(key=lambda g: g['key'])
pending.sort(key=lambda g: g['key'])
upcoming.sort(key=lambda g: g['key'])
fran_ids = sorted(FRAN_LABEL)
fidx = {f: i for i, f in enumerate(fran_ids)}

# ---------------------------------------------------------------- Elo ratings
# A FiveThirtyEight-style Elo over every game: K=20, 100 points of home advantage, a margin-of-victory multiplier,
# and a quarter of the way back to 1505 at the start of each season. Teams in the first season start at 1500,
# later expansion teams at 1300. g['p'] is the winner's pre-game win probability.
ELO_K, ELO_HCA = 20.0, 100.0
elo, elo_season = {}, {}


def elo_of(team, season):
    if team not in elo:
        elo[team] = 1500.0 if season == games[0]['season'] else 1300.0
    elif elo_season.get(team) != season:
        elo[team] = 0.75 * elo[team] + 0.25 * 1505.0
    elo_season[team] = season
    return elo[team]


def win_prob(ra, rb):
    return 1.0 / (1.0 + 10 ** (-(ra - rb) / 400.0))


for g in games:
    rw, rl = elo_of(g['wf'], g['season']), elo_of(g['lf'], g['season'])
    aw = rw + (ELO_HCA if g['home'] == g['wf'] else 0) - (ELO_HCA if g['home'] == g['lf'] else 0)
    p = win_prob(aw, rl)
    g['p'] = p
    mult = ((g['ws'] - g['ls'] + 3) ** 0.8) / (7.5 + 0.006 * (aw - rl))
    shift = ELO_K * mult * (1 - p)
    elo[g['wf']] = rw + shift
    elo[g['lf']] = rl - shift


def elo_now(team):
    """Rating going into the current season (applies the new-season regression if the team has not played yet)."""
    season = upcoming[0]['season'] if upcoming else games[-1]['season']
    r = elo.get(team, 1300.0)
    if elo_season.get(team) not in (None, season):
        r = 0.75 * r + 0.25 * 1505.0
    return r
names, nidx = [], {}


def N(n):
    if n not in nidx:
        nidx[n] = len(names); names.append(n)
    return nidx[n]


last_idx = {}
season_last = {}
for i, g in enumerate(games):
    last_idx[g['wf']] = i; last_idx[g['lf']] = i
    season_last[g['season']] = i

# ---------------------------------------------------------------- walk the chain
reigns, rows, vacancies = [], [], []
holder = None
cur = None
pending_award_season = None


def open_reign(team, name, g, kind, won_from, won_from_name):
    global cur
    cur = dict(team=team, name=name, start=g['date'], startKind=kind, startSeason=g['season'],
               wonFrom=won_from, wonFromName=won_from_name, defences=0, losses=0, end=None, endKind=None,
               endSeason=None, lostTo=None, lostToName=None)
    reigns.append(cur)


# state after each game, for season summaries
state_after = []
title_gids = []     # ESPN ids of title games: [gid, date, holder, opponent, holder won, reign n] (for player stats)

g0 = games[0]
holder = g0['wf']
open_reign(holder, g0['wn'], g0, g0['kind'], g0['lf'], g0['ln'])
cur['origin'] = True
rows.append([str(g0['date']), g0['season'], g0['kind'], fidx[holder], fidx[g0['lf']], N(g0['wn']), N(g0['ln']),
             g0['ws'], g0['ls'], 1, 1, 1, round(1000 * g0['p'])])   # origin game counted as a (title-winning) win
state_after.append(holder)

blocked = None      # the holder's game whose result is missing; the chain stops before it
pi = 0
for i in range(1, len(games)):
    g = games[i]
    while pi < len(pending) and pending[pi]['key'] < g['key']:
        if holder is not None and holder in (pending[pi]['home'], pending[pi]['away']):
            blocked = pending[pi]
            break
        pi += 1
    if blocked:
        cnt['held_back_after_missing_result'] = len(games) - i
        del games[i:]
        break
    if holder is not None and holder in (g['wf'], g['lf']):
        won = g['wf'] == holder
        opp = g['lf'] if won else g['wf']
        hn_, on_ = (g['wn'], g['ln']) if won else (g['ln'], g['wn'])
        hs_, os_ = (g['ws'], g['ls']) if won else (g['ls'], g['ws'])
        rows.append([str(g['date']), g['season'], g['kind'], fidx[holder], fidx[opp], N(hn_), N(on_), hs_, os_,
                     1 if won else 0, len(reigns), 0, round(1000 * (g['p'] if won else 1 - g['p']))])
        if g.get('gid'):
            title_gids.append([g['gid'], str(g['date']), fidx[holder], fidx[opp], 1 if won else 0, len(reigns)])
        if won:
            cur['defences'] += 1
        else:
            cur.update(end=g['date'], endKind=g['kind'], endSeason=g['season'], lostTo=opp, lostToName=on_, losses=1)
            holder = opp
            open_reign(opp, on_, g, g['kind'], g['lf'], g['ln'])
        if holder in DEFUNCT and last_idx[holder] == i:
            # a defunct franchise holds the title after its final game (won it, or defended it): vacate
            cur.update(end=g['date'], endKind=3, endSeason=g['season'], lostTo=None)
            vacancies.append(dict(date=str(g['date']), season=g['season'], team=fidx[holder]))
            holder, pending_award_season = None, g['season']
    if holder is None and pending_award_season is not None and i == season_last[pending_award_season]:
        champ = g['wf']
        holder = champ
        open_reign(champ, g['wn'], g, 3, None, None)
        vacancies[-1]['awardedTo'] = fidx[champ]
        vacancies[-1]['awardDate'] = str(g['date'])
        pending_award_season = None
    state_after.append(holder)
if not blocked and holder is not None:
    # a missing result after the last completed game: nothing to hold back, but report it
    blocked = next((p for p in pending[pi:] if holder in (p['home'], p['away'])), None)

last_season = games[-1]['season']
# A season is in progress if games are still scheduled, or its last game was not a playoff game.
in_progress_season = last_season if (unfinished[last_season] or blocked or games[-1]['kind'] != PO) else None

# reign number is 1-based and matches rows[..][10]
out_reigns = []
for n, r in enumerate(reigns, 1):
    current = r['end'] is None
    end = TODAY if current else r['end']
    out_reigns.append(dict(
        n=n, team=fidx[r['team']], name=N(r['name']), start=str(r['start']), end=None if current else str(r['end']),
        days=(end - r['start']).days, defences=r['defences'],
        startKind=r['startKind'], endKind=r['endKind'], startSeason=r['startSeason'],
        endSeason=r['endSeason'] if not current else games[-1]['season'],
        wonFrom=None if r['wonFrom'] is None else fidx[r['wonFrom']], lostTo=None if r['lostTo'] is None else fidx[r['lostTo']],
        wonFromName=None if r['wonFromName'] is None else N(r['wonFromName']),
        lostToName=None if r['lostToName'] is None else N(r['lostToName']),
        current=current, origin=bool(r.get('origin'))))

# ---------------------------------------------------------------- seasons
by_season = collections.defaultdict(list)
for i, g in enumerate(games):
    by_season[g['season']].append(i)
tg_season = collections.Counter(r[1] for r in rows)
chg_season = collections.Counter(r[1] for r in rows if r[9] == 0)
seasons = []
for s in sorted(by_season):
    idxs = by_season[s]
    start_h = state_after[idxs[0] - 1] if idxs[0] > 0 else None
    reg_end = None
    for i in idxs:
        if games[i]['kind'] == REG:
            reg_end = state_after[i]
    if reg_end is None:
        reg_end = start_h
    end_h = state_after[idxs[-1]]
    real = None if s == in_progress_season else games[idxs[-1]]['wf']
    seasons.append(dict(
        season=s, label=f"{s-1}-{str(s)[2:]}", startHolder=None if start_h is None else fidx[start_h],
        regEnd=None if reg_end is None else fidx[reg_end], endHolder=None if end_h is None else fidx[end_h],
        realChamp=None if real is None else fidx[real], inProgress=(s == in_progress_season),
        changes=chg_season.get(s, 0), titleGames=tg_season.get(s, 0), games=len(idxs),
        firstDate=str(games[idxs[0]]['date']), lastDate=str(games[idxs[-1]]['date'])))

meta = dict(generated=str(TODAY), firstGame=str(games[0]['date']), lastGame=str(games[-1]['date']),
            totalGames=len(games), games538=n538, counts=dict(cnt), titleGames=len(rows), reigns=len(out_reigns),
            vacancies=vacancies, currentHolder=None if holder is None else fidx[holder])
out = dict(meta=meta, fran=[dict(id=f, label=FRAN_LABEL[f], defunct=f in DEFUNCT,
                                color=COLOR[f][0] if f in COLOR else None, alt=COLOR[f][1] if f in COLOR else None)
                           for f in fran_ids], names=names,
           reigns=out_reigns, games=rows, seasons=seasons)
with open(OUT, 'w', encoding='utf-8') as f:
    json.dump(out, f, separators=(',', ':'))
print(json.dumps(meta, indent=1))
print('holder now:', FRAN_LABEL.get(holder))

# ---------------------------------------------------------------- site files
site = os.path.join(os.path.dirname(OUT), 'site')
os.makedirs(site, exist_ok=True)


def write_lines(path, arr):
    with open(path, 'w', encoding='utf-8') as f:
        f.write('[\n' + ',\n'.join(json.dumps(a, separators=(',', ':')) for a in arr) + '\n]\n')


reign_rows = [[r['n'], r['team'], r['name'], r['start'], r['end'], r['days'], r['defences'], r['startKind'],
               r['endKind'], r['startSeason'], r['endSeason'], r['wonFrom'], r['lostTo'], 1 if r['current'] else 0,
               r['wonFromName'], r['lostToName']]
              for r in out_reigns]
write_lines(os.path.join(site, 'reigns.json'), reign_rows)
write_lines(os.path.join(site, 'games.json'), rows)

# next scheduled game for the current holder (the first one after the last game in the chain)
nxt = None
if holder is not None:
    last_key = games[-1]['key']
    c = next((u for u in upcoming if u['key'] > last_key and holder in (u['home'], u['away'])), None)
    if c:
        nxt = dict(date=str(c['date']), utc=c['utc'], home=c['hn'], away=c['an'], kind=c['kind'], cup=c['cup'],
                   opp=fidx[c['away'] if c['home'] == holder else c['home']], pending=c is blocked)


# ---------------------------------------------------------------- fastest routes to the shield
# For every other active franchise: the fewest games with the shield on the line before it could be holding the
# shield, using the remaining schedule and assuming every result goes its way. Ties go to the earliest date.
# A chronological sweep: after each game, best[t] is the cheapest way team t could be holding the shield right now.
# A team holds after a game between A and B if it held and won (a defence) or the other team held and it won.
def fastest_routes():
    if holder is None:
        return []
    last_key = games[-1]['key']
    hold = {holder: (0, None)}          # team -> (games so far, linked path of steps)
    best = {}                           # team -> (games, game, path) for the cheapest takeover
    for u in upcoming:
        if u['key'] <= last_key or (u['date'] < TODAY and u is not blocked):
            continue                    # already played (result not in yet): only the holder's own can still count
        a, b = u['home'], u['away']
        ha, hb = hold.get(a), hold.get(b)
        if ha is None and hb is None:
            continue
        new = {}
        for t, o, ht, ho in ((a, b, ha, hb), (b, a, hb, ha)):
            cands = []
            if ht is not None:
                cands.append((ht[0] + 1, ((u, t, o, 0), ht[1])))          # t holds and wins: a defence
            if ho is not None:
                take = (ho[0] + 1, ((u, t, o, 1), ho[1]))                 # o holds and t wins: t takes it
                cands.append(take)
                if t != holder and (t not in best or take[0] < best[t][0]):
                    best[t] = (take[0], u, take[1])
            new[t] = min(cands, key=lambda c: c[0])
        hold.update(new)
    out_routes = []
    for t, (n, u, path) in best.items():
        if t in DEFUNCT:
            continue
        steps = []
        while path:
            (g, w, l, took), path = path
            wn, ln = (g['hn'], g['an']) if w == g['home'] else (g['an'], g['hn'])
            steps.append([str(g['date']), fidx[w], N(wn), fidx[l], N(ln), took, g['kind']])
        steps.reverse()
        out_routes.append([fidx[t], n, str(u['date']), steps])
    out_routes.sort(key=lambda r: (r[1], r[2], FRAN_LABEL[fran_ids[r[0]]]))
    return out_routes


routes = fastest_routes()
cnt['routes'] = len(routes)
print('fastest routes:', len(routes), 'teams reachable;',
      ', '.join(f"{fran_ids[r[0]]} {r[1]}" for r in routes[:5]), '...')

# ---------------------------------------------------------------- shield odds
# Simulate the rest of the schedule many times with Elo win probabilities (ratings held fixed) and count how
# often each team holds the shield at a few milestones. The random seed comes from the data, so the same data
# always gives the same numbers (no needless site changes between runs).
import bisect, hashlib, random
SIMS = 10000


def game_ts(u):
    try:
        return dt.datetime.fromisoformat(u['utc'].replace('Z', '+00:00')).timestamp()
    except (KeyError, ValueError, AttributeError):
        return dt.datetime(u['date'].year, u['date'].month, u['date'].day, 23, tzinfo=dt.timezone.utc).timestamp()


def us_end_of_day(d):
    """End of a US Eastern calendar day as a UTC timestamp (05:00 UTC the next morning, close enough all year)."""
    return dt.datetime(d.year, d.month, d.day, tzinfo=dt.timezone.utc).timestamp() + 29 * 3600


def shield_odds():
    if holder is None:
        return None
    last_key = games[-1]['key']
    sched = [u for u in upcoming if u['key'] > last_key and (u['date'] >= TODAY or u is blocked)]
    if not sched:
        return None
    probs, ts, by_team = [], [], collections.defaultdict(list)
    for i, u in enumerate(sched):
        rh, ra = elo_now(u['home']), elo_now(u['away'])
        probs.append(win_prob(rh + (0 if u.get('neutral') else ELO_HCA), ra))
        ts.append(game_ts(u))
        by_team[u['home']].append(i); by_team[u['away']].append(i)
    reg_end = max((u['date'] for u in sched if u['kind'] == REG), default=None)
    marks = []
    xmas = dt.date(TODAY.year, 12, 25)
    if TODAY < xmas and reg_end and xmas <= reg_end:
        marks.append(['Christmas Day', str(xmas)])
    for n in (7, 30):
        d = TODAY + dt.timedelta(days=n)
        if reg_end and d <= reg_end:
            marks.append([f'In {n} days', str(d)])
    if reg_end:
        marks.append(['End of the regular season', str(reg_end)])
    marks.sort(key=lambda m: m[1])
    mark_ts = [us_end_of_day(dt.date.fromisoformat(m[1])) for m in marks]
    horizon = us_end_of_day(reg_end) if reg_end else ts[-1]
    now_ts = us_end_of_day(TODAY - dt.timedelta(days=1))
    seed = hashlib.sha256(f"{last_key}|{holder}|{TODAY}|{len(sched)}".encode()).hexdigest()
    rnd = random.Random(seed)
    hold_at = [collections.Counter() for _ in marks]
    ever, days = collections.Counter(), collections.Counter()
    next_def = None
    for sim in range(SIMS):
        h, pos, since = holder, -1, now_ts
        seen = {holder}
        changes = []
        while True:
            lst = by_team[h]
            k = bisect.bisect_right(lst, pos)
            if k == len(lst) or ts[lst[k]] > horizon:
                break
            i = lst[k]; pos = i
            u = sched[i]
            home_wins = rnd.random() < probs[i]
            winner = u['home'] if home_wins else u['away']
            if winner != h:
                changes.append((ts[i], winner))
                days[h] += (ts[i] - since) / 86400.0
                h, since = winner, ts[i]
                if h not in seen:
                    seen.add(h); ever[h] += 1
        days[h] += (horizon - since) / 86400.0
        for m, mt in enumerate(mark_ts):
            hm = holder
            for t_, w in changes:
                if t_ <= mt:
                    hm = w
                else:
                    break
            hold_at[m][hm] += 1
    first = by_team[holder][0] if by_team[holder] else None
    if first is not None:
        u = sched[first]
        p_home = probs[first]
        next_def = round(1000 * (p_home if u['home'] == holder else 1 - p_home))
    teams = sorted({t for c in hold_at for t in c} | set(ever) | {holder} | set(days))
    table = []
    for t in teams:
        if t in DEFUNCT:
            continue
        table.append([fidx[t], round(elo_now(t)), [round(1000 * c[t] / SIMS) for c in hold_at],
                      round(1000 * ever[t] / SIMS) if t != holder else 1000, round(days[t] / SIMS, 1)])
    table.sort(key=lambda r: (-(r[2][-1] if r[2] else 0), -r[4]))
    return dict(sims=SIMS, marks=marks, table=table, nextDefence=next_def,
                ratings=sorted(([fidx[t], round(elo_now(t))] for t in fran_ids if t not in DEFUNCT and t in elo),
                               key=lambda r: -r[1]))


odds = shield_odds()
if odds:
    print('odds: next defence', odds['nextDefence'], 'per mille; top at season end:',
          ', '.join(f"{fran_ids[r[0]]} {r[2][-1] / 10:.1f}%" for r in odds['table'][:4]))

# ---------------------------------------------------------------- alternate timelines
# The same games, with the shield starting somewhere else. Two chains that reach the same holder at the same
# moment are identical from then on, so for the "start later" timelines the interesting fact is when they merge.
champ_of = {s['season']: (None if s['realChamp'] is None else fran_ids[s['realChamp']]) for s in seasons}
first_idx = {}
for i, g in enumerate(games):
    first_idx.setdefault(g['season'], i)


def alt_chain(start_season, start_holder, counts=lambda g: True, merge=True):
    h, reigns_n, since, spans = start_holder, 1, games[first_idx[start_season]]['date'], collections.Counter()
    for i in range(first_idx[start_season], len(games)):
        g = games[i]
        if counts(g) and h in (g['wf'], g['lf']) and g['wf'] != h:
            spans[h] += (g['date'] - since).days
            h, since, reigns_n = g['wf'], g['date'], reigns_n + 1
        if h in DEFUNCT and last_idx[h] <= i and champ_of.get(g['season']):
            # a folded team cannot defend it: as in the real rules, it goes to that season's champion
            spans[h] += (g['date'] - since).days
            h, since, reigns_n = champ_of[g['season']], g['date'], reigns_n + 1
        if merge and h == state_after[i]:
            return dict(merged=str(g['date']), days=(g['date'] - games[first_idx[start_season]]['date']).days)
    spans[h] += (TODAY - since).days
    return dict(merged=None, holder=fidx[h], since=str(since), reigns=reigns_n,
                top=[[fidx[t], d] for t, d in spans.most_common(3)])


def any_start(season, label):
    """Start the shield with every franchise that played that season and see how quickly each merges."""
    teams = sorted({g[k] for g in games[first_idx[season]:] if g['season'] == season for k in ('wf', 'lf')})
    res = []
    for t in teams:
        r = alt_chain(season, t)
        res.append([fidx[t], r['days'] if r['merged'] else None, r.get('merged'), None if r['merged'] else r['holder']])
    done = sorted(x[1] for x in res if x[1] is not None)
    slow = max((x for x in res if x[1] is not None), key=lambda x: x[1], default=None)
    return dict(season=season, label=label, teams=len(res), merged=len(done),
                median=done[len(done) // 2] if done else None, slowest=slow, open=[x for x in res if x[1] is None])


alts = dict(starts=[], regular=None)
for season, label in ((1977, '1976-77, the first season after the ABA merger'),
                      (1980, '1979-80, the first season with the three-point line'),
                      (2001, '2000-01, the first season of the 2000s'),
                      (cur_season_start := games[-1]['season'], f"{games[-1]['season'] - 1}-{str(games[-1]['season'])[2:]}, this season")):
    if season in first_idx:
        alts['starts'].append(any_start(season, label))
alts['regular'] = alt_chain(games[0]['season'], games[0]['wf'], counts=lambda g: g['kind'] == REG, merge=False)
print('alternate timelines:', [(a['season'], a['merged'], '/', a['teams'], 'median', a['median'], 'slowest', a['slowest']) for a in alts['starts']],
      'regular season only:', fran_ids[alts['regular']['holder']])

# games that should have finished at least three days ago but have no result: the source has stalled
stale = [p for p in pending if p['date'] <= TODAY - dt.timedelta(days=3)]
if nxt and odds:
    nxt['p'] = odds['nextDefence']
with open(os.path.join(os.path.dirname(OUT), 'title_games.json'), 'w', encoding='utf-8') as f:
    json.dump(title_gids, f, separators=(',', ':'))
meta_out = dict(meta=dict(meta, nextGame=nxt, routes=routes, odds=odds, alts=alts, stalePending=len(stale),
                          stalePendingExample=None if not stale else f"{stale[0]['date']} {stale[0]['an']} at {stale[0]['hn']}"),
                fran=out['fran'], names=names, seasons=seasons)
with open(os.path.join(os.path.dirname(OUT), 'meta.json'), 'w', encoding='utf-8') as f:
    json.dump(meta_out, f, separators=(',', ':'))
print('next game:', nxt)
if stale:
    print(f'warning: {len(stale)} games are 3+ days overdue with no result, e.g. {meta_out["meta"]["stalePendingExample"]}')
