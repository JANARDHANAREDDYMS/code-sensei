import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import ts from 'typescript';

const source = readFileSync(new URL('../src/agents/AgentClient.ts', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText;
const { AgentClient } = await import('data:text/javascript;base64,' + Buffer.from(compiled).toString('base64'));

function fakeResponse(body, status = 200) { return { ok: status < 400, status, json: async () => body }; }

test('assessment requests use the identity token and MCP API configuration', async () => {
  let call;
  const api = new AgentClient('http://agent/', () => 'id-token', async (url, options) => {
    call = { url, options }; return fakeResponse({ assessmentId: 'assessment' });
  });
  await api.create(['Array'], ['easy'], 'Practice arrays', 2);
  assert.equal(call.url, 'http://agent/assessments');
  assert.equal(call.options.headers.Authorization, 'Bearer id-token');
  assert.deepEqual(JSON.parse(call.options.body), { topics: ['Array'], difficulties: ['easy'], goals: 'Practice arrays', numberOfQuestions: 2 });
});

test('hint retries preserve the request identifier and do not select a tier', async () => {
  const calls = [];
  const api = new AgentClient('http://agent', () => 'token', async (url, options) => {
    calls.push(JSON.parse(options.body)); return fakeResponse({ text: 'Think about neighbors', level: 1 });
  });
  for (let i = 0; i < 2; i++) await api.hint('assessment', 'question', 'help', 'same-request');
  assert.deepEqual(calls, [{ prompt: 'help', requestId: 'same-request' }, { prompt: 'help', requestId: 'same-request' }]);
  assert.ok(!('level' in calls[0]));
});

test('submission sends code and language then reads its authenticated result', async () => {
  const calls = [];
  const result = { passed: 2, total: 3, executionTime: .01, memoryKb: 100, status: 'fail' };
  const api = new AgentClient('http://agent', () => 'token', async (url, options) => {
    calls.push({ url, options });
    return options.method === 'POST' ? fakeResponse({ submissionId: 'submission' }) : fakeResponse({ status: 'complete', result, codeOutput: 'Test 1: passed' });
  });
  await api.submit('assessment', 'question', 'candidate code', 'python', 'request');
  const completed = await api.waitForResult('assessment', 'question', 'submission', new AbortController().signal);
  assert.equal(completed.result.passed, 2);
  assert.deepEqual(JSON.parse(calls[0].options.body), { code: 'candidate code', language: 'python', requestId: 'request' });
  assert.match(calls[1].url, /\/submissions\/submission$/);
  assert.equal(calls[1].options.headers.Authorization, 'Bearer token');
});

test('aborting execution polling stops requests', async () => {
  const controller = new AbortController(); controller.abort();
  const api = new AgentClient('http://agent', () => '', async () => { throw new Error('must not call'); });
  await assert.rejects(() => api.waitForResult('a', 'q', 's', controller.signal), { name: 'AbortError' });
});

test('API errors become visible messages', async () => {
  const api = new AgentClient('http://agent', () => '', async () => fakeResponse({ detail: 'State changed; retry the request' }, 409));
  await assert.rejects(() => api.next('assessment'), /State changed/);
});
