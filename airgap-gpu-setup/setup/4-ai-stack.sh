#!/usr/bin/env bash
set -euo pipefail
source "${BASH_SOURCE[0]%/*}/common.sh"

DIFY_COMPOSE=${DIFY_COMPOSE:-$ROOT/local/dify/compose.yaml}
export OLLAMA_IMAGE=${OLLAMA_IMAGE:-ollama/ollama:0.6.8}
export OLLAMA_MODELS_DIR=${OLLAMA_MODELS_DIR:-$ROOT/local/models}
load_manifest
dify=(-p airgap-dify -f "$DIFY_COMPOSE")
ollama=(-p airgap-ollama -f "$ROOT/templates/ollama.compose.yaml")
if [[ $DRY_RUN == 1 ]]; then
    show docker network inspect "$SHARED_NETWORK"
    show docker network create --driver bridge "$SHARED_NETWORK"
elif ! docker network inspect "$SHARED_NETWORK" >/dev/null 2>&1; then
    docker network create --driver bridge "$SHARED_NETWORK"
fi
if [[ $DRY_RUN == 1 ]]; then
    show docker network inspect "$SHARED_NETWORK" --format '{{.Driver}}'
else
    driver=$(docker network inspect "$SHARED_NETWORK" --format '{{.Driver}}')
    [[ $driver == bridge ]] || fail '共有ネットワークに bridge が必要です'
fi
start_compose "${ollama[@]}"
start_compose "${dify[@]}"
run docker compose "${ollama[@]}" exec -T ollama ollama list
