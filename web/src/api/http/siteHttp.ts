import { ApiError } from '../types';
import type { Operations } from '../generated';
import type {
  ExchangeApi,
  LabelImportOptions,
  LabelImportResult,
  LabelPreview,
  LabelSource,
} from '../exchange';
import type { SiteApi } from '../site';
import type { GPUInventory, GPUSettings } from '../gpu';
import type { FolderRegistry, HomeSummary, RegisteredFolder, ServerQueue } from '../generated';
import { relativePathOf } from '../../domain/uploadPlan';
import type { Http } from './client';
import { createHttpLifecycle } from './lifecycleHttp';
import { createHttpLine } from './lineHttp';
import { createHttpReading } from './readingHttp';
import { createHttpSynthetic } from './syntheticHttp';
import { createHttpEnhancement } from './enhancementHttp';

type OpBody<K extends keyof Operations> = Operations[K] extends { body: infer B } ? B : never;
type ImportBody = OpBody<'POST /api/v2/projects/{project_id}/label-imports/folder'>;

interface ServerImportJob {
  id: string;
  state: string;
  import?: { added: number; skipped: { name: string; reason: string }[] };
}

interface ImportResponse {
  preview: LabelPreview;
  job: ServerImportJob | null;
}

const base = (projectId: string) => `/projects/${encodeURIComponent(projectId)}`;
const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

/** 업로드할 파일: 숨김 파일을 빼고 상대 경로를 그대로 보낸다 (이름표 파일과 사진을 함께). */
function formOf(files: File[]): FormData {
  const form = new FormData();
  const usable = files.filter(
    (f) =>
      !relativePathOf(f)
        .split('/')
        .some((p) => p.startsWith('.')),
  );
  for (const f of usable) form.append('files', f, f.name);
  for (const f of usable) form.append('relativePaths', relativePathOf(f));
  return form;
}

function body(options: LabelImportOptions, extra: Partial<ImportBody> = {}): ImportBody {
  return {
    format: options.format,
    reviewed: options.reviewed,
    mapping: options.mapping,
    ...(options.firstCornerAtHead ? { firstCornerAtHead: true } : {}),
    ...extra,
  };
}

export function createHttpExchange(http: Http): ExchangeApi {
  async function send(
    projectId: string,
    source: LabelSource,
    options: LabelImportOptions,
    extra: Partial<ImportBody>,
    signal?: AbortSignal,
  ): Promise<ImportResponse> {
    if (source.kind === 'folder')
      return http.json<ImportResponse>(`${base(projectId)}/label-imports/folder`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body(options, { ...extra, folder: source.folder })),
        ...(signal ? { signal } : {}),
      });
    return http.postFormWithProgress<ImportResponse>(
      `${base(projectId)}/label-imports?options=${encodeURIComponent(JSON.stringify(body(options, extra)))}`,
      formOf(source.files),
      () => undefined,
      undefined,
      signal,
    );
  }

  return {
    async previewLabels(projectId, source, options, signal) {
      return (await send(projectId, source, options, {}, signal)).preview;
    },
    async importLabels(projectId, source, options, previewToken, onJob, signal) {
      // 먼저 작업 번호를 받아 두어야 보내는 도중에도 취소를 요청할 수 있다.
      const { id } = await http.post<{ id: string }>(`${base(projectId)}/imports/reserve`);
      onJob(id);
      // 업로드 미리보기는 서버가 올린 파일을 보관하므로(30분) 토큰만 보내 적용한다. 파일을 다시 올리지 않는다.
      // 등록 폴더는 올린 파일이 없으므로 같은 폴더를 다시 읽는다.
      const response =
        source.kind === 'upload'
          ? await http.json<ImportResponse>(`${base(projectId)}/label-imports/apply`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ ...body(options), previewToken, jobId: id }),
              ...(signal ? { signal } : {}),
            })
          : await send(projectId, source, options, { previewToken, jobId: id }, signal);
      let job = response.job;
      for (let i = 0; job && !['done', 'failed', 'stopped'].includes(job.state) && i < 300; i++) {
        await sleep(300);
        job = await http.get<ServerImportJob>(`${base(projectId)}/jobs/${encodeURIComponent(id)}`);
      }
      if (!job) throw new ApiError('import_none', '가져오기 결과를 받지 못했습니다.');
      return {
        state: job.state as LabelImportResult['state'],
        added: job.import?.added ?? 0,
        skipped: job.import?.skipped ?? [],
      };
    },
    async cancelLabelImport(projectId, jobId) {
      await http.post(`${base(projectId)}/jobs/${encodeURIComponent(jobId)}/cancel`);
    },
    async exportLabels(projectId, format) {
      const blob = await http.blob(`${base(projectId)}/label-exports/${format}`);
      return { blob, filename: `labels-${format}.zip` };
    },
  };
}

export function createHttpSite(
  http: Http,
  resolveModel: (projectId: string) => Promise<string>,
): SiteApi {
  return {
    ...createHttpExchange(http),
    ...createHttpLifecycle(http),
    ...createHttpLine(http, resolveModel),
    ...createHttpReading(http),
    ...createHttpSynthetic(http),
    ...createHttpEnhancement(http),
    getGpus: () => http.get<GPUInventory>('/server/gpus'),
    async getServerQueue() {
      return (await http.collection<ServerQueue>('/server/queue')).items;
    },
    setGpuSettings: (settings) =>
      http.json<GPUSettings>('/server/gpus/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(settings),
      }),
    listServerFolders: () => http.collection<FolderRegistry>('/server/inspection-folders'),
    addServerFolder: (body) =>
      http.json<RegisteredFolder>('/server/inspection-folders', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: body.name, input: body.input, output: body.output ?? null }),
      }),
    renameServerFolder: (id, name) =>
      http.json<RegisteredFolder>(`/server/inspection-folders/${encodeURIComponent(id)}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name }),
      }),
    async removeServerFolder(id) {
      await http.deleteEmpty(`/server/inspection-folders/${encodeURIComponent(id)}`);
    },
    async getHome() {
      // 라인 결정의 알림은 저장된 라인 사진을 연다 (GET /projects/{id}/line-decisions/{lineDecisionId}/photo).
      return (await http.collection<HomeSummary>('/home')).items.map((item) => {
        const n = item.latestFieldNotice as { lineDecisionId?: unknown } | null | undefined;
        return n && typeof n.lineDecisionId === 'string' && n.lineDecisionId
          ? {
              ...item,
              latestFieldNotice: {
                ...n,
                linePhotoUrl: http.url(
                  `/projects/${encodeURIComponent(item.projectId)}/line-decisions/${encodeURIComponent(n.lineDecisionId)}/photo`,
                ),
              },
            }
          : item;
      });
    },
  };
}
