import { mkdir, writeFile } from 'node:fs/promises';
import path from 'node:path';

const output = process.argv[2];
if (!output || process.argv.length !== 3) {
  console.error('使い方: node make-samples.mjs samples');
  process.exit(1);
}

const documents = {
  '規程.md': '# 架空の利用規程\n共同作業室は利用票で予約する。\n利用後は備品を指定の棚に戻す。\n',
  '手順書.txt': '返却の手順\n利用票の番号を確認する。\n受付で備品の返却を記録する。\n',
  '議事録.md': '# 架空の打ち合わせ\n議題は備品の返却。\n架空取引先・月灯商会へ受付時刻を連絡する。\n次回は利用票を見直す。\n',
  '非公開-下書き.txt': '配信対象外の架空メモ。\n',
};
const root = path.join(output, 'documents');
await mkdir(root, { recursive: true });
await Promise.all([
  ...Object.entries(documents).map(([name, body]) => writeFile(path.join(root, name), body)),
  writeFile(path.join(output, 'exclude.txt'), '非公開-*\n'),
  writeFile(path.join(output, 'redact.txt'), '架空取引先・月灯商会\n'),
]);
