# applied-ai-portfolio

閉域環境（社外にデータを出さないネットワーク）での AI 活用、エッジ機器（Raspberry Pi）でのカメラ計測、写真や帳票を AI で確かめる仕組みを題材に、現場で起こりがちな課題に個人で取り組んだポートフォリオです。仕様・設計・検証は自分で行い、コードの作成には AI コーディングエージェント（Claude Code・Codex）を使いました。データはすべてスクリプトで生成する架空のものです。

## 全体の構成

```mermaid
flowchart LR
  subgraph Closed[閉域ネットワークでの構成イメージ]
    U[利用端末] --> D
    U --> A
    F[現場の写真] --> A
    subgraph Server[GPU サーバー]
      subgraph Net[Docker の共有ネットワーク]
        D[Dify] --> O[Ollama（GPU）]
        A[各アプリ<br>写真判定・帳票読み取りなど] --> O
      end
    end
    subgraph Pi[現場の Raspberry Pi]
      C[カメラ] --> I[推論・画像処理] --> R[端末内の記録]
    end
    R --> P[集計用 PC]
  end
```

## 収録物

### 画像

| 名前 | 一言 | 主な技術 |
| --- | --- | --- |
| [drawing-search](drawing-search/) | 図面の形と文字から類似図面を探す | Python、OpenCV、NumPy |
| [photo-check](photo-check/) | 写真を判定し、人の確認が必要な結果を振り分ける | Python、画像入力対応 AI |

### 文書と RAG

| 名前 | 一言 | 主な技術 |
| --- | --- | --- |
| [doc-reader](doc-reader/) | 注文書を読み取り、人の確認を経て CSV に出す | Python、画像入力対応 AI、CSV |
| [rag-pdf-extract](rag-pdf-extract/) | PDF の条文と表を RAG で扱える形に変換する | Python、PDF、RAG |
| [docs-search-mcp](docs-search-mcp/) | 文書を検索する MCP サーバー | Node.js、MCP、文書検索 |

### インフラ

| 名前 | 一言 | 主な技術 |
| --- | --- | --- |
| [airgap-gpu-setup](airgap-gpu-setup/) | 閉域 GPU サーバーを構築し、切断前に必要な資材を確認する | Bash、Docker Compose、NVIDIA Container Toolkit |

### エッジ

| 名前 | 一言 | 主な技術 |
| --- | --- | --- |
| [pi-people-counter](pi-people-counter/) | 入口のラインを通過した人数を方向別に数える | Python、SQLite、CSV |
| [pi-7seg-reader](pi-7seg-reader/) | 7セグ表示を読み、値の変化を画像とともに記録する | Python、OpenCV、CSV |

## 使った技術

| 分野 | 技術 |
| --- | --- |
| 言語 | Python、JavaScript（Node.js）、Bash |
| 画像処理 | OpenCV、NumPy、Pillow |
| AI | Dify、Ollama、画像入力対応 AI、RAG、MCP |
| データ | SQLite、JSON、CSV、PDF |
| インフラ | Linux、Docker Compose、NVIDIA Container Toolkit、Raspberry Pi |
| テスト | pytest、`node:test` |

## 共通する考え方

- **データを社外に出さない** → 画像や文書の処理と保管を閉域のサーバーや端末内で行う構成にします。
- **AI の出力を入力として確かめる** → データ形式や許容する値を検査してから次の処理に渡します。
- **AI は誤る前提で人が確認する** → 画像や一致語を残し、読み取りや判定の根拠を見返せるようにします。
- **ネットワークのない現場で動かす** → 機体で必要な資材を先にそろえ、計測結果は端末に記録します。
- **見逃しを減らす** → 判断が難しい写真や読み取り値は、確認できる形で人に回します。

## 動かし方

収録物の表から各フォルダの README を開き、依存の準備・サンプル生成・実行・テストの手順を確認してください。図は構成イメージです。実機や実モデルの検証範囲は各 README に記載しています。

## ライセンス

閲覧用の公開です。コード・文書・画像の利用・複製・改変・再配布はできません（[LICENSE](LICENSE)）。
