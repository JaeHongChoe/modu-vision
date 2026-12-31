/**
 * 재검 장수의 범위 표시와 "자동 합격까지"(조건별 남은 양, 예상 시점, 허용 뒤 사람이 확인할 양)의 문구.
 * 용어는 messages.ts의 용어집을 따른다: 처음 재검, 확인 대기. 평가 사진의 수는 domain/reviewCount의 세 이름으로 말한다.
 * 예상값에는 `예상`과 근거를 함께 쓴다. 절감이나 시점을 약속하는 문장은 쓰지 않는다.
 */
import { learningUnchecked } from './messages.designated';
import { evaluationName } from './messages.calibration';
import { num } from './domain/num';
import { reviewText } from './domain/reviewCount';

const one = (n: number) => n.toLocaleString('ko-KR', { maximumFractionDigits: 1 });

/** 같은 화면에 서로 다른 재검 장수가 나올 때 무엇을 센 수인지 밝힌다. */
export const countScope = {
  held: '자동 합격 보류 적용',
  allowed: '자동 합격 허용 상태',
  assumed: '자동 합격 허용 가정',
  /** 판정 기준 미리 보기의 재검 칸: 검증 사진 가운데 몇 장이며 어떤 상태를 가정했는가 */
  previewReview: (total: number, assumed: boolean, split: string) =>
    `검증 사진 ${num(total)}장 중 · ${assumed ? `${countScope.assumed} · ` : ''}${split}`,
  testAssumed: '시험 사진의 수치도 자동 합격을 허용한다고 가정했습니다.',
  inspections: '검사 목록의 확인 대기 사진입니다.',
  lineAll:
    '라인 기록 전체의 확인 대기입니다. 다른 사람이 맡은 건과 처리하지 못한 요청도 포함하므로 위의 라인 재검 수보다 많을 수 있습니다.',
  trendsPending: '이 기간에 검사한 사진 중 확인 대기입니다. 비운영 검사는 세지 않습니다.',
} as const;

