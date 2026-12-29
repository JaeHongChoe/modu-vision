import type { TrainingJob } from '../../api';
import type { StepItem } from '../../components/StepList';
import {
  automaticFraction,
  automaticStage,
  TRAINING_STAGE,
  type AutomaticPosition,
} from '../../domain/progress';
import { progress as P } from '../../messages.progress';
import { anomaly as A, train as M } from '../../messages';
import { durationText, record as R } from '../../messages.record';

/**
 * 학습 단계 목록. 자동 학습이면(auto) 지금 후보의 단계를 자동 학습 전체의 단계로 옮겨, 후보가 바뀌어도 앞으로만 간다.
 * 그때 "모델 학습" 칸은 몇 번째 후보인지와 후보 전체의 진행을 보인다.
 */
export function stepItems(
  job: TrainingJob,
  anomaly: boolean,
  auto?: AutomaticPosition,
  stopping = false,
): StepItem[] {
  const n = job.trainCount + job.validationCount;
  // 실패한 작업은 어느 단계였는지 알리지 않아 학습 전 단계로 온다. 자동 학습에서는 그 후보가 끝난 것이므로 목록이 뒤로 가지 않는다.
  const failed = Boolean(auto && job.status === 'failed');
  const at = failed ? TRAINING_STAGE.done : job.stage;
  const finalCheck = Boolean(auto && auto.candidate === auto.total && at === TRAINING_STAGE.done);
  const stage = finalCheck ? 3 : auto ? automaticStage(at, auto) : at;
  // 자동 학습의 가운데 후보들은 "모델 학습" 칸 안에서 준비·학습·검증을 모두 지난다
  const inside = auto && auto.total > 1 && stage === 2 && at !== 2;
  return M.stages.map((title, i): StepItem => {
    const state = i < stage ? 'done' : i === stage ? 'now' : 'todo';
    const item: StepItem = { title, state };
    // 최종 종료를 기다리는 동안에는 대기 뒤 시작이나 검증 완료를 예고하지 않는다.
    if (stopping && state === 'now' && (job.queued || job.stage !== 2)) return item;
    if (i === 0 && state === 'now' && job.stage === 0 && job.queued && !job.waitReason) {
      // 차례를 기다리는 중: 장치가 배정되면 사진 자료를 준비하고 학습한다
      item.detail = job.deviceNote;
    } else if (i === 0 && state === 'now' && job.preparation) {
      // 접수 뒤 서버가 학습 자료를 준비하는 중: 기존 원본 보관 → 원본 확인 → 자료 만들기
      const p = job.preparation;
      const num = (v: number | null) => (v === null ? '…' : v.toLocaleString('ko-KR'));
      item.detail =
        p.kind === 'preparing'
          ? R.prep.preparing
          : (p.kind === 'transferring' ? R.prep.transferring : R.prep.verifying)(
              num(p.checked),
              num(p.total),
            ) + (p.seconds ? R.prep.left(durationText(p.seconds)) : '');
      if (p.total) {
        item.progress = p.checked == null ? null : job.stageFraction;
        item.progressLabel = M.stages[0];
      }
    } else if (i === 0 && i <= stage && job.splitCounts) {
      const { train, val, test } = job.splitCounts;
      item.detail = M.stageSplit(train, val, test, anomaly);
    } else if (i === 0 && i <= stage && n > 0)
      // 서버가 사진 수를 알려 주지 않는 학습(검출 등)은 "사진 0장"이라 하지 않는다.
      item.detail = anomaly
        ? A.stagePhotos(job.trainCount, job.validationCount)
        : M.stagePhotos(n, job.trainCount, job.validationCount);
    if (i === 1 && i <= stage && !stopping)
      item.detail = auto && auto.candidate > 1 && at < 2 ? P.firstDevice : job.deviceNote;
    if (i === 2 && state === 'now') {
      const own = failed
        ? undefined
        : inside
          ? at < 2
            ? job.queued
              ? P.candidateWaiting
              : P.candidatePreparing
            : P.candidateValidating
          : !anomaly || job.totalRounds > 0
            ? M.stageTraining(job.round, job.totalRounds)
            : undefined;
      item.detail =
        auto && auto.total > 1
          ? [P.candidateOf(auto.candidate, auto.total), own].filter(Boolean).join(' · ')
          : own;
      item.progress =
        !inside && !failed && job.totalRounds <= 0
          ? null
          : auto && auto.total > 1
            ? automaticFraction(at, job.stageFraction, auto)
            : job.stageFraction;
      item.progressLabel = M.progressLabel;
    }
    if (i === 2 && state === 'done' && !failed)
      item.detail =
        auto && auto.total > 1
          ? P.candidateTrained(auto.candidate)
          : M.stageTrainingDone(job.round);
    if (i === 3 && i <= stage) {
      if (finalCheck || job.status === 'done')
        item.detail = finalCheck ? P.selecting : M.validationDone;
      else if (anomaly) item.detail = A.evaluate;
      else if (job.validationOnly && job.splitCounts)
        item.detail = M.candidateValidation(job.splitCounts.val);
      else if (job.splitCounts?.test === 0) item.detail = M.validationOnly(job.splitCounts.val);
      else
        item.detail =
          job.validationCount > 0 ? M.stageValidation(job.validationCount) : M.checkingValidation;
    }
    return item;
  });
}

/** 남은 시간 문장 앞에 가운뎃점을 붙인다 (없으면 빈 문자열). */
export const dot = (text: string, afterTime = true) => (text && afterTime ? `· ${text}` : text);
