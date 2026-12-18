#!/usr/bin/env bash
set -euo pipefail
source "${BASH_SOURCE[0]%/*}/common.sh"

MIN_DISK_GIB=${MIN_DISK_GIB:-60}
DISK_PATH=${DISK_PATH:-/}
[[ $MIN_DISK_GIB =~ ^[1-9][0-9]{0,5}$ ]] || fail 'MIN_DISK_GIB は正の整数で指定してください'

if [[ $DRY_RUN == 1 ]]; then
    show lsb_release -is
    show lsb_release -rs
    show df -Pk -- "$DISK_PATH"
else
    os=$(lsb_release -is)
    version=$(lsb_release -rs)
    [[ $os == Ubuntu && $version == 24.04 ]] || fail "対象 OS は Ubuntu 24.04 です: $os $version"
    disk=$(df -Pk -- "$DISK_PATH")
    read -r _ _ _ available _ <<< "${disk##*$'\n'}"
    [[ $available =~ ^[0-9]+$ ]] || fail 'ディスクの空き容量を取得できません'
    (( available >= MIN_DISK_GIB * 1024 * 1024 )) || fail "空き容量が ${MIN_DISK_GIB} GiB 未満です"
fi
if [[ $DRY_RUN == 1 ]]; then
    show nvidia-smi -L
else
    devices=$(nvidia-smi -L)
    [[ $devices == 'GPU '* ]] || fail 'GPU を確認できません'
    printf '%s\n' "$devices"
fi
