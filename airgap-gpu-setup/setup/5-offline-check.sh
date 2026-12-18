#!/usr/bin/env bash
set -euo pipefail
source "${BASH_SOURCE[0]%/*}/common.sh"

export OLLAMA_IMAGE=${OLLAMA_IMAGE:-ollama/ollama:0.6.8}
export OLLAMA_MODELS_DIR=${OLLAMA_MODELS_DIR:-$ROOT/local/models}
load_manifest
ollama=(docker compose -p airgap-ollama -f "$ROOT/templates/ollama.compose.yaml" exec -T ollama ollama)
missing=()

for image in "${images[@]}"; do
    if [[ $DRY_RUN == 1 ]]; then
        show docker image inspect -- "$image"
    elif ! docker image inspect -- "$image" >/dev/null 2>&1; then
        missing+=("イメージ: $image")
    fi
done
for model in "${models[@]}"; do
    if [[ $DRY_RUN == 1 ]]; then
        show "${ollama[@]}" show "$model"
    elif ! "${ollama[@]}" show "$model" >/dev/null 2>&1; then
        missing+=("Ollama モデル: $model")
    fi
done
for spec in "${packages[@]}"; do
    if [[ $DRY_RUN == 1 ]]; then
        show dpkg-query -W '-f=${db:Status-Status} ${Version}' -- "${spec%%=*}"
    elif ! package_ready "$spec"; then
        missing+=("apt パッケージ: $spec")
    fi
done

if [[ $DRY_RUN == 1 ]]; then
    printf '確認コマンドの表示のみです。切り離しの可否は判定していません。\n'
elif (( ${#missing[@]} > 0 )); then
    printf '不足または確認できない項目があります。\n' >&2
    printf '  %s\n' "${missing[@]}" >&2
    exit 1
else
    printf '必要な資材はすべてそろっています。外部ネットワークから切り離せます。\n'
fi
