/**
 * 학습 곡선(회차별 손실·검증 점수)과 모델의 한 장 처리 시간 계약.
 * 서버 계약: GET /projects/{id}/trainings/{run}/curves, GET·POST /projects/{id}/models/{model}/timing
 * (backend/api/v2/training_curves.py, backend/api/v2/model_timing.py).
 */
import type {
  CurvePoint,
  CurveSeries,
  ModelTiming,
  ModelTimingStatus,
  PhotoSize,
  TimingDevice,
  TrainingCurves,
} from './generated';

export type {
  CurvePoint,
  CurveSeries,
  ModelTiming,
  ModelTimingStatus,
  PhotoSize,
  TimingDevice,
  TrainingCurves,
};

export interface TrainingInsightApi {
  /** 학습 한 번(학습 작업 또는 후보 시험)의 회차 기록. 후보 시험은 후보마다 곡선 하나 */
  getTrainingCurves(projectId: string, runId: string): Promise<TrainingCurves>;
  /** 모델에 기록된 한 장 처리 시간. 잰 적이 없으면 timing이 null */
  getModelTiming(projectId: string, modelId: string): Promise<ModelTimingStatus>;
  /** 지금 이 서버에서 다시 잰다 (작업 권한) */
  measureModelTiming(projectId: string, modelId: string): Promise<ModelTimingStatus>;
}
