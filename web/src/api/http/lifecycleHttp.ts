import type { RejectHolds } from '../generated';
import type {
  DeletedModel,
  DiskReport,
  InspectionArchive,
  LifecycleApi,
  ReportJob,
  ReportsApi,
  Retention,
  RetentionStatus,
  PhotoReindex,
  PhotoReindexPreview,
  PhotoVerification,
} from '../lifecycle';
import type { Http } from './client';

const base = (projectId: string) => `/projects/${encodeURIComponent(projectId)}`;
const enc = encodeURIComponent;
const cleanup = (at?: string) => (at === undefined ? '' : `?cleanupOf=${enc(at)}`);

export function createHttpLifecycle(http: Http): LifecycleApi & ReportsApi {
  return {
    removalSummary: (p) => http.get(`${base(p)}/removal-holds?includeProject=true`),
    removalHolds: (p, run) =>
      http.get<RejectHolds | null>(`${base(p)}/removal-holds${run ? `?run=${enc(run)}` : ''}`),
    deleteModel: (p, m, at, seen) => {
      const query =
        seen && !at
          ? '?' +
            new URLSearchParams({
              expectedName: seen.name ?? '',
              expectedNote: seen.note ?? '',
            })
          : cleanup(at);
      return http.delete<DeletedModel>(`${base(p)}/models/${enc(m)}${query}`);
    },
    getInspectionArchive: (p, r) =>
      http.get<InspectionArchive>(`${base(p)}/inspections/${enc(r)}/archive`),
    archiveInspection: (p, r) =>
      http.post<InspectionArchive>(`${base(p)}/inspections/${enc(r)}/archive`),
    deleteInspection: (p, r, at, count) =>
      http.delete<InspectionArchive>(
        `${base(p)}/inspections/${enc(r)}` +
          (at !== undefined || count === undefined ? cleanup(at) : `?expectedReviewCount=${count}`),
      ),
    getProjectDisk: (p) => http.get<DiskReport>(`${base(p)}/disk-usage`),
    getServerDisk: () =>
      http.get<Awaited<ReturnType<LifecycleApi['getServerDisk']>>>('/server/disk-usage'),
    getRetention: (p) => http.get<RetentionStatus>(`${base(p)}/retention`),
    verifyPhotos: (p) => http.post<PhotoVerification>(`${base(p)}/photos/verify`),
    previewPhotoReindex: (p) => http.post<PhotoReindexPreview>(`${base(p)}/photos/reindex-preview`),
    reindexPhotos: (p, revision) =>
      http.json<PhotoReindex>(`${base(p)}/photos/reindex`, {
        method: 'POST',
        headers: { 'X-Modu-Photo-Revision': revision },
      }),
    setRetention: (p, retention, previous) =>
      http.json<Retention>(`${base(p)}/retention`, {
        method: 'PUT',
        headers: {
          'Content-Type': 'application/json',
          ...(previous !== undefined && { 'X-Modu-Retention-Previous': JSON.stringify(previous) }),
        },
        body: JSON.stringify(retention),
      }),

    startReport: (p, target) =>
      http.create<ReportJob>(
        '보고서 만들기가',
        target.kind === 'model'
          ? `${base(p)}/models/${enc(target.modelId)}/reports`
          : target.kind === 'evaluation'
            ? `${base(p)}/evaluation-sheets/${enc(target.sheetId)}/reports`
            : `${base(p)}/inspections/${enc(target.runId)}/reports`,
      ),
    getReport: (p, j) => http.get<ReportJob>(`${base(p)}/report-jobs/${enc(j)}`),
    async downloadReport(p, j, format) {
      const blob = await http.blob(`${base(p)}/report-jobs/${enc(j)}/${format}`);
      return { blob, filename: `report.${format}` };
    },
  };
}
