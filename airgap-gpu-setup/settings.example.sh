# 構築スクリプトが読む設定の例。機体ごとに写して値を直し、`source` してから各段を流す。
#   cp settings.example.sh local/settings.sh
#   source local/settings.sh
# 秘密の値（パスワード・鍵）はここに書かない。

# 各段を実行せず、打つコマンドだけを表示する（1 で有効）
export DRY_RUN=0

# 1-preflight：空き容量の下限（GiB）と調べる場所
export MIN_DISK_GIB=60
export DISK_PATH=/

# 2-docker：docker グループに加える利用者
export SETUP_USER=operator

# 共通：資材の一覧・共有ネットワーク・起動を待つ秒数
export MANIFEST="$PWD/manifest.txt"
export SHARED_NETWORK=airgap-ai
export WAIT_TIMEOUT=180

# 3-gpu：コンテナから GPU を確かめるイメージ（manifest.txt に載せる）
export GPU_TEST_IMAGE=nvidia/cuda:12.4.1-base-ubuntu22.04

# 4-ai-stack：Dify の Compose、Ollama のイメージとモデルの置き場
export DIFY_COMPOSE="$PWD/local/dify/compose.yaml"
export OLLAMA_IMAGE=ollama/ollama:0.6.8
export OLLAMA_MODELS_DIR="$PWD/local/models"
