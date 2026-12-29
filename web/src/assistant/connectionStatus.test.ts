import { expect, it } from 'vitest';
import { testConnection } from './connectionTest';
import { createFakeAssistant } from './fake';
import { createHttpAssistant } from './http';
import { providerKnown } from './ProviderNotice';

const state = { configured: true, provider: 'local' as const, model: 'vision' };
const revision = 'abcd'.repeat(16);
const header = 'X-Modu-Assistant-Connection';
const files = 'X-Modu-Assistant-Filenames';

it('모델 이름이 필요한 공급자와 개인 구독을 구분합니다', () => {
  expect(providerKnown(undefined)).toBe(false);
  expect(providerKnown({ ...state, provider: null })).toBe(false);
  expect(providerKnown({ ...state, model: '' })).toBe(false);
  expect(providerKnown({ ...state, provider: 'openai', model: ' ' })).toBe(false);
  expect(providerKnown({ ...state, provider: 'subscription', model: null })).toBe(true);
  expect(providerKnown({ ...state, configured: false })).toBe(false);
  expect(providerKnown(state)).toBe(true);
});

it.each([
  { [header]: '', [files]: 'allowed' },
  { [header]: 'x'.repeat(64), [files]: 'allowed' },
  { [header]: revision, [files]: 'unknown' },
  { [header]: revision, [files]: '' },
])('연결 또는 파일명 설정을 잃으면 전송처를 확정하지 않습니다', async (headers) => {
  const api = createHttpAssistant({
    fetch: async () => new Response(JSON.stringify(state), { headers }),
  });
  await expect(api.status()).rejects.toMatchObject({ code: 'invalid_assistant_status' });
});

it('새 요청에는 확인한 연결을 보내고 진행 중에는 처음의 연결을 읽습니다', async () => {
  const requests: unknown[] = [];
  const api = createHttpAssistant({
    fetch: async (url, init) => {
      if (init?.method === 'POST') {
        requests.push(JSON.parse(String(init.body)));
        return new Response(JSON.stringify({ id: 'test' }), { status: 202 });
      }
      if (String(url).includes('/events'))
        return new Response('{}', { headers: { [header]: 'a'.repeat(64) } });
      return new Response(JSON.stringify(state), {
        headers: { [header]: revision, [files]: 'allowed' },
      });
    },
  });
  const status = await api.status();
  expect(status).toEqual({ ...state, connection: revision, filenamesAllowed: true });
  const request = { message: '확인해 주십시오.', handles: [] };
  await expect(api.startRun(request)).rejects.toMatchObject({ code: 'http-412' });
  expect(requests).toEqual([]);
  const { id } = await api.startRun({ ...request, expectedConnection: status.connection });
  expect(requests).toEqual([{ ...request, expectedConnection: revision }]);
  expect((await api.events(id, 0)).connection).toBe('a'.repeat(64));
});

const settingsHeader = 'X-Modu-Assistant-Settings-Revision';

it('필수 설정을 읽지 못하면 사진 파일명 전송과 키 정보를 임의로 채우지 않습니다', async () => {
  const initial = await createFakeAssistant({ provider: 'local' }).getSettings();
  const view = {
    ...initial,
    allow_filenames: true,
    stored_key_status: 'missing',
    environment_key_status: 'missing',
    local_key_set: true,
    local_key_status: 'present',
  };
  const from = (source: unknown) =>
    createHttpAssistant({
      fetch: async () =>
        new Response(JSON.stringify(source), { headers: { [settingsHeader]: revision } }),
    });
  await expect(from(view).getSettings()).resolves.toEqual({ ...view, revision });
  for (const patch of [
    { allow_filenames: undefined },
    { allow_filenames: 1 },
    { local_key_set: undefined },
    { local_key_status: 'missing' },
    { stored_key_status: 'unknown' },
    { environment_key_status: null },
    { local_tools: 3 },
    { provider: 'subscription' },
    { local_model: null },
    { local_url: undefined },
    { local_ca: 7 },
    { local_networks: null },
    { local_networks: [''] },
    { models: [] },
    { models: ['other'] },
    { seconds: 0 },
    { tokens: '10' },
    { steps: 0.5 },
    { configured: null },
    { provider: 'openai', configured: true },
    { local_key_status: 'invalid', configured: true },
  ]) {
    await expect(from({ ...view, ...patch }).getSettings()).rejects.toMatchObject({
      code: 'invalid_assistant_settings',
    });
  }
});

