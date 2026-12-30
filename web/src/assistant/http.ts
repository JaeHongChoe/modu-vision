import type { AssistantApproval } from '../api/generated';
import { Http, type ClientOptions } from '../api/http/client';
import { ApiError } from '../api/types';
import { assistantLocal as L } from '../messages.assistantLocal';
import { singlePhoto } from './attachmentPlan';
import { readUsage } from './usage';
import { knownSettings } from './settingsState';
import type {
  AssistantApi,
  AssistantSettings,
  AssistantStatus,
  AssistantUsage,
  ConnectionTestResult,
  EventsPage,
  RunSummary,
  SettingsInput,
  UploadInput,
} from './types';

/** 목적지의 양식 그대로 임시 저장하므로, 서버가 재사용할 필드만 첨부한다. */
export function uploadForm(input: UploadInput) {
  const form = new FormData();
  const first = input.files[0];
  if (!first || (singlePhoto(input.purpose) && input.files.length !== 1))
    throw new ApiError('invalid_attachment', L.requestFiles.invalid);
  if (singlePhoto(input.purpose)) {
    form.append('file', first.file, first.path.split('/').at(-1));
  } else {
    for (const f of input.files) form.append('files', f.file, f.path.split('/').at(-1));
    if (input.purpose === 'import_photos' || input.purpose === 'import_labels')
      for (const f of input.files) form.append('relativePaths', f.path);
  }
  return form;
}

const settingsHeader = 'X-Modu-Assistant-Settings-Revision';

function reviewedSettings(revision?: string) {
  if (!revision || !/^[a-f0-9]{64}$/.test(revision))
    throw new ApiError('http-412', L.settingsChanged);
  return { [settingsHeader]: revision };
}

function settingsRevision(headers: Headers) {
  const revision = headers.get(settingsHeader);
  if (!revision || !/^[a-f0-9]{64}$/.test(revision))
    throw new ApiError('invalid_assistant_settings', L.settingsUnconfirmed);
  return revision;
}

function connection(headers: Headers) {
  const revision = headers.get('X-Modu-Assistant-Connection');
  return revision && /^[a-f0-9]{64}$/.test(revision) ? revision : undefined;
}

