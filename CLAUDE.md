# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Where development happens

Since 11/30/2026, development happens on **earth-mini** (Mac mini) in `~/Projects/footskill`. The owner drives it from the Claude phone app through an always-on Remote Control host: LaunchAgent `com.jimgeisler.claude-remote-footskill`, which shows up as "earth-mini footskill" and logs to `~/Library/Logs/claude-remote-footskill.log`. GitHub (`origin`) is the shared remote. Commit and push changes there so the laptop copy can `git pull`. `dashboard/deploy.sh` works from earth-mini (it reaches deep-thought over SSH). Docker isn't installed on earth-mini; build and stage on deep-thought.

## Python Environment

All Python code must be run using the virtual environment located in the `foot/` directory:

```bash
foot/bin/python3 footskill.py
```

Dependencies are installed in `foot/lib/python3.13/site-packages/` and include:
- trueskill (TrueSkill ranking algorithm)
- tinydb (JSON-based database)
- scipy (statistics)
- slack_sdk, python-dotenv, certifi (Slack sign-ups for `slack-teams`)

Flask is **not** installed in `foot/`. The web app runs in Docker with its own dependencies (`dashboard/requirements.txt`).

## Running the Application

### CLI Application
```bash
foot/bin/python3 footskill.py <command> [args]
```

Available commands:
- `save-game <date> <blue_players> <red_players> [Red|Blue|Balanced|Not Tracked]`
- `add-player <player_name> [template_player]` - Add new player, optionally clone rating from template
- `generate-teams <players> [--clone <new_player1> <template1> ...]` - Generate balanced teams
- `leaderboard [numberOfGames]` - Show player rankings (includes Streak and Trend columns)
- `attendance-stats <year>` - Show attendance statistics for a specific year (games played, longest streak, fake goalie games, new player status)
- `games` - Display all game history with win probabilities
- `teammates` - Show teammate statistics
- `bestteammates` - Show best teammate combinations for all players
- `mostleastplayed [numberOfGames]` - Show most/least played with statistics
- `mostgames [numberOfGames]` - Show players who have played most games together
- `lasttengames` - Show player participation counts in the last 10 games
- `uneven-games` - Show games where teams had unequal numbers of players
- `numberofgames` - Show total number of games in the database
- `save-game-paste [date] [result]` - Save a game by pasting a `Name Team` roster
- `slack-teams [-playerName ...]` - Generate teams from this week's Slack sign-ups (👍 on the Wednesday post in #general; :one:–:four: reactions mean bringing guests)
- `slack-attendees` - Show this week's Slack sign-ups
- `slack-validate` - Check `slack_player_map.json` names against known players

The CLI works on the laptop's copy of `team-rankings-db/`. Since the server now holds the real data, run `dashboard/deploy.sh --pull` first (see below).

### Legacy REST API Server
`server.py` is an old API for the iOS app and is not maintained (it calls `datamanager.getLeaderboard`, which no longer exists). The web app below replaced it.
```bash
foot/bin/python3 server.py
```

Endpoints:
- `GET /` - Get leaderboard (all players by rating)
- `POST /generate` - Generate teams from player list
- `GET /games` - Get all games
- `POST /games` - Create new game
- `POST /updategame` - Update existing game

### Footskill web app (deep-thought)
A Flask app served by gunicorn in Docker, used from a phone as a home-screen web app. It has three pages, linked to each other at the top:
- `/` - **Footskill Almanac**, a stats dashboard. It shows headline numbers, games per quarter, last-20-games attendance grid, current form (last 12 results vs career points per game), most improved (win % this year vs last), regulars' win % by year, attendance streaks, newcomers this year, biggest upsets (lowest pre-game TrueSkill odds, goalie included), and a ghost-goalie section.
- `/matchday` - **Match Day**, the web replacement for `slack-teams`. It only picks teams:
  1. Loads this week's Slack sign-ups. You can mark bailed players out, fill in guest names and add players.
  2. Shows the top 10 team splits (`output.generateTeamsWithPlayers`). You can first pin players to Blue or Red (tap a name under "Pin players to a team": once for Blue, twice for Red, again to unpin); only splits that keep them there are shown. Pins are remembered with the day's roster.
  3. Tapping "Use these teams" saves that split straight away as a `Pending` game (there's no separate Save step, so posting a screenshot can't lose the game). Choosing another option, or changing the date, replaces it while it's still Pending. A Numbers-style team sheet splits the field price among everyone but the goalie; the price is remembered per phone in localStorage and defaults to $193.50. If teams are already saved for this week, a notice says so.
