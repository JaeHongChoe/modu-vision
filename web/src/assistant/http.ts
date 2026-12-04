import { Http, type ClientOptions } from '../api/http/client';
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

/** 서버의 /api/v2/assistant 에 연결하는 구현 (팀 서버 로그인 세션과 CSRF를 쓴다). */
export function createHttpAssistant(options: ClientOptions = {}): AssistantApi {
  const http = new Http(options);
  const base = '/assistant';
  return {
    async listRuns(project) {
      const path = `${base}/runs${project ? `?project=${encodeURIComponent(project)}` : ''}`;
      const runs: RunSummary[] = [];
      for await (const page of http.pages<RunSummary[]>(path, (rows) => rows.length)) {
        runs.push(...page);
      }
      return runs;
    },
    startRun: (input) =>
      http.post<{ id: string }>(`${base}/runs`, {
        message: input.message,
        ...(input.project ? { project: input.project } : {}),
        handles: input.handles,
      }),
    events: async (runId, after) => {
      const page = await http.get<Partial<EventsPage>>(
        `${base}/runs/${encodeURIComponent(runId)}/events?after=${after}`,
      );
      return {
        project: page.project ?? null,
        state: page.state ?? 'failed',
        message: page.message ?? '',
        events: page.events ?? [],
        labelChoices: page.labelChoices ?? {},
        cursor: page.cursor ?? after,
      };
    },
    answer: async (runId, requestId, answer) => {
      await http.post(`${base}/runs/${encodeURIComponent(runId)}/answer`, { requestId, answer });
    },
    approve: async (runId, requestId, approve) => {
      await http.post(`${base}/runs/${encodeURIComponent(runId)}/approval`, { requestId, approve });
    },
    attachFiles: async (runId, requestId, handles) => {
      await http.post(`${base}/runs/${encodeURIComponent(runId)}/files`, { requestId, handles });
    },
    status: () => http.get<AssistantStatus>(`${base}/status`),
    testConnection: () => http.post<ConnectionTestResult>(`${base}/settings/test`),
    async usage() {
      const items: AssistantUsage['items'] = [];
      const users = new Map<string, { user: string; runs: number; tokens: number }>();
      const projects = new Map<string | null, AssistantUsage['byProject'][number]>();
      for await (const page of http.pages<AssistantUsage>(`${base}/usage`, (p) => p.items.length)) {
        items.push(...page.items);
        for (const row of page.byUser) {
          const total = users.get(row.user);
          if (total) {
            total.runs += row.runs;
            total.tokens += row.tokens;
          } else users.set(row.user, { ...row });
        }
        for (const row of page.byProject) {
          const total = projects.get(row.project);
          if (total) {
            total.runs += row.runs;
            total.tokens += row.tokens;
          } else projects.set(row.project, { ...row });
        }
      }
      return { items, byUser: [...users.values()], byProject: [...projects.values()] };
    },
    cancel: async (runId) => {
      await http.post(`${base}/runs/${encodeURIComponent(runId)}/cancel`);
    },
    upload: async (input: UploadInput) => {
      const form = new FormData();
      if (input.purpose === 'predict') {
        const first = input.files[0];
        if (first) form.append('file', first.file, first.path.split('/').at(-1));
      } else {
        for (const f of input.files) form.append('files', f.file, f.path.split('/').at(-1));
        for (const f of input.files) form.append('relativePaths', f.path);
      }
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
    getSettings: () => http.get<AssistantSettings>(`${base}/settings`),
    saveSettings: async (input: SettingsInput) => {
      // 서버는 PUT 한 번에 설정 전체를 바꾼다. 키를 보내지 않으면 저장된 키를 그대로 둔다.
      await http.json(`${base}/settings`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          model: input.model,
          allow_filenames: input.allow_filenames,
          steps: input.steps,
          tokens: input.tokens,
          seconds: input.seconds,
          ...(input.key ? { key: input.key } : {}),
        }),
      });
    },
  };
}
