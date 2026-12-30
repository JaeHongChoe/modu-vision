import { gpu } from '../../messages.line';
import { admin } from '../../messages.admin';
import { ApiError } from '../types';
import { exchange as M } from '../../messages.site';
import type { Operations } from '../generated';
import type { ExchangeApi, LabelImportOptions, LabelPreview, LabelSource } from '../exchange';
import type { SiteApi } from '../site';
import type { GPUInventory, GPUSettings } from '../gpu';
import type {
  AllowedFolder,
  FolderRegistry,
  HomeSummary,
  RegisteredFolder,
  ServerQueue,
  QueueReleaseResult,
} from '../generated';
import { labelUploadFiles } from '../../domain/exchange';
import { relativePathOf } from '../../domain/uploadPlan';
import type { Http } from './client';
import { createHttpLifecycle } from './lifecycleHttp';
import { createHttpLine } from './lineHttp';
import type { InspectionChoice } from '../inspection';
import { createHttpReading } from './readingHttp';
import { createHttpFolders } from './foldersHttp';
import { createHttpSynthetic } from './syntheticHttp';
import { createHttpEnhancement } from './enhancementHttp';
import { createHttpAlertMail } from './alertMailHttp';
import { createHttpSetup } from './setupHttp';
import { createHttpRegion } from './regionHttp';

type OpBody<K extends keyof Operations> = Operations[K] extends { body: infer B } ? B : never;
type ImportBody = OpBody<'POST /api/v2/projects/{project_id}/label-imports/folder'>;

interface ServerImportJob {
  id: string;
  state: string;
  stage?: string;
  import?: {
    added: number;
    skipped: { name: string; reason: string }[];
    recordedDefects?: number;
  };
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
  const usable = labelUploadFiles(files);
  for (const f of usable) form.append('files', f, f.name);
  for (const f of usable) form.append('relativePaths', relativePathOf(f));
  return form;
}

function body(options: LabelImportOptions, extra: Partial<ImportBody> = {}): ImportBody {
  return {
    format: options.format,
    expectedNormalLabel: options.expectedNormalLabel,
    reviewed: options.reviewed,
    ...(options.reviewEmpty ? { reviewEmpty: true } : {}),
    ...(options.duplicatePolicy ? { duplicatePolicy: options.duplicatePolicy } : {}),
    ...(options.replaceExisting ? { replaceExisting: true } : {}),
    ...(options.replaceExisting && options.replaceConfirmed ? { replaceConfirmed: true } : {}),
    ...(options.leaveOutFaulty ? { leaveOutFaulty: true } : {}),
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
        body: JSON.stringify(
          body(options, {
            ...extra,
            folder: source.folder,
            ...(source.folderMark ? { folderMark: source.folderMark } : {}),
          }),
        ),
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
    async labelFolders(projectId) {
      type Folders = Awaited<ReturnType<ExchangeApi['labelFolders']>>;
      const url = `${base(projectId)}/label-imports/folders`;
      return (await http.get<{ items: Folders }>(url)).items;
    },
    async importLabels(projectId, source, options, previewToken, onJob, signal) {
      // 먼저 작업 번호를 받아 두어야 보내는 도중에도 취소를 요청할 수 있다.
      const { id } = await http.post<{ id: string }>(`${base(projectId)}/imports/reserve`);
      const jobPath = `${base(projectId)}/jobs/${encodeURIComponent(id)}`;
      if (signal?.aborted) {
        // 작업 번호를 받기 전에 취소했다. 번호만 반납하고 적용 요청은 보내지 않는다.
        await http.post(`${jobPath}/cancel`).catch(() => undefined);
        throw new ApiError('import_cancelled', M.cancelled);
      }
      onJob(id);
      const unknown = () => new ApiError('label_import_unknown', M.importUnknown);
      let job: ServerImportJob | null = null;
      try {
        // 서버는 임시 보관한 원본을 사용하고 등록 폴더의 자료는 그 자리에서 다시 읽는다.
        const response =
          source.kind === 'upload'
            ? await http.json<ImportResponse>(`${base(projectId)}/label-imports/apply`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ ...body(options), previewToken, jobId: id }),
                ...(signal ? { signal } : {}),
              })
            : await send(projectId, source, options, { previewToken, jobId: id }, signal);
        job = response.job;
      } catch (error) {
        if (error instanceof ApiError && error.code === 'folder_changed') {
          await http.post(`${jobPath}/cancel`).catch(() => undefined);
          throw error;
        }
        // 응답이 끊겨도 등록은 끝났을 수 있다. 다시 등록하지 않고 같은 작업 번호로 결과를 조회한다.
        if (
          error instanceof ApiError &&
          !['unreachable', 'aborted'].includes(error.code) &&
          !/^http-5/.test(error.code)
        )
          throw error;
      }
      for (let i = 0; i < 300; i++) {
        if (job) {
          if (job.id !== id) throw unknown();
          if (job.state === 'stopped') throw new ApiError('import_cancelled', M.cancelled);
          if (job.state === 'done' || job.state === 'failed') {
            if (job.state === 'done' && !job.import) throw unknown();
            return {
              state: job.state,
              added: job.import?.added ?? 0,
              skipped: job.import?.skipped ?? [],
              ...(job.import?.recordedDefects
                ? { recordedDefects: job.import.recordedDefects }
                : {}),
            };
          }
          if (job.stage === 'waiting' && i >= 4) throw unknown();
          await sleep(300);
        }
        job = await http.get<ServerImportJob>(jobPath).catch(() => {
          throw unknown();
        });
      }
      throw unknown();
    },
    async cancelLabelImport(projectId, jobId) {
      await http.post(`${base(projectId)}/jobs/${encodeURIComponent(jobId)}/cancel`);
    },
    async exportLabels(projectId, format, omitWorkerNames) {
      const { blob, headers } = await http.blobWithHeaders(
        `${base(projectId)}/label-exports/${format}` +
          (omitWorkerNames ? '?omitWorkerNames=true' : ''),
      );
      const leftOut = Number(headers.get('X-Photos-Left-Out') ?? 0);
      return { blob, filename: `labels-${format}.zip`, ...(leftOut > 0 ? { leftOut } : {}) };
    },
  };
}

