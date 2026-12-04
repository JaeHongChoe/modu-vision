import { ApiError } from '../api/types';
import type {
  AssistantApi,
  AssistantSettings,
  EventsPage,
  RunState,
  RunSummary,
  ServerEvent,
  SettingsInput,
} from './types';

/**
 * 메모리 안의 가짜 도우미. 서버 없이 화면(패널·설정)을 보고 시험하기 위한 것으로, 정해 둔 장면을 시간 순서대로 흘린다.
 * 장면은 주소의 `?assistant=`로 고른다 (기본 journey). `fast`가 있으면 대기 시간을 거의 없앤다.
 * 사건의 모양은 backend/assistant/runtime.py 가 만드는 것과 같다.
 */

export type Scenario =
  | 'journey'
  | 'question'
  | 'approval'
  | 'rejected'
  | 'training'
  | 'budget'
  | 'provider-error'
  | 'session'
  | 'unconfigured'
  | 'files'
  | 'idle';

export interface FakeAssistantOptions {
  scenario: Scenario;
  fast: boolean;
  member: boolean;
}

const SCENARIOS: readonly string[] = [
  'journey',
  'question',
  'approval',
  'rejected',
  'training',
  'budget',
  'provider-error',
  'session',
  'unconfigured',
  'files',
  'idle',
];

export function parseFakeAssistantOptions(search: string): FakeAssistantOptions {
  const q = new URLSearchParams(search);
  const s = q.get('assistant') ?? 'journey';
  return {
    scenario: (SCENARIOS.includes(s) ? s : 'journey') as Scenario,
    fast: (q.get('fake') ?? '').split(',').includes('fast') || q.has('assistant-fast'),
    member: q.get('role') === 'member',
  };
}

const ALIAS = { good: 'label_3f9a1c20be71', bad: 'label_8d02e5a4c6f1' };
const op = (tool: string) => `${tool}_api_v2_${tool}_post`;
const call = (tool: string, usage: number, text: string): ServerEvent => ({
  type: 'call',
  text,
  operationId: op(tool),
  fields: [],
  usage,
});
const done = (tool: string, usage: number, result: Record<string, unknown>): ServerEvent => ({
  type: 'result',
  text: '',
  operationId: op(tool),
  result,
  usage,
  displayNames: { [ALIAS.good]: '양품', [ALIAS.bad]: '불량' },
});
/** 서버는 작업 확인(get_job)을 호출 사건 없이 진행 사건 한 줄로 보낸다 (progressId로 갱신). */
const progress = (usage: number, result: Record<string, unknown>): ServerEvent => ({
  type: 'progress',
  text: '작업 진행 상태',
  operationId: op('get_job'),
  progressId: String(result.id),
  result,
  usage,
});

interface Run {
  id: string;
  project: string | null;
  state: RunState;
  message: string;
  events: ServerEvent[];
  labels: Record<string, string>;
  wait: ((value: string | boolean | string[]) => void) | null;
  cancelled: boolean;
}

