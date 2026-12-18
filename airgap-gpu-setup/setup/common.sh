#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd -- "${BASH_SOURCE[0]%/*}/.." && pwd)
DRY_RUN=${DRY_RUN:-0}
MANIFEST=${MANIFEST:-$ROOT/manifest.txt}
export SHARED_NETWORK=${SHARED_NETWORK:-airgap-ai}
WAIT_TIMEOUT=${WAIT_TIMEOUT:-180}

fail() {
    printf '%s\n' "$*" >&2
    exit 1
}

show() {
    printf '%q ' "$@"
    printf '\n'
}

run() {
    if [[ $DRY_RUN == 1 ]]; then
        show "$@"
    else
        "$@"
    fi
}

load_manifest() {
    local line kind value extra number=0
    local -A seen=()
    images=() models=() packages=()
    while IFS= read -r line || [[ -n $line ]]; do
        ((number += 1))
        read -r kind value extra <<< "${line%%#*}"
        [[ -n $kind ]] || continue
        [[ $value =~ ^[a-zA-Z0-9][a-zA-Z0-9._/+@:=~-]*$ && -z $extra ]] ||
            fail "マニフェストの形式が違います（${number} 行目）"
        [[ -z ${seen[$kind:$value]+found} ]] || continue
        seen[$kind:$value]=1
        case $kind in
            image) images+=("$value") ;;
            model) models+=("$value") ;;
            apt) packages+=("$value") ;;
            *) fail "マニフェストの分類が違います（${number} 行目）" ;;
        esac
    done < "$MANIFEST"
    [[ ${#images[@]} -gt 0 && ${#models[@]} -gt 0 && ${#packages[@]} -gt 0 ]] ||
        fail 'マニフェストには image・model・apt が各1件以上必要です'
}

package_ready() {
    local spec=$1 installed
    installed=$(dpkg-query -W -f='${db:Status-Status} ${Version}' -- "${spec%%=*}" 2>/dev/null) || return 1
    [[ $installed == 'installed '* ]] || return 1
    [[ $spec != *=* || ${installed#installed } == "${spec#*=}" ]]
}

install_packages() {
    local spec
    local -a missing=()
    for spec in "$@"; do
        if [[ $DRY_RUN == 1 ]] || ! package_ready "$spec"; then
            missing+=("$spec")
        fi
    done
    if (( ${#missing[@]} > 0 )); then
        run apt-get install -y --no-download --no-install-recommends -- "${missing[@]}"
    fi
    for spec in "$@"; do
        if [[ $DRY_RUN == 1 ]]; then
            show dpkg-query -W '-f=${db:Status-Status} ${Version}' -- "${spec%%=*}"
        elif ! package_ready "$spec"; then
            fail "パッケージを確認できません: $spec"
        fi
    done
}

packages_for() {
    local wanted spec found
    selected=()
    for wanted in "$@"; do
        found=0
        for spec in "${packages[@]}"; do
            [[ ${spec%%=*} == "$wanted" ]] || continue
            [[ $found == 0 ]] || fail "パッケージの版指定が重複しています: $wanted"
            selected+=("$spec")
            found=1
        done
        [[ $found == 1 ]] || fail "マニフェストにパッケージがありません: $wanted"
    done
}

start_compose() {
    local -a compose=(docker compose "$@")
    local image
    local -a required=()
    # 起動の前に、構成にある全イメージが関門の検査対象に入ることを確かめる。
    if [[ $DRY_RUN == 1 ]]; then
        show "${compose[@]}" config --images
    else
        local configured
        configured=$("${compose[@]}" config --images)
        mapfile -t required <<< "$configured"
        for image in "${required[@]}"; do
            require_image "$image"
        done
    fi
    run "${compose[@]}" up -d --wait --wait-timeout "$WAIT_TIMEOUT" --pull never --no-build
}

require_image() {
    local image=$1 listed
    for listed in "${images[@]}"; do
        [[ $image != "$listed" ]] || return 0
    done
    fail "マニフェストにイメージがありません: $image"
}
