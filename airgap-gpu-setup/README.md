# 閉域 GPU サーバーの構築

同じマニフェストと構成を使い、複数の GPU サーバーに Dify と Ollama を載せます。外部ネットワークから切り離す前に、必要なイメージ・モデル・パッケージが機体にそろっているかを確かめます。

```text
$ bash setup/5-offline-check.sh
不足または確認できない項目があります。
  イメージ: ollama/ollama:0.6.8
  Ollama モデル: llama3.2:3b
  apt パッケージ: nvidia-container-toolkit
```

## 使った技術

| 分野 | 使ったもの | 何に使ったか |
| --- | --- | --- |
| ホスト構築 | Bash、Ubuntu、APT、systemd | 前提確認、パッケージの導入と Docker の起動 |
| GPU | NVIDIA Container Toolkit、`nvidia-smi` | ホストとコンテナからの GPU 確認 |
| AI 基盤 | Docker Compose、Dify、Ollama | Dify と Ollama の起動、共有ネットワーク |
| オフライン搬入 | `docker save` / `docker load`、SHA-256 | イメージの搬入と転送時の破損確認 |
| テスト | Python、pytest | 偽コマンドを使った手順の検証 |

## 処理の流れ

```mermaid
flowchart TD
  A[準備側でイメージを束ね SHA-256 を記録] --> B[1-preflight OS・容量・GPU を確認]
  B --> C[2-docker Docker と利用者グループを設定]
  C --> H[機体でハッシュを確認してイメージを取り込む]
  H --> D[3-gpu コンテナから GPU を確認]
  D --> E[4-ai-stack Ollama・Dify と共有ネットワーク]
  E --> J{5-offline-check イメージ・モデル・apt がそろったか}
  J -- 不足あり --> K[不足を一覧表示して停止]
  J -- そろった --> L[外部ネットワークから切り離せる]
```

1. 準備側で対象機と同じアーキテクチャのイメージをまとめます。`1-preflight` は OS・空き容量・ホストから見える GPU を確認します。
2. `2-docker` は Docker と Compose を導入し、利用者を `docker` グループに加えます。機体側ではハッシュ照合に成功したバンドルだけを読み込みます。
3. `3-gpu` は NVIDIA Container Toolkit を設定し、ローカルイメージのコンテナから GPU を確認します。
4. `4-ai-stack` は共有ネットワークを作り、Ollama と Dify を起動します。
5. `5-offline-check` はマニフェストと機体の状態を照合し、不足があればすべて表示して失敗します。すべて確認できた場合だけ、外部ネットワークから切り離せると表示します。

## 動かし方

### 搬入前の準備

1. 機体は Ubuntu 24.04、`lsb_release`、動作する NVIDIA ドライバを用意します。Docker Compose 2.30 以上を使います。
2. APT の参照先とパッケージの一覧を準備し、依存分を含む `.deb` を機体の APT キャッシュに置きます。`2-docker` と `3-gpu` は `--no-download` で導入します。機体ごとの版をそろえるには `apt パッケージ名=版` を記入し、バンドルは同じアーカイブを各機体に搬入します。
3. [settings.example.sh](settings.example.sh) を `local/settings.sh` に写して値を直し、`source local/settings.sh` で環境変数を設定します。機体側の設定・構成・資材は `local/` に置けます（git には入れません）。機体の実設定や機密値は各環境で管理します。
4. Dify は使用するリリースの Compose 一式を準備し、`DIFY_COMPOSE` にその Compose ファイルを指定します。Ollama に接続するサービスを共有ネットワークにつなぎ、接続先を `http://ollama:11434` に設定します。

`manifest.txt` をもとに全イメージ・Ollama のモデル・APT パッケージを列挙します。Dify の `docker compose -f <ファイル> config --images` に出るイメージも加えます。モデルは準備側で取得済みのモデルディレクトリを、マニフェストやイメージと一緒に搬入します。`OLLAMA_MODELS_DIR` にはマニフェストと blob を含むモデルディレクトリの絶対パスを指定します。

### 準備側と機体側で実行

コマンドはこのフォルダで実行します。準備側の Docker にマニフェストのイメージが入っている状態で、バンドルを作ります。出力先は新規ディレクトリを指定します。

```sh
bash bundle/make-bundle.sh local/image-bundle
```

機体側ではバンドルを `local/image-bundle/` に置きます。環境変数を設定し、`2-docker`・`3-gpu` はシステムを変更できる権限で実行します。`docker` グループの変更は再ログイン後に反映されます。

```sh
DRY_RUN=1 bash setup/1-preflight.sh
DRY_RUN=1 bash setup/5-offline-check.sh

bash -e <<'SETUP'
bash setup/1-preflight.sh
bash setup/2-docker.sh
bash bundle/load-bundle.sh local/image-bundle
bash setup/3-gpu.sh
bash setup/4-ai-stack.sh
bash setup/5-offline-check.sh
SETUP
```

`DRY_RUN=1` は各段とバンドルで使えます。実行候補のコマンドを表示し、機体の状態は変えません。

### テスト

Python 3.10 以上を使います。

```sh
python -m pip install -r requirements.txt
python -m pytest
```

テストは一時領域に置いた偽コマンドを使います。冒頭の不足例と同じ分岐は `python -m pytest -k offline_check_reports` で検証できます。

## 工夫したこと

- **切断後に必要な物を取得できない** → 全項目を照合し、機体上で確認できなかった物を一度に一覧にします。Compose の起動前にもイメージがマニフェストに含まれているかを確かめます。
- **転送で壊れたイメージを入れてしまう** → 単一のアーカイブを SHA-256 で照合し、成功してから Docker に渡します。
- **同じ段を流し直すと設定が増える** → 既存のパッケージ・グループ・GPU ランタイム・ネットワークを確かめ、構成の変わったサービスは Compose で更新します。

## 制約・これから

この構成では、GPU 実機での構築、外部ネットワークから切り離した後の通し運転、実モデルでの推論は未検証です。NVIDIA ドライバは機種に合わせて運用側で導入します。Dify の構成、イメージ、モデル、APT キャッシュは配備環境で準備します。
