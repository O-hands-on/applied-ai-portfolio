import { constants } from 'node:fs';
import { open, readdir, readFile, realpath, stat } from 'node:fs/promises';
import path from 'node:path';
import { createInterface } from 'node:readline';

const extensions = new Set([
  '.txt', '.md', '.csv', '.json', '.py', '.js', '.mjs', '.cjs', '.ts', '.tsx', '.jsx',
  '.html', '.css', '.sh', '.sql', '.c', '.h', '.cpp', '.cs', '.java', '.go', '.rs', '.rb', '.php',
]);
const maxSearchBytes = 256 * 1024;
const escapeRegex = value => value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const slash = value => value.split(path.sep).join('/');
const wildcards = new Map([['**/', '(?:.*/)?'], ['**', '.*'], ['*', '[^/]*'], ['?', '[^/]']]);

class DocumentError extends Error {}

function configPath(env, name) {
  if (!env[name]) throw new Error(`環境変数 ${name} を設定してください`);
  return path.resolve(env[name]);
}

async function loadList(env, name) {
  try {
    const file = await realpath(configPath(env, name));
    if (!(await stat(file)).isFile()) throw new Error();
    const text = await readFile(file, 'utf8');
    return { file, entries: text.split(/\r?\n/u).map(line => line.trim()).filter(Boolean) };
  } catch {
    throw new Error(`環境変数 ${name} に読み取れるリストファイルを指定してください`);
  }
}

