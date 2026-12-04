#!/usr/bin/env python3
"""Build the NBA lineal title chain from game results.

Inputs:  DATA dir (nbaallelo.csv, FiveThirtyEight, 1946-47..2014-15, ABA rows ignored)
         ESPN dir (nba_schedule_YYYY.csv for 2016..2027, sportsdataverse)
Usage:   build_chain.py DATA ESPN OUT.json TODAY(YYYY-MM-DD)

Rules
  * The first game ever played (Knicks 68, Huskies 66, Nov 1 1946) makes the Knicks the first holder.
  * Whoever beats the holder takes the title. Every competitive game counts: regular season,
    play-in, playoffs, NBA Cup. Preseason, Summer League and All-Star exhibitions do not (and are not in the data).
  * If a defunct franchise wins its last-ever game while holding the title, the title is vacated and is
    awarded to that season's actual champion when the season's final game is played.
"""
import csv, glob, re, json, sys, datetime as dt, os, collections

DATA, ESPN, OUT, TODAY = sys.argv[1], sys.argv[2], sys.argv[3], dt.date.fromisoformat(sys.argv[4])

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


def add(date, key, season, kind, wf, lf, wn, ln, ws, ls):
    games.append(dict(date=date, key=key, season=season, kind=kind, wf=wf, lf=lf, wn=wn, ln=ln, ws=ws, ls=ls))


for x in csv.DictReader(open(os.path.join(DATA, 'nbaallelo.csv'))):
    if x['_iscopy'] != '0' or x['lg_id'] != 'NBA':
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
    add(date, (date.toordinal(), 0, '', int(x['gameorder'])), int(x['year_id']),
        PO if x['is_playoffs'] == '1' else REG, wf, lf, ERA[wt], ERA[lt], ws, ls)
n538 = len(games)

seen, cnt = set(), collections.Counter()
unfinished = collections.Counter()      # season -> games still to be played (today or later)
espn_files = sorted(glob.glob(os.path.join(ESPN, 'nba_schedule_*.csv')))
latest_file = espn_files[-1]
for pth in espn_files:
    if int(re.search(r'(\d{4})', os.path.basename(pth)).group(1)) < 2016:
        continue
    for x in csv.DictReader(open(pth, encoding='utf-8')):
        if x['status_type_completed'].lower() != 'true':
            if x['game_date'] and dt.date.fromisoformat(x['game_date'][:10]) >= TODAY - dt.timedelta(days=1):
                unfinished[int(x['season'])] += 1
            continue
        gid = x['game_id'] or x['id']
        if gid in seen:
            continue
        seen.add(gid)
        if x['season_type'] not in ('2', '3', '5'):
            cnt['skipped_season_type_' + x['season_type']] += 1
            continue
        hf = ESPN_FIX.get(x['home_name'], x['home_name'])
        af = ESPN_FIX.get(x['away_name'], x['away_name'])
        if hf not in FRAN_LABEL or af not in FRAN_LABEL:
            cnt['skipped_nonleague:' + hf + ' v ' + af] += 1      # All-Star exhibitions etc.
            continue
        hn = x['home_display_name'].replace('LA Clippers', 'Los Angeles Clippers')
        an = x['away_display_name'].replace('LA Clippers', 'Los Angeles Clippers')
        hs, as_ = int(float(x['home_score'])), int(float(x['away_score']))
        date = dt.date.fromisoformat(x['game_date'][:10])
        kind = {'2': REG, '3': PO, '5': PI}[x['season_type']]
        key = (date.toordinal(), 1, x['date'], int(gid))
        # winner comes from the scores (ESPN's winner flags are inconsistently cased / sometimes blank)
        if hs == as_:
            raise SystemExit(f'tied score {x["game_date"]} {hf} {af}')
        if hs > as_:
            add(date, key, int(x['season']), kind, hf, af, hn, an, hs, as_)
        else:
            add(date, key, int(x['season']), kind, af, hf, an, hn, as_, hs)
        cnt['espn_games'] += 1

games.sort(key=lambda g: g['key'])
fran_ids = sorted(FRAN_LABEL)
fidx = {f: i for i, f in enumerate(fran_ids)}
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
last_season = max(season_last)
# A season is in progress if games are still scheduled, or its last game was not a playoff game.
in_progress_season = last_season if (unfinished[last_season] or games[-1]['kind'] != PO) else None

# ---------------------------------------------------------------- walk the chain
reigns, rows, vacancies = [], [], []
holder = None
cur = None
pending_award_season = None


def open_reign(team, name, g, kind, won_from):
    global cur
    cur = dict(team=team, name=name, start=g['date'], startKind=kind, startSeason=g['season'],
               wonFrom=won_from, defences=0, losses=0, end=None, endKind=None, endSeason=None, lostTo=None)
    reigns.append(cur)


# state after each game, for season summaries
state_after = []

g0 = games[0]
holder = g0['wf']
open_reign(holder, g0['wn'], g0, g0['kind'], g0['lf'])
cur['origin'] = True
rows.append([str(g0['date']), g0['season'], g0['kind'], fidx[holder], fidx[g0['lf']], N(g0['wn']), N(g0['ln']),
             g0['ws'], g0['ls'], 1, 1, 1])      # holder-side row: origin game counted as a (title-winning) win
state_after.append(holder)

