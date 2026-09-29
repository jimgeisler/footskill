#!/bin/sh
# deep-thought holds the real footskill data (games, starting ratings, Slack player map).
#
# Usage: dashboard/deploy.sh               copy code to deep-thought and rebuild the container (never touches data)
#        dashboard/deploy.sh --pull        copy the server's data to this laptop (run before using the CLI)
#        dashboard/deploy.sh --push-data   overwrite the server's data with this laptop's copy (asks first)
set -e
cd "$(dirname "$0")/.."
HOST=deep-thought
DEST=footskill
DATA="team-rankings-db/db.json team-rankings-db/player-starting-ratings.json"

case "$1" in
--pull)
	rsync -av "$HOST:$DEST/team-rankings-db/db.json" "$HOST:$DEST/team-rankings-db/player-starting-ratings.json" team-rankings-db/
	rsync -av "$HOST:$DEST/team-rankings-db/slack_player_map.json" slack_player_map.json
	git status --short team-rankings-db slack_player_map.json
	;;
--push-data)
	printf "This replaces the games on deep-thought with this laptop's copy. Games saved on the server since your last --pull will be lost. Continue? [y/N] "
	read -r answer
	[ "$answer" = "y" ] || { echo "Cancelled."; exit 1; }
	rsync -av $DATA "$HOST:$DEST/team-rankings-db/"
	rsync -av slack_player_map.json "$HOST:$DEST/team-rankings-db/slack_player_map.json"
	;;
"")
	rsync -av --exclude-from=.dockerignore --exclude=.dockerignore --exclude=slack_player_map.json ./ "$HOST:$DEST/"
	ssh "$HOST" "cd $DEST && docker compose up -d --build"
	;;
*)
	sed -n '4,6p' "$0"; exit 1
	;;
esac
