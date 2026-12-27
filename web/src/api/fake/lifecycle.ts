import { ApiError } from '../types';
import { SAMPLE_INSPECTION_REPORT_HTML, SAMPLE_MODEL_REPORT_HTML } from './sampleReport';
import type { InspectionRun } from '../inspection';
import type {
  DiskReport,
  InspectionArchive,
  LifecycleApi,
  ReportJob,
  ReportsApi,
  Retention,
} from '../lifecycle';
import { errorReferences, friendlyMessage } from '../errors';

interface Deps {
  speedUp: number;
  /** 시험용: 서버 저장 공간이 거의 찼다 */
  diskFull: boolean;
  projectName(projectId: string): string;
  activeOf(projectId: string): string | null;
  hasModel(projectId: string, modelId: string): boolean;
  removeModel(projectId: string, modelId: string): void;
  runs(projectId: string): InspectionRun[];
  /** 보관·삭제 기록 (검사 목록의 보관 필터와 공유) */
  archives: Map<string, { at: string; deletedAt: string | null }>;
  /** 기존 사진 원본 옮기기 장면: running(기본) · partial(두 장 실패) · done */
  transferScene?: string;
  endingHolds?: boolean;
  holdsUnavailable?: boolean;
}

/** 첫 접근 뒤 서버가 기존 사진 원본을 보관 저장소로 옮기는 진행 (가짜: 초당 40장) */
const TRANSFER_TOTAL = 4800;
const TRANSFER_RATE = 40;

const GB = 1024 ** 3;
const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));
const fail = (code: string, details?: Record<string, unknown>) =>
  new ApiError(code, friendlyMessage(code, '', details), errorReferences(code, details));

