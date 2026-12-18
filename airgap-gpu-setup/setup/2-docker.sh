#!/usr/bin/env bash
set -euo pipefail
source "${BASH_SOURCE[0]%/*}/common.sh"

SETUP_USER=${SETUP_USER:-${SUDO_USER:-}}
[[ $SETUP_USER =~ ^[a-z_][a-z0-9_-]*$ ]] || fail 'SETUP_USER に利用者名を指定してください'
load_manifest
packages_for docker-ce docker-ce-cli containerd.io docker-compose-plugin
run id "$SETUP_USER"
install_packages "${selected[@]}"
run systemctl enable --now docker
if [[ $DRY_RUN == 1 ]]; then
    show getent group docker
    show groupadd -f docker
    show id -nG "$SETUP_USER"
    show usermod -aG docker "$SETUP_USER"
    show id -nG "$SETUP_USER"
else
    getent group docker >/dev/null || groupadd -f docker
    groups=$(id -nG "$SETUP_USER")
    if [[ " $groups " != *' docker '* ]]; then
        usermod -aG docker "$SETUP_USER"
    fi
    groups=$(id -nG "$SETUP_USER")
    [[ " $groups " == *' docker '* ]] || fail '利用者の docker グループを確認できません'
fi
run docker info --format '{{.ServerVersion}}'
run docker compose version
