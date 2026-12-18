#!/usr/bin/env bash
set -euo pipefail
source "${BASH_SOURCE[0]%/*}/../setup/common.sh"

[[ $# == 1 && -n $1 ]] || fail '使い方: make-bundle.sh 新しい出力ディレクトリ'
destination=${1%/}
[[ -n $destination && ! -e $destination && ! -L $destination ]] || fail '新しい出力先を指定してください'
load_manifest

if [[ $DRY_RUN == 1 ]]; then
    show mktemp -d -- "$destination.XXXXXX"
    show docker save -o "$destination.XXXXXX/images.tar" -- "${images[@]}"
    show sha256sum -- images.tar
    show mv -T -- "$destination.XXXXXX" "$destination"
    exit 0
fi

stage=$(mktemp -d -- "$destination.XXXXXX")
cleanup() {
    if [[ -d $stage ]]; then
        rm -f -- "$stage/images.tar" "$stage/SHA256SUMS"
        rmdir -- "$stage"
    fi
}
trap cleanup EXIT
docker save -o "$stage/images.tar" -- "${images[@]}"
(
    cd -- "$stage"
    sha256sum -- images.tar > SHA256SUMS
    sha256sum -c --strict -- SHA256SUMS
)
mv -T -- "$stage" "$destination"