for i in range(1, len(games)):
    g = games[i]
    if holder is not None and holder in (g['wf'], g['lf']):
        won = g['wf'] == holder
        opp = g['lf'] if won else g['wf']
        hn_, on_ = (g['wn'], g['ln']) if won else (g['ln'], g['wn'])
        hs_, os_ = (g['ws'], g['ls']) if won else (g['ls'], g['ws'])
        rows.append([str(g['date']), g['season'], g['kind'], fidx[holder], fidx[opp], N(hn_), N(on_), hs_, os_,
                     1 if won else 0, len(reigns), 0])
        if won:
            cur['defences'] += 1
        else:
            cur.update(end=g['date'], endKind=g['kind'], endSeason=g['season'], lostTo=opp, losses=1)
            holder = opp
            open_reign(opp, on_, g, g['kind'], g['lf'])
        if holder in DEFUNCT and last_idx[holder] == i:
            # a defunct franchise holds the title after its final game (won it, or defended it): vacate
            cur.update(end=g['date'], endKind=3, endSeason=g['season'], lostTo=None)
            vacancies.append(dict(date=str(g['date']), season=g['season'], team=fidx[holder]))
            holder, pending_award_season = None, g['season']
    if holder is None and pending_award_season is not None and i == season_last[pending_award_season]:
        champ = g['wf']
        holder = champ
        open_reign(champ, g['wn'], g, 3, None)
        vacancies[-1]['awardedTo'] = fidx[champ]
        vacancies[-1]['awardDate'] = str(g['date'])
        pending_award_season = None
    state_after.append(holder)

# reign number is 1-based and matches rows[..][10]
out_reigns = []
for n, r in enumerate(reigns, 1):
    current = r['end'] is None
    end = TODAY if current else r['end']
    out_reigns.append(dict(
        n=n, team=fidx[r['team']], name=N(r['name']), start=str(r['start']), end=None if current else str(r['end']),
        days=(end - r['start']).days, defences=r['defences'] - (1 if r.get('origin') else 0) if False else r['defences'],
        startKind=r['startKind'], endKind=r['endKind'], startSeason=r['startSeason'],
        endSeason=r['endSeason'] if not current else games[-1]['season'],
        wonFrom=None if r['wonFrom'] is None else fidx[r['wonFrom']], lostTo=None if r['lostTo'] is None else fidx[r['lostTo']],
        current=current, origin=bool(r.get('origin'))))

# fix: origin row is not a defence, and rows flagged origin=1 in col 11; cur['defences'] never counted it, fine.

# ---------------------------------------------------------------- seasons
by_season = collections.defaultdict(list)
for i, g in enumerate(games):
    by_season[g['season']].append(i)
tg_season = collections.Counter(r[1] for r in rows)
chg_season = collections.Counter(r[1] for r in rows if r[9] == 0)
seasons = []
prev = games[0]['wf'] if False else None
for s in sorted(by_season):
    idxs = by_season[s]
    start_h = state_after[idxs[0] - 1] if idxs[0] > 0 else None
    reg_end = None
    for i in idxs:
        if games[i]['kind'] != PO:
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
out = dict(meta=meta, fran=[dict(id=f, label=FRAN_LABEL[f], defunct=f in DEFUNCT) for f in fran_ids], names=names,
           reigns=out_reigns, games=rows, seasons=seasons)
json.dump(out, open(OUT, 'w'), separators=(',', ':'))
print(json.dumps(meta, indent=1))
print('holder now:', FRAN_LABEL.get(holder))

# ---------------------------------------------------------------- site files
site = os.path.join(os.path.dirname(OUT), 'site')
os.makedirs(site, exist_ok=True)


def write_lines(path, arr):
    with open(path, 'w') as f:
        f.write('[\n' + ',\n'.join(json.dumps(a, separators=(',', ':')) for a in arr) + '\n]\n')


reign_rows = [[r['n'], r['team'], r['name'], r['start'], r['end'], r['days'], r['defences'], r['startKind'],
               r['endKind'], r['startSeason'], r['endSeason'], r['wonFrom'], r['lostTo'], 1 if r['current'] else 0]
              for r in out_reigns]
write_lines(os.path.join(site, 'reigns.json'), reign_rows)
write_lines(os.path.join(site, 'games.json'), rows)

# next scheduled game for the current holder
nxt = None
if holder is not None:
    cands = []
    for x in csv.DictReader(open(latest_file, encoding='utf-8')):
        if x['status_type_completed'].lower() == 'true':
            continue
        hf = ESPN_FIX.get(x['home_name'], x['home_name']); af = ESPN_FIX.get(x['away_name'], x['away_name'])
        if holder in (hf, af) and x['game_date'][:10] >= str(TODAY - dt.timedelta(days=1)):
            cands.append((x['date'], x['game_date'][:10], x['home_display_name'], x['away_display_name'], hf, af))
    cands.sort()
    if cands:
        c = cands[0]
        nxt = dict(date=c[1], utc=c[0], home=c[2].replace('LA Clippers', 'Los Angeles Clippers'),
                   away=c[3].replace('LA Clippers', 'Los Angeles Clippers'),
                   opp=fidx[c[5] if c[4] == holder else c[4]])
meta_out = dict(meta=dict(meta, nextGame=nxt), fran=out['fran'], names=names, seasons=seasons)
json.dump(meta_out, open(os.path.join(os.path.dirname(OUT), 'meta.json'), 'w'), separators=(',', ':'))
print('next game:', nxt)
