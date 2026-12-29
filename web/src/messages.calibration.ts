/**
 * 첫날 기준 맞춤: 사람이 확인한 현장 사진으로 불합격 기준과 판정 기준을 다시 맞추는 곳과, 자동 불합격 중지 알림.
 * 서버: backend/api/v2/calibration.py. 용어는 messages.ts의 용어집을 따른다
 * (재검, 합격 후보, 불합격, 운영 모델, 확신도, 과검출, 놓친 불량).
 */
import { percentText } from './domain/scoreAxis';
import { ruleLimit, thresholdPercent as cutoff } from './domain/thresholdText';
import { formatStampSeconds } from './domain/format';
import type { RejectSafety } from './api/generated';

export { cutoff };

const ko = (n: number) => Math.round(n).toLocaleString('ko-KR');
export const evaluationName = (split?: string | null) =>
  split === 'test' ? '시험' : split === 'val' ? '검증' : '평가';
/** 비율을 소수 첫째 자리 백분율로 쓴다 (0.834 → "83.4%"). */
export const pct = (v: number | null | undefined) =>
  v == null || !Number.isFinite(v)
    ? '—'
    : v > 0 && v < 0.0005
      ? '0.1% 미만'
      : `${Number(percentText(v, 1)).toLocaleString('ko-KR', { maximumFractionDigits: 6 })}%`;
/** 판정이 엇갈린 사진의 원점수는 같은 자릿수로 대조한다. */
const predictionScore = (v: number) =>
  `${v === 1 || v === 0 ? (v * 100).toFixed(2) : percentText(v, 2)}%`;

/** 재검 이유 code → 문장 (messages.routing.ts의 재검 이유에 더한다). */
export const calibrationReasons: Record<string, string> = {
  reject_suspended:
    '모델은 불합격으로 보았습니다. 이 모델의 자동 불합격이 멈춘 동안 불합격 판정은 사람이 확정합니다.',
};

function rejectBound(lower: number | null | undefined, limit: number) {
  if (lower == null || !Number.isFinite(lower)) return '하한 계산 불가';
  // 반올림한 하한과 중지 기준이 같아 보여도 실제 초과 여부는 구별한다.
  if (lower > limit && pct(lower) === pct(limit))
    return `하한 ${ruleLimit(limit, '이하', true)}% 초과`;
  return `하한 ${pct(lower)}`;
}