// 등록 해제나 우선 작업 접수로 쪽 경계가 움직이면 중복 없이 누락될 수도 있다.
// 전체 목록의 변경 번호가 같을 때만 합치고, 변경이 겹치면 한 번만 처음부터 읽는다.
async function orderedList<T extends { items: { id: string }[]; orderRevision: string }>(
  http: Http,
  path: string,
  conflict: () => ApiError,
): Promise<T> {
  for (let attempt = 0; attempt < 2; attempt++) {
    const seen = new Set<string>();
    let result: T | undefined;
    for (let offset = 0; ; offset += 100) {
      const page = await http.get<T>(path + (offset ? '?offset=' + offset : ''));
      if (!result) result = { ...page, items: [] };
      else if (!result.orderRevision || result.orderRevision !== page.orderRevision) break;
      for (const row of page.items) seen.add(row.id);
      if (seen.size !== result.items.length + page.items.length) break;
      result.items.push(...page.items);
      if (page.items.length < 100) return result;
    }
  }
  throw conflict();
}

export function createHttpSite(
  http: Http,
  resolveModel: (projectId: string, expected?: InspectionChoice) => Promise<string>,
): SiteApi {
  return {
    ...createHttpExchange(http),
    ...createHttpLifecycle(http),
    ...createHttpLine(http, resolveModel),
    ...createHttpReading(http),
    ...createHttpFolders(http),
    ...createHttpSynthetic(http),
    ...createHttpEnhancement(http),
    ...createHttpAlertMail(http),
    ...createHttpSetup(http),
    ...createHttpRegion(http),
    getGpus: () => http.get<GPUInventory>('/server/gpus'),
    async getServerQueue() {
      const { items, unconfirmedReservations } = await orderedList<ServerQueue>(
        http,
        '/server/queue',
        () => new ApiError('queue_changed', gpu.queueChanged),
      );
      return { items, unconfirmedReservations: unconfirmedReservations ?? [] };
    },
    releaseReservation: (item, reason) =>
      http.post<QueueReleaseResult>(
        base(item.projectId) +
          '/queue/reservations/' +
          encodeURIComponent(item.jobId) +
          '/confirm-release',
        { reason, revision: item.revision, confirm: true },
      ),
    setGpuSettings: (settings, previous) =>
      http.json<GPUSettings>('/server/gpus/settings', {
        method: 'PUT',
        headers: {
          'Content-Type': 'application/json',
          ...(previous && {
            'X-Modu-Gpu-Previous': JSON.stringify([
              previous.allowedGpuIndices,
              previous.maxConcurrentJobs,
            ]),
          }),
        },
        body: JSON.stringify(settings),
      }),
    listServerFolders: () =>
      orderedList<FolderRegistry>(
        http,
        '/server/inspection-folders',
        () => new ApiError('folder_list_changed', admin.folders.listChanged),
      ),
    addServerFolder: (body) =>
      http.json<RegisteredFolder>('/server/inspection-folders', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: body.name,
          input: body.input,
          output: body.output ?? null,
          outputName: body.outputName,
        }),
      }),
    renameServerFolder: (id, name, outputName, revision) =>
      http.json<RegisteredFolder>(`/server/inspection-folders/${encodeURIComponent(id)}`, {
        method: 'PATCH',
        headers: {
          'Content-Type': 'application/json',
          ...(revision != null && { 'X-Modu-Folder-Revision': revision }),
        },
        body: JSON.stringify({ name, outputName }),
      }),
    confirmServerFolder: (id, revision, directory) =>
      http.json<RegisteredFolder>(
        `/server/inspection-folders/${encodeURIComponent(id)}/confirm-output` +
          (directory === undefined ? '' : `?expectedDirectory=${encodeURIComponent(directory)}`),
        {
          method: 'POST',
          headers: { ...(revision != null && { 'X-Modu-Folder-Revision': revision }) },
        },
      ),
    addAllowedFolder: (body) =>
      http.json<AllowedFolder>('/server/inspection-folders/roots', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }),
    async removeAllowedFolder(id) {
      await http.deleteEmpty(`/server/inspection-folders/roots/${encodeURIComponent(id)}`, {});
    },
    async removeServerFolder(id, revision) {
      await http.deleteEmpty(
        `/server/inspection-folders/${encodeURIComponent(id)}`,
        revision != null ? { 'X-Modu-Folder-Revision': revision } : {},
      );
    },
    async releaseServerFolder(id, body, revision) {
      await http.postEmpty(
        `/server/inspection-folders/${encodeURIComponent(id)}/release`,
        body,
        revision != null ? { 'X-Modu-Folder-Revision': revision } : {},
      );
    },
    async getHome(signal) {
      // 라인 결정의 알림은 저장된 라인 사진을 연다 (GET /projects/{id}/line-decisions/{lineDecisionId}/photo).
      // 쪽을 읽는 사이에 멈춘 프로젝트가 다시 시작하면 뒤의 프로젝트가 한 자리씩 밀려 다음 쪽에 또 온다. 한 번씩만 모은다.
      const projects = new Map<string, HomeSummary['items'][number]>();
      const uncounted = new Map<string, NonNullable<HomeSummary['uncounted']>[number]>();
      let storageWarning: HomeSummary['storageWarning'] = null;
      let trainingDevice: HomeSummary['trainingDevice'] = null;
      // 멈춘 프로젝트의 알림은 그 프로젝트를 지나간 쪽부터 뒤의 모든 쪽에 오고, 읽을 수 없는 검사의 알림은 그 프로젝트가
      // 있는 쪽에만 온다. 모든 쪽의 알림을 한 번씩만 모은다. 번호와 이름을 알 수 없는 알림도 `noticeKey`는 프로젝트마다 하나다.
      const stopped = new Map<string, NonNullable<HomeSummary['stoppedProjects']>[number]>();
      for await (const page of http.pages<HomeSummary>(
        '/home',
        // 세지 못한 프로젝트도 이 쪽의 자리를 차지한다. 빼고 세면 다음 쪽을 읽지 않는다.
        (p) => p.places ?? p.items.length + (p.uncounted?.length ?? 0),
        500,
        signal,
        500, // 앞쪽 프로젝트의 열람 권한을 다음 쪽에서 모두 다시 확인하는 비용을 줄인다.
      )) {
        // 앞에 프로젝트가 추가되면 같은 프로젝트가 다음 쪽에도 온다. 뒤에 읽은 상태로 바꾼다.
        for (const item of page.items) {
          uncounted.delete(item.projectId);
          projects.set(item.projectId, item);
        }
        // 같은 쪽 안에서는 순서를 알 수 없으므로 미집계를 우선한다.
        for (const project of page.uncounted ?? []) {
          projects.delete(project.projectId);
          uncounted.set(project.projectId, project);
        }
        storageWarning ??= page.storageWarning;
        trainingDevice ??= page.trainingDevice;
        for (const notice of page.stoppedProjects ?? []) stopped.set(notice.noticeKey, notice);
      }
      const items = [...projects.values()].map((item) => {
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
      return {
        items,
        trainingDevice: trainingDevice ?? null,
        storageWarning: storageWarning ?? null,
        ...(uncounted.size > 0 && { uncounted: [...uncounted.values()] }),
        ...(stopped.size > 0 && { stoppedProjects: [...stopped.values()] }),
      };
    },
  };
}