export function createFakeAssistant(options: Partial<FakeAssistantOptions> = {}): AssistantApi {
  const opts: FakeAssistantOptions = {
    scenario: 'journey',
    fast: false,
    member: false,
    ...options,
  };
  const runs: Run[] = [];
  let seq = 0;
  let settings: AssistantSettings = {
    model: 'gpt-4.1-mini',
    allow_filenames: false,
    steps: 24,
    tokens: 120000,
    seconds: 1800,
    configured: opts.scenario !== 'unconfigured',
    models: ['gpt-4.1-mini', 'gpt-4.1'],
  };
  const pause = (ms: number) =>
    new Promise<void>((r) => setTimeout(r, opts.fast ? Math.min(ms, 15) : ms));

  async function play(run: Run, scenario: Scenario) {
    const emit = (ev: ServerEvent, state?: RunState) => {
      if (run.cancelled) return;
      if (state) run.state = state;
      run.events.push(ev);
    };
    const ask = async (text: string) => {
      run.state = 'question';
      run.labels = { 양품: ALIAS.good, 불량: ALIAS.bad };
      emit({ type: 'question', text, requestId: `q${run.events.length}` }, 'question');
      const answer = (await new Promise<string | boolean | string[]>(
        (r) => (run.wait = r),
      )) as string;
      run.state = 'running';
      run.labels = {};
      emit({ type: 'answer', text: '사용자가 답변했습니다.', answer });
      return answer;
    };
    const approve = async (ev: ServerEvent) => {
      emit(
        { ...ev, type: 'approval', requestId: `a${run.events.length}`, digest: 'x' },
        'approval',
      );
      const ok = (await new Promise<string | boolean | string[]>((r) => (run.wait = r))) as boolean;
      run.state = 'running';
      emit({
        type: 'decision',
        text: ok ? '작업을 승인했습니다.' : '작업을 거절했습니다.',
      });
      return ok;
    };
    const requestFiles = async (purpose: 'import_photos' | 'predict') => {
      emit(
        {
          type: 'files',
          text: '사용할 사진을 첨부해 주세요.',
          requestId: `f${run.events.length}`,
          purpose,
        },
        'files',
      );
      const handles = (await new Promise<string | boolean | string[]>(
        (r) => (run.wait = r),
      )) as string[];
      run.state = 'running';
      emit({ type: 'attached', text: '사용자가 사진을 첨부했습니다.', count: handles.length });
      return handles;
    };
    const fail = (status: number | null) =>
      emit({ type: 'error', text: '요청을 수행할 수 없어 중단했습니다.', status }, 'failed');
    const stopped = () => run.cancelled;
    try {
      emit({ type: 'plan', text: '요청을 확인하고 필요한 작업을 순서대로 진행합니다.' });
      await pause(400);
      if (scenario === 'session') {
        emit(call('get_project', 120, '프로젝트 확인 작업을 요청했습니다.'));
        await pause(300);
        emit(
          done('get_project', 120, {
            photoCount: 51,
            modelCount: 0,
            labels: [ALIAS.good, ALIAS.bad],
          }),
        );
        await pause(400);
        return fail(401);
      }
      if (scenario === 'provider-error') {
        emit(call('list_projects', 80, '프로젝트 목록 작업을 요청했습니다.'));
        await pause(300);
        emit(done('list_projects', 80, { items: [{ id: 'a1b2c3d4' }] }));
        await pause(500);
        return fail(null);
      }
      if (scenario === 'budget') {
        for (const [tool, r] of [
          ['get_project', { photoCount: 51, modelCount: 0, labels: [ALIAS.good, ALIAS.bad] }],
          ['list_photos', { counts: { total: 51, unlabeled: 0, train: 36, val: 9, test: 6 } }],
        ] as const) {
          emit(call(tool, 800, ''));
          await pause(300);
          emit(done(tool, 1600, r));
          await pause(300);
        }
        emit({ type: 'final', text: '관리자가 설정한 실행 한도에 도달했습니다.' }, 'budget');
        return;
      }
      if (scenario === 'files') {
        emit(call('create_project', 300, '프로젝트 만들기 작업을 요청했습니다.'));
        await pause(300);
        run.project = 'a1b2c3d4';
        emit(done('create_project', 600, { id: run.project }));
        await requestFiles('import_photos');
        if (stopped()) return;
        emit(call('import_photos', 900, '사진 가져오기 작업을 요청했습니다.'));
        await pause(300);
        emit(done('import_photos', 1200, { id: 'j0000001', state: 'queued' }));
        for (const state of ['running', 'running', 'done']) {
          await pause(300);
          emit(progress(1200, { id: 'j0000001', state, stage: 'indexing' }));
        }
        emit(call('list_photos', 1500, '사진·이름표 확인 작업을 요청했습니다.'));
        await pause(300);
        emit(
          done('list_photos', 1800, {
            counts: { total: 51, unlabeled: 0, labels: { [ALIAS.good]: 30, [ALIAS.bad]: 21 } },
          }),
        );
        emit(
          {
            type: 'final',
            text: `사진 51장을 가져왔습니다. ${ALIAS.good} 30장, ${ALIAS.bad} 21장입니다.`,
            usage: 1900,
          },
          'done',
        );
        return;
      }
      if (scenario === 'journey' || scenario === 'question' || scenario === 'idle') {
        if (!run.project) {
          emit(call('create_project', 300, '프로젝트 만들기 작업을 요청했습니다.'));
          await pause(500);
          run.project = 'a1b2c3d4';
          emit(done('create_project', 600, { id: run.project }));
          await pause(300);
          emit(call('import_photos', 900, '사진 가져오기 작업을 요청했습니다.'));
          await pause(600);
          emit(done('import_photos', 1200, { id: 'j0000001', state: 'queued' }));
          for (const n of [0, 1]) {
            await pause(400);
            emit(
              progress(1200, { id: 'j0000001', state: n ? 'done' : 'running', stage: 'indexing' }),
            );
          }
        }
        emit(call('list_photos', 1500, '사진·이름표 확인 작업을 요청했습니다.'));
        await pause(400);
        emit(
          done('list_photos', 1800, {
            counts: {
              total: 51,
              unlabeled: 0,
              train: 36,
              val: 9,
              test: 6,
              labels: { [ALIAS.good]: 30, [ALIAS.bad]: 21 },
            },
          }),
        );
        await pause(400);
        if (scenario === 'idle') {
          emit(
            {
              type: 'final',
              text: '사진 51장과 이름표 2개를 확인했습니다. 학습할 수 있는 상태입니다.',
              usage: 1800,
            },
            'done',
          );
          return;
        }
        const normal = await ask('어떤 이름표가 정상(양품)입니까?');
        if (stopped()) return;
        if (scenario === 'question') {
          emit(
            { type: 'final', text: `정상 이름표를 '${normal}'(으)로 확인했습니다.`, usage: 2000 },
            'done',
          );
          return;
        }
        emit(call('patch_project', 2100, '프로젝트 설정 변경 작업을 요청했습니다.'));
        await pause(300);
        emit(done('patch_project', 2200, { normalLabel: ALIAS.good }));
        await pause(300);
        emit(call('start_training', 2300, '모델 학습 작업을 요청했습니다.'));
        await pause(400);
        emit(done('start_training', 2400, { id: 'j0000002', state: 'queued' }));
        for (let epoch = 0; epoch <= 5; epoch++) {
          await pause(500);
          emit(
            progress(2400, {
              id: 'j0000002',
              state: epoch === 5 ? 'done' : 'running',
              stage: epoch === 5 ? 'finishing' : 'training',
              epoch,
              epochs: 5,
              modelId: 'm0000001',
            }),
          );
          if (stopped()) return;
        }
        emit(call('model_results', 2600, '검사 결과 확인 작업을 요청했습니다.'));
        await pause(400);
        emit(
          done('model_results', 2700, {
            total: 9,
            correct: 8,
            usedForSelection: 1,
            mistakes: [{}],
          }),
        );
        emit(
          {
            type: 'final',
            text: '검증 사진 9장 중 8장을 맞혔습니다. 결과 화면에서 틀린 사진을 확인하십시오.',
            usage: 2900,
          },
          'done',
        );
        return;
      }
      if (scenario === 'training') {
        emit(call('start_training', 300, '모델 학습 작업을 요청했습니다.'));
        await pause(300);
        emit(done('start_training', 400, { id: 'j0000002', state: 'queued' }));
        for (let epoch = 0; epoch < 40; epoch++) {
          await pause(opts.fast ? 5 : 1000);
          emit(
            progress(400, {
              id: 'j0000002',
              state: 'running',
              stage: 'training',
              epoch: Math.min(epoch, 3),
              epochs: 10,
            }),
          );
          if (stopped()) return;
          if (opts.fast && epoch >= 6) break;
        }
        await new Promise<void>(() => undefined);
      }
      if (scenario === 'approval' || scenario === 'rejected') {
        emit(call('get_project', 100, '프로젝트 확인 작업을 요청했습니다.'));
        await pause(300);
        emit(
          done('get_project', 120, {
            photoCount: 51,
            modelCount: 1,
            labels: [ALIAS.good, ALIAS.bad],
          }),
        );
        const ok = await approve({
          type: 'approval',
          text: '선택 사진 삭제 작업을 승인하시겠습니까?',
          target: {
            project_id: run.project ?? 'a1b2c3d4',
            // 프로젝트가 있으면 그 프로젝트의 앞 사진 세 장 (샘플 데이터의 사진 번호 규칙)
            ids: run.project
              ? [1, 2, 3].map((n) => `${run.project}-p${n}`)
              : ['p_' + 'a'.repeat(32), 'p_' + 'b'.repeat(32), 'p_' + 'c'.repeat(32)],
          },
          projectPhotoCount: 51,
          projectModelCount: 1,
          recoverable: false,
        });
        if (!ok) return fail(403);
        emit(call('delete_photos', 300, '선택 사진 삭제 작업을 요청했습니다.'));
        await pause(400);
        emit(done('delete_photos', 400, {}));
        emit({ type: 'final', text: '사진 3장을 삭제했습니다.', usage: 500 }, 'done');
      }
    } catch {
      /* 장면이 중단되었다 */
    }
  }

  const find = (id: string) => {
    const run = runs.find((r) => r.id === id);
    if (!run) throw new ApiError('http-404', '현재 요청을 수행할 수 없습니다.');
    return run;
  };

  return {
    demoAdministrator: !opts.member,
    async listRuns(project) {
      return runs
        .filter((r) => !project || r.project === project)
        .map<RunSummary>((r) => ({ id: r.id, project: r.project, state: r.state }))
        .reverse();
    },
    async startRun({ message, project }) {
      if (opts.scenario === 'unconfigured')
        throw new ApiError('http-503', '관리자가 회사 API 키 연결을 설정해야 합니다.');
      const run: Run = {
        id: `run${(seq += 1).toString().padStart(4, '0')}`,
        project: project ?? null,
        state: 'running',
        message,
        events: [],
        labels: {},
        wait: null,
        cancelled: false,
      };
      runs.push(run);
      void play(run, opts.scenario);
      return { id: run.id };
    },
    async events(id, after): Promise<EventsPage> {
      const run = find(id);
      return {
        project: run.project,
        state: run.state,
        message: run.message,
        events: run.events.slice(after, after + 250),
        labelChoices: run.state === 'question' ? run.labels : {},
        cursor: Math.min(run.events.length, after + 250),
      };
    },
    async answer(id, _requestId, answer) {
      const run = find(id);
      run.wait?.(answer);
    },
    async approve(id, _requestId, approve) {
      const run = find(id);
      run.wait?.(approve);
    },
    async attachFiles(id, _requestId, handles) {
      const run = find(id);
      if (run.state !== 'files') throw new ApiError('http-409', '');
      run.wait?.(handles);
    },
    async status() {
      return settings.configured
        ? { configured: true, provider: 'openai' as const, model: settings.model }
        : { configured: false, provider: null, model: null };
    },
    async testConnection() {
      if (!settings.configured) throw new ApiError('http-503', '');
      return { provider: 'openai', model: settings.model, answer: '확인', tokens: 12 };
    },
    async usage() {
      const tokensOf = (r: Run) => Math.max(0, ...r.events.map((e) => e.usage ?? 0));
      const items = runs.map((r) => ({
        user: 'u-admin',
        project: r.project,
        runs: 1,
        tokens: tokensOf(r),
      }));
      const sum = <K extends 'user' | 'project'>(key: K) => {
        const out = new Map<string | null, { runs: number; tokens: number }>();
        for (const i of items) {
          const row = out.get(i[key]) ?? { runs: 0, tokens: 0 };
          row.runs += 1;
          row.tokens += i.tokens;
          out.set(i[key], row);
        }
        return [...out];
      };
      return {
        items,
        byUser: sum('user').map(([user, v]) => ({ user: user ?? '', ...v })),
        byProject: sum('project').map(([project, v]) => ({ project, ...v })),
      };
    },
    async cancel(id) {
      const run = find(id);
      run.cancelled = true;
      run.state = 'cancelled';
      run.events.push({
        type: 'final',
        text: '도우미 실행을 중단했습니다. 이미 접수한 작업은 작업 화면에서 확인하십시오.',
      });
    },
    async upload({ files, onProgress }) {
      const total = files.reduce((n, f) => n + f.file.size, 0) || 1;
      onProgress?.(total, total);
      return Array.from({ length: 32 }, () => Math.floor(Math.random() * 16).toString(16)).join('');
    },
    async getSettings() {
      return { ...settings };
    },
    async saveSettings(input: SettingsInput) {
      settings = {
        ...settings,
        model: input.model,
        allow_filenames: input.allow_filenames,
        steps: input.steps,
        tokens: input.tokens,
        seconds: input.seconds,
        configured: settings.configured || !!input.key,
      };
    },
  };
}