it('연결 시험의 공급자와 모델, 표시할 답변과 목록을 대조합니다', async () => {
  const api = createFakeAssistant({ provider: 'local' });
  const settings = await api.getSettings();
  const result = await api.testConnection();
  for (const patch of [
    { model: 'other' },
    { provider: 'openai', toolCalling: null, models: null },
    { answer: ' ' },
    { answer: '\u200b' },
    { toolCalling: 'no' },
    { toolCalling: null },
    { models: ['ok', null] },
    { models: 42 },
    { modelsTotal: 60 },
    { tokensEstimated: 'yes' },
    { models: Array.from({ length: 51 }, (_, i) => String(i)) },
    { models: Array.from({ length: 50 }, (_, i) => String(i)), modelsTotal: 50 },
    { models: Array.from({ length: 50 }, (_, i) => String(i)), modelsTotal: 60.5 },
  ]) {
    const transport = createHttpAssistant({
      fetch: async () =>
        new Response(JSON.stringify({ ...result, ...patch }), {
          headers: { [settingsHeader]: revision },
        }),
    });
    expect(await testConnection(transport, revision, settings)).toEqual({ kind: 'unconfirmed' });
  }
  for (const models of [null, [], ['a', 'b']]) {
    const transport = createHttpAssistant({
      fetch: async () =>
        new Response(JSON.stringify({ ...result, models }), {
          headers: { [settingsHeader]: revision },
        }),
    });
    expect(await testConnection(transport, revision, settings)).toMatchObject({
      kind: 'ok',
      models,
    });
  }
});

it('승인 대기 중인 요청에서 실행할 값이 빠지면 과거 기록과 구별한다', async () => {
  const card = { type: 'approval', tool: 'start_training', text: '학습 작업' };
  const writeValues = {
    tool: 'start_training',
    count: 1,
    rows: [{ path: 'body.speed', label: '학습 방식', value: '빠르게' }],
  };
  for (const [state, values] of [
    ['approval', undefined],
    ['done', undefined],
    ['approval', writeValues],
  ] as const) {
    const api = createHttpAssistant({
      fetch: async () =>
        new Response(JSON.stringify({ state, events: [{ ...card, writeValues: values }] })),
    });
    const page = await api.events('r', 0);
    expect(page.events[0]?.writeValues).toEqual(
      state === 'approval' ? (values ?? null) : undefined,
    );
  }
});

it('첨부 목록은 같은 요청과 도구의 승인 대기에만 연결한다', async () => {
  const tool = 'import_photos';
  const card = { type: 'approval', requestId: 'r1', tool, text: '사진 가져오기' };
  const files = { requestId: 'r1', tool, count: 1, names: ['사진.png'] };
  for (const [state, pendingFiles, expected] of [
    ['approval', files, files],
    ['approval', { ...files, tool: 'inspect_uploaded' }, null],
    ['approval', { ...files, requestId: 'other' }, null],
    ['approval', undefined, null],
    ['done', files, undefined],
  ] as const) {
    const api = createHttpAssistant({
      fetch: async () => new Response(JSON.stringify({ state, events: [card], pendingFiles })),
    });
    const page = await api.events('r', 0);
    expect(page.events[0]?.pendingFiles).toEqual(expected);
    expect(page.pendingFiles).toBeUndefined();
  }
});

it('대기 중인 같은 요청과 프로젝트에만 전사를 붙이고 기록의 전사는 무시한다', async () => {
  const card = {
    type: 'approval',
    requestId: 'r',
    tool: 'accept',
    text: '전사 확정',
    pendingTranscript: { texts: ['이전 기록'] },
  };
  const draft = {
    requestId: 'r',
    projectId: 'project',
    modelId: 'm',
    photoId: 'p',
    revision: 2,
    texts: ['새 문자'],
    accepted: null,
  };
  for (const [state, pendingTranscript, expected] of [
    ['approval', draft, draft],
    ['approval', { ...draft, requestId: 's' }, null],
    ['approval', { ...draft, projectId: 'other' }, null],
    ['approval', undefined, null],
    ['done', draft, undefined],
  ] as const) {
    const api = createHttpAssistant({
      fetch: async () =>
        new Response(
          JSON.stringify({ state, project: 'project', events: [card], pendingTranscript }),
        ),
    });
    const page = await api.events('r', 0);
    expect(page.events[0]?.pendingTranscript).toEqual(expected);
    expect(page.pendingTranscript).toBeUndefined();
  }
});

