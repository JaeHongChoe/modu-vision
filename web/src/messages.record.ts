import type { CurrentEvaluation, EvaluationRequired } from './api/generated';
import type { EvaluationFilesNotice, InputChange } from './api/types';
import { formatDateTime } from './domain/format';
import { num } from './domain/num';
import type { ReindexCounts } from './domain/reindex';
import { reviewText, type ReviewCounts } from './domain/reviewCount';
/**
 * 학습 자료 기록(모델마다 학습할 때 고정한 사진·이름표·분할), 현재 기준으로 다시 평가, 모델 비교의 상태,
 * 학습 접수 뒤 자료 준비, 원본 확인 실패, 기존 사진 원본 옮기기의 문구.
 * 어조와 용어는 messages.ts 머리의 용어집을 따른다. 한 상태는 한 문장으로 말한다.
 */

/** 다시 평가에서 뺀 사진의 이유 */
const EXCLUSION: Record<string, string> = {
  removed: '지움',
  replaced: '파일이 바뀜',
  unlabelled: '이름표 없음',
  processing_failed: '채점 실패',
};

const counted = (value?: number | null) => (value == null ? '미측정' : `${num(value)}장`);

type Changes = Pick<InputChange, 'added' | 'removed' | 'edited' | 'splitOnlyCount' | 'count'>;

function breakdown({ added, removed, edited, splitOnlyCount }: Changes) {
  const other = edited - (splitOnlyCount ?? 0);
  return [
    added > 0 && `추가 ${num(added)}장`,
    removed > 0 && `삭제 ${num(removed)}장`,
    other > 0 &&
      (splitOnlyCount === null
        ? `학습 자료 변경 ${num(other)}장`
        : `이름표나 파일 변경 ${num(other)}장`),
    splitOnlyCount && `학습·평가 배정만 변경 ${num(splitOnlyCount)}장`,
  ]
    .filter(Boolean)
    .join(' · ');
}

function photoChanges(change: Changes) {
  const { count, added, removed, edited, splitOnlyCount } = change;
  const n = num(count);
  if (added === count) return `사진 ${n}장이 추가되었습니다.`;
  if (removed === count) return `사진 ${n}장이 삭제되었습니다.`;
  if (splitOnlyCount === count) return `사진 ${n}장의 학습·평가 배정만 바뀌었습니다.`;
  if (edited === count && splitOnlyCount === null) return `사진 ${n}장의 학습 자료가 바뀌었습니다.`;
  if (edited === count && !splitOnlyCount) return `사진 ${n}장의 이름표나 파일이 바뀌었습니다.`;
  return `사진 ${n}장이 바뀌었습니다(${breakdown(change)}).`;
}

type Orientation = {
  status: 'affected' | 'unknown' | 'inputs' | 'files';
  change?: EvaluationRequired['change'];
  photos: number;
  unread: number;
  canReevaluate: boolean;
  /** 서버가 사진을 아직 확인하고 있다. 다시 평가할 일이 아니다. */
  checking?: boolean;
};
type Learned = Omit<Orientation, 'canReevaluate'>;

function inputChange({ change, photos }: Orientation) {
  switch (change) {
    case 'labels':
      return `평가한 뒤 사진 ${num(photos)}장의 이름표가 바뀌었습니다.`;
    case 'photos':
      return `평가한 뒤 사진 ${num(photos)}장의 파일이 바뀌었습니다.`;
    case 'gone':
      return `평가한 사진 ${num(photos)}장이 현재 목록에 없습니다.`;
    case 'good':
      return '평가한 뒤 양품 이름표가 바뀌었습니다.';
    case 'region':
      return '평가한 뒤 검사 영역이 바뀌었습니다.';
    case 'criterion':
      return '다시 평가한 뒤 판정 기준이 바뀌었습니다.';
    default:
      return '평가에 사용한 사진 기록을 확인할 수 없습니다.';
  }
}

const CHECKING =
  '확인은 자동으로 진행되며 자동 합격은 보류됩니다. 확인이 끝난 뒤 이 화면을 다시 여십시오.';

/** 다시 평가하거나 학습할 권한이 없는 역할에게: 이 평가를 누가 어떻게 바로잡는가 */
const reevaluationBy = (canReevaluate: boolean) =>
  canReevaluate
    ? '담당자가 다시 평가해야 합니다.'
    : '다시 평가할 시험 사진이 없어 담당자가 다시 학습해야 합니다.';

