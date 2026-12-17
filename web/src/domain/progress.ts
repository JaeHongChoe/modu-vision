import type { TimeLeft } from '../api/types';
import type { InspectionPace } from '../api/inspection';
import { progress as P } from '../messages.progress';

/** 서버가 준 남은 시간 근거(TimeLeft·SearchTimeEstimate 공통 모양) */
export interface RemainingLike {
  seconds?: number | null;
  remainingSeconds?: number | null;
  basis: TimeLeft['basis'];
}

/** 서버의 남은 시간을 한 줄로 옮긴다. 숫자가 없으면 지어내지 않는다. 끝난 작업은 빈 문자열. */
export function remainingText(t: RemainingLike | null | undefined, withBasis = false): string {
  if (!t) return P.estimating;
  if (t.basis === 'done') return '';
  if (t.basis === 'finishing') return P.finishing;
  if (t.basis === 'stopping') return P.stopping;
  const seconds = t.seconds ?? t.remainingSeconds;
  if (seconds == null || t.basis === 'estimating') return P.estimating;
  const text = P.aboutLeft(seconds < 60 ? 0 : Math.ceil(seconds / 60));
  return withBasis && (t.basis === 'pace' || t.basis === 'history')
    ? `${text} (${P.basis[t.basis]})`
    : text;
}

/** 검사의 처리 속도·남은 시간. 진행 중이 아니면 빈 문자열. */
export function paceText(pace: InspectionPace | null | undefined): string {
  if (!pace) return '';
  if (pace.basis === 'idle') return P.idle;
  const parts: string[] = [];
  if (pace.photosPerMinute != null) parts.push(P.perMinute(pace.photosPerMinute));
  if (pace.basis === 'measured' && pace.remainingSeconds != null)
    parts.push(remainingText({ seconds: pace.remainingSeconds, basis: 'pace' }));
  else parts.push(P.estimating);
  return parts.join(' · ');
}

export function paceLine(pace: InspectionPace, markers?: number | null): string {
  if (pace.basis === 'idle') {
    const message = markers === null ? P.markerUnknown : markers ? P.markerWait(markers) : P.idle;
    return pace.photosPerMinute == null
      ? message
      : P.idleWithRate(message, P.perMinute(pace.photosPerMinute));
  }
  if (pace.photosPerMinute != null) return `${P.paceLabel}: ${paceText(pace)}`;
  if (pace.basis === 'measured' && pace.remainingSeconds != null) return paceText(pace);
  return P.measuring;
}

/** 자동 학습에서 지금 후보(1부터)의 위치 */
export interface AutomaticPosition {
  candidate: number;
  total: number;
}

/** 학습 단계 번호: 0 사진 정리, 1 서버 장치 준비, 2 모델 학습, 3 검증, 4 끝남 (messages.ts training.stages) */
export const TRAINING_STAGE = {
  photos: 0,
  device: 1,
  training: 2,
  validation: 3,
  done: 4,
} as const;

/**
 * 자동 학습 전체의 단계. 후보마다 학습 작업이 따로 있어 작업의 단계는 후보가 바뀔 때 처음으로 돌아간다.
 * 화면은 자동 학습 하나를 한 줄의 단계로 보인다: 사진 정리·장치 준비는 첫 후보에서 한 번, 모델 학습은 모든 후보,
 * 검증은 마지막 후보에서. 그래서 단계 표시는 앞으로만 간다.
 */
export function automaticStage(stage: number, at: AutomaticPosition): number {
  const { candidate, total } = at;
  if (total <= 1) return stage;
  if (candidate <= 1) return Math.min(stage, TRAINING_STAGE.training);
  if (candidate < total) return TRAINING_STAGE.training;
  return Math.max(stage, TRAINING_STAGE.training);
}

/** 자동 학습의 "모델 학습" 막대: 끝난 후보와 지금 후보의 진행을 합친 0~1 */
export function automaticFraction(
  stage: number,
  stageFraction: number,
  at: AutomaticPosition,
): number {
  const own =
    stage < TRAINING_STAGE.training ? 0 : stage === TRAINING_STAGE.training ? stageFraction : 1;
  const total = Math.max(1, at.total);
  return Math.min(1, Math.max(0, (Math.max(1, at.candidate) - 1 + own) / total));
}