export const progress = {
  title: '자동 합격까지 남은 조건',
  summary: (met: number, total: number) => `자동 합격 조건 ${num(total)}개 중 ${num(met)}개 충족`,
  columns: { condition: '조건', required: '필요', has: '현재', remaining: '남은 양' },
  metRows: (n: number) => `충족한 조건 ${num(n)}개`,
  allMet: '조건을 모두 충족했습니다.',
  condition: {
    designated: '운영 모델 지정',
    normal_label: '학습 때의 양품 이름표 유지',
    training_basis: '모델의 학습·판정 기준 근거',
    stored_defects: '저장 평가에서 비교한 불량 사진',
    stored_missed: '저장 평가에서 놓친 불량',
    stored_misclassified: '저장 평가에서 양품으로 오분류한 불량',
    stored_locations: '저장 평가에서 위치를 찾지 못한 불량 사진',
    region: '현재 검사 영역의 평가',
    field_defects: '현장에서 확정한 불량 부품',
    field_stop: '자동 합격 중지 사유',
    reentry_defects: '다시 지정한 뒤 확정한 불량 부품',
    reentry_missed: '다시 지정한 뒤 놓친 불량 부품',
    reentry_good: '다시 지정한 뒤 확정한 양품 부품',
    drift: '변화 감지 보류',
    other: '그 밖의 보류 사유',
  },
  /** 시험 사진의 불량을 부품으로 셀 때 (서버가 단위를 part로 준다) */
  storedUnits: '저장 평가의 독립 불량 부품',
  /** 수로 세지 않는 조건의 필요·현재 값 */
  fact: {
    designated: { required: '지정', met: '지정함', unmet: '지정 전' },
    normal_label: { required: '변경 없음', met: '변경 없음', unmet: '변경됨' },
    training_basis: { required: '확인됨', met: '확인됨', unmet: '근거 부족' },
    region: { required: '평가 완료', met: '평가 완료', unmet: '확인 필요' },
    field_stop: { required: '없음', met: '없음', unmet: '있음' },
    drift: { required: '없음', met: '없음', unmet: '보류 중' },
    other: { required: '없음', met: '없음', unmet: '있음' },
  } as Record<string, { required: string; met: string; unmet: string }>,
  amount: (n: number, unit: string | null | undefined) =>
    `${num(n)}${unit === 'part' ? '개' : '장'}`,
  atLeast: (text: string) => `${text} 이상`,
  unmeasured: '미측정',
  /** 앞선 사진 때문에 아직 셀 수 없는 수. 0개로 쓰지 않는다. */
  countHeld: '집계 보류',
  countWaiting: '집계 대기',
  met: '충족',
  unmet: '확인 필요',
  blocked: '이 모델로 충족 불가',
  stopped: '추가 확인만으로 충족 불가',
  waiting: (left: string) => `${left} · 앞선 확인 대기`,
  reason: {
    model_not_designated: '결과를 확인한 뒤 운영 모델로 지정하십시오.',
    learning_check_failed: learningUnchecked,
    patch_model:
      '이 모델 유형은 자동 합격을 지원하지 않습니다. 합격 후보를 모두 사람이 확인합니다.',
    learned_enhancement:
      '학습한 복원 모델을 거친 사진은 자동 합격할 수 없습니다. 합격 후보를 모두 사람이 확인합니다.',
    pretrained_required:
      '승인된 사전 학습 파일로 학습한 모델이 아닙니다. 승인된 파일로 다시 학습하십시오.',
    trained_from_nothing:
      '사전 학습 파일 없이 만든 모델이라 합격 기준이 없습니다. 양품으로 본 사진을 모두 사람이 확인합니다.',
    model_without_pass_cutoff:
      '합격 기준을 정하지 않는 종류의 모델입니다. 양품으로 본 사진을 모두 사람이 확인합니다.',
    more_than_two_labels:
      '이전 버전에서 이름표 3개 이상으로 학습해 합격 기준이 없습니다. 양품으로 본 사진을 모두 사람이 확인합니다.',
    no_training_pass_cutoff:
      '학습할 때 합격 기준을 정하지 못했습니다. 양품으로 본 사진을 모두 사람이 확인합니다.',
    stored_evaluation_required: '저장 평가가 자동 합격 기준을 충족하지 않습니다.',
    no_field_gate:
      '이 모델에는 현장 근거를 셀 판정 기준이 없습니다. 다시 학습한 모델로 확인하십시오.',
    stored_missed: '놓친 불량이 있으면 충족할 수 없습니다. 불량 사진을 보강해 다시 학습하십시오.',
    stored_misclassified:
      '불량을 양품으로 오분류하면 충족할 수 없습니다. 불량 사진을 보강해 다시 학습하십시오.',
    stored_defects: '불량 사진을 추가하고 다시 학습하면 새 평가로 확인합니다.',
    calibration_processing_failed:
      '점수를 계산하지 못한 검증 사진이 있어 판정 기준을 확인할 수 없습니다. 원본을 확인하고 다시 학습하십시오.',
    insufficient_good_score_variation:
      '양품 사진의 점수가 구분되지 않아 판정 기준을 정할 수 없습니다. 양품 사진을 보강해 다시 학습하십시오.',
    earlier_review:
      '앞선 검사에 확인하지 않은 사진이 있습니다. 확인을 마치면 이후에 확정한 불량을 반영합니다.',
    deleted_review: '삭제한 검사에 확인하지 않은 사진이 있어 현장 근거를 모두 반영할 수 없습니다.',
    reentry_missed: '판정이 맞으면 이 모델로는 충족할 수 없습니다. 해당 판정을 다시 확인하십시오.',
    unknown: '보류 사유를 확인하지 못했습니다. 관리자에게 문의하십시오.',
  } as Record<string, string>,
  /** 놓친 불량이 필요한 수를 바꾼 경우. 확인한 수가 사라지지 않는다는 점도 밝힌다. */
  raised: (missed: number, base: number, required: number) =>
    `놓친 불량 부품 ${num(missed)}개가 있어 필요한 불량 부품이 ${num(base)}개에서 ${num(required)}개로 늘었습니다. 이미 확인한 수는 유지됩니다.`,
  missRule: '불량을 놓치면 필요한 수가 늘고, 자동 합격이 중지될 수 있습니다.',
  resetRule:
    '모델, 합격 기준, 양품 이름표, 검사 영역 중 하나를 바꾸면 현장에서 확정한 불량 부품을 0개부터 다시 셉니다.',

  pace: {
    title: '예상 시점',
    /** 접힌 카드의 한 줄 */
    short: (days: number | null) =>
      days === null ? '예상 시점: 1년 이상' : `예상 시점: 약 ${num(days)}일 뒤`,
    shortNone: '예상 시점: 자료 부족',
    estimate: (window: number, parts: number, days: number | null) =>
      `최근 ${num(window)}일 동안 확정한 불량 부품 ${num(parts)}개의 속도가 이어지고 불량을 놓치지 않으면, 필요한 수를 채우는 데 ${days === null ? '1년 이상 걸립니다' : `약 ${num(days)}일이 걸립니다`}.`,
    range: (low: number, high: number | null) =>
      `확정한 수가 적을수록 범위가 넓습니다. 95% 범위: ${num(low)}일 ~ ${high === null ? '1년 이상' : `${num(high)}일`}.`,
    caution: '예상값입니다. 이 시점에 자동 합격을 허용한다는 뜻이 아닙니다.',
    notEnough: (window: number, parts: number, minDays: number, minParts: number) =>
      `자료 부족. 최근 ${num(window)}일 동안 확정한 불량 부품은 ${num(parts)}개입니다. ${num(minDays)}일 이상의 기록과 ${num(minParts)}개 이상의 불량 부품이 있어야 계산합니다.`,
    noRecords: (minDays: number, minParts: number) =>
      `자료 부족. 현재 기준으로 검사한 기록이 없습니다. ${num(minDays)}일 이상의 기록과 ${num(minParts)}개 이상의 불량 부품이 있어야 계산합니다.`,
    firstDay: (parts: number, minDays: number, minParts: number) =>
      `자료 부족. 현재 기준의 검사 기록이 아직 하루치가 되지 않습니다. 확정한 불량 부품은 ${num(parts)}개입니다. ${num(minDays)}일 이상의 기록과 ${num(minParts)}개 이상의 불량 부품이 있어야 계산합니다.`,
    otherConditions: '계산하지 않음. 현장 확인만으로 충족할 수 없는 조건이 남아 있습니다.',
    waiting: '계산하지 않음. 앞선 검사의 확인을 마치면 계산합니다.',
  },

  opened: {
    /** 양품 평가 사진이 적은 모델: 어림값과 범위를 함께 적는다 */
    ranged: (per: number, range: string) =>
      `허용 후 1,000장 중 사람이 확인할 양(예상): 약 ${num(per)}장 · ${range}`,
    title: '자동 합격을 허용한 뒤 사람이 확인할 양',
    /** 95% 범위는 지금 확인할 양의 줄(messages.calibration의 dailyRange) 한 곳에만 적는다. */
    short: (now: number | null, after: number) =>
      now === null
        ? `허용 후 사람이 확인할 양: 1,000장 중 약 ${num(after)}장(예상)`
        : `사람이 확인할 양: 1,000장 중 약 ${num(now)}장 → 허용 후 약 ${num(after)}장(예상)`,
    /** 허용해도 줄지 않는 경우. 늘어난 수로 화살표를 그리지 않고 말과 이유로 적는다. */
    noGain: (photos: number, passed: number, sample: number) =>
      `허용 후 사람이 확인할 양(예상): 지금 판정 기준에서는 줄지 않습니다. 평가 사진 ${num(photos)}장 중 합격 후보가 ${num(passed)}장${sample > 0 ? `이고, 표본으로 확인할 사진 약 ${one(sample)}장이 더해지기 때문입니다.` : '이기 때문입니다.'}`,
    basis: (split: string | null | undefined, photos: number, review: number, sample: number) =>
      `${evaluationName(split)} 사진 ${num(photos)}장에 현재 판정 기준을 적용한 예상입니다. ${reviewText({ modelReview: review })}과 표본 확인 약 ${one(sample)}장을 더했습니다(${countScope.assumed}).`,
    caution:
      '현장의 불량 비율이나 사진 조건이 평가 사진과 다르면 달라집니다. 확인할 양이 줄어든다고 보장하지 않습니다.',
    unavailable: {
      cannot_open: '이 모델은 자동 합격을 지원하지 않아 계산하지 않습니다.',
      evaluation_missed:
        '이 모델은 저장 평가에서 불량을 놓치거나 잘못 판정해 계산하지 않습니다. 불량 사진을 보강해 다시 학습하십시오.',
      no_scores: '현재 판정 기준을 적용할 수 있는 평가 사진이 없어 계산할 수 없습니다.',
      missing_good: '평가 사진에 양품이 없어 계산할 수 없습니다.',
      missing_defect: '평가 사진에 불량이 없어 계산할 수 없습니다.',
    } as Record<string, string>,
  },
} as const;
