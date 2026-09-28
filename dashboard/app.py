"""Footskill Almanac: serves the stats dashboard, recomputed whenever the game data changes."""
import json
import os
import sys
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The footskill modules open 'team-rankings-db/...' relative to the working directory.
os.chdir(ROOT)
sys.path.insert(0, ROOT)

from flask import Flask, render_template, send_from_directory  # noqa: E402
from tinydb import TinyDB  # noqa: E402

import datamanager  # noqa: E402

import stats  # noqa: E402

DATA_FILES = [os.path.join(ROOT, 'team-rankings-db', f) for f in ('db.json', 'player-starting-ratings.json')]

app = Flask(__name__)
_cache = {'key': None, 'json': None}
_lock = threading.Lock()


def _data_key():
    return tuple(os.stat(f).st_mtime_ns if os.path.exists(f) else 0 for f in DATA_FILES)


def stats_json():
    with _lock:
        key = _data_key()
        if key != _cache['key']:
            # A sync replaces the files, so reopen them rather than read the old copies.
            datamanager.db = TinyDB(datamanager.database)
            datamanager.player_ratings_db = TinyDB(datamanager.player_ratings_database)
            data = stats.compute_stats()
            # Escape '</' so player names can never close the <script> tag.
            _cache['json'] = json.dumps(data, default=str).replace('</', '<\\/')
            _cache['key'] = key
        return _cache['json']


@app.route('/')
def almanac():
    return render_template('almanac.html', data=stats_json())


@app.route('/api/stats')
def api_stats():
    return app.response_class(stats_json(), mimetype='application/json')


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
