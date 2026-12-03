#!/usr/bin/env bash
# Copies the app and manifests to the k3s node and applies them.
#   ./deploy.sh              # node reached as `ssh homelab`
#   NODE=other ./deploy.sh
set -euo pipefail
cd "$(dirname "$0")"
NODE=${NODE:-homelab}
rsync -a --delete app.py k8s/ "$NODE:notion-bookmarks/"
ssh "$NODE" 'kubectl apply -k notion-bookmarks && kubectl -n bookmarks rollout status deploy/app --timeout=90s'
