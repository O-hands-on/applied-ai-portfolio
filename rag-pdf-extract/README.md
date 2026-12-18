# RAG 向け PDF 抽出

文字付きの規程・マニュアルの PDF を、検索システムに取り込める Markdown と JSONL に変換します。原文を要約せず、出典をたどりながら条文や表を確認できます。

![架空の利用規則のPDFと抽出後のMarkdown。空白で揃えた表に区切り線が入り、記入欄に空欄の印が付く](docs/before-after.png)

## 使った技術

| 分野 | 使ったもの | 何に使ったか |
| --- | --- | --- |
| PDF 抽出 | pdfplumber | 文字・単語の座標と罫線付きの表を取得 |
| 変換 | Python 3.10 以上、Markdown、JSON Lines | 条文ごとの分割、出典の記録、取り込み用の出力 |
| サンプルと画像 | ReportLab、pypdfium2、Pillow | 架空の PDF と原文・変換結果の比較画像を生成 |
| テスト | pytest | 架空 PDF から出力までの処理を検証 |

## 処理の流れ

```mermaid
flowchart LR
  A["文字付き PDF"] --> B["文字と位置を取得"]
  B --> C["条文・解説・附則に分割"]
  C --> D["空白の表と記入欄を変換"]
  D --> E["チャンク別 Markdown と chunks.jsonl"]
  A --> F["指定ページの罫線付き表を検出"]
  G["JSON の表定義"] --> F
  F --> H["識別語で 1 表を選んで Markdown に変換"]
```

1. PDF から文字とそのページ・座標を取得します。
2. 本文のある条文を分割し、解説と附則を別の見出しで記録します。本文のない条見出しは目次として除きます。
3. 座標が揃った空白区切りの表を Markdown に変換し、記入欄に `［空欄］` を入れます。チャンクごとに見出し、ファイル名、ページを付けます。
4. 罫線付きの表は、JSON に記載したページの候補から識別語で一つを選び、列名を付け替えて Markdown に出力します。

## 動かし方

このフォルダで実行します。テストだけを実行する場合、PDF サンプルはテストが一時フォルダに生成します。

```sh
python -m pip install -r requirements.txt
python make_samples.py --out samples
python split_articles.py samples/rules.pdf --out out/rules
python extract_table.py samples/fees.pdf --def tables/fees.json --out out/fees.md
python make_preview.py samples/rules.pdf --chunks out/rules/chunks.jsonl --out docs/before-after.png
python -m pytest
```

比較画像の日本語フォントは `--font` または環境変数 `JP_FONT` で指定できます。既定は `/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc` です。

`out/rules` にチャンク別の Markdown と `chunks.jsonl` ができます。JSONL の各行には `id`、`title`、`kind`、`source`、`pages`、`markdown` が入り、ページ番号は 1 から始まります。表定義の例は [tables/fees.json](tables/fees.json) です。同じ列見出しがある試算用と正式区分のうち、`header_token` に指定した正式区分を選びます。

## 工夫したこと

- **目次と本文の重複** → 見出しの後に本文がある条だけを出力し、目次の位置に依存せず判定します。
- **規程と解説の混同** → `【第○条 …】` の解説を分割し、小さい条番号が解説中に登場した場合は引用としてそのまま残します。附則では番号を数え直します。
- **罫線のない表の転記ミス** → 短い語と数値のある行を候補にし、全行で列数と横位置が揃った場合に表にします。合わないときは元の行を残します。
- **同じ列見出しの表の取り違え** → 定義ファイルの識別語に当たる表が 0 個または 2 個以上なら処理を止めます。
- **記入欄と字間の区別** → 単位の前にある広い記入欄に印を付け、数字や単位を分断する狭い字間だけを詰めます。

## 制約・これから

文字の層がないスキャン画像だけの PDF は対象外です。条見出しや段組の形式によっては、分割後の確認が必要です。サンプルはすべて架空で、実在の規程での動作は未検証です。回答を作る AI との連携も未検証です。
