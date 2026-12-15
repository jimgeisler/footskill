"""Footskill web app: the Almanac stats dashboard and the Match Day team picker."""
import json
import os
import sys
import threading
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The footskill modules open 'team-rankings-db/...' relative to the working directory.
os.chdir(ROOT)
sys.path.insert(0, ROOT)

from flask import Flask, jsonify, render_template, request, send_from_directory  # noqa: E402
from tinydb import TinyDB  # noqa: E402

import constants  # noqa: E402
import datamanager  # noqa: E402
import output  # noqa: E402
import slackbot  # noqa: E402
import stats  # noqa: E402
from playersmanager import PlayersManager  # noqa: E402

DATA_FILES = [os.path.join(ROOT, 'team-rankings-db', f) for f in ('db.json', 'player-starting-ratings.json')]
RESULTS = [constants.blue, constants.red, constants.balanced, constants.notTracked]
TEAM_OPTIONS = 10

app = Flask(__name__)
# TinyDB isn't thread-safe, and ratings are rebuilt from the files, so every data access goes through this lock.
_lock = threading.RLock()
_cache = {'key': None, 'json': None}


def _data_key():
    return tuple(os.stat(f).st_mtime_ns if os.path.exists(f) else 0 for f in DATA_FILES)


def _refresh():
    """Reload the data files and ratings if they changed since the last request. Call with _lock held."""
    key = _data_key()
    if key == _cache['key']:
        return
    # A sync replaces the files, so reopen them rather than read the old copies.
    datamanager.db = TinyDB(datamanager.database)
    datamanager.player_ratings_db = TinyDB(datamanager.player_ratings_database)
    output.playersManager = PlayersManager()
    data = stats.compute_stats()
    # Escape '</' so player names can never close the <script> tag.
    _cache['json'] = json.dumps(data, default=str).replace('</', '<\\/')
    _cache['key'] = key


def stats_json():
    with _lock:
        _refresh()
        return _cache['json']


def error(message, status=400):
    return jsonify({'error': message}), status


def _known_players():
    """Real players, most games first."""
    players = [p for p in output.playersManager.tempAllPlayers if p['name'] != 'goalie' and p['records']]
    players.sort(key=lambda p: (-p['records'][-1]['games_played'], p['name']))
    return [{'name': p['name'], 'games': p['records'][-1]['games_played']} for p in players]


def _game_json(g):
    return {'date': g['date'], 'blue': g['blue_team'], 'red': g['red_team'], 'result': g['result'],
            'pickedBlue': g.get('picked_blue'), 'pickedRed': g.get('picked_red')}


def _lineup(body):
    """Blue and red player lists from a request, or an error message."""
    # The goalie is added back automatically whenever the sides are uneven.
    blue = [n.strip() for n in body.get('blue', []) if n.strip() and n.strip() != 'goalie']
    red = [n.strip() for n in body.get('red', []) if n.strip() and n.strip() != 'goalie']
    if not blue or not red:
        return None, None, 'Both teams need players.'
    if len(set(blue + red)) != len(blue + red):
        return None, None, 'A player is listed twice.'
    return blue, red, None


# ---------------------------------------------------------------- pages

@app.route('/')
def almanac():
    return render_template('almanac.html', data=stats_json())


@app.route('/matchday')
def matchday():
    return render_template('matchday.html')


@app.route('/results')
def results():
    return render_template('results.html')


# ---------------------------------------------------------------- api

@app.route('/api/stats')
def api_stats():
    return app.response_class(stats_json(), mimetype='application/json')


@app.route('/api/players')
def api_players():
    with _lock:
        _refresh()
        return jsonify({'players': _known_players()})


@app.route('/api/slack/attendees')
def api_slack_attendees():
    client = slackbot.get_client()
    if not client:
        return error('The Slack token is missing on the server. Add SLACK_BOT_TOKEN to ~/footskill/.env.', 500)
    try:
        post = slackbot.find_weekly_post(client)
        if not post:
            return error("Couldn't find this week's sign-up post in #general from the last 7 days.", 404)
        attendees, unmapped, guests = slackbot.get_attendees_from_post(client, post)
    except Exception as e:  # Slack API errors
        return error(f'Slack request failed: {e}', 502)
    return jsonify({
        'attendees': attendees,
        'unmapped': [{'id': uid, 'name': name} for uid, name in unmapped],
        'guests': [{'host': host, 'count': count} for host, count in guests],
        'postedTs': float(post['ts']),
    })


