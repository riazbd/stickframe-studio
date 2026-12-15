#!/bin/bash
# Re-applies sf-devfw whenever a container starts, stops or (dis)connects from a network,
# so new addresses after a restart, recreate or deploy are covered within a second.
A=/opt/projects/stickframe/devfw/sf-devfw-apply.sh
"$A" || true
docker events --filter type=container --filter type=network \
  --filter event=start --filter event=die --filter event=connect --filter event=disconnect \
  --format '{{.Type}} {{.Action}}' | while read -r _; do "$A" || true; done