it('도우미 설정에서 확인한 값으로만 저장하고 연결을 시험하고 키를 지웁니다', async () => {
  const seen: Array<[string | undefined, string | null]> = [];
  const view = await createFakeAssistant({ provider: 'local' }).getSettings();
  const api = createHttpAssistant({
    fetch: async (_url, init) => {
      seen.push([init?.method, new Headers(init?.headers).get(settingsHeader)]);
      expect(String(init?.body)).not.toContain('revision');
      return new Response(
        JSON.stringify(
          init?.method
            ? { ...state, answer: '확인', tokens: 2, toolCalling: true, models: ['vision'] }
            : view,
        ),
        {
          headers: { [settingsHeader]: String(seen.length).repeat(64) },
        },
      );
    },
  });
  const first = await api.getSettings();
  expect(first.revision).toBe('1'.repeat(64));
  const saved = await api.saveSettings(first);
  expect(saved).toBe('2'.repeat(64));
  const tested = await testConnection(api, saved || undefined);
  expect(tested).toMatchObject({ kind: 'ok', revision: '3'.repeat(64) });
  expect(await api.removeLocalKey(tested.kind === 'ok' ? tested.revision : undefined)).toBe(
    '4'.repeat(64),
  );
  expect(seen).toEqual([
    [undefined, null],
    ['PUT', '1'.repeat(64)],
    ['POST', '2'.repeat(64)],
    ['DELETE', '3'.repeat(64)],
  ]);
});

it('도우미 설정의 확인 값이 없으면 전송하지 않고 응답에서 누락되면 성공으로 보지 않습니다', async () => {
  let requests = 0;
  const api = createHttpAssistant({
    fetch: async () => {
      requests += 1;
      return new Response(JSON.stringify({ ...state, answer: '확인' }), {
        headers: { [header]: revision },
      });
    },
  });
  const before = await createFakeAssistant().getSettings();
  for (const value of [undefined, '', '잘못된 값']) {
    await expect(api.saveSettings({ ...before, revision: value })).rejects.toMatchObject({
      code: 'http-412',
    });
    await expect(api.removeLocalKey(value)).rejects.toMatchObject({ code: 'http-412' });
    await expect(api.testConnection(value)).rejects.toMatchObject({ code: 'http-412' });
  }
  expect(requests).toBe(0);
  const unknown = { code: 'invalid_assistant_settings' };
  await expect(api.getSettings()).rejects.toMatchObject(unknown);
  await expect(api.saveSettings({ ...before, revision })).rejects.toMatchObject(unknown);
  await expect(api.removeLocalKey(revision)).rejects.toMatchObject(unknown);
  await expect(api.testConnection(revision)).rejects.toMatchObject(unknown);
  expect(requests).toBe(4);
});

it('연결 시험 응답을 읽지 못한 경우 공급자의 응답을 단정하지 않습니다', async () => {
  for (const fetch of [
    async () => {
      throw new Error();
    },
    async () => new Response(''),
    async () => new Response('{}', { status: 504 }),
    async () => new Response('{"answer":"확인"}'),
  ]) {
    const api = createHttpAssistant({ fetch });
    expect(await testConnection(api, revision)).toEqual({ kind: 'unconfirmed' });
  }
});

it('도우미 설정이 시험 전에 바뀐 경우와 시험 중에 바뀐 경우를 구분합니다', async () => {
  for (const [status, kind] of [
    [412, 'outdated'],
    [409, 'changed'],
  ] as const) {
    const api = createHttpAssistant({ fetch: async () => new Response('{}', { status }) });
    expect(await testConnection(api, revision)).toEqual({ kind });
  }
});
