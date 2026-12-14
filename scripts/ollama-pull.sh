#!/usr/bin/env bash
# Downloads a model for the bundled Ollama (docker-compose.ollama.yml) into WA_DATA_DIR/ollama.
#
#   scripts/ollama-pull.sh [model]        default qwen2.5:3b; a 7-8B model (qwen2.5:7b) reads messy letters better, slower
#
# The Ollama container has no route out, so the download runs in a separate, short-lived container that does, as the
# same unprivileged user, writing to the same folder. Choose the same model name on the Inbox page.
set -euo pipefail
cd "$(dirname "$0")/.."
model="${1:-qwen2.5:3b}"
case "$model" in *[!A-Za-z0-9._:/-]*) echo "not a model name: $model" >&2; exit 1 ;; esac
data="$(grep -E '^WA_DATA_DIR=' .env 2>/dev/null | tail -1 | cut -d= -f2- || true)"
data="${data:-/mnt/user/appdata/world-assistant}"
tag="$(grep -E '^WA_OLLAMA_TAG=' .env 2>/dev/null | tail -1 | cut -d= -f2- || true)"
tag="${tag:-0.40.21}"
mkdir -p "$data/ollama"
chown 10001:10001 "$data/ollama" 2>/dev/null || true
docker run --rm --user 10001:10001 --cap-drop ALL --security-opt no-new-privileges:true \
  -e HOME=/data -e OLLAMA_MODELS=/data/models -e MODEL="$model" -v "$data/ollama:/data" \
  --entrypoint sh "ollama/ollama:$tag" -c 'ollama serve >/dev/null 2>&1 & for i in $(seq 1 30); do ollama list >/dev/null 2>&1 && break; sleep 1; done; ollama pull "$MODEL"'
echo "Done. On the Inbox page choose Ollama, leave the address blank, and set the model to $model."