export function createFakeLifecycle(deps: Deps): LifecycleApi & ReportsApi {
  const archives = deps.archives;
  const retention = new Map<string, Retention>();
  const transfers = new Map<string, number>();
  const reports = new Map<string, ReportJob & { started: number; failing: boolean }>();
  let seq = 0;
  const now = () => new Date().toISOString();
  const archiveView = (id: string): InspectionArchive => {
    const a = archives.get(id);
    return { id, archivedAt: a?.at ?? null, deletedAt: a?.deletedAt ?? null };
  };
  const disk = (scale: number): DiskReport => ({
    bytes: {
      photos: Math.round(4.2 * GB * scale),
      models: Math.round(2.6 * GB * scale),
      runs: Math.round(1.1 * GB * scale),
      caches: Math.round(0.4 * GB * scale),
      linePhotos: Math.round(3.1 * GB * scale),
    },
    totalBytes: 500 * GB,
    freeBytes: (deps.diskFull ? 8 : 312) * GB,
    minimumFreeBytes: 20 * GB,
  });
  const runOf = (projectId: string, id: string) => deps.runs(projectId).find((r) => r.id === id);

  return {
    async removalHolds(_project, run) {
      if (deps.holdsUnavailable) {
        await sleep(1000);
        return null;
      }
      if (deps.endingHolds) return { unidentified: 2, fileNames: 1, pictures: run ? 0 : 3 };
      return { unidentified: 0, fileNames: 0, pictures: 0 };
    },
    async deleteModel(projectId, modelId, cleanupOf) {
      if (cleanupOf !== undefined) throw fail('deletion_changed');
      await sleep(120 / deps.speedUp);
      if (!deps.hasModel(projectId, modelId)) throw fail('not_found');
      if (deps.activeOf(projectId) === modelId) throw fail('model_active');
      const referencing = deps
        .runs(projectId)
        .filter((r) => r.modelId === modelId && !archives.has(r.id))
        .map((r) => r.id);
      if (referencing.length)
        throw fail('model_inspection_reference', { inspectionIds: referencing });
      deps.removeModel(projectId, modelId);
      return { id: modelId, deletedAt: now() };
    },
    async getInspectionArchive(projectId, runId) {
      if (!runOf(projectId, runId)) throw fail('not_found');
      return archiveView(runId);
    },
    async archiveInspection(projectId, runId) {
      const run = runOf(projectId, runId);
      if (!run) throw fail('not_found');
      if (run.state === 'running' || run.state === 'accepted' || run.state === 'stopping')
        throw fail('inspection_active');
      if (!archives.has(runId)) archives.set(runId, { at: now(), deletedAt: null });
      return archiveView(runId);
    },
    async deleteInspection(projectId, runId, cleanupOf) {
      if (!runOf(projectId, runId)) throw fail('not_found');
      const a = archives.get(runId);
      if (!a) throw fail('inspection_not_archived');
      if (cleanupOf !== undefined && a.deletedAt !== cleanupOf) throw fail('deletion_changed');
      a.deletedAt = a.deletedAt ?? now();
      return archiveView(runId);
    },
    async getProjectDisk(projectId) {
      await sleep(80 / deps.speedUp);
      return disk(projectId.length % 3 === 0 ? 0.4 : 0.15);
    },
    async getServerDisk() {
      await sleep(80 / deps.speedUp);
      return { ...disk(1), backup: { finishedAt: null, schedule: 'inactive' } };
    },
    async getRetention(projectId) {
      const started = transfers.get(projectId) ?? performance.now();
      transfers.set(projectId, started);
      const scene = deps.transferScene ?? 'running';
      const checked =
        scene === 'running'
          ? Math.min(
              TRANSFER_TOTAL,
              1312 + Math.floor(((performance.now() - started) / 1000) * TRANSFER_RATE),
            )
          : TRANSFER_TOTAL;
      const failures: Record<string, string> =
        scene === 'partial' ? { 'IMG_0412.jpg': 'missing', 'IMG_0977.jpg': 'hash_mismatch' } : {};
      return {
        ...(retention.get(projectId) ?? { keepRecentModels: null }),
        originalTransfer: {
          state: checked < TRANSFER_TOTAL ? 'running' : scene === 'partial' ? 'partial' : 'done',
          checked,
          total: TRANSFER_TOTAL,
          estimatedSeconds:
            checked < TRANSFER_TOTAL ? Math.ceil((TRANSFER_TOTAL - checked) / TRANSFER_RATE) : 0,
          failures,
        },
      };
    },
    async verifyPhotos() {
      await sleep(400 / deps.speedUp);
      return { verified: 48, elapsedSeconds: 0.4 };
    },
    async previewPhotoReindex(projectId) {
      await sleep(400 / deps.speedUp);
      return {
        projectName: deps.projectName(projectId),
        revision: 'a'.repeat(64),
        registered: 48,
        unchanged: 48,
        added: 0,
        missing: 0,
        changed: 0,
        indexed: 48,
      };
    },
    async reindexPhotos(_projectId, revision) {
      if (revision !== 'a'.repeat(64)) throw fail('photo_index_changed');
      await sleep(600 / deps.speedUp);
      return { indexed: 48 };
    },
    async setRetention(projectId, value) {
      if (value.keepRecentModels != null && value.keepRecentModels < 1)
        throw new ApiError('invalid_request', '1 이상의 정수를 입력하십시오.');
      retention.set(projectId, value);
      return value;
    },

    async startReport(projectId, target) {
      await sleep(100 / deps.speedUp);
      if (deps.diskFull)
        throw fail('disk_nearly_full', { freeBytes: 8 * GB, minimumFreeBytes: 20 * GB });
      const job = {
        id: `report_${++seq}`,
        state: 'accepted' as ReportJob['state'],
        kind: target.kind,
        targetId:
          target.kind === 'model'
            ? target.modelId
            : target.kind === 'evaluation'
              ? target.sheetId
              : target.runId,
        createdAt: now(),
        downloadUrls: null,
        error: null,
        started: Date.now(),
        failing: false,
      };
      reports.set(`${projectId}:${job.id}`, job);
      return { ...job };
    },
    async getReport(projectId, jobId) {
      const job = reports.get(`${projectId}:${jobId}`);
      if (!job) throw fail('not_found');
      const age = (Date.now() - job.started) * deps.speedUp;
      if (age > 1800) {
        job.state = 'completed';
        job.downloadUrls = {
          html: `/report/${jobId}/html`,
          xlsx: `/report/${jobId}/xlsx`,
          ...(job.kind === 'model' ? { csv: `/report/${jobId}/csv` } : {}),
        };
      } else if (age > 400) job.state = 'running';
      return { ...job };
    },
    async downloadReport(projectId, jobId, format) {
      const job = reports.get(`${projectId}:${jobId}`);
      if (!job || job.state !== 'completed') throw fail('report_not_ready');
      return {
        blob: new Blob(
          [
            format === 'html'
              ? job.kind === 'model'
                ? SAMPLE_MODEL_REPORT_HTML
                : SAMPLE_INSPECTION_REPORT_HTML
              : format === 'csv'
                ? '집계 구분\r\n'
                : 'xlsx',
          ],
          {
            type:
              format === 'html'
                ? 'text/html'
                : format === 'csv'
                  ? 'text/csv'
                  : 'application/octet-stream',
          },
        ),
        filename: `report.${format}`,
      };
    },
  };
}