const RETRAIN = '다시 평가할 시험 사진이 없으므로 다시 학습하십시오.';

const RETRY_ORIGINAL =
  '원본을 열지 못한 사진은 서버가 자동으로 다시 확인합니다. 이 안내가 계속 남으면 ';

/** 학습 사진의 방향이 맞지 않는 모델에는 새 학습만 남는다. 학습할 수 없는 사람에게는 누가 하는지 말한다 (R745) */
const trainAgain = (readOnly: boolean) =>
  readOnly ? '담당자가 다시 학습해야 합니다.' : '다시 학습하십시오.';
const retryTraining = (readOnly: boolean) =>
  `${RETRY_ORIGINAL}${trainAgain(readOnly)} 이 모델의 자동 합격은 보류됩니다.`;

export const record = {
  learningCheckFailed:
    '학습 성과를 자동으로 확인하지 못했습니다. 검증 사진의 결과를 직접 확인한 뒤 사용하십시오. 다시 학습하여 확인될 때까지 합격 후보는 사람이 확인합니다.',
  /* 결과·모델 목록의 기록 한 줄 */
  trainingFigures: '학습 당시 사진과 이름표로 계산한 수치입니다.',
  frozen: '숫자는 학습할 때 고정한 사진과 이름표로 낸 값입니다.',
  legacy:
    '학습 자료 기록이 없는 이전 모델입니다. 평가한 사진이 학습 때의 사진인지 비교할 수 없었습니다. 숫자는 학습 당시 값이며 다시 평가할 수 없습니다.',
  legacyTag: '자료 기록 없음',
  legacyTagNote:
    '이 모델은 학습할 때의 사진·이름표 기록이 없어 비교하거나 다시 평가할 수 없습니다.',
  changed: (change: Changes) => `그 뒤 ${photoChanges(change)} 다음 학습부터 반영됩니다.`,
  unchanged: '그 뒤 바뀐 사진은 없습니다.',
  originalLabels: '학습 당시 이름표',
  originalAreaAndLabels: '학습 당시 검사 영역과 이름표',
  changesFailed: '학습 후 바뀐 사진이 있는지 확인하지 못했습니다.',
  changedSince: (change: Changes) => `학습 후 ${photoChanges(change)}`,
  checkRecord: '평가 기록 확인',
  lastReview: '마지막으로 다시 평가한 결과',
  reviewDetails: '다시 평가한 기록 보기',
  testUse: (used: number, total: number) => `시험 사진 ${num(total)}장 중 ${num(used)}장 사용`,

  /* 저장한 평가가 검사와 다른 방향으로 읽은 사진. 다시 평가하면 없어진다. */
  orientation: (
    { status, photos, unread, canReevaluate, checking, change }: Orientation,
    /** 다시 평가하거나 학습할 권한이 없는 사람에게 보인다 */
    readOnly = false,
  ) =>
    status === 'inputs'
      ? inputChange({ status, change, photos, unread, canReevaluate }) +
        ' 이전 평가 수치는 현재 검사 성능을 나타내지 않습니다.' +
        (readOnly ? ` ${reevaluationBy(canReevaluate)}` : '')
      : checking
        ? `저장된 평가가 사진을 검사와 같은 방향으로 읽었는지 확인하고 있습니다. ${CHECKING}`
        : status === 'affected'
          ? `평가 사진 중 방향 정보가 있는 ${num(photos)}장을 검사와 다른 방향으로 읽어 이 평가의 수치는 검사 성능을 나타내지 않습니다. ` +
            (readOnly
              ? reevaluationBy(canReevaluate)
              : canReevaluate
                ? '다시 평가하면 검사가 보는 방향으로 수치를 계산합니다. 다시 평가한 결과는 자동 합격의 근거로 쓰지 않습니다.'
                : RETRAIN)
          : `평가 사진 ${num(unread)}장의 방향 정보를 확인하지 못해 이 평가의 수치가 검사 성능을 나타내는지 알 수 없습니다. ` +
            RETRY_ORIGINAL +
            (readOnly
              ? reevaluationBy(canReevaluate)
              : canReevaluate
                ? '다시 평가하십시오. 다시 평가한 결과는 자동 합격의 근거로 쓰지 않습니다.'
                : '다시 학습하십시오.'),
  /* 학습 사진의 방향 정보를 반영하지 않은 모델. 새로 학습할 때까지 남는다. */
  orientationTraining: ({ status, photos, unread, checking }: Learned, readOnly = false) =>
    checking
      ? `이 모델이 검사와 같은 방향의 사진으로 학습되었는지 확인하고 있습니다. ${CHECKING}`
      : status === 'affected'
        ? `이 모델은 학습 사진 중 ${num(photos)}장의 방향 정보가 반영되지 않은 상태로 학습되었습니다. 검사에서는 방향을 바로잡은 사진을 봅니다. ${trainAgain(readOnly)} 이 모델의 자동 합격은 보류됩니다.`
        : `학습 사진 ${num(unread)}장의 방향 정보를 확인하지 못해 이 모델이 검사와 같은 방향의 사진으로 학습되었는지 알 수 없습니다. ${retryTraining(readOnly)}`,
  /** 평가 수치는 기준을 충족해도 자동 합격이 열리지 않는 이유. 지정 창과 예상량이 수치 옆에 쓴다. */
  trainingHold: ({ status, photos, unread, checking }: Learned) =>
    checking
      ? '학습 사진의 방향을 확인하고 있어 자동 합격을 보류합니다. 확인은 자동으로 진행됩니다.'
      : status === 'affected'
        ? `학습 사진 ${num(photos)}장을 검사와 다른 방향으로 학습한 모델입니다. 평가 수치와 관계없이 이 모델의 자동 합격은 보류되며 합격 후보는 사람이 확인합니다. 다시 학습하십시오.`
        : `학습 사진 ${num(unread)}장의 방향 정보를 확인하지 못한 모델입니다. ${retryTraining(false)}`,
  trainingHeld: '학습 사진의 방향으로 인한 보류 · 합격 후보 재검',

  /**
   * 저장한 평가의 수치를 지금의 성능으로 쓰지 않는 자리마다 같은 말로 쓴다.
   * 다시 평가할 수 없고 다시 평가한 기록도 없으면 남은 일은 다시 학습이다 (R745).
   */
  reevaluateFirst: (f: {
    status?: string;
    checking?: boolean;
    canReevaluate?: boolean;
    reevaluatedAt?: string | null;
  }) =>
    f.checking
      ? f.status === 'files'
        ? '모델 파일 확인 중'
        : '방향 확인 중'
      : f.canReevaluate === false && !f.reevaluatedAt
        ? '다시 학습 필요'
        : '다시 평가 필요',
  currentEvaluation: ({ evaluatedAt, evaluated, metrics: m }: CurrentEvaluation) =>
    `재평가 · ${formatDateTime(evaluatedAt)} · 시험 사진 ${counted(evaluated)} · ` +
    // 양품 이름표가 없는 종류 분류에는 놓친 불량이 없다. 정답 수를 말한다.
    (m.defects == null && m.goods == null && m.wrong != null
      ? `정답 ${num(evaluated - m.wrong)} / ${counted(evaluated)}`
      : `놓친 불량 ${counted(m.missed)} · ${reviewText(m)}`),
  previousEvaluation: (at?: string | null) =>
    `이전 평가 기록 · ${at ? formatDateTime(at) : '평가 시각 미기록'} · 현재 검사 성능 아님`,
  earlierRecord: '이전 평가 기록 · 현재 검사 성능 아님',
  reevaluateWhy: (
    f: Orientation & { evaluatedAt?: string | null; reevaluatedAt?: string | null },
    /** 다시 평가하거나 학습할 권한이 없는 사람에게 보인다: 시키지 않고 누가 하는지 말한다 */
    readOnly = false,
  ) =>
    f.status === 'files' && f.checking
      ? '파일 확인이 끝나면 현재 평가 수치를 표시합니다.'
      : f.status === 'files' || f.status === 'inputs'
        ? (f.status === 'files'
            ? '지금의 모델 파일로 평가했는지 확인할 수 없습니다.'
            : inputChange(f)) +
          (f.reevaluatedAt
            ? ' 다시 평가한 수치는 결과 확인의 평가 기록에 있습니다.'
            : readOnly
              ? ` ${reevaluationBy(f.canReevaluate)}`
              : f.canReevaluate
                ? ' 결과 확인에서 다시 평가하십시오.'
                : ` ${RETRAIN}`)
        : f.checking
          ? `평가 사진의 방향을 확인하고 있습니다. ${CHECKING}`
          : (f.status === 'affected'
              ? `저장된 평가가 방향 정보가 있는 사진 ${num(f.photos)}장을 검사와 다른 방향으로 읽어 현재 검사 성능을 알 수 없습니다.`
              : `저장된 평가에서 사진 ${num(f.unread)}장의 방향을 확인하지 못해 현재 검사 성능을 알 수 없습니다.`) +
            (f.reevaluatedAt
              ? ' 다시 평가한 수치는 결과 확인의 평가 기록에 있습니다. 다시 평가한 결과는 자동 합격의 근거로 쓰지 않습니다.'
              : readOnly
                ? ` ${reevaluationBy(f.canReevaluate)}`
                : f.canReevaluate
                  ? ' 결과 확인에서 다시 평가하십시오.'
                  : ` ${RETRAIN}`),

  /** 평가는 그 평가가 읽은 모델 파일에만 쓴다. 지금의 파일로 한 평가인지 모를 때 지정 창과 결과 확인이 같은 말을 한다 */
  evaluationFiles: (f: EvaluationFilesNotice, onResult = false) => {
    if (f.status === 'noted')
      return `표시한 평가가 지금의 모델 파일로 한 것인지는 확인할 수 없습니다. 이 버전을 처음 시작한 ${formatDateTime(f.notedAt)}에 파일을 기록했고, 그 뒤에 바뀌면 알립니다.`;
    const what =
      f.status === 'other'
        ? '표시한 평가는 지금의 모델 파일로 한 것이 아닙니다.'
        : '표시한 평가를 지금의 모델 파일로 한 것인지 기록이 없습니다.';
    const next = f.reevaluatedAt
      ? `지금 파일의 결과는 ${formatDateTime(f.reevaluatedAt)}에 다시 평가한 기록에 있습니다.`
      : f.canReevaluate
        ? `지금 파일의 결과를 보려면 ${onResult ? '' : '결과 확인에서 '}다시 평가하십시오.`
        : '다시 평가할 시험 사진이 없습니다.';
    return `${what} ${next} 다시 평가한 결과는 자동 합격의 근거로 쓰지 않습니다.`;
  },

  /* 현재 기준으로 다시 평가 */
  reevaluate: '현재 기준으로 다시 평가',
  reevaluateNote:
    '학습 당시 시험 사진 가운데 남아 있는 사진을 지금 이름표로 다시 채점합니다. 학습 당시 결과는 그대로 남습니다.',
  reevaluating: '다시 평가하는 중…',
  waiting: '서버의 평가 순서를 기다리는 중입니다.',
  evaluating: '시험 사진을 채점하는 중입니다. 이 화면을 떠나도 서버에서 계속합니다.',
  reevaluated: '다시 평가했습니다.',
  evaluationFailed: '평가하지 못했습니다.',
  noTestPhotos: '이 모델은 학습 때 나눠 둔 시험 사진이 없어 다시 평가할 수 없습니다.',
  history: (n: number) => `다시 평가한 기록 ${num(n)}건`,
  historyLoading: '기록을 불러오는 중…',
  historyFailed: '다시 평가한 기록을 불러오지 못했습니다.',
  retryHistory: '저장한 기록 다시 불러오기',
  kindName: (name: string) => `‘${name}’`,
  wrongPhotos: '오분류 사진 보기',
  wrongTitle: '다시 평가할 때 잘못 분류한 사진',
  wrongFailed: '오분류 사진을 불러오지 못했습니다.',
  wrongMismatch: '평가 기록과 오분류 사진 수가 다릅니다. 평가 기록을 확인하십시오.',
  missedPhotos: '놓친 사진 보기',
  missedTitle: '다시 평가할 때 놓친 불량',
  missedFailed: '놓친 사진을 불러오지 못했습니다.',
  missedMismatch: '평가 기록과 놓친 사진 수가 다릅니다. 평가 기록을 확인하십시오.',
  missedLabel: '다시 평가한 이름표',
  missedPrediction: '모델 예측',
  missedVerdict: '기준 판정',
  missedRouting: '당시 설정 반영',
  colWhen: '때',
  colWho: '평가한 사람',
  colPhotos: '쓴 시험 사진',
  colResult: '결과',
  photos: (used: number, total: number) =>
    `${used.toLocaleString('ko-KR')} / ${total.toLocaleString('ko-KR')}장`,
  excluded: (parts: string) => `뺀 사진: ${parts}`,
  exclusionCounts: (reasons: Record<string, string>) => {
    const counts = new Map<string, number>();
    for (const r of Object.values(reasons)) counts.set(r, (counts.get(r) ?? 0) + 1);
    return [...counts].map(([r, n]) => `${EXCLUSION[r] ?? r} ${num(n)}장`).join(' · ');
  },
  partial: '부분 평가',
  partialNote:
    '학습 당시 시험 사진의 90% 미만으로 평가했거나 채점에 실패한 사진이 있습니다. 다른 모델과 순위를 매기는 데 쓰지 마십시오.',
  unscored: '채점하지 못한 사진이 있습니다. 원본과 모델을 확인한 뒤 다시 평가하십시오.',
  unknown: '평가 결과를 확인할 수 없습니다.',
  noneLeft: '평가할 사진이 남지 않았습니다',
  resultCorrect: (correct: number, total: number | null) =>
    total === null ? `정답 ${num(correct)}장` : `정답 ${num(correct)} / ${num(total)}장`,
  resultInspection: (
    missed?: number | null,
    rejects?: number | null,
    review: ReviewCounts = {},
    reason?: 'normal_label_changed' | 'no_defects',
  ) =>
    `놓친 불량 ${counted(missed)} · 과검출 ${counted(rejects)} · ${reviewText(review)}` +
    (reason === 'normal_label_changed'
      ? ' · 평가 당시의 양품 이름표가 모델의 학습 기록과 일치하지 않습니다. 현재 양품 이름표로 다시 학습하십시오.'
      : reason === 'no_defects'
        ? ' · 시험 사진의 불량 이름표를 확인하십시오.'
        : ''),

  /** 판정 기준을 학습 뒤에 바꿨을 때: 결과 표는 학습 때 기준, 새 판정·검사는 지금 기준 */
  thresholdFrozen: (training: string, current: string) =>
    `저장된 평가 결과는 학습 당시 기준 ${training}로 계산했습니다. 현재 기준 ${current}는 새 판정과 검사에 씁니다.`,

  /** 영역 분할: 저장된 평가를 지금 기준에서 다시 센다 */
  countedAgain: (training: string, current: string) =>
    `저장된 평가는 학습 당시 기준 ${training}로 계산했습니다. 이 화면의 수치는 현재 기준 ${current}에서 다시 계산한 결과입니다.`,

  /* 모델 비교의 상태: 한 문장씩 */
  compare: {
    sameManifest: '같은 사진·이름표·설정으로 학습한 모델들입니다.',
    samePhotos: (validation: boolean) =>
      `같은 ${validation ? '검증' : '시험'} 사진을 각 모델이 학습할 때의 이름표로 채점했습니다.`,
    differentLabels: (n: number, validation: boolean, classification: boolean) =>
      `같은 ${validation ? '검증' : '시험'} 사진이지만 ${n.toLocaleString('ko-KR')}장의 정답 이름표가 모델마다 달라 순위를 매기지 않습니다.` +
      (classification ? ' 양품으로 지정한 이름표가 다른 경우도 포함합니다.' : ''),
    notComparable:
      '평가 사진 구성이나 학습 자료 기록이 달라 비교할 수 없습니다. 사진과 이름표 구성이 같은 모델을 고르십시오.',
    legacy: '학습 자료 기록이 없는 이전 모델은 비교할 수 없습니다.',
    waiting: '비교 순서를 기다리는 중입니다.',
    evaluating: '모델마다 평가 사진을 채점하는 중입니다. 이 화면을 떠나도 서버에서 계속합니다.',
    noRank: '순위 없음',
  },

  /* 학습 중 편집 */
  duringTraining:
    '학습 중에도 사진과 이름표를 고칠 수 있습니다. 지금 고친 것은 다음 학습부터 반영됩니다.',
  duringTrainingCount: (change: Changes) =>
    change.added || change.removed || change.splitOnlyCount || change.splitOnlyCount === null
      ? `학습 중입니다. 학습을 시작한 뒤 ${photoChanges(change)} 다음 학습부터 반영됩니다.`
      : `학습 중입니다. 학습을 시작한 뒤 고친 사진 ${num(change.count)}장은 다음 학습부터 반영됩니다.`,
  duringTrainingNone: '학습 중입니다. 지금 고치는 사진과 이름표는 다음 학습부터 반영됩니다.',
  trainingOpen: '학습 진행 보기',

  /* 학습 접수 뒤 자료 준비 (작업 안의 진행) */
  prep: {
    transferring: (checked: string, total: string) =>
      `기존 사진 원본을 보관하는 중 · ${num(checked)} / ${num(total)}장`,
    verifying: (checked: string, total: string) =>
      `사진 원본을 확인하는 중 · ${num(checked)} / ${num(total)}장`,
    preparing: '학습 자료를 만드는 중',
    left: (text: string) => ` · ${text} 남음`,
    lead: '학습은 접수되었습니다. 서버가 접수 시점의 사진과 이름표로 학습 자료를 준비합니다.',
  },

  /* 원본 확인 실패 (photo_integrity) */
  integrity: {
    title: '사진 원본을 확인하지 못해 학습을 멈췄습니다',
    lead: (n: number) =>
      `서버에 보관한 원본이 없거나 내용이 달라진 사진 ${n.toLocaleString('ko-KR')}장이 있습니다. 사진 폴더의 파일이 프로그램 밖에서 바뀌었을 수 있습니다.`,
    photos: '확인하지 못한 사진',
    more: (n: number) => `외 ${n.toLocaleString('ko-KR')}장`,
    fixAdmin:
      '관리 › 저장 공간에서 이 프로젝트의 사진 폴더를 확인하고 재색인한 뒤 다시 학습하십시오.',
    fixMember: '관리자에게 이 프로젝트의 사진 폴더 확인과 재색인을 요청한 뒤 다시 학습하십시오.',
    open: '저장 공간 열기',
  },

  /* 관리 › 저장 공간: 기존 사진 원본 옮기기와 사진 폴더 확인 */
  originals: {
    title: '사진 원본',
    project: (name: string, id: string) => `프로젝트 ‘${name}’ (번호 ${id})`,
    lead: '학습은 서버에 보관한 사진 원본을 씁니다. 사진 폴더를 프로그램 밖에서 바꿨다면 현재 파일과 보관한 원본을 먼저 확인하십시오.',
    running: (checked: string, total: string) =>
      `기존 사진 원본을 보관 저장소로 옮기는 중 · ${num(checked)} / ${num(total)}장`,
    left: (text: string) => ` · 약 ${text} 남음`,
    done: '기존 사진 원본의 보관 절차를 마쳤습니다. 현재 사진과 색인은 사진 폴더 확인에서 대조할 수 있습니다.',
    queued: '사진 원본 보관을 준비하는 중입니다.',
    partial: (n: number) =>
      `이전 보관 작업에서 사진 ${n.toLocaleString('ko-KR')}장의 원본을 옮기지 못했습니다. 현재 상태는 사진 폴더 확인에서 다시 확인하십시오.`,
    failedList: '옮기지 못한 사진',
    more: (n: number) => `더 보기 · ${num(n)}장 남음`,
    incomplete: '사진 원본 보관 상태를 확인하지 못했습니다. 사진 폴더를 확인하십시오.',
    changed:
      '사진 폴더의 파일과 색인이 다르거나 폴더에 바로 가기가 있습니다. 사진과 백업을 대조하십시오. 의도한 변경일 때만 재색인하십시오.',
    verify: '사진 폴더 확인',
    verifying: '확인하는 중…',
    verified: (n: number) => `사진 ${n.toLocaleString('ko-KR')}장이 색인과 같습니다.`,
    reindex: '재색인',
    reindexing: '재색인하는 중…',
    previewing: '변경 내용 확인 중…',
    incompletePlan:
      '재색인할 프로젝트와 사진 수를 확인할 수 없습니다. 프로젝트를 확인한 뒤 재색인을 다시 선택하십시오.',
    total: (plan: ReindexCounts) =>
      `현재 ${num(plan.registered)}장 → 재색인 후 ${num(plan.indexed)}장`,
    changes: (plan: ReindexCounts) =>
      `유지 ${num(plan.unchanged)}장 · 변경 ${num(plan.changed)}장 · 추가 ${num(plan.added)}장 · 목록에서 제외 ${num(plan.missing)}장`,
    effects: (plan: ReindexCounts) => {
      if (!plan.indexed)
        return plan.registered
          ? '모든 사진이 목록에서 빠집니다. 사진이 사라진 이유를 먼저 확인하십시오.'
          : '사진 폴더와 색인이 모두 비어 있습니다.';
      if (plan.added || plan.changed)
        return '그대로인 사진은 번호와 확인 기록을 유지합니다. 바뀌거나 새로 생긴 사진은 새 번호를 받습니다. 이름표와 표시를 다시 확인하십시오.';
      if (plan.missing)
        return '폴더에 없는 사진은 목록에서 빠집니다. 남은 사진의 번호와 확인 기록은 유지됩니다.';
      return '사진 목록과 번호, 확인 기록은 그대로입니다. 보관한 원본이 빠졌다면 현재 사진으로 다시 보관합니다.';
    },
    next: (n: number) => `새 번호를 받은 사진 ${num(n)}장의 이름표와 표시를 확인하십시오.`,
    photos: '사진과 이름표 보기',
    movement: '이동하거나 이름을 바꾼 파일은 기존 목록에서 빠지고 새 사진으로 등록됩니다.',
    check: (plan: ReindexCounts) =>
      plan.added || plan.changed || plan.missing
        ? '의도한 변경인지 사진 폴더와 백업을 확인하십시오.'
        : '사진 폴더와 백업을 확인하십시오.',
    inspect: '사진 원본 확인',
    receiptMissing: '사진 수가 기록되지 않았습니다. 사진 원본에서 다시 확인하십시오.',
    reindexed: (n: number) => `사진 ${n.toLocaleString('ko-KR')}장으로 색인을 다시 만들었습니다.`,
    reindexTitle: '사진 폴더로 색인을 다시 만드시겠습니까?',
    reindexConfirm: '재색인',
    keep: '취소',
  },
} as const;

