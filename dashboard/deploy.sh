#!/bin/sh
# Copies footskill (code and game data) to deep-thought and rebuilds the dashboard container.
# Usage: dashboard/deploy.sh          code + data, rebuild the container
#        dashboard/deploy.sh --data   game data only (the dashboard picks it up on the next page load)
set -e
cd "$(dirname "$0")/.."
HOST=deep-thought
DEST=footskill

if [ "$1" = "--data" ]; then
	rsync -av team-rankings-db/*.json "$HOST:$DEST/team-rankings-db/"
	exit 0
fi

rsync -av --exclude-from=.dockerignore --exclude=.dockerignore ./ "$HOST:$DEST/"
ssh "$HOST" "mkdir -p $DEST/team-rankings-db"
rsync -av team-rankings-db/*.json "$HOST:$DEST/team-rankings-db/"
ssh "$HOST" "cd $DEST && docker compose up -d --build"
