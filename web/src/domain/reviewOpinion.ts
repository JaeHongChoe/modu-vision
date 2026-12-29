/**
 * 한 장씩 확인에서 "모델이 무엇이라고 했는가"와 확정 단추의 안전 규칙.
 * 원칙: 불량을 합격으로 내보내지 않는다. 모델이 불량 쪽으로 보았거나 판단을 낼 수 없었던 사진을
 * 합격으로 확정하는 일은 한 번 더 누르는 의도적인 동작이어야 하고, 불합격 확정은 늘 한 번에 된다.
 * 무작위 표본(표본 확인)은 모델 판단을 보이지 않으므로 단추 동작도 다른 사진과 같게 둔다.
 */
import type { InspectionRow } from '../api/inspection';
import type { TaskKind } from '../api/types';
import { anomaly as A } from '../messages';
import { anomalyBand } from './anomaly';
import { reviewFlow as RF } from '../messages.review';
import { reviewLeft as RL } from '../messages.reviewleft';
import { carryNotice, watchHistory } from '../messages.inspect';
import { sameLabel } from './searchText';
import { scorePercentText } from './thresholdText';
import {
  isAuditSample,
  isCarried,
  isProcessingFailed,
  recheckReason,
  saidDecision,
} from './inspection';

/** 모델(또는 이어받은 판정)이 기운 쪽: 불량, 양품, 알 수 없음 */
export type Lean = 'defect' | 'good' | 'unknown';

export interface Opinion {
  lean: Lean;
  /** 화면에 보일 한 줄 (무작위 표본은 판단을 숨긴다는 문장) */
  line: string;
  /** 판단을 숨긴 표본인가 */
  hidden: boolean;
  exactLine?: string;
}

export { isProcessingFailed, isWithoutPhoto } from './inspection';

/** 서버가 준 값만으로 모델의 판단을 읽는다. 종류 분류(분류 모드)는 합격·불합격이 아니므로 다루지 않는다. */
export function modelOpinion(
  row: InspectionRow,
  task: TaskKind,
  normalLabel: string | null,
): Opinion {
  if (isAuditSample(row)) return { lean: 'good', line: RF.opinion.hidden, hidden: true };
  if (isProcessingFailed(row)) return { lean: 'unknown', line: RF.opinion.none, hidden: false };
  // 이어받은 판정을 바꾸는 행은 사람이 앞서 정한 값이 기준이다.
  const carried = isCarried(row) ? saidDecision(row) : null;
  if (carried === 'NG' || carried === 'OK')
    return {
      lean: carried === 'NG' ? 'defect' : 'good',
      line: RF.opinion.carried(carried === 'NG'),
      hidden: false,
    };
  const conf = typeof row.confidence === 'number' ? row.confidence : null;
  if ((task === 'goodbad' || task === 'kinds') && row.prediction && normalLabel) {
    const good = sameLabel(row.prediction, normalLabel);
    return {
      lean: good ? 'good' : 'defect',
      line: RF.opinion.classified(good, conf === null ? null : scorePercentText(conf)),
      hidden: false,
    };
  }
  if (task === 'anomaly' && typeof row.score === 'number' && typeof row.threshold === 'number') {
    const { band, pass, fail } = anomalyBand({
      ...row,
      score: row.score,
      threshold: row.threshold,
    });
    const value = row.score;
    const describe = (fmt: (v: number) => string) => {
      const score = fmt(value);
      if (band === 'review')
        return fail === null
          ? RF.opinion.abovePass(score, fmt(pass))
          : A.judgeBetween(score, fmt(pass), fmt(fail));
      return row.failThreshold !== undefined && band === 'pass'
        ? RF.opinion.passCandidate(score, fmt(pass))
        : RF.opinion.score(band === 'fail', score, fmt(fail ?? pass));
    };
    const exact = describe(String);
    const compact = (n: number) => n.toFixed(4);
    const values = fail == null ? [value, pass] : [value, pass, fail];
    // 판정이 달라지는 두 값이 같은 숫자로 보일 때는 접지 않고 바로 보여 준다.
    const collision = new Set(values.map(compact)).size !== new Set(values).size;
    const line = collision ? exact : describe(compact);
    const rounded = values.some((n) => Number(compact(n)) !== n);
    return {
      lean: band === 'review' ? 'unknown' : band === 'fail' ? 'defect' : 'good',
      line,
      exactLine: rounded && line !== exact ? exact : undefined,
      hidden: false,
    };
  }
  const found = task === 'segmentation' ? row.regions : task === 'location' ? row.boxes : undefined;
  if (found !== undefined)
    return {
      lean: found.length > 0 ? 'defect' : 'good',
      line: RF.opinion.found(task === 'segmentation', found.length),
      hidden: false,
    };
  if (row.verdict === 'NG') return { lean: 'defect', line: RF.opinion.verdictNg, hidden: false };
  if (row.candidates && row.candidates.length > 0)
    return { lean: 'defect', line: RF.opinion.found(false, row.candidates.length), hidden: false };
  return { lean: 'unknown', line: RF.opinion.none, hidden: false };
}