/** 초 → "3분", "1시간 20분" (남은 시간·허용량이 풀리는 때) */
export function durationText(seconds: number): string {
  const s = Math.max(1, Math.round(seconds));
  if (s < 60) return `${s}초`;
  const minutes = Math.round(s / 60);
  if (minutes < 60) return `${minutes}분`;
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return m ? `${h}시간 ${m}분` : `${h}시간`;
}

/** 지금부터 seconds 뒤의 시각: 오늘이면 "14:32", 아니면 "12월 4일 14:32" */
export function clockAfter(seconds: number, now = new Date()): string {
  const at = new Date(now.getTime() + seconds * 1000);
  const hm = `${String(at.getHours()).padStart(2, '0')}:${String(at.getMinutes()).padStart(2, '0')}`;
  return at.toDateString() === now.toDateString()
    ? hm
    : `${at.getMonth() + 1}월 ${at.getDate()}일 ${hm}`;
}

/** 계정 허용량 거절 (서버 code upload_quota · job_quota) */
export const allowance = {
  /** 남은 양 (조회 시점의 값. 동시에 올리는 요청이 있으면 실제 접수는 응답을 따른다) */
  uploadsLeft: (files: number, bytes: string, window: string) =>
    `최근 ${window} 기준으로 더 올릴 수 있는 파일 ${num(files)}개 · 약 ${bytes}`,
  uploadsOut: (window: string) =>
    `최근 ${window} 동안 올린 파일 수나 용량이 계정 한도에 도달했습니다. 이전에 올린 파일이 집계 기간에서 빠지면 다시 올릴 수 있습니다.`,
  jobsLeft: (left: number, limit: number) =>
    `이 계정이 동시에 맡길 수 있는 학습·검사 작업: ${limit.toLocaleString('ko-KR')}건 중 ${left.toLocaleString('ko-KR')}건 남음`,
  jobsOut: (limit: number) =>
    `이 계정은 학습·검사 작업을 동시에 ${limit.toLocaleString('ko-KR')}건까지 맡길 수 있으며 지금 모두 쓰고 있습니다. 진행 중인 작업이 하나 끝나면 시작할 수 있습니다.`,
  window: (seconds: number) =>
    seconds === 86400
      ? '24시간'
      : seconds % 3600 === 0
        ? `${seconds / 3600}시간`
        : durationText(seconds),
  upload: (seconds: number | null, window?: string) =>
    seconds === null
      ? '한 번에 보낼 수 있는 파일 수나 용량을 넘었습니다. 폴더를 나눠 올리십시오.'
      : `이 계정에서 ${window ? window + ' 동안 ' : ''}올린 파일 수나 용량이 한도를 넘었습니다. 약 ${durationText(seconds)} 뒤(${clockAfter(seconds)})부터 다시 올릴 수 있습니다.`,
  jobs: '이 계정이 동시에 맡길 수 있는 학습·검사 작업 수에 닿았습니다. 진행 중인 작업이 하나 끝나면 바로 다시 시작할 수 있습니다.',
} as const;