- `/results` - **Results**, used any time before the next Match Day. Pending games come first. You record the result, and can edit the lineup first if teams changed on the field; the teams as originally picked stay in `picked_blue` / `picked_red`. Finished games can have their result or teams corrected. **Add a game by hand** enters teams that weren't picked on Match Day, such as a missed week: the date defaults to the Monday before today, you place players on Blue/Red and tap the result (or save as Pending). These games have no `picked_*` fields.

Live at `http://deep-thought:8092` over Tailscale (container `footskill`, code in `~/footskill` on the server, host port 8092).

**Files**
- `dashboard/app.py` - routes and JSON API: `/api/stats`, `/api/players`, `/api/slack/attendees`, `POST /api/teams` (optional `pinBlue` / `pinRed` name lists), `GET/POST /api/games` (POST takes optional `result`, `manual: true` to skip storing `picked_*`, and `replace: true` to overwrite a game that is still Pending), `POST /api/games/result` (optional `blue`/`red` to change the lineup), `POST /api/games/delete` (pending games only).
- `dashboard/stats.py` - `compute_stats()` for the Almanac. It replays games with `PlayersManager` to get pre-game odds and the goalie's rating history.
- `dashboard/templates/almanac.html`, `matchday.html`, `results.html` - single-file pages (inline CSS/JS, Google Fonts). The Almanac gets its stats JSON injected as `{{ data }}`.
- `dashboard/static/` - home-screen icons (a mowed pitch with a ball on the centre spot) and the favicon. The manifest is served by `app.py`.
- `Dockerfile`, `docker-compose.yml`, `.dockerignore` at the repo root. `dashboard/deploy.sh` does deploys.

**How it handles data**
- All data access goes through one lock in `app.py`, because TinyDB isn't thread-safe.
- `_refresh()` watches the modification times of `db.json` and `player-starting-ratings.json`. When either changes, it reopens the TinyDB files (a sync replaces them, so the old handles would read stale data), rebuilds `output.playersManager`, and recomputes the stats. Otherwise the cached stats are served.
- Team picks from the web omit `goalie` from saved lineups. As everywhere else, it's re-added to the short side when ratings are calculated.
- The default game date is computed on the phone (today if it's Monday, otherwise next Monday), because the server clock runs on UTC.

**deep-thought holds the real data.** `~/footskill/team-rankings-db/` on the server (games, starting ratings, and `slack_player_map.json`, found via `SLACK_PLAYER_MAP_FILE`) is mounted into the container. The Slack token lives in `~/footskill/.env`, which is never committed or baked into the image. The laptop copies are snapshots.
- `dashboard/deploy.sh` - copy code to deep-thought and rebuild the container (never touches data)
- `dashboard/deploy.sh --pull` - copy the server's data to the laptop (do this before using the CLI or committing data)
- `dashboard/deploy.sh --push-data` - overwrite the server's data with the laptop's copy (asks first; loses games saved on the server since the last pull)

**Testing changes before deploying.** Don't test writes against the live app. Run a throwaway copy on deep-thought instead:
1. rsync the code to `~/footskill-staging`.
2. Copy `~/footskill/team-rankings-db/*.json` into it.
3. `docker build -t footskill-staging .` and `docker run` it on port 8099 (8093 is now taken by another app), with the data dir mounted and `SLACK_PLAYER_MAP_FILE` set. Add `--env-file .env` only if Slack is needed.
4. Exercise it with curl.
5. Remove the container, the image and the directory afterwards.

For phone-width screenshots, headless Chrome won't lay out narrower than 500px. Put the page in a 390px iframe on a harness page served from the same origin (`docker cp` it into the staging container's `dashboard/static/`). Don't use `--disable-web-security`/`--user-data-dir` (Chrome hangs). Wrap the Chrome call in a hard timeout.

**Not done yet:** automatic Git backups of the server data, and pointing the laptop CLI at the server instead of a local copy.

## Architecture

### Data Flow
1. **Game History** (`team-rankings-db/db.json`) - Source of truth for all games
2. **Player Starting Ratings** (`team-rankings-db/player-starting-ratings.json`) - Custom starting ratings for new players
3. **PlayersManager** - Rebuilds all player ratings from game history on initialization
4. **TrueSkill Algorithm** - Updates ratings after each game using mu (skill) and sigma (uncertainty)

### Core Modules

**footskill.py** - CLI entry point that parses commands and calls appropriate functions

