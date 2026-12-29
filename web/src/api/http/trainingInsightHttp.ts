import type {
  MeasuredTimes,
  ModelTimingStatus,
  TrainingCurves,
  TrainingInsightApi,
} from '../trainingInsight';
import type { Http } from './client';
import { splitJobId } from './mapping';

const base = (projectId: string) => `/projects/${encodeURIComponent(projectId)}`;
const enc = encodeURIComponent;

/** 화면은 학습 작업 번호를 프로젝트 번호와 묶어 들고 다닌다. 서버에는 작업 번호만 보낸다. */
const rawRun = (projectId: string, id: string) => {
  const parts = splitJobId(id);
  return parts && parts.projectId === projectId ? parts.jobId : id;
};

export function createHttpTrainingInsight(http: Http): TrainingInsightApi {
  return {
    getTrainingCurves: (p, run) =>
      http.get<TrainingCurves>(`${base(p)}/trainings/${enc(rawRun(p, run))}/curves`),
    getModelTiming: (p, m) => http.get<ModelTimingStatus>(`${base(p)}/models/${enc(m)}/timing`),
    measureModelTiming: (p, m) =>
      http.create<ModelTimingStatus>('처리 시간 측정이', `${base(p)}/models/${enc(m)}/timing`),
    getMeasuredTimes: async (p) =>
      (
        await http.get<{ measuredTimes?: MeasuredTimes | null }>(
          `${base(p)}/training/estimate?measuredTimes=true`,
        )
      ).measuredTimes ?? {},
  };
}