export async function loadDocuments(env) {
  let root;
  try {
    root = await realpath(configPath(env, 'DOCS_ROOT'));
    if (!(await stat(root)).isDirectory()) throw new Error();
  } catch {
    throw new Error('環境変数 DOCS_ROOT に配信先のフォルダを指定してください');
  }
  const [exclude, redact] = await Promise.all([
    loadList(env, 'DOCS_EXCLUDE_FILE'),
    loadList(env, 'DOCS_REDACT_FILE'),
  ]);
  const configFiles = new Set([exclude.file, redact.file]);
  const patterns = exclude.entries.map(glob => ({
    fullPath: glob.includes('/'),
    // **/ には途中のフォルダがない場合も含める。
    pattern: new RegExp(
      `^${glob.split(/(\*\*\/|\*\*|\*|\?)/u).map(part => wildcards.get(part) ?? escapeRegex(part)).join('')}$`,
      'isu',
    ),
  }));
  const sensitive = redact.entries.length
    ? new RegExp(redact.entries.sort((a, b) => b.length - a.length).map(escapeRegex).join('|'), 'giu')
    : null;
  const mask = text => sensitive ? text.replace(sensitive, '***') : text;

  function excluded(relative) {
    const parts = slash(relative).split('/');
    return parts.some((name, index) => patterns.some(({ fullPath, pattern }) => pattern.test(
      fullPath ? parts.slice(0, index + 1).join('/') : name,
    )));
  }

  async function resolveFile(relative) {
    if (typeof relative !== 'string' || !relative || /[\\\0]/u.test(relative)
        || /^[a-z]:/iu.test(relative) || path.isAbsolute(relative)
        || relative.split('/').some(part => !part || part === '.' || part === '..')
        || excluded(relative) || !extensions.has(path.extname(relative).toLowerCase())) {
      throw new DocumentError('文書を参照できません');
    }
    try {
      const resolved = await realpath(path.join(root, relative));
      const resolvedRelative = path.relative(root, resolved);
      if (!resolvedRelative || resolvedRelative === '..' || resolvedRelative.startsWith(`..${path.sep}`)
          || path.isAbsolute(resolvedRelative) || configFiles.has(resolved) || excluded(resolvedRelative)
          || !extensions.has(path.extname(resolvedRelative).toLowerCase())) {
        throw new Error();
      }
      return resolved;
    } catch {
      throw new DocumentError('文書を参照できません');
    }
  }

  async function openFile(relative) {
    const resolved = await resolveFile(relative);
    try {
      // 解決済みの末尾がリンクに置き換わった場合も、そのリンクを開かない。
      const file = await open(resolved, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
      try {
        const info = await file.stat();
        if (!info.isFile()) throw new Error();
        // 開いた後にパスを再検査し、配信対象と同じファイルを指すことを確かめる。
        const verified = await stat(await resolveFile(relative));
        if (info.dev !== verified.dev || info.ino !== verified.ino) throw new Error();
        return { file, size: info.size };
      } catch (error) {
        await file.close();
        throw error;
      }
    } catch {
      throw new DocumentError('文書を参照できません');
    }
  }

  async function* walk(directory = '', expired = () => false) {
    if (expired()) return;
    let entries;
    try {
      const folder = path.join(root, directory);
      if (await realpath(folder) !== folder) return;
      entries = await readdir(folder, { withFileTypes: true });
      if (await realpath(folder) !== folder) return;
    } catch (error) {
      if (directory) return;
      throw error;
    }
    entries.sort((a, b) => a.name < b.name ? -1 : Number(a.name > b.name));
    for (const entry of entries) {
      if (expired()) return;
      const relative = directory ? `${directory}/${entry.name}` : entry.name;
      if (excluded(relative)) continue;
      if (entry.isDirectory()) {
        yield* walk(relative, expired);
      } else if (entry.isFile() || entry.isSymbolicLink()) {
        try {
          const resolved = await resolveFile(relative);
          if (entry.isFile() || (await stat(resolved)).isFile()) yield relative;
        } catch (error) {
          if (!(error instanceof DocumentError) && error.code !== 'ENOENT') throw error;
        }
      }
    }
  }

  async function listFiles({ offset, limit }) {
    const files = [];
    let skipped = 0;
    for await (const relative of walk()) {
      if (skipped < offset) {
        skipped++;
      } else {
        if (files.length === limit) return { files, nextOffset: offset + files.length };
        files.push(mask(relative));
      }
    }
    return { files, nextOffset: null };
  }

  async function readDoc({ path: relative, startLine, limit }) {
    const { file } = await openFile(relative);
    const stream = file.createReadStream({ encoding: 'utf8', autoClose: false });
    const reader = createInterface({ input: stream, crlfDelay: Infinity });
    const lines = [];
    let number = 0;
    try {
      for await (const line of reader) {
        if (++number < startLine) continue;
        if (lines.length === limit) return { path: mask(relative), lines, nextLine: number };
        lines.push({ line: number, text: mask(line) });
      }
      return { path: mask(relative), lines, nextLine: null };
    } finally {
      reader.close();
      stream.destroy();
      await file.close();
    }
  }

  async function searchText(relative) {
    const { file, size } = await openFile(relative);
    try {
      if (size > maxSearchBytes) return null;
      // 読み込み中に追記されても、上限を超える文書を検索に使わない。
      const buffer = Buffer.allocUnsafe(maxSearchBytes + 1);
      let length = 0;
      while (length < buffer.length) {
        const { bytesRead } = await file.read(buffer, length, buffer.length - length, length);
        if (!bytesRead) break;
        length += bytesRead;
      }
      return length > maxSearchBytes ? null : buffer.toString('utf8', 0, length);
    } finally {
      await file.close();
    }
  }

  async function searchDocs({ query, limit, timeoutMs }) {
    const terms = query.trim().toLowerCase().split(/\s+/u);
    const deadline = performance.now() + timeoutMs;
    const expired = () => performance.now() >= deadline;
    const results = [];
    let timer;
    const cutoff = new Promise(resolve => {
      timer = setTimeout(() => resolve({ results: [...results], limited: false, timedOut: true }), timeoutMs);
    });
    try {
      return await Promise.race([scan(terms, limit, results, expired), cutoff]);
    } finally {
      clearTimeout(timer);
    }
  }

  async function scan(terms, limit, results, expired) {
    for await (const relative of walk('', expired)) {
      if (expired()) break;
      let text;
      try {
        text = await searchText(relative);
      } catch (error) {
        if (error instanceof DocumentError) continue;
        throw error;
      }
      if (expired()) break;
      if (text === null) continue;
      const displayedPath = mask(relative);
      const lines = mask(text).split(/\r\n|\n|\r/u);
      const excerpts = findMatch(terms, path.basename(displayedPath), lines, expired);
      if (excerpts === null || expired()) continue;
      if (results.length === limit) return { results, limited: true, timedOut: false };
      results.push({ path: displayedPath, excerpts });
    }
    return { results, limited: false, timedOut: expired() };
  }

  return { listFiles, readDoc, searchDocs };
}

function findMatch(terms, filename, lines, expired) {
  const lowerName = filename.toLowerCase();
  const remaining = new Set(terms.filter(term => !lowerName.includes(term)));
  const excerptLines = new Map();
  let matches = 0;
  for (let index = 0; index < lines.length && !expired(); index++) {
    const lower = lines[index].toLowerCase();
    const positions = terms.map(term => lower.indexOf(term));
    const hits = positions.filter(position => position >= 0);
    if (hits.length) {
      for (const [position, term] of terms.entries()) {
        if (positions[position] >= 0) remaining.delete(term);
      }
      if (matches++ < 3) {
        for (let nearby = Math.max(0, index - 1); nearby <= Math.min(lines.length - 1, index + 1); nearby++) {
          if (!excerptLines.has(nearby)) excerptLines.set(nearby, 0);
        }
        excerptLines.set(index, Math.max(0, Math.min(...hits) - 30));
      }
      if (remaining.size === 0 && matches >= 3) break;
    }
  }
  return remaining.size ? null : [...excerptLines].map(([index, start]) => ({
    line: index + 1,
    text: lines[index].slice(start, start + 300),
  }));
}