/** 합격 확정에 한 번 더 누르기가 필요한가: 모델이 양품으로 본 사진만 한 번에 합격으로 확정한다. */
export const passNeedsConfirm = (opinion: Opinion): boolean => opinion.lean !== 'good';

/**
 * 이 사진의 합격은 한 번 더 눌러야 하는가. 첫 확인과 두 사람 확인이 이 한 가지 조건을 함께 쓴다.
 * 이전 사람의 불합격과 이번 모델의 불량 판단 중 어느 쪽도 한 번에 합격으로 뒤집지 않는다.
 */
export const passAsksTwice = (
  row: InspectionRow | undefined,
  opinion: Opinion | null,
  changedNormal: boolean | undefined,
): boolean =>
  row !== undefined &&
  (row.reason === 'legacy_model_inputs' ||
    Boolean(row.needsReview) ||
    Boolean(row.handoutStop) ||
    Boolean(row.rejectedBefore) ||
    (isCarried(row) && row.decision === 'NG') ||
    Boolean(changedNormal) ||
    row.verdict === 'NG' ||
    (opinion !== null && passNeedsConfirm(opinion)));

/** 합격을 기록하는 단추: 화면마다 이름과 키가 다르다 */
export interface PassButton {
  key: string;
  label?: string;
}

/** 이미 한 번 더 확인하도록 정해진 사진에 표시할 사유. 확정 조건을 판단하지 않는다. */
export function passConfirmation(
  row: InspectionRow,
  opinion: Opinion | null,
  changedNormal: boolean | undefined,
  normal: string | null,
  { key, label }: PassButton = RF.passButton,
) {
  const ownDefects = row.regionDecisions?.filter((r) => r.ownDefect && r.defectStands).length ?? 0;
  if (ownDefects) return RF.passArmedRecheck(RL.ownDefect(ownDefects), key, label);
  if (row.returnedForDisagreement || row.needsReview || row.reason === 'legacy_model_inputs')
    return RF.passArmedRecheck(recheckReason(row) ?? carryNotice.unknownReason, key, label);
  if (row.handoutStop) return RF.passArmedRecheck(row.handoutStop.message, key, label);
  if (isCarried(row) && row.decision === 'NG') return RF.passArmedCarried(key, label);
  if (changedNormal)
    return normal
      ? watchHistory.passAgain(key, label)
      : RF.passArmedRecheck(watchHistory.previous(normal), key, label);
  if (opinion?.lean === 'unknown')
    return row.reason === 'low_confidence' && row.score != null && row.failThreshold !== undefined
      ? RF.passArmedRecheck(RF.opinion.bandReview, key, label)
      : RF.passArmedUnknown(key, label);
  if (opinion?.lean === 'defect' || row.verdict === 'NG') return RF.passArmed(key, label);
  if (row.rejectedBefore) return RF.passArmedRecheck(RF.rejectedBefore, key, label);
  return RF.passArmedRecheck(carryNotice.unknownReason, key, label);
}

/** 사람이 모델 판단과 다르게 확정했는가 (판단을 알 수 없거나 숨긴 표본은 아니라고 본다) */
export function overturned(opinion: Opinion, decision: string | null): boolean {
  if (opinion.hidden || opinion.lean === 'unknown' || decision === null) return false;
  if (decision !== 'OK' && decision !== 'NG') return false;
  return (decision === 'NG') !== (opinion.lean === 'defect');
}