**datamanager.py** - Database layer for games and player starting ratings
- `createNewGame()` - Add game to history (refuses a second game on the same date and returns the existing one)
- `getAllGames()` - Retrieve game history (sorted by date)
- `getGame()` / `updateGame()` / `deleteGame()` - Look up, replace, or remove a game by date
- `addPlayerWithStartingRating()` - Set custom starting rating for new player
- `getPlayerStartingRating()` - Get custom starting rating if exists

**playersmanager.py** - Manages player state and rating calculations
- `populatePlayersFromGameHistory()` - Rebuilds all player ratings from scratch by replaying games
- `generatePlayerHistoryForGame()` - Updates player records and ratings for a single game
- `newPlayerStructure()` - Creates new player with default or custom starting rating
- Auto-adds "goalie" player to balance uneven teams

**output.py** - Output formatting and team generation
- Various `print*()` functions for displaying leaderboards, games, teammates
- `win_probability()` - Calculate win probability between teams using TrueSkill
- `getCurrentStreak()` - Calculate current win/loss/draw streak for a player (e.g., "W3", "L2")
- `getRatingTrend()` - Calculate rating trend over the last 10 games (e.g., "↑15.2", "↓3.5")
- `getAttendanceStatsByYear()` / `printAttendanceStatsByYear()` - Attendance stats per year including games played, longest streak, fake goalie games, and new player detection
- `generateTeamsWithPlayers()` - Core team generation logic: every split of the players, fairest first. Optional `pinned_blue` / `pinned_red` name sets keep only the splits with those players on that side

**slackbot.py** - Finds this week's sign-up post in #general and maps Slack users to player names via `slack_player_map.json`

**dashboard/** - The deep-thought web app (see above)

**server.py** - Legacy Flask REST API for the iOS app (unmaintained)

**constants.py** - Shared constants including:
- Results: `blue`, `red`, `balanced`, `notTracked`, `pending`
- `env` - Global TrueSkill environment instance

### Key Patterns

**Rating System**: Uses TrueSkill with two components:
- `mu` - Skill estimate (higher = better)
- `sigma` - Uncertainty (starts high, decreases with more games)

**Player Cloning**: The `--clone` feature allows generating teams with hypothetical players who have ratings based on existing players. This is useful for "what if" scenarios.

**Goalie Balancing**: When teams have unequal numbers, the group really plays a ghost "goalie" on the short side. The virtual "goalie" player is added automatically to the smaller team. It has its own record and TrueSkill rating, which are used both for picking teams and for rating updates. It doesn't pay a share of the field. One game (7/13/2026) lists `goalie` in a lineup explicitly, which has the same effect.

**Game Results**: Games can be `Red`, `Blue`, `Balanced` (draw), `Not Tracked` (played, not used for rating updates), or `Pending` (teams picked on Match Day, not played yet; skipped by ratings and the Almanac).

## iOS Application

`FootskillApp/` is an old SwiftUI iOS app by a friend of the owner. It talks to the legacy `server.py`. It isn't in use, so don't design around it; if it's picked back up, it will be adapted to the new API.
- Model layer: `Player.swift`, `Game.swift`, `GeneratedTeams.swift`
- Controller: `DataManager.swift` handles API calls
- Views: SwiftUI views for player/game lists and team generation

## Database Structure

Both databases use TinyDB (JSON-based):

**team-rankings-db/db.json**:
```json
{
  "games": [
    {
      "date": "MM/DD/YYYY",
      "blue_team": ["player1", "player2"],
      "red_team": ["player3", "player4"],
      "result": "Red|Blue|Balanced|Not Tracked|Pending",
      "picked_blue": ["player1", "player2"],
      "picked_red": ["player3", "player4"]
    }
  ]
}
```

Dates are `M/D/YYYY` (older games may be zero-padded). `picked_blue` / `picked_red` exist only on games saved from Match Day: the teams as generated, before any changes made on the field. Games are stored under a numeric-key `games` table (TinyDB), not a list.

**team-rankings-db/player-starting-ratings.json**:
```json
[
  {
    "name": "player_name",
    "starting_mu": 25.0,
    "starting_sigma": 8.333
  }
]
```

## Testing

Tests use pytest (there are currently no test files in the repo). Run with:
```bash
foot/bin/python3 -m pytest test_best_teammate.py
```

## Important Notes

- Player ratings are ALWAYS recalculated from scratch by replaying all games in chronological order
- Adding a game to history automatically triggers rating recalculation for all affected players
- The system assumes games are in chronological order (sorted by date)
- Custom starting ratings allow new players to start at a specific skill level while maintaining high uncertainty
