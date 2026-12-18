import { createInterface } from 'node:readline';
import { loadDocuments } from './documents.mjs';

const protocols = new Set(['2024-11-05', '2025-03-26', '2025-06-18', '2025-11-25']);
const pageSize = { type: 'integer', minimum: 1, maximum: 100, default: 20 };
const tools = [
  {
    name: 'listFiles', description: '配信対象のファイルを一覧表示する',
    inputSchema: {
      type: 'object', additionalProperties: false,
      properties: { offset: { type: 'integer', minimum: 0, default: 0 }, limit: pageSize },
    },
  },
  {
    name: 'searchDocs', description: 'ファイル名と本文を AND 検索し、一致行の前後を返す',
    inputSchema: {
      type: 'object', additionalProperties: false, required: ['query'],
      properties: {
        query: { type: 'string', minLength: 1, maxLength: 256 },
        limit: pageSize,
        timeoutMs: { type: 'integer', minimum: 10, maximum: 2000, default: 750 },
      },
    },
  },
  {
    name: 'readDoc', description: 'ルートからの相対パスで文書を指定し、行単位で読む',
    inputSchema: {
      type: 'object', additionalProperties: false, required: ['path'],
      properties: {
        path: { type: 'string', minLength: 1, maxLength: 4096 },
        startLine: { type: 'integer', minimum: 1, default: 1 },
        limit: pageSize,
      },
    },
  },
];

const isObject = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const validId = value => value === null || typeof value === 'string' || typeof value === 'number';
const errorResponse = (id, code, message) => ({ jsonrpc: '2.0', id, error: { code, message } });
const resultResponse = (id, result) => ({ jsonrpc: '2.0', id, result });

function validateArguments(input, schema) {
  if (!isObject(input) || Object.keys(input).some(key => !Object.hasOwn(schema.properties, key))) {
    throw new Error('引数の形式が正しくありません');
  }
  const args = {};
  for (const [name, rule] of Object.entries(schema.properties)) {
    const value = Object.hasOwn(input, name) ? input[name] : rule.default;
    if (rule.type === 'integer' && (!Number.isSafeInteger(value)
        || value < rule.minimum || value > (rule.maximum ?? Number.MAX_SAFE_INTEGER))) {
      throw new Error(`${name} に指定範囲の整数を入力してください`);
    }
    if (rule.type === 'string' && (typeof value !== 'string'
        || value.trim().length < rule.minLength || value.length > rule.maxLength)) {
      throw new Error(`${name} に空でない文字列を入力してください`);
    }
    args[name] = value;
  }
  return args;
}

async function callTool(params, documents, id) {
  if (!isObject(params) || typeof params.name !== 'string') {
    return errorResponse(id, -32602, 'ツール名を指定してください');
  }
  const tool = tools.find(item => item.name === params.name);
  if (!tool) return errorResponse(id, -32602, '指定されたツールはありません');
  let args;
  try {
    const input = Object.hasOwn(params, 'arguments') ? params.arguments : {};
    args = validateArguments(input, tool.inputSchema);
  } catch (error) {
    return errorResponse(id, -32602, error.message);
  }
  try {
    const result = await documents[tool.name](args);
    return resultResponse(id, { content: [{ type: 'text', text: JSON.stringify(result) }] });
  } catch {
    // システムの例外には配信外の絶対パスが含まれ得る。
    return resultResponse(id, {
      isError: true, content: [{ type: 'text', text: '文書を参照できません' }],
    });
  }
}

async function dispatch(message, documents) {
  if (!isObject(message) || message.jsonrpc !== '2.0' || typeof message.method !== 'string'
      || (Object.hasOwn(message, 'id') && !validId(message.id))) {
    return errorResponse(null, -32600, 'JSON-RPC の要求の形式が正しくありません');
  }
  // 通知は応答を返さない。初期化完了の通知に追加の処理は不要。
  if (!Object.hasOwn(message, 'id')) return undefined;
  const { id, method, params } = message;
  switch (method) {
    case 'initialize':
      if (!isObject(params) || typeof params.protocolVersion !== 'string') {
        return errorResponse(id, -32602, 'protocolVersion を指定してください');
      }
      return resultResponse(id, {
        protocolVersion: protocols.has(params.protocolVersion) ? params.protocolVersion : '2025-11-25',
        capabilities: { tools: {} },
        serverInfo: { name: 'docs-search-mcp', version: '1.0.0' },
      });
    case 'notifications/initialized':
    case 'ping':
      return resultResponse(id, {});
    case 'tools/list':
      return resultResponse(id, { tools });
    case 'tools/call':
      return callTool(params, documents, id);
    default:
      return errorResponse(id, -32601, '指定されたメソッドはありません');
  }
}

async function main() {
  const documents = await loadDocuments(process.env);
  const input = createInterface({ input: process.stdin, crlfDelay: Infinity });
  for await (const line of input) {
    let message;
    try {
      message = JSON.parse(line);
    } catch {
      process.stdout.write(JSON.stringify(errorResponse(null, -32700, 'JSON を解析できません')) + '\n');
      continue;
    }
    const response = await dispatch(message, documents);
    if (response !== undefined) process.stdout.write(JSON.stringify(response) + '\n');
  }
}

main().catch(error => {
  console.error(error.message);
  process.exitCode = 1;
});
