#!/usr/bin/env bash
set -euo pipefail
source "${BASH_SOURCE[0]%/*}/common.sh"

GPU_TEST_IMAGE=${GPU_TEST_IMAGE:-nvidia/cuda:12.4.1-base-ubuntu22.04}
load_manifest
require_image "$GPU_TEST_IMAGE"
packages_for nvidia-container-toolkit
install_packages "${selected[@]}"
if [[ $DRY_RUN == 1 ]]; then
    show docker info --format '{{json .Runtimes}}'
    show nvidia-ctk runtime configure --runtime=docker
    show systemctl restart docker
else
    runtimes=$(docker info --format '{{json .Runtimes}}')
    if [[ $runtimes != *'"nvidia"'* ]]; then
        nvidia-ctk runtime configure --runtime=docker
        systemctl restart docker
    fi
fi
gpu_probe=(docker run --rm --pull never --network none --gpus all "$GPU_TEST_IMAGE" nvidia-smi -L)
if [[ $DRY_RUN == 1 ]]; then
    show "${gpu_probe[@]}"
else
    devices=$("${gpu_probe[@]}")
    [[ $devices == 'GPU '* ]] || fail 'コンテナから GPU を確認できません'
    printf '%s\n' "$devices"
fi
