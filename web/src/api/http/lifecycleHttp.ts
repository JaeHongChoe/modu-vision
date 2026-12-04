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
  PhotoVerification,
} from '../lifecycle';
import type { Http } from './client';

const base = (projectId: string) => `/projects/${encodeURIComponent(projectId)}`;
const enc = encodeURIComponent;

export function createHttpLifecycle(http: Http): LifecycleApi & ReportsApi {
  return {
    deleteModel: (p, m) => http.delete<DeletedModel>(`${base(p)}/models/${enc(m)}`),
    getInspectionArchive: (p, r) =>
      http.get<InspectionArchive>(`${base(p)}/inspections/${enc(r)}/archive`),
    archiveInspection: (p, r) =>
      http.post<InspectionArchive>(`${base(p)}/inspections/${enc(r)}/archive`),
    deleteInspection: (p, r) => http.delete<InspectionArchive>(`${base(p)}/inspections/${enc(r)}`),
    getProjectDisk: (p) => http.get<DiskReport>(`${base(p)}/disk-usage`),
    getServerDisk: () => http.get<DiskReport>('/server/disk-usage'),
    getRetention: (p) => http.get<RetentionStatus>(`${base(p)}/retention`),
    verifyPhotos: (p) => http.post<PhotoVerification>(`${base(p)}/photos/verify`),
    reindexPhotos: (p) => http.post<PhotoReindex>(`${base(p)}/photos/reindex`),
    setRetention: (p, retention) =>
      http.json<Retention>(`${base(p)}/retention`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(retention),
      }),

    startReport: (p, target) =>
      http.post<ReportJob>(
        target.kind === 'model'
          ? `${base(p)}/models/${enc(target.modelId)}/reports`
          : `${base(p)}/inspections/${enc(target.runId)}/reports`,
      ),
    getReport: (p, j) => http.get<ReportJob>(`${base(p)}/report-jobs/${enc(j)}`),
    async downloadReport(p, j, format) {
      const blob = await http.blob(`${base(p)}/report-jobs/${enc(j)}/${format}`);
      return { blob, filename: `report.${format}` };
    },
  };
}
