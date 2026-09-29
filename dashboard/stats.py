"""Computes the stats shown on the Footskill Almanac dashboard from the game history."""
import itertools
from collections import defaultdict, Counter
from datetime import date

import datamanager
from playersmanager import PlayersManager
from output import win_probability

TRACKED = ('Red', 'Blue', 'Balanced')
PENDING = 'Pending'


def d(s):
    m, dd, y = s.split('/')
    return date(int(y), int(m), int(dd))


def norm(s):
    m, dd, y = s.split('/')
    return f'{int(m)}/{int(dd)}/{y}'


def compute_stats():
    games = sorted((g for g in datamanager.getAllGames() if g['result'] != PENDING), key=lambda g: d(g['date']))
    for g in games: g['date'] = norm(g['date'])

    # replay ratings to get pre-game win probability
    pm = PlayersManager(); pm.clearPlayers()
    upsets = []
    goalie_log = []
    for g in games:
        if g['result'] not in TRACKED:
            continue
        b = [pm.findOrCreateNewPlayer(n) for n in g['blue_team']]
        r = [pm.findOrCreateNewPlayer(n) for n in g['red_team']]
        if len(b) > len(r): r = r + [pm.findOrCreateNewPlayer('goalie')]
        elif len(r) > len(b): b = b + [pm.findOrCreateNewPlayer('goalie')]
        pb = win_probability(b, r)
        g['_pblue'] = pb
        gside = 'Blue' if any(p['name'] == 'goalie' for p in b) else 'Red' if any(p['name'] == 'goalie' for p in r) else None
        gpre = pm.findOrCreateNewPlayer('goalie') if gside else None
        gpre = (gpre['mu'], gpre['sigma']) if gside else None
        if g['result'] == 'Blue': upsets.append((pb, g, 'Blue'))
        elif g['result'] == 'Red': upsets.append((1 - pb, g, 'Red'))
        pm.generatePlayerHistoryForGame(g)
        if gside:
            gp = pm.findOrCreateNewPlayer('goalie')
            mates = [n for n in (g['blue_team'] if gside == 'Blue' else g['red_team']) if n != 'goalie']
            opp = [n for n in (g['red_team'] if gside == 'Blue' else g['blue_team']) if n != 'goalie']
            res = 'D' if g['result'] == 'Balanced' else ('W' if g['result'] == gside else 'L')
            goalie_log.append({'date': g['date'], 'side': gside, 'res': res, 'mates': mates, 'opp': opp,
                               'pwin': pb if gside == 'Blue' else 1 - pb, 'mu': gp['mu'], 'sigma': gp['sigma'],
                               'rank': gp['mu'] - 3 * gp['sigma'], 'muBefore': gpre[0]})
    upsets.sort(key=lambda x: x[0])

    def outcome(g, name):
        side = 'Blue' if name in g['blue_team'] else 'Red'
        if g['result'] == 'Balanced': return 'D'
        if g['result'] not in TRACKED: return 'N'
        return 'W' if g['result'] == side else 'L'

    players = defaultdict(list)  # name -> list of (idx, outcome)
    for i, g in enumerate(games):
        for n in g['blue_team'] + g['red_team']:
            players[n].append((i, outcome(g, n)))

    def rec(lst):
        w = sum(o == 'W' for o in lst); l = sum(o == 'L' for o in lst); dr = sum(o == 'D' for o in lst)
        n = w + l + dr
        return {'w': w, 'l': l, 'd': dr, 'n': n, 'winpct': w / n if n else None, 'ppg': (3*w + dr) / n if n else None}

    N = len(games)
    last_year = d(games[-1]['date']).year
    by_year = Counter(d(g['date']).year for g in games)
    by_quarter = Counter(f"{d(g['date']).year} Q{(d(g['date']).month-1)//3+1}" for g in games)
    res = Counter(g['result'] for g in games)

    # Recent attendance grid: last 20 games
    RECENT = 20
    recent_games = games[-RECENT:]
    recent_names = sorted({n for g in recent_games for n in g['blue_team'] + g['red_team'] if n != 'goalie'},
                          key=lambda n: (-sum(n in g['blue_team'] + g['red_team'] for g in recent_games), n))
    grid = []
    for n in recent_names:
        cells = [outcome(g, n) if n in g['blue_team'] + g['red_team'] else '' for g in recent_games]
        grid.append({'name': n, 'cells': cells, 'count': sum(c != '' for c in cells), **rec(cells)})

    # Current & longest attendance streaks
    streaks = []
    for n, lst in players.items():
        idxs = [i for i, _ in lst]
        longest = cur = 1; best_end = idxs[0]
        for a, b in zip(idxs, idxs[1:]):
            cur = cur + 1 if b == a + 1 else 1
            if cur > longest: longest, best_end = cur, b
        current = 0
        if idxs[-1] == N - 1:
            current = 1
            for a, b in zip(reversed(idxs[:-1]), reversed(idxs[1:])):
                if b == a + 1: current += 1
                else: break
        streaks.append({'name': n, 'longest': longest, 'current': current, 'total': len(idxs),
                        'first': games[idxs[0]]['date'], 'last': games[idxs[-1]]['date'],
                        'longest_end': games[best_end]['date']})

    # Hot form: last 12 tracked games vs everything before
    FORM = 12
    form = []
    for n, lst in players.items():
        if n == 'goalie': continue
        outs = [o for _, o in lst if o in 'WLD']
        if len(outs) < FORM + 15: continue
        if lst[-1][0] < N - 20: continue  # must be active
        recent, before = rec(outs[-FORM:]), rec(outs[:-FORM])
        form.append({'name': n, 'recent': recent, 'before': before, 'delta': recent['ppg'] - before['ppg'], 'recentSeq': outs[-FORM:]})
    form.sort(key=lambda x: -x['delta'])

    # Most improved: this year vs previous year
    improved = []
    for n, lst in players.items():
        cur = [o for i, o in lst if d(games[i]['date']).year == last_year and o in 'WLD']
        prev = [o for i, o in lst if d(games[i]['date']).year == last_year - 1 and o in 'WLD']
        if len(cur) >= 8 and len(prev) >= 8:
            a, b = rec(cur), rec(prev)
            improved.append({'name': n, 'cur': a, 'prev': b, 'delta': a['winpct'] - b['winpct']})
    improved.sort(key=lambda x: -x['delta'])

    # Win % by year for top regulars
    regulars = [n for n, lst in sorted(players.items(), key=lambda kv: -len(kv[1])) if n != 'goalie'][:8]
    years = sorted(by_year)

    # Newcomers this year
    newcomers = [{'name': s['name'], 'first': s['first'], 'total': s['total'], **rec([o for _, o in players[s['name']]])}
                 for s in streaks if d(s['first']).year == last_year and s['name'] != 'goalie']
    newcomers.sort(key=lambda x: d(x['first']))

    # Roster sizes
    sizes = Counter(len(g['blue_team']) + len(g['red_team']) for g in games)

    # Most common teammate pairs this year
    pairs = Counter()
    for g in games:
        if d(g['date']).year != last_year: continue
        for team in (g['blue_team'], g['red_team']):
            for a, b in itertools.combinations(sorted(team), 2): pairs[(a, b)] += 1

    out = {
        'lastDate': games[-1]['date'], 'firstDate': games[0]['date'], 'thisYear': last_year,
        'totalGames': N, 'trackedGames': sum(res[k] for k in TRACKED), 'results': dict(res),
        'distinctPlayers': len([n for n in players if n != 'goalie']),
        'playersThisYear': len({n for g in games if d(g['date']).year == last_year for n in g['blue_team'] + g['red_team']}),
        'byYear': {str(k): by_year[k] for k in years},
        'byQuarter': sorted(by_quarter.items(), key=lambda kv: (kv[0][:4], kv[0][-1])),
        'recentGames': [{'date': g['date'], 'result': g['result'], 'size': len(g['blue_team']) + len(g['red_team'])} for g in recent_games],
        'grid': grid,
        'streaks': sorted([s for s in streaks if s['name'] != 'goalie'], key=lambda s: -s['longest'])[:8],
        'currentStreaks': sorted([s for s in streaks if s['current'] > 0], key=lambda s: -s['current'])[:8],
        'form': form,
        'improved': improved,
        'newcomers': newcomers,
        'sizes': dict(sorted(sizes.items())),
        'topPairs': [{'a': a, 'b': b, 'n': c} for (a, b), c in pairs.most_common(5)],
        'upsets': [{'date': g['date'], 'prob': p, 'winner': w,
                    'winners': g['blue_team'] if w == 'Blue' else g['red_team'],
                    'losers': g['red_team'] if w == 'Blue' else g['blue_team']} for p, g, w in upsets[:5]],
        'goalie': goalie_log,
        'finalRatings': sorted([{'name': p['name'], 'rank': p['mu'] - 3 * p['sigma'], 'mu': p['mu']} for p in pm.tempAllPlayers], key=lambda x: -x['rank']),
        'unevenByYear': {str(y): sum(1 for g in games if d(g['date']).year == y and g['result'] in TRACKED and len([n for n in g['blue_team'] if n != 'goalie']) != len([n for n in g['red_team'] if n != 'goalie'])) for y in years},
        'trackedByYear': {str(y): sum(1 for g in games if d(g['date']).year == y and g['result'] in TRACKED) for y in years},
        'regularsByYear': [{'name': n, 'years': {str(y): rec([o for i, o in players[n] if d(games[i]['date']).year == y]) for y in years}} for n in regulars],
    }
    return out