@app.route('/api/teams', methods=['POST'])
def api_teams():
    body = request.get_json(silent=True) or {}
    names = [n.strip() for n in body.get('players', []) if n and n.strip()]
    names = list(dict.fromkeys(n for n in names if n != 'goalie'))  # the goalie is added automatically
    if len(names) < 4:
        return error('Add at least 4 players to pick teams.')
    if len(names) > 20:
        return error('Team picking tries every split, so it tops out at 20 players.')
    if any(',' in n for n in names):
        return error('Player names can\'t contain commas.')
    # Players pinned to a side; the rest are split by the algorithm.
    pin_blue = {n.strip() for n in body.get('pinBlue', []) if n and n.strip() in names}
    pin_red = {n.strip() for n in body.get('pinRed', []) if n and n.strip() in names}
    if pin_blue & pin_red:
        return error('A player is pinned to both teams.')
    side_size = (len(names) + 1) // 2  # the goalie evens out an odd number
    if len(pin_blue) > side_size or len(pin_red) > side_size:
        return error(f'Each team has {side_size} players, so pin at most {side_size} to one side.')
    with _lock:
        _refresh()
        known = {p['name'] for p in output.playersManager.tempAllPlayers}
        options = output.generateTeamsWithPlayers(', '.join(names), pinned_blue=pin_blue, pinned_red=pin_red)[:TEAM_OPTIONS]
    return jsonify({
        'newPlayers': [n for n in names if n not in known],
        'options': [{
            'blue': [p['name'] for p in o['blue']],
            'red': [p['name'] for p in o['red']],
            'blueWin': o['blue_win'],
            'fairness': o['fairness'],
        } for o in options],
    })


@app.route('/api/games')
def api_games():
    limit = request.args.get('limit', default=8, type=int)
    with _lock:
        _refresh()
        games = datamanager.getAllGames(reverse=True)[:limit]
    return jsonify({'games': [_game_json(g) for g in games]})


@app.route('/api/games', methods=['POST'])
def api_save_game():
    body = request.get_json(silent=True) or {}
    game_date = (body.get('date') or '').strip()
    try:
        m, d, y = (int(x) for x in game_date.split('/'))
        date(y, m, d)
    except ValueError:
        return error('Use a date like 9/28/2026.')
    game_date = f'{m}/{d}/{y}'
    blue, red, problem = _lineup(body)
    if problem:
        return error(problem)
    # Games entered by hand (manual) can be saved with their result straight away.
    manual = bool(body.get('manual'))
    result = body.get('result', constants.pending)
    if result not in RESULTS + [constants.pending]:
        return error(f'Result must be one of: {", ".join(RESULTS + [constants.pending])}.')
    with _lock:
        _refresh()
        existing = datamanager.getGame(game_date)
        if existing:
            # Match Day saves teams as soon as they're chosen, and choosing again replaces them until the game is played.
            if not (body.get('replace') and existing['result'] == constants.pending and result == constants.pending):
                return error(f'There is already a game saved for {game_date}.', 409)
            datamanager.deleteGame(game_date)
        game = datamanager.createNewGame(game_date, blue, red, result)
        if not manual:
            # Keep the teams as picked, so changes made on the field can be seen later.
            game = dict(game, picked_blue=list(blue), picked_red=list(red))
            datamanager.updateGame(game)
    return jsonify({'game': _game_json(game)})


@app.route('/api/games/result', methods=['POST'])
def api_game_result():
    body = request.get_json(silent=True) or {}
    result = body.get('result')
    if result not in RESULTS:
        return error(f'Result must be one of: {", ".join(RESULTS)}.')
    with _lock:
        _refresh()
        game = datamanager.getGame(body.get('date', ''))
        if not game:
            return error('That game is not in the database.', 404)
        if 'blue' in body or 'red' in body:
            blue, red, problem = _lineup(body)
            if problem:
                return error(problem)
            game.setdefault('picked_blue', game['blue_team'])
            game.setdefault('picked_red', game['red_team'])
            game['blue_team'], game['red_team'] = blue, red
        game['result'] = result
        datamanager.updateGame(game)
    return jsonify({'game': _game_json(game)})


@app.route('/api/games/delete', methods=['POST'])
def api_delete_game():
    body = request.get_json(silent=True) or {}
    with _lock:
        _refresh()
        game = datamanager.getGame(body.get('date', ''))
        if not game:
            return error('That game is not in the database.', 404)
        if game['result'] != constants.pending:
            return error('Only games that haven\'t been played yet can be removed here.')
        datamanager.deleteGame(game['date'])
    return jsonify({'deleted': game['date']})


# ---------------------------------------------------------------- app shell

@app.route('/manifest.webmanifest')
def manifest():
    return app.response_class(json.dumps({
        'name': 'Footskill Almanac',
        'short_name': 'Footskill',
        'start_url': '/',
        'display': 'standalone',
        'background_color': '#f2f5f0',
        'theme_color': '#17613d',
        'icons': [
            {'src': '/static/icon-192.png', 'sizes': '192x192', 'type': 'image/png'},
            {'src': '/static/icon-512.png', 'sizes': '512x512', 'type': 'image/png', 'purpose': 'any maskable'},
        ],
    }), mimetype='application/manifest+json')


@app.route('/favicon.ico')
def favicon():
    return send_from_directory(app.static_folder, 'favicon-32.png', mimetype='image/png')


@app.route('/healthz')
def healthz():
    return 'ok'


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 8000)))
