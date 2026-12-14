#!/bin/sh
# Ship origin/main to production on the VPS: UI build -> image -> tests in that image -> swap -> health check.
# Production is touched only if the tests pass; if the new server doesn't come up, the previous image is restored.
#   sh /opt/projects/stickframe/build/deploy/ship.sh        (the test-and-deploy workflow runs this over ssh)
set -eu
D=/opt/projects/stickframe
exec 9>/tmp/stickframe-ship.lock
flock -w 1800 9 || { echo "another ship is running"; exit 1; }
export GIT_SSH_COMMAND="ssh -i $D/devkeys/id_ed25519 -o UserKnownHostsFile=$D/devkeys/known_hosts -o IdentitiesOnly=yes"
cd $D/build
git fetch -q origin
git reset -q --hard origin/main
git clean -qfdx -e frontend/node_modules
SHA=$(git rev-parse --short HEAD)
PREV=$(cat $D/.shipped 2>/dev/null || echo none)
echo "== shipping $SHA ($(git log -1 --format=%s)); live before: $PREV"
# Docs-only pushes (BUILD_STATUS.md, docs/...) don't restart production (a restart kills a running agency tick).
if [ "$PREV" != none ] && git cat-file -e "$PREV" 2>/dev/null \
   && [ -z "$(git diff --name-only "$PREV" HEAD | grep -vE '(\.md$|^docs/)' || true)" ]; then
    rsync -a --exclude .git --exclude frontend/node_modules --exclude tests --include '*/' --include '*.md' --exclude '*' $D/build/ $D/app/
    echo "$SHA" > $D/.shipped
    echo "== docs only - production not restarted. LIVE: $SHA"
    exit 0
fi

echo "-- UI build"
docker run --rm --cpus 1 -v $D/build/frontend:/f -w /f node:22-alpine \
    sh -c "npm ci --no-audit --no-fund --loglevel=error && npm run build" >/tmp/sf-ui.log 2>&1 \
    || { tail -40 /tmp/sf-ui.log; echo "UI BUILD FAILED - production untouched"; exit 1; }

echo "-- image"
docker build -q -t stickframe:candidate -f deploy/Dockerfile . >/dev/null

echo "-- tests (new image, new code, throwaway data)"
docker run --rm --cpus 1 -m 1200m -u 0 -v $D/build:/src -w /src -e PYTHONDONTWRITEBYTECODE=1 stickframe:candidate \
    python -m pytest tests -m "not slow and not live" -q -p no:cacheprovider \
    || { echo "TESTS FAILED - production untouched"; exit 1; }

# A swap restarts the server and cuts off a running agency tick. 2026-12-13, owner: "Why waiting on building this
# software?" Deploys used to wait up to 150 min for a running video, which held every fix back behind it. Now a fix
# goes out at once: a cut-off video does not use the day's attempts and the startup tick makes a new one.
HOLD=$D/work/data/agency.hold
LOCKF=$D/work/data/agency.lock
touch "$HOLD"
trap 'rm -f "$HOLD"' EXIT
[ -e "$LOCKF" ] && echo "-- a video was being made: it is cut off and made again after the swap"

# read by the startup tick: a video this swap cuts off was cut by a deploy, not a crash, and is carried on whatever
# its count of restarts (agency/runner.py cut_by_deploy)
date +%s > "$D/work/data/agency.deployed"

echo "-- swap"
docker tag stickframe:latest stickframe:previous 2>/dev/null || true
docker tag stickframe:candidate stickframe:latest
rsync -a --delete --exclude .git --exclude frontend/node_modules --exclude tests $D/build/ $D/app/
cp $D/app/deploy/compose.yml $D/compose.yml
mkdir -p $D/work $D/devwork && chown 1500 $D/work $D/devwork
cd $D && docker compose up -d --no-build web 2>&1 | tail -2

healthy() {
    for i in $(seq 1 24); do
        sleep 5
        docker exec stickframe-web python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8765/api/health',timeout=5)" 2>/dev/null && return 0
    done
    return 1
}
if healthy; then
    echo "$SHA" > $D/.shipped
    echo "== LIVE: $SHA"
    docker logs --tail 8 stickframe-web 2>&1
else
    echo "!! new server not healthy - rolling back"
    docker logs --tail 60 stickframe-web 2>&1
    docker tag stickframe:previous stickframe:latest
    docker compose up -d --no-build web 2>&1 | tail -2
    healthy && echo "rolled back to $PREV (healthy)" || echo "ROLLBACK ALSO UNHEALTHY"
    exit 1
fi

# The dev box keeps its terminal session unless its image inputs changed (a rebuild restarts it).
if [ "$PREV" = none ] || ! docker ps -q --filter name=stickframe-dev | grep -q . \
   || git -C $D/build diff --name-only "$PREV" HEAD -- requirements.txt deploy/Dockerfile deploy/Dockerfile.dev deploy/devbox.bashrc 2>/dev/null | grep -q .; then
    echo "-- dev box rebuild"
    chown -R 1500 $D/src $D/devkeys
    docker compose build -q dev && docker compose up -d dev 2>&1 | tail -1
fi
docker image prune -f >/dev/null 2>&1 || true
