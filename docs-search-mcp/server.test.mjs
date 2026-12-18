import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { closeSync, openSync, readFileSync, writeFileSync } from 'node:fs';
import { mkdir, mkdtemp, rm, symlink, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { before, after, test } from 'node:test';
import { fileURLToPath } from 'node:url';

const server = fileURLToPath(new URL('./server.mjs', import.meta.url));
const samples = fileURLToPath(new URL('./make-samples.mjs', import.meta.url));
const request = (id, method, params) => ({ jsonrpc: '2.0', id, method, params });
const call = (id, name, args = {}) => request(id, 'tools/call', { name, arguments: args });
const data = response => JSON.parse(response.result.content[0].text);
let fixture;
let env;
let privateName;

before(async () => {
  fixture = await mkdtemp(path.join(tmpdir(), 'docs-search-'));
  const sampleRun = spawnSync(process.execPath, [samples, fixture], { encoding: 'utf8', timeout: 5000 });
  assert.equal(sampleRun.status, 0, sampleRun.stderr);
  const root = path.join(fixture, 'documents');
  env = {
    DOCS_ROOT: root,
    DOCS_EXCLUDE_FILE: path.join(fixture, 'exclude.txt'),
    DOCS_REDACT_FILE: path.join(fixture, 'redact.txt'),
  };
  privateName = '架空取引先・月灯商会';
  const nested = path.join(root, 'nested');
  const outside = path.join(fixture, 'outside');
  await Promise.all([mkdir(nested), mkdir(outside)]);
  await Promise.all([
    writeFile(path.join(outside, 'outside.txt'), '境界の外の文書'),
    writeFile(path.join(root, 'large.txt'), '先頭行\n' + 'あ'.repeat(100_000) + '\n大容量の検索用の語\n'),
    writeFile(path.join(root, '図面.pdf'), '対応する拡張子の外'),
    writeFile(path.join(root, `${privateName}.txt`), 'ファイル名にも伏せ字を適用する。'),
    writeFile(path.join(root, 'constructor'), 'パターンの確認用'),
    writeFile(path.join(nested, 'draft-1.md'), '除外対象の検索用の語'),
    writeFile(path.join(nested, 'visible.py'), '# 掲載対象のソース'),
    writeFile(env.DOCS_EXCLUDE_FILE, '非公開-*\n**/draft-?.md\nconstructor\n'),
  ]);
  await Promise.all([
    symlink(path.join(outside, 'outside.txt'), path.join(root, 'outside-file.txt')),
    symlink(outside, path.join(root, 'outside-dir'), 'dir'),
    symlink(path.join(root, '非公開-下書き.txt'), path.join(root, 'alias.txt')),
  ]);
});

after(async () => {
  if (fixture) await rm(fixture, { recursive: true, force: true });
});

function exchange(messages, overrides = {}) {
  const input = messages.map(message => typeof message === 'string' ? message : JSON.stringify(message));
  const paths = ['requests.jsonl', 'responses.jsonl', 'server.log'].map(name => path.join(fixture, name));
  writeFileSync(paths[0], input.join('\n') + '\n');
  const descriptors = paths.map((file, index) => openSync(file, index === 0 ? 'r' : 'w'));
  let run;
  try {
    // 標準入力と二つの出力をファイルに接続し、終了後も各ストリームを検査できるようにする。
    run = spawnSync(process.execPath, [server], {
      stdio: descriptors, env: { ...env, ...overrides }, timeout: 8000,
    });
  } finally {
    descriptors.forEach(descriptor => closeSync(descriptor));
  }
  assert.ifError(run.error);
  return { status: run.status, stdout: readFileSync(paths[1], 'utf8'), stderr: readFileSync(paths[2], 'utf8') };
}

function responses(...messages) {
  const run = exchange(messages);
  assert.equal(run.status, 0, run.stderr || String(run.error ?? ''));
  assert.equal(run.stderr, '');
  const replies = run.stdout.trim().split('\n').filter(Boolean).map(line => JSON.parse(line));
  assert.equal(replies.length, messages.filter(message => typeof message === 'string' || message.id !== undefined).length);
  return replies;
}

test('初期化・通知・ツール一覧・ping', () => {
  const [init, list, ping] = responses(
    request(1, 'initialize', { protocolVersion: '2025-06-18' }),
    { jsonrpc: '2.0', method: 'notifications/initialized' },
    request(2, 'tools/list'), request(3, 'ping'),
  );
  assert.equal(init.result.protocolVersion, '2025-06-18');
  assert.deepEqual(init.result.capabilities, { tools: {} });
  assert.deepEqual(list.result.tools.map(tool => tool.name), ['listFiles', 'searchDocs', 'readDoc']);
  assert.ok(list.result.tools.every(tool => tool.inputSchema.type === 'object'));
  assert.deepEqual(ping, { jsonrpc: '2.0', id: 3, result: {} });
});

test('一覧をページングし、除外対象と配信外のリンクを表示しない', () => {
  const [all, page1, page2, tail] = responses(
    call(1, 'listFiles', { limit: 100 }),
    call(2, 'listFiles', { limit: 2 }),
    call(3, 'listFiles', { offset: 2, limit: 2 }),
    call(4, 'listFiles', { offset: 100 }),
  ).map(data);
  assert.deepEqual(all.files, ['large.txt', 'nested/visible.py', '手順書.txt', '***.txt', '規程.md', '議事録.md']);
  assert.equal(all.nextOffset, null);
  assert.deepEqual(page1, { files: all.files.slice(0, 2), nextOffset: 2 });
  assert.deepEqual(page2, { files: all.files.slice(2, 4), nextOffset: 4 });
  assert.deepEqual(tail, { files: [], nextOffset: null });
});

test('検索はファイル名と複数行の本文にまたがる AND、前後行、件数制限を扱う', () => {
  const [found, acrossLines, shortPage, absent, filename, denied] = responses(
    call(1, 'searchDocs', { query: '議事録　受付' }),
    call(2, 'searchDocs', { query: '議題 見直す' }),
    call(3, 'searchDocs', { query: '利用票', limit: 1 }),
    call(4, 'searchDocs', { query: '議事録 見当たりません' }),
    call(5, 'searchDocs', { query: 'visible.py' }),
    call(6, 'searchDocs', { query: '除外対象の検索用の語' }),
  ).map(data);
  const [match] = found.results;
  assert.equal(match.path, '議事録.md');
  assert.deepEqual(match.excerpts.map(line => line.line), [2, 3, 4]);
  assert.equal(match.excerpts[1].text, '***へ受付時刻を連絡する。');
  assert.equal(acrossLines.results[0].path, '議事録.md');
  assert.equal(shortPage.results.length, 1);
  assert.equal(shortPage.limited, true);
  assert.deepEqual(absent.results, []);
  assert.equal(filename.results[0].path, 'nested/visible.py');
  assert.deepEqual(denied.results, []);
});

test('閲覧は行でページングし、大きい文書は検索から外す', () => {
  const [first, last, beyond, large, skipped, masked] = responses(
    call(1, 'readDoc', { path: '議事録.md', startLine: 2, limit: 2 }),
    call(2, 'readDoc', { path: '議事録.md', startLine: 4, limit: 2 }),
    call(3, 'readDoc', { path: '議事録.md', startLine: 50 }),
    call(4, 'readDoc', { path: 'large.txt', startLine: 3, limit: 1 }),
    call(5, 'searchDocs', { query: '大容量の検索用の語' }),
    call(6, 'searchDocs', { query: privateName }),
  ).map(data);
  assert.equal(first.nextLine, 4);
  assert.deepEqual(first.lines, [
    { line: 2, text: '議題は備品の返却。' }, { line: 3, text: '***へ受付時刻を連絡する。' },
  ]);
  assert.equal(last.nextLine, null);
  assert.deepEqual(last.lines, [{ line: 4, text: '次回は利用票を見直す。' }]);
  assert.deepEqual(beyond.lines, []);
  assert.deepEqual(large.lines, [{ line: 3, text: '大容量の検索用の語' }]);
  assert.deepEqual(skipped.results, []);
  assert.deepEqual(masked.results, []);
});

test('相対パスの逸脱、リンク、除外ファイル、非対応拡張子への閲覧を断る', () => {
  const paths = [
    '../outside/outside.txt', path.join(fixture, 'outside', 'outside.txt'),
    'outside-file.txt', 'outside-dir/outside.txt', 'alias.txt', '非公開-下書き.txt',
    'nested/draft-1.md', '図面.pdf', 'nested/../規程.md',
  ];
  for (const reply of responses(...paths.map((relative, id) => call(id, 'readDoc', { path: relative })))) {
    assert.equal(reply.result.isError, true);
    assert.equal(reply.result.content[0].text, '文書を参照できません');
  }
});

test('リストファイルは両方必須で、空のリストは使える', async () => {
  const missing = path.join(fixture, 'missing.txt');
  for (const name of ['DOCS_EXCLUDE_FILE', 'DOCS_REDACT_FILE']) {
    const run = exchange([request(1, 'ping')], { [name]: missing });
    assert.equal(run.status, 1, run.stderr);
    assert.equal(run.stdout, '');
    assert.match(run.stderr, new RegExp(name));
  }
  const empty = path.join(fixture, 'documents', 'empty.txt');
  await writeFile(empty, '');
  try {
    const run = exchange([call(1, 'listFiles'), call(2, 'readDoc', { path: 'empty.txt' })],
      { DOCS_EXCLUDE_FILE: empty, DOCS_REDACT_FILE: empty });
    assert.equal(run.status, 0, run.stderr);
    const [list, read] = run.stdout.trim().split('\n').map(line => JSON.parse(line));
    assert.ok(!data(list).files.includes('empty.txt'));
    assert.equal(read.result.isError, true);
  } finally {
    await rm(empty);
  }
});

test('壊れた JSON・不正な要求・未知のメソッド・引数にエラーを返す', () => {
  const replies = responses(
    '{"jsonrpc":"2.0",',
    { jsonrpc: '1.0', id: 1, method: 'ping' },
    request(2, 'unknown'),
    call(3, 'searchDocs', { query: '　' }),
    call(4, 'readDoc', { path: '議事録.md', startLine: 0 }),
    call(5, 'listFiles', { limit: 101 }),
    call(6, 'searchDocs', { query: '受付', timeoutMs: 2001 }),
    request(7, 'ping'),
  );
  assert.deepEqual(replies.slice(0, 7).map(reply => reply.error.code), [-32700, -32600, -32601,
    -32602, -32602, -32602, -32602]);
  assert.equal(replies[0].id, null);
  assert.deepEqual(replies[7].result, {});
});