/** 서버의 /api/v2/assistant 에 연결하는 구현 (팀 서버 로그인 세션과 CSRF를 쓴다). */
export function createHttpAssistant(options: ClientOptions = {}): AssistantApi {
  const http = new Http(options);
  const base = '/assistant';
  return {
    async listRuns(project, page) {
      if (page) {
        const query = new URLSearchParams({
          previews: 'true',
          limit: String(page.limit),
          offset: String(page.offset),
        });
        if (project) query.set('project', project);
        return http.get<RunSummary[]>(`${base}/runs?${query.toString()}`);
      }
      const path = `${base}/runs${project ? `?project=${encodeURIComponent(project)}` : ''}`;
      const runs: RunSummary[] = [];
      for await (const page of http.pages<RunSummary[]>(path, (rows) => rows.length)) {
        runs.push(...page);
      }
      return runs;
    },
    startRun: async (input) => {
      if (!input.expectedConnection) throw new ApiError('http-412', L.providerChanged);
      return http.post<{ id: string }>(`${base}/runs`, {
        message: input.message,
        expectedConnection: input.expectedConnection,
        ...(input.project ? { project: input.project } : {}),
        handles: input.handles,
      });
    },
    events: async (runId, after) => {
      const { data: page, headers } = await http.jsonWithHeaders<Partial<EventsPage>>(
        `${base}/runs/${encodeURIComponent(runId)}/events?after=${after}`,
        { signal: AbortSignal.timeout(30_000) },
      );
      const events = page.events ?? [];
      // 전사 원문은 이 응답의 대기 요청에만 연결한다. 저장된 사건에 섞여 있으면 무시한다.
      for (const event of events) delete event.pendingTranscript;
      // 예전 기록은 계속 읽을 수 있다. 승인 대기 중인 실제 요청에 값 목록이 없으면 실행을 막는다.
      const pending = events.at(-1);
      if (page.state === 'approval' && pending?.type === 'approval') {
        if (pending.writeValues === undefined) pending.writeValues = null;
        if (pending.tool === 'accept') {
          const draft = page.pendingTranscript;
          pending.pendingTranscript =
            draft && draft.requestId === pending.requestId && draft.projectId === page.project
              ? draft
              : null;
        }
        if (pending.tool === 'import_photos' || pending.tool === 'inspect_uploaded') {
          const files = page.pendingFiles;
          pending.pendingFiles =
            files && files.requestId === pending.requestId && files.tool === pending.tool
              ? files
              : null;
        }
      }
      return {
        connection: connection(headers),
        project: page.project ?? null,
        state: page.state ?? 'failed',
        message: page.message ?? '',
        events,
        labelChoices: page.labelChoices ?? {},
        cursor: page.cursor ?? after,
      };
    },
    answer: async (runId, requestId, answer) => {
      await http.post(`${base}/runs/${encodeURIComponent(runId)}/answer`, { requestId, answer });
    },
    approve: async (runId, requestId, approve, visibleMs) => {
      const data = await http.json<AssistantApproval>(
        `${base}/runs/${encodeURIComponent(runId)}/approval`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ requestId, approve, visibleMs }),
          signal: AbortSignal.timeout(30_000),
        },
      );
      if (data?.accepted !== true) throw new ApiError('unconfirmed', '');
      if (approve && data.removal) return data.removal;
    },
    attachFiles: async (runId, requestId, handles) => {
      await http.post(`${base}/runs/${encodeURIComponent(runId)}/files`, { requestId, handles });
    },
    status: async () => {
      const { data, headers } = await http.getWithHeaders<AssistantStatus>(`${base}/status`);
      const current = connection(headers);
      const filenames = headers.get('X-Modu-Assistant-Filenames');
      if (
        data?.configured !== false &&
        (!current || (filenames !== 'allowed' && filenames !== 'redacted'))
      )
        throw new ApiError('invalid_assistant_status', L.providerUnknown);
      return { ...data, connection: current, filenamesAllowed: filenames === 'allowed' };
    },
    testConnection: async (revision) => {
      const { data, headers } = await http.jsonWithHeaders<ConnectionTestResult>(
        `${base}/settings/test`,
        {
          method: 'POST',
          headers: reviewedSettings(revision),
        },
      );
      return { ...data, revision: settingsRevision(headers) };
    },
    usage: () =>
      readUsage((offset) =>
        http.get<AssistantUsage>(`${base}/usage${offset ? '?offset=' + offset : ''}`),
      ),
    cancel: async (runId) => {
      await http.post(`${base}/runs/${encodeURIComponent(runId)}/cancel`);
    },
    upload: async (input: UploadInput) => {
      const form = uploadForm(input);
      const query = new URLSearchParams({ purpose: input.purpose });
      if (input.project) query.set('project', input.project);
      const res = await http.postFormWithProgress<{ handle: string }>(
        `${base}/uploads?${query.toString()}`,
        form,
        input.onProgress ?? (() => undefined),
        undefined,
        input.signal,
      );
      return res.handle;
    },
    getSettings: async () => {
      const { data, headers } = await http.getWithHeaders<AssistantSettings>(`${base}/settings`);
      if (!knownSettings(data))
        throw new ApiError('invalid_assistant_settings', L.settingsUnconfirmed);
      return { ...data, revision: settingsRevision(headers) };
    },
    saveSettings: async (input: SettingsInput) => {
      // 서버는 PUT 한 번에 설정 전체를 바꾼다. 키를 보내지 않으면 저장된 키를 그대로 둔다.
      const { headers } = await http.jsonWithHeaders(`${base}/settings`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json', ...reviewedSettings(input.revision) },
        body: JSON.stringify({
          model: input.model,
          allow_filenames: input.allow_filenames,
          steps: input.steps,
          tokens: input.tokens,
          seconds: input.seconds,
          provider: input.provider,
          local_url: input.local_url,
          local_model: input.local_model,
          local_ca: input.local_ca,
          ...(input.key ? { key: input.key } : {}),
          ...(input.local_key ? { local_key: input.local_key } : {}),
          ...(input.reuse_local_key ? { reuse_local_key: true } : {}),
        }),
      });
      return settingsRevision(headers);
    },
    removeLocalKey: async (revision) => {
      const { headers } = await http.jsonWithHeaders(`${base}/settings/key?provider=local`, {
        method: 'DELETE',
        headers: reviewedSettings(revision),
      });
      return settingsRevision(headers);
    },
  };
}
