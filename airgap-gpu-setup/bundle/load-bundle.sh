#!/usr/bin/env bash
set -euo pipefail
source "${BASH_SOURCE[0]%/*}/../setup/common.sh"

[[ $# == 1 ]] || fail '使い方: load-bundle.sh バンドルディレクトリ'
if [[ $DRY_RUN == 1 ]]; then
    show cd -- "$1"
    show sha256sum -c --strict -- SHA256SUMS
    show docker load -i images.tar
    exit 0
fi

cd -- "$1"
[[ -f SHA256SUMS && ! -L SHA256SUMS && -f images.tar && ! -L images.tar ]] ||
    fail 'バンドルに通常ファイルの SHA256SUMS と images.tar が必要です'
mapfile -t sums < SHA256SUMS
pattern='^[0-9a-f]{64}  images\.tar$'
# 検査したアーカイブだけを読み込めるよう、一覧のファイル名を固定する。
[[ ${#sums[@]} == 1 && ${sums[0]} =~ $pattern ]] || fail 'SHA256SUMS の形式が違います'
sha256sum -c --strict -- SHA256SUMS
docker load -i images.tar