export const calibration = {
  open: '첫날 기준 맞춤',
  title: '첫날 기준 맞춤',
  eyebrow: (project: string) => `${project} · 운영 · 모델`,
  lead: '결과 화면의 평가 사진과 실제 생산 사진은 촬영 조건이나 불량 비율이 다를 수 있습니다. 현장에서 사람이 확인한 첫 사진 수백 장으로 불합격 기준을 다시 맞추고, 바뀌는 양을 같은 사진에서 미리 봅니다.',
  loading: '확인한 현장 사진을 읽는 중…',
  failed: '기준 맞춤 정보를 읽지 못했습니다.',
  noServer: '이 화면은 서버에 연결한 경우에만 씁니다.',
  noModel:
    '운영 모델이 없습니다. 검증을 마친 모델을 지정하고 현장 사진의 판정을 확인하면 기준을 맞출 수 있습니다.',
  unavailable: {
    unsupported_task: '첫날 기준 맞춤은 양품/불량 분류 모델에서만 씁니다.',
    no_pass_gate: '현재 양품 이름표에 적용할 수 있는 판정 기준이 없습니다.',
    not_designated: '운영 모델만 기준을 맞춥니다.',
  } as Record<string, string>,
  checkNormal:
    '양품 이름표와 학습 결과를 확인하십시오. 판정 기준을 정할 수 없었다면 사진과 이름표를 보강해 다시 학습하십시오.',
  askNormal: '품질 담당자에게 양품 이름표와 학습 결과 확인을 요청하십시오.',
  resultLink: '모델 결과 확인',
  modelLine: (name: string) => `운영 모델: ${name}`,
  /** 진행 */
  progressTitle: '확인한 현장 사진',
  region: (revision: number) => (revision ? `검사 영역 판 ${ko(revision)}` : '사진 전체'),
  regionBasis: (revision: number, excluded: number) =>
    `현재 검사 영역(판 ${ko(revision)})과 같은 범위에서 검사한 사진만 셉니다.` +
    (excluded ? ` 검사 영역이 다르거나 기록이 없는 사진 ${ko(excluded)}장은 제외했습니다.` : ''),
  regionSafety: '자동 불합격 중지는 검사 영역과 관계없이 이 모델의 모든 검사에 적용됩니다.',
  reload: '현재 기준 다시 확인',
  progress: (confirmed: number, minimum: number) => `${ko(confirmed)}장 / 최소 ${ko(minimum)}장`,
  progressDetail: (good: number, defects: number) =>
    `사람이 확인한 양품 ${ko(good)}장 · 불량 ${ko(defects)}장`,
  rejectProgress: (flagged: number, minimum: number) =>
    `이 중 모델이 불량으로 본 사진(확신도 50% 이상) ${ko(flagged)}장 / 불합격 기준 맞춤에 최소 ${ko(minimum)}장`,
  latestOnly: '같은 사진을 여러 번 검사했으면 사람이 마지막으로 확정한 판정만 한 번 셉니다.',
  excludedByReview: (photos: number) =>
    `두 사람 확인에서 마지막 판정에 동의한 기록이 없는 사진 ${ko(photos)}장은 위 집계와 기준 맞춤에서 제외했습니다.`,
  conflictTitle: '같은 사진에서 마지막 판정을 확인할 수 없습니다.',
  conflictBody: (inspect: boolean) =>
    '확정 시각이 같거나, 확정 기록이 불완전하거나, 검사 당시의 검사 영역 기록을 읽을 수 없어 어느 판정과 예측을 쓸지 알 수 없습니다. 해당 사진은 집계에서 제외했으며 기준을 적용할 수 없습니다. ' +
    (inspect
      ? '검사 기록을 확인해 잘못된 확정은 되돌린 뒤 다시 판정하십시오. 검사 영역 기록을 읽을 수 없는 사진은 다시 검사해 확정하십시오.'
      : '판정을 확정할 수 있는 담당자에게 확인을 요청하십시오.'),
  conflictCount: (photos: number, shown: number) =>
    photos > shown
      ? `확인할 사진 ${ko(photos)}장 중 ${ko(shown)}장입니다. 아래 사진을 확인한 뒤 이 화면을 다시 열어 나머지를 확인하십시오.`
      : `확인할 사진 ${ko(photos)}장 · 사진마다 관련 기록을 최대 2건 표시합니다.`,
  conflictVerdict: (verdict: 'OK' | 'NG', at: string | null) =>
    `${verdict === 'OK' ? '합격' : '불합격'} 확정 · ${at ?? '시각 확인 불가'}`,
  conflictPrediction: (name: string, score: number, scores: number[]) => {
    const shown = predictionScore(score);
    const same = scores.some((other) => other !== score && predictionScore(other) === shown);
    return `모델 예측 ‘${name}’ · 확신도 ${shown}${same ? ` (원점수 ${score})` : ''}`;
  },
  conflictMissingName: '사진 이름 기록 없음',
  conflictReview: (inspect: boolean, id: string) => (inspect ? '사진 확인' : `검사 보기 · ${id}번`),
  conflictSearch: '이름으로 기록 찾기',
  conflictLink: '검사 기록 열기',
  notReady: (needed: number) =>
    `사람이 확인한 현장 사진이 ${ko(needed)}장 더 필요합니다. 운영 모델로 사진을 검사한 뒤 ‘검사 기록’에서 해당 검사를 열어 재검을 마치십시오. 자동으로 불합격한 사진이 있으면 ‘불합격’을 선택해 그 사진도 확정하십시오.`,
  pendingChecks: (needed: number, rejects: number, canReview: boolean) =>
    (needed > 0
      ? `사람이 확인한 현장 사진이 ${ko(needed)}장 더 필요합니다. `
      : `모델이 불량으로 본 사진을 ${ko(rejects)}장 더 확인해야 합니다. `) +
    (canReview
      ? '검사 기록에서 해당 검사를 열어 재검을 마치십시오. 자동으로 불합격한 사진이 있으면 ‘불합격’을 선택해 그 사진도 확정하십시오. 검사 기록이 없으면 담당자에게 폴더 검사를 요청하십시오.'
      : '검사자나 담당자에게 판정 확인을 요청하십시오.'),
  inspectLink: '폴더 검사 열기',
  needRejected: (n: number) =>
    `불합격 기준을 맞추려면 모델이 불량으로 본 사진을 ${ko(n)}장 더 확인하십시오.`,
  /** 기준 */
  settingTitle: '기준',
  colItem: '항목',
  colCurrent: '지금',
  colProposed: '맞춘 기준',
  passCutoff: '판정 기준(양품 확신도)',
  rejectCutoff: '불합격 기준(불량 확신도)',
  automaticReject: '자동 불합격',
  automaticOn: '사용',
  automaticOff: '중지 · 모두 재검',
  /** 저장된 기준은 '함'이지만 불합격 표본 확인이 멈춘 동안 */
  automaticSuspended: '중지 · 표본 확인 결과에 따라 모두 재검',
  trainingCutoff: (v: string) => `학습 때 정한 판정 기준 ${v}`,
  /** 전후 비교 */
  compareTitle: '확인한 현장 사진에서 바뀌는 것',
  compareCaption: (photos: number) =>
    `사람이 확인한 현장 사진 ${ko(photos)}장을 두 기준으로 판정한 결과`,
  rowShareHeld: '사람이 확인하는 비율 — 자동 합격 보류 중',
  rowShareOpened: '사람이 확인하는 비율 — 자동 합격 허용 가정',
  compareConditions: (offered: boolean) =>
    (offered ? '자동 합격을 보류한 경우와 허용한 경우를 가정해 비교합니다. ' : '') +
    '기준을 맞춰도 자동 합격 보류나 중지는 해제되지 않습니다.',
  sampleRate: (percent: number) =>
    `자동 판정 후보 중 ${percent}%를 표본으로 뽑아 확인합니다. 양품과 불량 비율이 달라지면 예상량도 달라집니다.`,
  sampleAll: '표본 확인 비율이 100%이므로 자동 판정 후보도 모두 사람이 확인합니다.',
  /** 맞춘 기준 열의 수치에는 95% 범위를 두지 않는다. 그 까닭 */
  fittedOnSamePhotos: '같은 사진으로 맞춘 값입니다. 실제 운영에서는 이보다 나쁠 수 있습니다.',
  fitLimit:
    '같은 사진으로 불합격 기준을 정하고 양품 비율을 계산했습니다. 이번에 목표를 충족해도 다음 묶음에서는 목표를 넘을 수 있습니다. 불합격 표본을 계속 확인하십시오.',
  rowRejectPurity: (limit: number) =>
    `자동 불합격 후보 중 양품 비율 (목표 ${ruleLimit(limit, '이하', true)}% 이하)`,
  rowGoodShare: '전체 양품 중 자동 불합격 후보 비율',
  rowGoodRejected: '확인 없이 불합격되는 양품 (예상)',
  rowDefectCandidates: '합격 후보가 되는 불량',
  rowDefectPassed: '자동 합격 허용 시 놓치는 불량 (예상)',
  share: (v: number, low: number | null | undefined, high: number | null | undefined) =>
    low == null || high == null || (low === high && v === low)
      ? pct(v)
      : `${pct(v)} (95% 범위 ${pct(low)}~${pct(high)})`,
  rate: (part: number, total: number, empty: string) =>
    total ? `${ko(part)}장 / ${ko(total)}장 (${pct(part / total)})` : empty,
  noCandidates: '자동 불합격 후보 없음',
  notMeasured: '미측정',
  remaining: (n: number, percent: number) => {
    const left = (n * (100 - percent)) / 100;
    if (left === 0) return '0장';
    if (left === n) return `${ko(n)}장`;
    return left < 0.1
      ? '0.1장 미만'
      : `약 ${left.toLocaleString('ko-KR', { maximumFractionDigits: 1 })}장`;
  },
  goodRejected: (n: number, percent: number): string =>
    n && percent ? `후보 ${ko(n)}장 중 ${calibration.remaining(n, percent)}` : `${ko(n)}장`,
  photos: (n: number) => `${ko(n)}장`,
  unchanged: '지금 기준이 확인한 사진에 맞습니다. 바꿀 것이 없습니다.',
  fittedKeep: '지금 기준이 확인한 사진에 맞습니다. 재검 비율을 낮추려면 아래 권고를 확인하십시오.',
  /** 규칙 */
  rulesTitle: '맞추는 규칙',
  rules: (limit: number, minimum: number, flagged: number) => [
    `불합격 기준: 표본 확인 전 불합격 후보 가운데 양품이 ${ruleLimit(limit, '이하', true)}% 이하가 되는 가장 낮은 값을 고릅니다(50%부터). 그런 값이 없으면 자동 불합격을 중지하고 불합격 판정을 모두 재검으로 보냅니다. 모델이 불량으로 본 사진 중 확신도 50% 이상인 사진을 ${ko(flagged)}장 이상 확인해야 바꿉니다.`,
    '판정 기준은 낮추지 않습니다. 합격 후보가 된 불량의 양품 확신도보다 높게만 올립니다.',
    '기준 맞춤은 자동 합격을 바꾸지 않습니다. 판정 기준을 올리면 현장 근거는 새 기준으로 다시 모읍니다.',
    `확인한 현장 사진이 ${ko(minimum)}장 이상일 때만 제안합니다. 학습·평가에 쓴 사진, 비운영 검사, 이전 판정을 이어받은 사진은 세지 않습니다.`,
  ],
  /** 이유 */
  rejectReason: {
    fitted: '확인한 사진에 맞춰 불합격 기준을 정했습니다.',
    above_good: '불량으로 본 양품보다 높게 불합격 기준을 정했습니다.',
    no_safe_cutoff:
      '어느 기준에서도 불합격 후보 중 양품 비율이 목표를 넘습니다. 자동 불합격을 중지하고 모두 재검합니다.',
    too_few_reject_candidates: '불합격 후보를 더 확인하기 전에는 불합격 기준을 바꾸지 않습니다.',
  } as Record<string, string>,
  noConfirmedDefects:
    '확인한 불량 사진이 없어 합격 후보가 되는 불량을 측정할 수 없습니다. 불량 사진의 확인 결과가 필요합니다.',
  passReason: {
    no_defect_passes: '합격 후보가 된 불량이 없어 판정 기준은 그대로 둡니다.',
    raised_above_defect: '합격 후보가 된 불량보다 높게 판정 기준을 올립니다.',
    defect_at_full_confidence:
      '확신도 100%로 양품이라고 본 불량이 있어 기준으로는 막을 수 없습니다. 모델을 다시 학습해야 합니다.',
  } as Record<string, string>,
  /** 재학습 권고 */
  retrainTitle: '다시 학습 권고',
  retrain: {
    review_share: (share: string, limit: string) =>
      `자동 합격을 허용해도 표본을 제외한 재검 비율이 ${share}로 권고 기준 ${limit}를 넘습니다. 확인한 현장 사진을 학습에 추가해 재검 비율을 낮출 수 있는지 검토할 필요가 있습니다.`,
    defect_pass_blocked: () =>
      '판정 기준을 올려도 막을 수 없는 불량이 있습니다. 확인한 현장 사진을 더해 모델을 다시 학습해야 합니다.',
  } as Record<string, (share: string, limit: string) => string>,
  retrainLink: '현장에서 배운 것으로 다시 학습',
  askRetrain: '품질 담당자에게 위 내용을 전달해 재학습 검토를 요청하십시오.',
  /** 적용 */
  applyTitle: '적용',
  reasonLabel: '사유',
  reasonHint: '예: 첫 묶음 350장을 모두 확인했습니다.',
  apply: '맞춘 기준 적용',
  applying: '적용하는 중…',
  applied: '맞춘 기준을 적용했습니다. 아래 기준 맞춤 이력에 남았습니다.',
  applyForbidden: '관리자 또는 프로젝트 소유자만 기준을 적용하고 되돌립니다.',
  reasonRequired: '사유를 입력하십시오.',
  rollbackTitle: '되돌리기',
  rollbackLead: '마지막 기준 맞춤 전의 기준으로 돌아갑니다.',
  resumeRejects:
    '적용하면 표본 확인 결과에 따라 중지된 자동 불합격을 다시 사용합니다. 새로 중지된 경우에는 계속 재검합니다.',
  restoreStop:
    '되돌리면 표본 확인 결과에 따라 자동 불합격이 다시 중지됩니다. 불합격 후보를 모두 재검으로 보냅니다.',
  rollbackTarget: (when: string | null, number: string) =>
    `${when ? when + ' · ' : ''}기준 맞춤 번호 ${number}`,
  safetyAction: {
    refit: '표본 확인으로 자동 불합격이 중지된 상태에서 불합격 기준을 다시 맞췄습니다.',
    retain: '표본 확인에 따른 자동 불합격 중지를 유지했습니다.',
    restore: '표본 확인에 따른 자동 불합격 중지도 복원했습니다.',
  },
  rollbackReasonHint: '예: 맞춘 기준에서 재검이 크게 늘어 이전 기준으로 돌아갑니다.',
  rollback: '이전 기준으로 되돌리기',
  rolledBack: '이전 기준으로 되돌렸습니다. 아래 기준 맞춤 이력에 남았습니다.',
  designationLink: '운영 모델과 지정 이력 보기',
  /** 이력 */
  historyTitle: '기준 맞춤 이력',
  legacyRestore: '기본 기준으로 복원 (당시 기준값 미기록)',
  missingSetting: '기준값 미기록',
  historyEmpty: '아직 기준을 맞춘 적이 없습니다.',
  action: { apply: '기준 맞춤', rollback: '되돌림' } as Record<string, string>,
  historyLine: (photos: number | null | undefined, before: number, after: number) =>
    photos
      ? `확인 사진 ${ko(photos)}장 · 불합격 후보인 양품(표본 확인 전) ${ko(before)}장 → ${ko(after)}장`
      : '',
  settingText: (passCut: number, rejectCut: number, automatic: boolean) =>
    `판정 기준 ${cutoff(passCut)} · ${automatic ? '불합격 기준 ' + cutoff(rejectCut) : '자동 불합격 중지'}`,
  /** 자동 불합격 안전 장치 */
  safetyTitle: '불합격 표본 확인',
  safetyLead: (limit: number) =>
    `불합격 후보 중 표본으로 뽑힌 사진을 사람이 확인합니다. 확인 비율이 100%이면 모두 확인합니다. 표본에서 양품으로 확인된 비율의 한쪽 95% 하한이 ${ruleLimit(limit, '초과', true)}%를 넘으면 이 모델의 자동 불합격을 중지하고, 기준을 다시 맞출 때까지 불합격 판정을 모두 재검으로 보냅니다.`,
  safetyLine: ({
    since,
    samples,
    overturned,
    overturnLower95,
    limit,
  }: Pick<RejectSafety, 'since' | 'samples' | 'overturned' | 'overturnLower95' | 'limit'>) => {
    const start =
      since > 0 && since <= 8.64e12
        ? formatStampSeconds(new Date(since * 1000).toISOString())
        : null;
    const period = start ? `${start} 이후 접수분 · ` : '';
    return (
      period +
      (samples
        ? `확인한 불합격 표본 ${ko(samples)}장 중 양품 ${ko(overturned)}장 (${rejectBound(overturnLower95, limit)})`
        : '확인한 불합격 표본이 아직 없습니다.')
    );
  },
  /** 운영 현황의 알림 */
  noticeTitle: '자동 불합격 중지',
  noticeOther: (number: string) => `자동 불합격 중지 · 운영 모델 아님 · 번호 ${number}`,
  short: '불합격 후보도 모두 사람이 확인합니다.',
  statusLink: '운영 현황 보기',
  statusFailed: '자동 불합격 중지 여부를 확인하지 못했습니다. 운영 현황에서 다시 확인하십시오.',
  atStart: '검사를 접수할 때 자동 불합격이 중지되어 있었습니다.',
  during: (n: number) => `이 검사에서 자동 불합격 중지로 재검에 보낸 사진 ${ko(n)}장`,
  historical: '검사 당시 자동 불합격 중지',
  noticeSafety: ({
    samplesAtStop,
    overturnedAtStop,
    pendingAtStop,
  }: Pick<RejectSafety, 'samplesAtStop' | 'overturnedAtStop' | 'pendingAtStop'>) => {
    const why =
      samplesAtStop && overturnedAtStop != null
        ? `중지 당시 불합격 표본 ${ko(samplesAtStop)}장 중 ${ko(overturnedAtStop)}장에 양품 판정이 있었습니다.` +
          (pendingAtStop
            ? ` 당시 두 사람 확인을 마치지 않은 ${ko(pendingAtStop)}장도 포함했습니다.`
            : '')
        : '불합격 표본에서 양품 비율이 중지 기준을 넘었습니다.';
    return why + ' 이 모델의 불합격 판정은 기준을 다시 맞출 때까지 모두 재검으로 갑니다.';
  },
  noticeModel: (active: boolean, model: string, detail = false) =>
    (detail ? '' : '자동 불합격 중지 · ') +
    (active ? `운영 ${model}` : `${model} (운영 모델 아님)`),
  noticeView: '기준 맞춤 보기',
  noticeLoading: '자동 불합격 중지 여부를 확인하는 중입니다.',
  noticeUnknown: (model: string, detail = false) =>
    (detail ? '' : '자동 불합격 중지 · ') + `운영 모델 여부 미확인 · ${model}`,
  noticeFailed: '자동 불합격 중지 여부를 확인하지 못했습니다.',
  noticeTime: (at: string) => `중지 시각 ${at}`,
  noticeTrigger: (samples: number, overturned: number, pending = 0) =>
    pending > 0
      ? `중지 당시 불합격 표본 ${ko(samples)}장 중 ${ko(overturned)}장에 양품 판정이 있었습니다. 당시 두 사람 확인을 마치지 않은 ${ko(pending)}장도 포함했습니다.`
      : `중지 당시 불합격 표본 ${ko(samples)}장 중 ${ko(overturned)}장이 양품이었습니다.`,
  noticeTriggerUnknown: '중지 당시의 표본 수와 양품 수는 확인할 수 없습니다.',
  noticeUnconfirmed:
    '운영 현황에 중지 기록이 있습니다. 현재 상태를 확인할 때까지 불합격 판정은 사람이 확인하십시오.',
  noticePrevious: '마지막으로 확인한 표본 집계입니다.',
  noticeSample: (samples: number, overturned: number, current: boolean) =>
    samples === 0
      ? '확인한 불합격 표본 기록이 없습니다. 이 모델의 불합격 판정은 기준을 다시 맞출 때까지 모두 재검으로 갑니다.'
      : `${current ? '현재까지 확인한' : '확인한'} 불합격 표본 ${ko(samples)}장 중 ${ko(overturned)}장이 양품이었습니다. 이 모델의 불합격 판정은 기준을 다시 맞출 때까지 모두 재검으로 갑니다.`,
  noticeCalibration:
    '기준 맞춤에서 자동 불합격을 중지했습니다. 불합격 판정은 모두 재검으로 갑니다.',
  noticeAction: '기준 다시 맞추기',
  /** 결과 화면의 예측 */
  basis: (split: string | null | undefined, random: boolean) =>
    `${random ? `${evaluationName(split)} 사진은 학습한 기간 안에서 무작위로 고른 사진입니다. ` : ''}${split === 'val' ? '검증 사진은 모델을 고르는 데도 쓰였습니다. ' : ''}생산 시기나 촬영 조건이 달라지면 결과도 달라질 수 있습니다. 현장 사진을 확인하면 현장 기준 수치도 함께 보입니다.`,
  dailyRange: (low: number, high: number) =>
    low === high
      ? `95% 범위의 양 끝을 반올림하면 모두 ${ko(low)}장입니다.`
      : `95% 범위 약 ${ko(low)}~${ko(high)}장(사진 수로 생기는 범위만)`,
  goodRejectBound: (
    split: string | null | undefined,
    good: number,
    rejected: number,
    upper: number | null | undefined,
    sampled = false,
  ) =>
    `${evaluationName(split)} 양품 ${ko(good)}장 중 ${sampled ? '표본 확인 전 불합격 후보' : '확인 없이 불합격'} ${ko(rejected)}장 · ${upper == null ? '95% 상한 계산 불가' : `같은 조건에서 최대 ${pct(upper)}로 추정합니다(95% 상한).`}`,
  fieldBatch: (
    photos: number,
    share: number,
    goodRejected: number,
    goodShare: number | null | undefined,
    sampled = false,
  ) =>
    `현장 기준: 사람이 확인한 현장 사진 ${ko(photos)}장에 지금 설정을 적용하면 재검과 표본 확인을 합한 비율 ${pct(share)}, ${sampled ? '표본 확인 전 불합격 후보인' : '확인 없이 불합격되는'} 양품 ${ko(goodRejected)}장${goodShare == null ? '' : `(양품의 ${pct(goodShare)})`}.`,
  fieldBatchLink: '첫날 기준 맞춤에서 보기',
} as const;
