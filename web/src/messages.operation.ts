/**
 * 운영: 운영 모델 지정과 그 이력, 비운영 검사. 어조는 합니다체.
 * 용어: 운영 모델(사람이 지정한, 실시간 검사·라인 판정에 쓰는 모델 하나), 지정 이력, 비운영 검사(운영 모델이 아닌 모델의 일회 검사).
 * 정책: 불량은 합격시키면 안 됩니다. 과검출은 자동 불합격을 멈추지 않으면 사람 확인 없이 처리될 수 있습니다.
 */
import type { ReentryEvidence } from './api/generated';
import type { DesignationOrigin, ValidationFacts } from './api/designation';
import type { FieldAssessment, LaterResults } from './api/generated';
import { particle } from './domain/josa';
import { formatDateTime, formatShortId } from './domain/format';
import { num } from './domain/num';
import {
  designatedModel,
  modelFiles,
  modelFilesNotice,
  type OperatingModel,
} from './messages.designated';
import { inputState } from './messages.inputState';
import { classReview } from './messages.routing';

const facts = (f: ValidationFacts) =>
  (f.misclassifiedDefects == null ? '' : `${classReview.count(f.misclassifiedDefects)} · `) +
  (f.split === 'test' ? '시험 ' : f.split === 'val' ? '검증 ' : '') +
  `불량 ${num(f.defects)}장 중 놓친 불량 ${num(f.missed)}장` +
  (f.overcalls === null ? '' : ` · 과검출 ${num(f.overcalls)}장`);

export const operation = {
  unlinkedTitle: (name: string, count: number) =>
    `${name} · 작업 기록과 맞지 않는 검사 ${num(count)}건`,
  unlinkedBody:
    '해당 검사는 검사 목록과 재검 수에서 빠져 있으며 실시간 검사는 재개되지 않습니다. 설치 관리자에게 복구를 요청하십시오. 관리자는 원본을 보존하고 같은 시점의 프로젝트와 사용자 데이터 폴더를 함께 복구한 뒤 서버를 다시 시작하십시오.',
  label: '운영 모델',
  none: '운영 모델을 지정하지 않았습니다.',
  manageForInspection: '모델 관리 및 보고서',
  reportForInspection: '모델 정보 및 보고서',
  noneTrained: '학습을 마친 모델이 없습니다.',
  noneNote:
    '실시간 검사는 운영 모델로만 합니다. 지정하기 전에 하는 사진·폴더 검사는 비운영 검사로 기록되며 자동 합격 근거가 되지 않습니다.',
  showing: '이 화면의 모델',
  latest: '가장 최근 학습',
  autoSelected: '자동 학습에서 선택',
  sorting: {
    title: '종류 분류',
    scope: '사진을 종류별로 분류합니다. 합격과 불합격은 판정하지 않습니다.',
    reviewScope: (threshold: string | null) =>
      `폴더 검사와 실시간 검사에서는 확신도가 ${threshold ? threshold + ' 미만인' : '낮은'} 사진을 재검합니다.`,
    singleScope:
      '단일 사진 판정에서는 재검 기준을 적용하지 않고 예측한 종류와 확신도를 보여 줍니다.',
    review:
      '확신도가 낮은 사진은 사람이 종류를 확인합니다. 처리하지 못한 사진은 원본을 확인하십시오.',
    noOperating:
      '실시간 검사에는 운영 모델이 필요합니다. 지정하기 전에 하는 사진·폴더 검사는 비운영 검사로 기록됩니다.',
    designate:
      '결과 확인에서 종류별 분류 결과를 확인한 뒤 운영 모델로 지정하십시오. 지정하기 전에 하는 검사는 비운영 검사로 기록됩니다.',
    live: '서버의 입력 폴더에 들어오는 사진을 종류별로 분류합니다. 검사를 시작할 때 기준을 기록합니다. 합격과 불합격은 판정하지 않습니다.',
    liveReview:
      '확신도가 낮거나 처리하지 못한 사진은 재검합니다. 서버를 다시 시작해도 감시는 이어집니다.',
    watching:
      '화면을 닫아도 서버가 폴더를 계속 지켜봅니다. 아래에서 분류 결과와 재검할 사진을 확인하십시오.',
    scratch:
      '사전 학습 파일 없이 만든 모델입니다. 시험 결과를 현장 판정이나 출하 근거로 사용하지 마십시오.',
    use: '종류 분류에만 사용하십시오. 운영 전에는 종류별로 분류 결과를 확인하십시오.',
    prepare: '양품·불량 분류를 위한 기준 설정',
    prepareNote:
      '아래 기준을 바꿔도 종류 분류는 그대로입니다. 양품·불량 검사로 바꾸려면 사진을 가져온 뒤 양품 이름표를 지정하십시오. 다른 종류는 모두 불량으로 봅니다.',
    normalLink: '사진과 이름표에서 양품 이름표 확인',
    noNormal: '양품에 해당하는 이름표를 지정하지 않아 합격·불합격 기준이 없습니다.',
    manageNormal: '양품 이름표를 바꾸려면 프로젝트 담당자에게 요청하십시오.',
    unmatched:
      '이 모델의 종류 중 현재 양품 이름표에 해당하는 종류가 없습니다. 사진과 이름표 화면에서 양품 이름표를 확인하십시오.',
    noPass: '종류 분류에는 자동 합격 기준을 적용하지 않습니다.',
    validation: '검증 사진',
    test: '시험 사진',
    errors: (total: number, wrong: number) => `${num(total)}장 중 오분류 ${num(wrong)}장`,
    failed: (total: number, n: number) => `${num(total)}장 중 처리 실패 ${num(n)}장`,
    missing: (total: number) => `${num(total)}장 · 오분류 미측정`,
    check: '지정 사유가 필요합니다',
    explain: '종류별 분류 결과를 검토한 뒤 이 모델을 사용할 이유를 적으십시오.',
    details:
      '오분류는 예측한 종류가 이름표와 다른 사진입니다. 종류 분류에는 자동 합격 기준을 적용하지 않습니다.',
    recorded: '학습 당시의 양품·불량 평가',
    recordedNote: '학습할 때 기록한 수치입니다. 종류 분류에는 적용하지 않습니다.',
    loading: '평가 기록을 불러오는 중입니다.',
    unavailable: '평가 기록을 불러오지 못했습니다.',
    retry: '평가 기록 다시 불러오기',
  },
  designationLimited: '운영 권한이 있는 프로젝트 소유자 또는 관리자만 지정할 수 있습니다.',
  /** 확인 창을 여는 단추 (지정 동작) */
  designate: '운영 모델로 지정…',
  designateAgain: '운영 모델 다시 지정…',
  /** 후보를 비교하는 학습의 둘째부터의 후보에 현장 사진 표시가 빠지던 버전에서 지정한 운영 모델 */
  designatedUncompared: {
    text: '현장 사진으로 학습한 이 운영 모델은 고정한 평가 사진으로 비교하지 않고 지정했습니다. 다른 모델과 비교하면 이 모델의 결과도 함께 확인할 수 있습니다.',
    link: '현장에서 배운 것에서 비교',
  },
  /** 지정한 뒤에 운영 모델의 파일이 바뀜: 다시 지정할 때까지 판정하지 않는다 */
  filesChanged: {
    pill: '자동 판정 중지',
    title: '운영 모델 파일 변경',
    effect: modelFiles.missingOrChanged,
    act: `${modelFiles.restore} ${modelFiles.effect}`,
    ask: `운영 권한이 있는 프로젝트 소유자 또는 관리자에게 이 내용을 알리고 확인된 전체 사본을 되돌려 놓은 뒤 운영 모델을 다시 지정하도록 요청하십시오. ${modelFiles.effect}`,
    short: `${modelFiles.missingOrChanged} ${modelFiles.restore}`,
    link: '운영 현황에서 확인',
  },
  checkRestriction: '지정 제한 확인…',
  /** 모델 목록으로 이동하는 링크 (지정하지 않는다) */
  goToList: '모델 목록에서 고르기',
  rollback: '이전 모델로 되돌리기…',
  current: '운영 중',
  currentReplace: '운영 중 · 교체 필요',
  /** 이 화면의 모델이 운영 모델이 아닐 때의 짧은 표시 */
  notOperating: '운영 모델 아님',
  /** 운영 모델보다 나중에 학습한 모델이 있을 때 (결과 화면은 운영 모델의 숫자를 보인다) */
  newer: '새로 학습한 모델',
  newerNote:
    '운영 모델이 아니며, 이 화면의 숫자는 운영 모델의 것입니다. 지정 확인 창에서 두 모델의 평가 결과를 견줄 수 있습니다.',
  dialog: {
    title: '운영 모델 지정',
    againTitle: '운영 모델 다시 지정',
    againTo: '다시 지정할 모델',
    againEffect:
      '지정한 뒤에 들어오는 사진은 지금 파일로 판정합니다. 이미 재검으로 보낸 사진은 사람이 확인합니다.',
    /** 검사할 수 없는 모델: 서버의 이유 문장 뒤에 붙인다 */
    notDesignated: '그래서 운영 모델로 지정할 수 없습니다.',
    rollbackTitle: '이전 모델로 되돌리기',
    loading: '평가 결과를 불러오는 중…',
    failed: '지정 전 확인 내용을 불러오지 못했습니다.',
    changes: '바뀌는 것',
    from: '지금 운영 모델',
    to: '새 운영 모델',
    rollbackTo: '되돌릴 모델',
    confirmNotUsable: '검사에 쓰지 말라는 모델임을 확인했습니다',
    confirmMissing: '확인란을 선택하십시오.',
    noneYet: '없음',
    effects: [
      '새로 시작하는 실시간 검사와 사진·폴더 검사가 새 운영 모델을 씁니다. 다시 학습해도 운영 모델은 바뀌지 않습니다.',
      '실시간 검사는 접수한 사진을 처리한 뒤 새 운영 모델을 사용합니다. 모델을 불러오지 못하거나 검사 방식이 달라지면 운영 현황에서 중지 사유를 확인하십시오.',
      '이전 운영 모델을 지정한 라인 요청은 판정 없이 거절됩니다. 현재 운영 모델을 확인하고 같은 요청 키와 사진으로 다시 보내십시오.',
      '이전 모델의 평가와 현장 확인 결과는 새 운영 모델로 이어지지 않습니다.',
    ],
    passAfter: '지정 후 자동 합격:',
    passStopped: '보류 · 저장 평가 기준을 충족해도 합격 후보는 사람이 확인합니다.',
    validation: '평가 결과',
    validationNote:
      '각 모델이 학습 때 기록한 평가 사진의 판정입니다. 두 모델의 사진 구성이 다르면 숫자를 직접 견줄 수 없습니다.',
    colItem: '항목',
    colCandidate: '새 운영 모델',
    colCurrent: '지금 운영 모델',
    differentGroup:
      '사진이나 이름표 구성이 다릅니다. 두 모델의 장수만으로 성능을 비교하지 마십시오.',
    unknownGroup:
      '사진과 이름표 구성이 같은지 확인하지 못했습니다. 두 모델의 장수만으로 성능을 비교하지 마십시오.',
    retryCurrent: '지금 운영 모델의 검사 영역 다시 확인',
    rowDefects: '평가 사진의 불량',
    rowMissed: '놓친 불량',
    roleNow: '현재 기준',
    roleThen: '학습 당시',
    roleDesignation: '지정 당시',
    normal: (names: string[]) =>
      names.length
        ? `양품 이름표 ${names.map((name) => `‘${name}’`).join(', ')}`
        : '양품 이름표 없음',
    roleWarning: '학습 당시와 현재 기준에서 놓친 불량을 각각 확인하십시오.',
    sortingTraining: '학습 당시 양품·불량 기준의 기록입니다. 지금은 종류만 분류합니다.',
    sortingArea: (count: number) => `이 영역의 이전 양품·불량 평가에서 놓친 불량 ${num(count)}장`,
    roleNote:
      '학습 당시와 현재의 양품 이름표로 같은 평가 사진을 확인한 결과입니다. 두 기준의 장수를 더하지 마십시오.',
    splitMissed: (split: string | null | undefined, n: number) =>
      `${split === 'test' ? '시험' : split === 'val' ? '검증' : '기록된 평가'}에서 놓친 불량 ${num(n)}장`,
    split: (split: string | null | undefined) =>
      split === 'test' ? '시험' : split === 'val' ? '검증' : '기록된 평가',
    total: (n: number) => ` / ${num(n)}장`,
    savedMisses: '저장된 평가의 놓친 불량',
    rowOvercalls: '과검출',
    anomalyOvercalls:
      '과검출은 이상 점수가 합격 후보 기준 이상인 양품입니다. 실제 검사에서는 재검 또는 불합격 후보가 됩니다.',
    unknown: '알 수 없음',
    noRecord: '기록 없음',
    unmeasured: '미측정',
    count: (n: number) => `${num(n)}장`,
    warnMissedTitle: '평가에서 불량을 놓친 모델입니다',
    selectionTitle: '검증 사진에서 놓침이 있었습니다',
    selectionMissed: (n: number) =>
      `모델 선택에 쓴 검증 사진 중 적어도 ${num(n)}장에서 불량을 놓쳤거나 불량 위치를 찾지 못했습니다.`,
    wrongGoodTitle: '불량을 양품으로 오분류한 모델입니다',
    wrongGood: '확신도가 낮아 재검으로 보낸 오분류도 지정 사유를 적어야 합니다.',
    wrongGoodCount: classReview.count,
    /** 서버의 지정 거절 문장(designation.held_out_sentence)과 같은 문장 */
    heldOutNotRecomputed: (rows: number, unmatched: number, reason?: string) =>
      reason === 'manifest_mismatch'
        ? '저장된 시험 사진 번호가 학습 기록과 일치하는지 확인할 수 없습니다. 다시 평가하십시오.'
        : `시험 사진 ${num(rows)}장 중 ${num(unmatched)}장의 기록을 대조하지 못해 시험 결과를 다시 계산하지 못했고 저장된 결과로 판단했습니다.`,
    unreadTitle: '저장된 평가 결과를 읽을 수 없습니다',
    /** 서버의 문장(designation.UNREAD_RESULTS)과 같은 문장 */
    unreadBody: '저장된 평가 결과에 읽을 수 없는 부분이 있어 놓친 불량이 몇 장인지 알 수 없습니다.',
    unreadAsk:
      '운영 모델로 쓰기 전에 서버 관리자에게 이 모델의 저장된 평가를 확인하도록 요청하십시오. 확인할 때까지 이 모델은 합격 후보를 자동으로 합격시키지 않습니다.',
    passCutoff: (percent: string) =>
      `판정 기준 ${percent}는 합격 후보가 되기 위한 최소 양품 확신도입니다. 자동 합격이 보류되면 합격 후보도 사람이 확인합니다.`,
    warnMissedBody: (n: number) =>
      `평가 사진의 불량 중 ${num(n)}장이 합격 후보입니다. 불량은 합격시키면 안 됩니다.`,
    rowLocations: '위치를 찾지 못한 불량 사진',
    warnLocationsTitle: '평가에서 위치를 찾지 못한 불량 사진이 있는 모델입니다',
    warnLocationsBody: (n: number) =>
      `놓친 불량은 없지만, 불량 사진 ${num(n)}장에서 표시한 불량 자리를 찾지 못했습니다. 이 사진들은 다른 자리의 표시로 불합격이나 재검이 되었습니다. 위치 표시를 그대로 신뢰하지 마십시오.`,
    warnPartialTitle: '평가를 마치지 못했습니다',
    warnPartialBody: (n: number) =>
      `검증 사진 ${num(n)}장을 판정하지 못해 놓친 불량과 과검출은 미측정입니다. 결과 확인에서 원인을 확인하십시오.`,
    warnNoneTitle: '비교할 검증 불량이 없습니다',
    warnNoneBody: '이 모델이 불량을 잡는지 평가 사진으로 확인하지 못했습니다.',
    clean:
      '평가 사진의 불량을 놓치지 않았습니다. 자동 불합격을 사용하면 양품도 사람 확인 없이 불합격 처리될 수 있습니다.',
    reason: '지정 사유',
    reasonRequired: '지정 사유 (필수)',
    reasonHint: '지정한 사람과 시각, 사유를 지정 이력에 남깁니다.',
    staleHint: '입력한 사유는 저장하지 않았습니다.',
    blockedHint: '지정할 수 없는 모델은 사유를 입력하거나 저장할 수 없습니다.',
    unsuitable: '평가 결과가 검사에 부적합합니다.',
    discardReason: '지정 사유를 지우고 창을 닫으시겠습니까?',
    reasonLost: '창을 닫으면 입력한 사유가 사라집니다.',
    keepReason: '계속 작성',
    discard: '지우고 닫기',
    reasonMissing: '지정 사유를 두 글자 이상 적으십시오.',
    separateField:
      '고정한 사진과 시험·검증 사진은 따로 평가합니다. 불량을 놓친 사진을 확인하십시오.',
    /** 학습한 뒤에 저장한 결과의 놓친 불량. 종류마다 가장 많은 결과 하나다 (서버 later_results.py) */
    laterResults: ({ evaluation, comparison }: LaterResults) =>
      [
        evaluation &&
          `다시 평가한 기록${evaluation.evaluatedAt ? `(${formatDateTime(evaluation.evaluatedAt)})` : ''}에서 놓친 불량 ${num(evaluation.missed)}장`,
        comparison &&
          `모델 비교 기록에서 ${
            comparison.missed
              ? `놓친 불량 ${num(comparison.missed)}장`
              : `불량을 양품으로 오분류 ${num(comparison.misclassifiedDefects ?? 0)}장`
          }`,
      ]
        .filter(Boolean)
        .join(' · ') + '. 지금의 이름표를 기준으로 센 수입니다.',
    fieldResult: ({
      defects,
      missed,
      trial,
      unavailable,
      heldMissed,
      goods,
      overcalls,
      review,
    }: FieldAssessment) =>
      (missed == null
        ? unavailable
          ? '고정한 사진에서 놓친 불량 미측정.'
          : '고정한 사진에서 비교할 불량이 없습니다.'
        : `고정한 사진에서 불량 ${num(defects)}장 중 놓친 불량 ${num(missed)}장` +
          (heldMissed ? ` · 이 중 ${num(heldMissed)}장은 재검으로 보류했습니다.` : '.')) +
      (overcalls == null
        ? unavailable
          ? ' 과검출 미측정.'
          : ' 비교할 양품이 없습니다.'
        : ` 양품 ${num(goods)}장 중 과검출 ${num(overcalls)}장.`) +
      ` 재검 ${num(review)}장.` +
      (trial ? ` 전체에 비운영 검사 ${num(trial)}장이 포함됩니다.` : '') +
      (unavailable ? ` 판정 불가 ${num(unavailable)}장은 제외했습니다.` : ''),
    fieldComparison:
      '지정하려면 ‘현장에서 배운 것’에서 고정한 평가 사진을 확인하고 현재 운영 모델과 비교하십시오.',
    already: '이미 운영 모델입니다.',
    filesChangedTitle: '운영 모델 파일이 없거나 바뀌었습니다',
    /** earlier: 표시한 평가가 바뀌기 전 파일의 결과다 (서버의 evaluationBeforeChange) */
    filesChanged: (earlier: boolean) =>
      modelFiles.restore +
      ' ' +
      (earlier ? '표시한 평가는 바뀌기 전 파일의 결과입니다. ' : '') +
      '다시 지정하면 지금 파일로 검사하며, 그 뒤에 들어온 새 부품만 따로 셉니다.',
    notUprightTitle: '다시 평가가 필요한 모델입니다',
    confirm: '운영 모델로 지정',
    confirmRollback: '이전 모델로 되돌리기',
    confirming: '지정하는 중…',
    cancel: '취소',
    done: '운영 모델을 지정했습니다. 지정 이력에 기록했습니다.',
    doneRollback: '이전 모델로 되돌렸습니다. 지정 이력에 기록했습니다.',
    error: '운영 모델을 지정하지 못했습니다.',
  },
  history: {
    title: '운영 모델 지정 이력',
    lead: '운영 모델을 누가, 언제, 왜 지정했는지의 기록입니다. 기록은 고치거나 지울 수 없습니다.',
    show: '지정 이력 보기',
    empty: '아직 지정한 기록이 없습니다.',
    loading: '지정 이력을 불러오는 중…',
    failed: '지정 이력을 불러오지 못했습니다.',
    caption: '운영 모델 지정 이력, 최근 것부터',
    colAt: '지정 시각',
    colKind: '구분',
    colActor: '지정한 사람',
    colModel: '운영 모델',
    colPrevious: '이전 모델',
    colValidation: '지정 때 평가',
    colReason: '사유',
    colMore: '자세히',
    origin: {
      designation: '지정',
      rollback: '되돌리기',
      migration: '업그레이드 때 이전',
      reader: '리더 만들기',
    } satisfies Record<DesignationOrigin, string>,
    server: '서버',
    upgrade: '서버 업데이트',
    criteriaTitle: '자동 합격 기준 변경 이력',
    beforeDesignation: '운영 모델 지정 전',
    minimumChanged: (before: number, after: number) =>
      `최소 불량 사진 ${num(before)}장 → ${num(after)}장`,
    allowed: '자동 합격 예외 허용',
    storedOnly: '저장 평가 기준만 예외 허용',
    withdrawn: '자동 합격 예외 해제',
    approvedField: (defects: number, missed: number) =>
      defects === 0
        ? '당시 현장 불량 부품 0개 · 놓친 불량 미측정'
        : `당시 현장 불량 부품 ${num(defects)}개 중 놓친 불량 ${num(missed)}개`,
    oldApproval: '이전 기록에 허용 당시의 기준과 평가가 모두 남아 있지 않습니다.',
    approvedPhotos: (split: string | null, defects: number, missed: number) =>
      `${split === 'val' ? '검증' : split === 'test' ? '시험' : '저장 평가'} 불량 사진 ${num(defects)}장 중 놓친 불량 ${num(missed)}장`,
    reevaluated: (count: number, missed?: number | null) =>
      `다시 평가한 시험 사진 ${num(count)}장 · ${missed == null ? '놓친 불량 미측정' : `놓친 불량 ${num(missed)}장`}`,
    basis: (minimum: number, target: string) =>
      `허용 당시 불량 사진 최소 ${num(minimum)}장 · 놓친 불량 비율 목표 ${target}`,
    cutoff: (reject: boolean, value: string) => `${reject ? '불합격' : '판정'} 기준 ${value}`,
    noCutoff: '판정 기준 미기록',
    regionRevision: (revision: number) => `검사 영역 판 ${num(revision)}`,
    localOperator: '현장 사용자',
    none: '없음',
    noReason: '—',
    migrationNote:
      '업그레이드 때 이전: 명시적 지정이 생기기 전부터 검사에 쓰던 모델을 서버가 운영 모델로 기록한 것입니다.',
    facts,
    noFacts: '미측정',
    modeMissing: '지정 당시 검사 방식 기록 없음',
    recordedSetting: '저장된 설정',
    warned: '경고',
  },
  trial: {
    tag: '비운영 검사 · 현장 판정 아님',
    count: (n: number) => `이 중 비운영 검사 ${num(n)}장 · 현장 판정 아님`,
    before: '비운영 검사로 기록됩니다. 이 결과로 출하 여부를 결정하지 마십시오.',
    output:
      '사람이 확정한 값도 비운영 검사 기록입니다. 현장 판정이나 출하 근거로 사용하지 마십시오.',
    note: '합격 후보도 사람이 확인합니다. 확정한 결과는 비운영 검사 기록으로만 남으며 출하 판정이나 자동 합격 근거가 되지 않습니다.',
    start:
      '운영 모델을 지정하지 않아 결과 화면의 모델로 비운영 검사를 합니다. 결과는 자동 합격 근거가 되지 않습니다.',
  },
  watchBlocked: {
    title: '운영 모델을 먼저 지정하십시오',
    body: '실시간 검사는 운영 모델로만 시작합니다. 결과 확인이나 운영 → 모델에서 운영 모델을 지정한 뒤 다시 시작하십시오.',
  },
  /** 결과 화면·역할별 결과 화면 맨 위: 이 화면의 숫자가 어느 모델의 것인가 */
  modelLoading: '평가한 모델의 이름을 확인하는 중…',
  modelMissing: '평가한 모델의 이름을 확인하지 못했습니다. 운영 모델과 같은지 확인하십시오.',
  compareEntry: '학습 모델 비교',
  compareNeedsTwo: '비교하려면 학습을 한 번 더 진행하십시오.',
  compareNeedsSameSplit: '같은 기호의 다른 모델이 없습니다.',
  resultOf: {
    autoSelected: '운영 모델이 없어 자동 학습에서 선택한 모델을 표시합니다.',
    latest: '운영 모델이 없어 가장 최근에 학습한 모델을 표시합니다.',
    newer: '이 모델 뒤에 학습한 모델이 있습니다.',
  },
} as const;

/** 운영 영역: 지정한 운영 모델로 날마다 검사하고 사람이 확인하는 곳. 네 묶음은 현황 · 검사 · 모델 · 기록. */
export const area = {
  title: '운영',
  eyebrow: (name: string) => `${name} · 운영`,
  tabsLabel: '운영 묶음',
  tabs: { overview: '현황', inspect: '검사', model: '모델', records: '결정 기록' },
  back: '운영 현황',
  backModel: '운영 모델',
} as const;

const ko = (n: number) => n.toLocaleString('ko-KR');
const evidenceRate = new Intl.NumberFormat('ko-KR', {
  style: 'percent',
  maximumSignificantDigits: 17,
});
const lastPhoto = (time: string) => `마지막 사진 · ${time}`;

export const overview = {
  ledgerLoss: {
    title: (address: boolean) =>
      address ? '판정 기록과 통보 주소가 유실되었습니다' : '판정 기록이 유실되었습니다',
    body: (at: string, line: boolean) =>
      `${at}에 판정 기록 파일이 없어진 것을 확인했습니다. 검사에 남은 판정은 다시 기록했습니다. ${
        line
          ? '라인 판정과 전송 대기 중이던 통보는 복구할 수 없습니다. 라인 담당자와 누락된 판정을 대조하십시오.'
          : '전송 대기 중이던 통보는 복구할 수 없습니다. 통보를 받는 곳과 누락된 판정을 대조하십시오.'
      }`,
    address: (at: string) =>
      `수신처에 ${at}부터 주소를 다시 등록할 때까지 통보를 보내지 못했다고 알리십시오. 통보 주소를 다시 입력하고 새 서명 암호를 수신처에 등록한 뒤 시험 전송으로 확인하십시오.`,
    settings: '통보 주소 설정',
    acknowledge: '판정 기록 유실을 확인했습니다',
    tag: '판정 기록 유실',
    home: (address: boolean, line: boolean) => {
      const check = line ? '라인 판정을' : '통보를 받는 곳과 누락된 판정을';
      return address
        ? `${check} 대조하고 통보 주소를 다시 입력하십시오.`
        : line
          ? '라인 담당자와 누락된 판정을 대조하십시오.'
          : `${check} 대조하십시오.`;
    },
  },
  omittedTitle: '상태를 계산하지 못해 목록에서 제외한 검사가 있습니다',
  noticeKinds: (count: number) => `운영 알림 ${num(count)}종`,
  noticeCount: (count: number) => `${num(count)}건`,
  omittedInspections: (count: number) =>
    `검사 ${num(count)}건의 상태를 계산하지 못해 목록에 번호만 표시합니다. 검사 파일은 읽을 수 있으므로 백업에서 복원하지 마십시오. 서버 로그를 확인하십시오.`,
  title: '운영 현황',
  normalRequired: {
    title: '양품 이름표를 지정하십시오',
    body: '현재 양품으로 지정된 이름표가 없습니다. 지정할 때까지 사진을 재검으로 보냅니다.',
  },
  loading: '운영 현황을 불러오는 중…',
  modelsFailed: '모델 목록을 불러오지 못했습니다.',
  statusUnknown: '현재 상태를 확인할 수 없습니다.',
  readAgain: '상태 다시 읽기',
  noPhotos: '등록한 사진이 없습니다.',
  recoverSpace: (button: string, state?: string) =>
    [state, `공간을 확보한 뒤 ‘${button}’를 누르십시오.`].filter(Boolean).join(' '),
  checkSpace: '저장 공간 확인 (새 탭)',
  statusLoading: '검사 입력 상태와 운영 알림을 확인하는 중입니다.',
  statusFailed:
    '운영 상태를 불러오지 못했습니다. 자동 합격 기준, 합격 취소의 경고, 검사 입력 상태와 운영 알림을 확인하지 못했습니다.',
  reloadStatus: '운영 상태 다시 불러오기',
  runsFailed: '검사 목록을 읽지 못해 확인 대기 장수와 실시간 검사 상태를 확인할 수 없습니다.',
  restoration: {
    lead: '사진 복원 프로젝트입니다. 복원 전후의 화질을 비교합니다.',
    empty: '등록한 사진이 없습니다. 복원 학습에 쓸 기준 사진을 추가하십시오.',
    prepare: '사진 쌍 복원 학습',
    pair: '학습에서 사진 쌍을 고르십시오. 학습을 마치면 결과 확인에서 복원 전후를 비교할 수 있습니다.',
    training: '학습에서 복원 학습의 진행 상태를 확인하십시오.',
    trained: '학습한 복원 모델이 있습니다',
    result: '결과 확인에서 학습한 복원 모델을 고르고 복원 전후를 비교하십시오.',
    limited: '복원 학습과 결과에 관해서는 프로젝트 담당자에게 문의하십시오.',
    guide: '사진 복원 설명서',
  },
  noModel: {
    title: '학습을 마친 모델이 없습니다',
    prepare: '사진과 이름표를 준비한 뒤 학습을 시작하십시오.',
    train:
      '사진과 이름표를 확인하고 학습을 마치십시오. 학습 결과를 확인한 뒤 운영을 준비할 수 있습니다.',
    requestTraining:
      '품질 담당자에게 모델 학습을 요청하십시오. 학습이 끝나면 결과를 확인할 수 있습니다.',
    queued: '학습 대기 중입니다.',
    running: '학습 중입니다.',
    stopping: '학습을 중지하는 중입니다.',
    watching: '학습 상태가 바뀌면 이 화면이 갱신됩니다.',
    limited: (inspect: boolean) =>
      '프로젝트 담당자에게 모델 학습과 운영 준비 상태를 확인하십시오. ' +
      (inspect
        ? '재검이 남아 있으면 이곳에서 확인을 시작할 수 있습니다.'
        : '검사 후에는 검사 기록과 확인 대기 장수를 볼 수 있습니다.'),
    empty: '등록한 사진이 없습니다. 먼저 사진을 추가하고 학습에 쓸 이름표를 확인하십시오.',
    add: '사진 추가',
    after: '사진을 준비한 뒤',
    review: '사진과 이름표 확인',
    counting: '학습에 쓸 사진의 이름표를 확인하고 있습니다.',
    unknown: '이름표 상태를 확인하지 못했습니다.',
    fewLabeled: (ready: number, minimum: number) =>
      `이름표를 붙인 사진은 ${ko(ready)}장입니다. 분류 학습에는 이름표가 2개 이상, 이름표마다 사진 ${ko(minimum)}장 이상 필요합니다.`,
    fewReviewed: (ready: number, minimum: number, masks: boolean) =>
      `확인한 사진은 ${ko(ready)}장입니다. 학습하려면 사진을 ${ko(minimum)}장 이상 확인하고 ${masks ? '불량 영역을 칠한 사진' : '불량 박스가 있는 사진'}을 포함해야 합니다.`,
    fewGroups:
      '학습과 기준 설정에 서로 다른 양품 묶음이 필요합니다. 양품 사진과 묶음을 확인하십시오.',
    unreviewed: (total: number, waiting: number) =>
      `등록한 사진 ${ko(total)}장 중 확인하지 않은 사진 ${ko(waiting)}장이 있습니다.`,
    unlabeled: (total: number, waiting: number) =>
      `등록한 사진 ${ko(total)}장 중 이름표가 없는 사진 ${ko(waiting)}장이 있습니다.`,
    markPhotos: '사진별로 불량을 표시하고 확인을 마치십시오.',
    checkLabels: '학습에 쓸 사진의 이름표를 확인하십시오.',
    body: '학습을 마치면 결과 확인에서 검증 결과를 보고 운영 모델을 지정합니다. 운영은 그다음부터 시작합니다.',
    request:
      '학습을 마치면 결과 확인에서 검증 결과를 보고 운영 권한이 있는 프로젝트 소유자나 관리자에게 운영 모델 지정을 요청하십시오.',
    action: '학습으로',
  },
  noOperating: {
    title: '운영 모델을 지정하면 운영을 시작합니다',
    blockedTitle: '운영 모델로 지정할 수 있는 모델이 없습니다',
    other:
      '최근에 학습한 모델은 사전 학습 파일의 운영 승인 요건을 충족하지 않습니다. 모델 목록에서 다른 모델의 평가 결과와 지정 제한을 확인하십시오.',
    otherWeak:
      '최근에 학습한 모델은 불량을 찾는 비율이 낮아 검사에 쓰거나 운영 모델로 지정할 수 없습니다. 모델 목록에서 다른 모델의 평가 결과와 지정 제한을 확인하십시오.',
    /** 모든 모델이 검사에 쓸 수 없다: 이유가 모델마다 다를 수 있어 결과 확인으로 이끈다 */
    noneAllowed:
      '학습한 모델은 모두 검사에 쓸 수 없습니다. 결과 확인에서 모델마다 이유를 확인하고, 불량 사진과 표시를 보강한 뒤 다시 학습하십시오.',
    body: '결과 확인에서 검증 결과를 확인한 뒤 운영 모델로 지정하십시오. 지정하기 전에 하는 검사는 비운영 검사로 기록되며 자동 합격 근거가 되지 않습니다.',
    bodyLimited:
      '운영 모델은 운영 권한이 있는 프로젝트 소유자 또는 관리자가 지정합니다. 지정하면 이곳에 운영 상태와 할 일이 표시됩니다.',
    pretrainedLimited:
      '승인된 사전 학습 파일 없이 학습한 모델은 운영 검사에 사용할 수 없습니다. 프로젝트 담당자에게 사전 학습 파일을 사용한 재학습과 운영 준비를 요청하십시오.',
    toResult: '결과 확인으로',
    toModels: '모델 목록 보기',
  },
  todo: {
    title: '지금 할 일',
    review: (n: number) => `재검 ${ko(n)}장`,
    /** 재검 전체를 나눈 수. 담당자와 보기 전용에게만 보인다. */
    /** others: 같은 사진을 불합격으로 판정한 사람만 끝낼 수 있는 재검 (waiting에 들어 있다) */
    parts: (first: number, waiting: number, others = 0) => {
      const second = waiting - others;
      if (!first && !others) return '모두 두 번째 확인을 기다리는 사진입니다.';
      if (!first && !second)
        return '모두 같은 사진을 불합격으로 판정한 사람이 다시 판정해야 하는 사진입니다.';
      return `이 가운데 ${[
        first > 0 && `첫 판정이 필요한 사진 ${ko(first)}장`,
        second > 0 && `두 번째 확인을 기다리는 사진 ${ko(second)}장`,
        others > 0 &&
          `같은 사진을 불합격으로 판정한 사람이 다시 판정해야 하는 사진 ${ko(others)}장`,
      ]
        .filter(Boolean)
        .join(', ')}`;
    },
    startFirstAria: (start: string, n: number) => `${start} · 첫 판정이 필요한 사진 ${ko(n)}장`,
    linePhotos: (n: number) => `라인 재검 ${ko(n)}장`,
    linePhotoScope: '사진을 보관한 라인 판정 중 다른 사람이 맡은 건은 뺍니다.',
    /** 사진을 보관하지 않은 기록이 섞이면 장이 아니라 건으로 세고, 그 수를 따로 밝힌다. */
    lineRecords: (n: number) => `라인 재검 ${ko(n)}건`,
    lineNoPhoto: (n: number) =>
      `이 가운데 ${ko(n)}건은 사진이 보관되지 않았거나 읽을 수 없어 부품을 직접 확인해야 합니다. 다른 사람이 맡은 건은 뺍니다.`,
    lineStart: '라인 재검 확인 시작',
    second: (n: number) => `두 사람 확인 ${ko(n)}장`,
    secondScope: '직접 판정한 사진과 다른 사람이 맡은 사진은 제외합니다.',
    /** 두 번째 확인을 기다리는 합격은 현재 판정이 재검이다. 그래서 위의 재검 수에도 들어 있다. */
    secondIncluded: '위의 재검 수에도 들어 있습니다.',
    /** 불합격의 두 번째 확인은 재검이 아니다. 오늘에서처럼 따로 세고 따로 연다. */
    rejects: (n: number) => `불합격 두 번째 확인 ${ko(n)}장`,
    rejectsApart: '지금 판정은 불합격이며 재검 수에는 들지 않습니다.',
    rejectsStartAria: (n: number) => `불합격 두 번째 확인 ${ko(n)}장 시작`,
    secondStart: '두 사람 확인 시작',
    secondStartAria: (n: number) => `두 사람 확인 ${ko(n)}장 시작`,
    secondError: '두 사람 확인 목록을 불러오지 못했습니다.',
    secondElsewhere: (n: number) =>
      `이 모델에서 두 사람 확인을 마치지 않은 사진이 ${ko(n)}장 있습니다. 첫 판정자와 다른 사람이 확인해야 합니다. 목록에 없으면 담당자에게 확인을 요청하십시오.`,
    lineStartAria: (n: number) => `라인 재검 ${ko(n)}장 확인 시작`,
    lineRecordsStartAria: (n: number) => `라인 재검 ${ko(n)}건 확인 시작`,
    lineError: '라인 재검 목록을 불러오지 못했습니다.',
    failed: '검사 목록을 불러오지 못해 확인 대기 장수를 확인할 수 없습니다.',
    reload: '검사 목록 다시 불러오기',
    archivedReview: '보관한 검사의 현장 확인이 남아 있습니다.',
    reviewRuns: (n: number) => `검사 ${ko(n)}건에 남아 있습니다`,
    withTrials: (n: number) => '이 중 비운영 검사 ' + ko(n) + '장 · 운영 검사부터 확인합니다.',
    trialOnly: '모두 비운영 검사입니다. 운영 추이에 포함되지 않습니다.',
    startTrial: '비운영 검사 재검 확인 시작',
    startTrialAria: (n: number) => '비운영 검사 재검 ' + ko(n) + '장 확인 시작',
    start: '재검 확인 시작',
    startAria: (n: number) => `재검 ${ko(n)}장 확인 시작`,
    none: '검사 목록에 확인할 사진이 없습니다.',
    noReviewYet: '현재 확정할 재검은 없습니다. 진행 중인 검사가 끝나면 다시 확인하십시오.',
    unknownReviews:
      '일부 검사의 재검 장수를 확인할 수 없습니다. 검사 기록과 입력 자료를 대조하십시오.',
    knownOnly: '장수를 확인한 검사만 합산했습니다.',
    deletedFailed: '삭제한 검사의 미처리 내역을 확인하지 못했습니다.',
    leftTitle: '검사 당시 미처리 내역',
    leftFiles: (n: number) => '판정하지 않은 파일 ' + ko(n) + '개',
    leftUnknown: '미처리 수량 미확인',
    leftNote: (operate: boolean) =>
      '각 검사가 끝났을 때의 기록입니다. 입력 자료와 이후 검사 기록을 대조하십시오. ' +
      (operate
        ? '판정이 없는 사진은 다시 검사하십시오.'
        : '판정이 없는 사진은 프로젝트 담당자에게 다시 검사를 요청하십시오.'),
    leftLimited: '검사 기록에 사진이 없어도 판정하지 않은 파일이 있을 수 있습니다.',
    received: (at: string) => '접수 ' + at,
    runList: '검사 목록 보기',
    leftDeleted: (admin: boolean) =>
      admin
        ? '삭제한 검사는 열 수 없습니다. 삭제 전 백업과 현장 기록을 대조하십시오.'
        : '삭제한 검사는 열 수 없습니다. 관리자에게 삭제 전 백업 확인을 요청하십시오.',
    runNumber: (id: string) => '검사 번호 ' + id,
    openRun: '검사 기록 보기',
    openRunAria: (id: string) => '검사 기록 보기 · 검사 번호 ' + id,
    moreRuns: (n: number) => `다른 미처리 내역 ${ko(n)}건 보기`,
    currentPage: (current: number, pages: number) => ko(current) + ' / ' + ko(pages) + '쪽',
    deleted: (n: number, partial: boolean) =>
      '삭제한 검사의 확인 대기 ' + (partial ? '최소 ' : '') + ko(n) + '장',
    deletedNote: (admin: boolean) =>
      '해당 검사에서 사진을 열거나 판정을 확정할 수 없습니다. ' +
      (admin
        ? '출하 전에 결정 기록을 현장 기록 및 백업과 대조하십시오.'
        : '출하 전에 현장 기록과 대조하고 관리자에게 백업 확인을 요청하십시오.'),
    deletedRecords: '전체 재검 기록 보기',
    line: (n: number) => `라인 재검 기록 전체 ${ko(n)}건`,
    lineScope: '전체 기간 · 비운영 검사 제외',
    lineDetails:
      '결정 기록에서 출처가 ‘라인’인 재검을 찾으십시오. 처리하지 못한 요청도 포함됩니다.',
    lineHold: '확인이 끝나기 전에는 해당 부품을 출하하지 마십시오.',
    linePending: '라인 재검 건수를 확인하는 중입니다.',
    linePreparing: '이전 기록을 정리한 뒤 전체 기간의 라인 재검 건수가 표시됩니다.',
    lineFailed: '라인 재검 건수를 확인하지 못했습니다.',
    lineUnknown:
      '전체 기간의 라인 재검 건수를 알 수 없습니다. 결정 기록과 현장 기록을 대조하십시오.',
    readOnly: '현재 역할로는 판정을 확정할 수 없습니다.',
    viewRun: '재검이 남은 최근 운영 검사 보기',
    viewTrial: '재검이 남은 최근 비운영 검사 보기',
    startInspection: '폴더 검사 시작',
    samples: (n: number) => `표본 확인 대기 부품 ${ko(n)}개`,
    samplesDeadline: (at: string) => `가장 이른 기한 ${at}`,
    samplesNoDeadline: '표본 확인 기한을 알 수 없습니다. 대기 표본을 바로 확인하십시오.',
    samplesUnknown: '표본 확인 대기 여부를 알 수 없습니다. 자동 합격 근거를 다시 확인하십시오.',
    samplesNote: '부품 하나에 여러 사진이 있을 수 있습니다. 기한을 넘기면 자동 합격을 보류합니다.',
    samplesElsewhere:
      '검사 목록에 확인 대기 사진은 없습니다. 결정 기록에서 보관한 검사를 확인하십시오.',
    pendingOnly: '표본 확인 대기',
    records: '결정 기록 보기',
  },
  state: {
    title: '상태',
    newSamples: '새 표본 확인 기한',
    newSamplesDeadline: (h: number) =>
      `선정 후 ${ko(h)}시간입니다. 이미 뽑힌 표본에는 선정 당시의 기한이 적용됩니다.`,
    model: '운영 모델',
    noModel: '지정하지 않음',
    designated: (at: string, who: string) => `· ${at}에 ${who} 지정`,
    history: '지정 이력 보기',
    autoPass: '자동 합격',
    notMeasured: '현재 운영 모델의 자동 합격 상태를 확인할 수 없습니다.',
    notEvaluated:
      '모델을 평가하지 못했습니다. 학습 결과에서 이유를 확인하고, 합격 후보도 사람이 확인하십시오.',
    evidence: '근거 보기',
    unavailable: '확인할 수 없습니다.',
    evidenceFailed: '자동 합격 근거를 다시 읽지 못했습니다. 합격 여부를 확인한 뒤 작업하십시오.',
    unknownCount: '미측정',
    evidenceHelp: '자동 합격 기준 읽기',
    boundValue: (upper: number) => `95% 신뢰 상한 ${evidenceRate.format(upper)}`,
    evidenceNote:
      '저장 평가와 현장 확인 조건을 함께 봅니다. 상한만으로 자동 합격 여부를 정하지 않습니다.',
    cumulativeEvidence: '누적 근거 보기',
    fieldMisses: (n: number, disputed = 0) =>
      `현장 확인 누적 · 모델이 합격으로 본 불량 부품 ${ko(n)}개${disputed ? ` · 의견이 갈린 ${ko(disputed)}장` : ''}`,
    approximate: '비슷한 사진끼리 묶어 센 수는 실제 부품 수와 다를 수 있습니다.',
    checkingEvidence: '자동 합격 근거를 확인하는 중입니다.',
    checkEvidence: '근거 확인 필요',
    conflictingEvidence:
      '자동 합격 근거와 현재 기준이 일치하는지 확인할 수 없습니다. 합격 후보는 사람이 확인하십시오.',
    inconsistentMiss:
      '합격으로 본 불량이 보고되었으나 수량을 확인할 수 없습니다. 확인이 끝날 때까지 해당 부품의 출하를 보류하십시오.',
    openUncertain:
      '자동 합격으로 처리될 수 있지만 근거로 목표 충족 여부를 확인할 수 없습니다. 합격 후보도 사람이 확인하십시오.',
    grouped: '하위 폴더 이름이나 부품 번호를 여러 부품에 쓰면 실제 부품 수와 다를 수 있습니다.',
    groupHelp: '현장 확인을 묶는 기준',
    target: '놓친 불량 비율 목표',
    targetValue: (v: number) => evidenceRate.format(v) + ' 이하',
    damaged: '불량 수를 확인할 수 없습니다. 입력 사진과 판정 기록을 대조하십시오.',
    reentryHelp: '재지정 확인 기준',
    /** offered: 자동 합격을 여는 버전에서만 더 확인할 수를 말한다 */
    reentryHold: (counts: ReentryEvidence | null | undefined, offered = true) => {
      if (!counts)
        return '재지정 후 확인 수를 불러오지 못했습니다. 합격 후보도 사람이 확인하십시오.';
      if (!offered) return '다시 지정한 뒤 처음 들어온 부품만 따로 셉니다.';
      if (counts.missed > 0)
        return '재지정 후 놓친 불량이 있어 확인 수를 늘려도 이번 보류를 해제할 수 없습니다. 합격 후보도 사람이 확인하십시오.';
      const rest = [
        counts.additionalZeroMissDefectsNeeded
          ? `불량 부품 ${ko(counts.additionalZeroMissDefectsNeeded)}개`
          : '',
        counts.confirmedGood < 1 ? '양품 부품 1개' : '',
      ].filter((part): part is string => part !== '');
      const last = rest[rest.length - 1];
      return last
        ? `재지정 후 놓친 불량 없이 ${rest.join('과 ')}${particle(last, '을/를')} 더 확인해야 합니다.`
        : '재지정 후 확인이 끝날 때까지 합격 후보도 사람이 확인하십시오.';
    },
    reentryCounts: (counts: ReentryEvidence) =>
      `새로 확인한 독립 부품 · 막은 불량 부품 ${ko(counts.caught)}개 · 놓친 불량 부품 ${ko(counts.missed)}개 · 양품 부품 ${ko(counts.confirmedGood)}개`,
    otherModel:
      '자동 합격 근거는 운영 모델이 아닌 모델의 것이어서 여기에 표시하지 않습니다. 결과 확인에서 확인하십시오.',
  },
  inputs: {
    title: '입력',
    watch: '실시간 검사',
    watchState: {
      accepted: '시작하는 중',
      paused: inputState.stopped,
      stopping: inputState.stopping,
      failed: inputState.stopped,
    } as Record<string, string>,
    watchLast: (t: string) => `오늘 마지막 판정 ${t}`,
    noneToday: '오늘 판정 기록 없음',
    queue: (n: number) => '대기 중인 파일 ' + ko(n) + '개',
    queueUnknown: '대기 중인 파일 수 미확인',
    watchNote:
      '오늘 마지막 판정은 사진별 첫 판정을 기준으로 합니다. 대기 중인 파일은 안정화·재시도·판정을 기다리는 파일입니다.',
    pausedCount: '마지막 폴더 확인 기준',
    otherModel: '운영 모델이 아닌 모델',
    noWatch: '실행 중인 실시간 검사가 없습니다.',
    failed: '실시간 검사가 실행 중인지 확인할 수 없습니다.',
    reload: '실시간 검사 다시 불러오기',
    watchUnknown: '실시간 검사 상태를 확인하지 못했습니다.',
    startWatch: '실시간 검사 시작',
    open: '열기',
    openAria: (name: string) => `${name} 열기`,
    line: '라인 판정',
    lineLast: (t: string) => `오늘 마지막 요청 ${t}`,
    lineNone: '오늘 받은 요청이 없습니다.',
    /** 라인 키 한 줄: 발급할 때 정한 키 이름 (이름 없는 이전 키는 키 번호 앞 8자) */
    lineKey: (name: string) => `라인 · ${name}`,
    lineKeyNone: '받은 사진이 없습니다.',
    lineKeyPhoto: (time: string | null): string =>
      time ? lastPhoto(time) : '마지막 사진을 받은 시각을 확인할 수 없습니다.',
    loading: '판정 기록을 읽는 중입니다.',
    partial: '일부 기록만 읽어 마지막 시각을 알 수 없습니다.',
    unknown: '판정 기록을 읽지 못해 마지막 시각을 알 수 없습니다.',
  },
  /** 입력이 멈췄거나 운영 모델과 다른 모델로 도는 입력의 경고 한 줄 */
  passCriterion: {
    title: '자동 합격 기준',
    /** 자동 합격을 열지 않는 버전: 잠금 문장 다음에 붙는, 지금 확인을 기다리는 수 */
    waiting: (n: number) => `지금 확인을 기다리는 사진은 ${num(n)}장입니다.`,
    check: '근거 다시 확인',
    conflict: '저장 기준과 프로젝트에서 읽은 근거가 일치하지 않습니다. 근거를 다시 확인하십시오.',
    invalid:
      '저장 평가의 수량과 기준을 대조할 수 없습니다. 다시 확인해도 같으면 서버 관리자에게 문의하십시오.',
    minimum: (count: number | string) =>
      `저장 평가에서 불량 사진을 ${num(count)}장 이상 비교하고 한 장도 놓치지 않아야 합니다.`,
    measured: (defects: number, missed: number) =>
      `저장 평가 · 비교한 불량 사진 ${num(defects)}장 · 놓친 불량 ${num(missed)}장`,
    beforeDesignation: '운영 모델을 지정하면 그 모델의 저장 평가 결과를 여기에 표시합니다.',
    changeMinimum: '최소 불량 사진 수 변경',
    unmeasured: '저장 평가의 불량 비교 결과가 미측정입니다.',
    differentArea: '학습 당시의 저장 평가는 현재 검사 영역의 자동 합격 근거로 쓸 수 없습니다.',
    reassessed:
      '다시 평가한 결과만으로는 자동 합격 기준에 필요한 불량 사진 수를 확인할 수 없습니다. 아래 시험 사진 수에는 양품도 포함됩니다.',
    field: (n: number, misses: number, model?: OperatingModel | null) =>
      (n === 0
        ? `${designatedModel.name(model)}에 대해 현장에서 확인한 불량 부품이 아직 없습니다. 놓친 불량은 미측정입니다.`
        : `${designatedModel.name(model)}에 대해 현장에서 확인한 불량 부품 ${num(n)}개 중 놓친 불량은 ${num(misses)}개입니다.`) +
      designatedModel.scope(model),
    fieldLabel: '저장 평가와 현장 확인이 모두 필요합니다.',
    located: (missed: number) => ` · 위치를 찾지 못한 불량 사진 ${num(missed)}장`,
    beforeModel: '아직 운영 모델이 없습니다.',
    enhancement: '사진 복원 결과로 합격·불합격을 판정하지 않습니다.',
    enhancementScope: '저장한 값은 사진 복원에 적용되지 않습니다.',
    enhancementChange: '변경한 값과 사유는 이력에 남습니다.',
    reading: '문자 읽기에는 불량 사진으로 비교한 저장 평가가 없습니다.',
    test: '시험 사진',
    validation: '검증 사진',
    unknownSplit: '평가 사진 구분 미상',
    overlap:
      '같은 사진이 두 수에 모두 들어갈 수 있습니다. 놓친 불량과 위치를 찾지 못한 불량 사진 수를 더하지 마십시오.',
    locationsUnknown:
      '이 평가에는 위치를 찾지 못한 불량 사진 수가 없습니다. 0장으로 간주하지 마십시오.',
    stale: '마지막으로 읽은 기준입니다. 운영 현황을 다시 불러와 현재 기준을 확인하십시오.',
    modelChanged:
      '운영 모델이 변경되었습니다. 운영 현황을 다시 불러온 뒤 변경 내용을 확인하십시오.',
    held: '기준 미충족 · 합격 후보 재검',
    stored_evaluation: '저장 평가 기준 충족',
    /** 아래 셋은 이전 버전이 남긴 기록(검사 접수 당시의 기준, 지정 이력)의 이름이다. 지금은 어떤 유형에서도 만들지 않는다. */
    legacy_allowance: '기존 명시적 허용 유지',
    manager_exception: '담당자 서면 예외 허용',
    storedException: '저장 평가에 담당자 서면 예외 허용',
    reason: '변경 사유',
    reasonHint: '500자 이내로 입력하십시오.',
    reasonLimit: '변경 사유를 500자 이내로 줄이십시오.',
    reasonMissing: '변경 사유에 읽을 수 있는 문자를 입력하십시오.',
    reasonFull: '변경 사유 전체 보기',
    change: '기준 변경',
    count: '최소 불량 사진 수',
    staleArea: (revision: number) =>
      `검사 영역이 바뀌어 입력한 내용을 저장할 수 없습니다. 현재 영역(판 ${num(revision)})과 평가 결과를 확인한 뒤 다시 입력하십시오.`,
    startOver: '입력한 내용 지우고 다시 시작',
    reloading: '자동 합격 근거와 판정 기준이 일치하지 않아 다시 확인하고 있습니다.',
    staleCriterion:
      '자동 합격 기준이나 근거가 바뀌어 입력한 내용을 저장할 수 없습니다. 최소 불량 사진 수와 평가 결과를 확인한 뒤 다시 입력하십시오.',
    staleRule:
      '판정 기준이 바뀌어 입력한 내용을 저장할 수 없습니다. 현재 기준과 자동 합격 근거를 확인한 뒤 다시 입력하십시오.',
    forRule: (reject: boolean, threshold: string) =>
      `현재 ${reject ? '불합격' : '판정'} 기준 ${threshold}.`,
    ruleScope:
      '이 기준은 현재 검사 조건의 저장 평가에 적용합니다. 판정 기준이나 검사 영역을 바꾸면 평가를 다시 확인해야 합니다.',
    beforeRaise: '자동 합격을 보류하는 동안에는 높인 최소 불량 사진 수를 다시 낮출 수 없습니다.',
    noLowering:
      '지금은 최소 불량 사진 수를 낮출 수 없습니다. 자동 합격을 보류한 사유를 확인하십시오.',
    unavailable: '자동 합격 예외는 허용하지 않습니다. 합격 후보는 사람이 확인합니다.',
    confirmModel: (project: string, number: string) => `${project} · 운영 모델 번호 ${number}`,
    confirmMinimum: (count: number) => `최소 불량 사진 수 ${num(count)}장`,
    unknownField: '현장에서 확인한 불량과 놓친 불량은 미측정입니다.',
    currentEvidence: '현재 검사 조건의 집계',
    revisionUnavailable:
      '기준의 변경 여부를 확인할 수 없습니다. 다시 확인해도 같으면 서버 관리자에게 업데이트 여부를 문의하십시오.',
    digits: '소수점과 기호를 빼고 숫자만 입력하십시오.',
    belowFloor: '최소 불량 사진 수는 30장보다 적게 정할 수 없습니다. 30장 이상으로 입력하십시오.',
    tooMany: '정확히 저장할 수 있는 장수를 넘었습니다. 더 작은 수를 입력하십시오.',
    noChange: '장수가 현재 기준과 같습니다.',
    oldMinimum:
      '저장된 최소 장수가 지금 입력할 수 있는 범위를 넘습니다. 이력에서 끝자리가 달라질 수 있습니다. 저장 전에 위의 장수를 대조하십시오. 새로 입력하는 장수는 기존보다 작으므로 기준이 완화됩니다.',
    fullMinimum: (digits: number) => `최소 장수 전체 보기 (${num(digits)}자리)`,
    countHint:
      '최소 장수는 30장 이상으로 정할 수 있고, 이 프로젝트의 다음 운영 모델에도 적용됩니다.',
    relax: '최소 불량 사진 수를 낮추시겠습니까?',
    relaxHint:
      '비교한 불량 사진이 더 적어도 저장 평가 기준을 충족할 수 있습니다. 불량이 사람 확인 없이 통과할 수 있습니다.',
    approvalHint: '다른 사유로 자동 합격이 계속 보류될 수 있습니다. 저장 후 상태를 확인하십시오.',
    relaxWord: '기준 완화',
    existing: (n: number | string) => `최소 불량 사진 수 · ${num(n)}장`,
    compare: (from: number | string, to: number) =>
      `최소 불량 사진 수 · ${num(from)}장 → ${num(to)}장`,
    noModel: '운영 모델 미지정',
    confirm: '확인하고 저장',
    changed: '작성 중 기준이나 근거가 바뀌었습니다. 변경 이력을 대조한 뒤 다시 작성하십시오.',
    changedInDialog: '기준을 다시 확인해야 합니다. 취소한 뒤 현재 기준을 확인하십시오.',
    modelPending:
      '운영 모델을 확인할 때까지 현재 기준을 표시하지 않습니다. 위의 안내에서 다시 시도하십시오.',
    draftPending: '입력한 값은 그대로 남아 있습니다. 운영 모델과 기준을 다시 확인하십시오.',
    modelInDialog:
      '운영 모델을 다시 확인해야 합니다. 이 창에서는 저장을 요청하지 않았습니다. 취소한 뒤 모델을 대조하십시오.',
    replaced:
      '운영 모델이 바뀌어 입력한 값을 적용할 수 없습니다. 모델과 기준을 대조한 뒤 다시 작성하십시오.',
    pausedConfirmation: '입력한 확인 문구 (읽기 전용)',
    priorModel: '입력할 때의 모델',
    currentModel: '현재 모델',
    prior: (n: number | string) => `입력할 때의 기준 · 최소 ${num(n)}장`,
    current: (n: number | string) => `현재 기준 · 최소 ${num(n)}장`,
    reset: '입력을 지우고 다시 작성',
    saved: '자동 합격 기준을 저장했습니다.',
    savedHere: '이 화면에서 저장한 기준',
    savedSetting: (n: number | string) => `최소 ${num(n)}장`,
    savedDifferent:
      '이 화면에서 저장한 값이 현재 기준과 다릅니다. 변경 이력에서 모델과 장수를 대조하십시오.',
    savedReading: '저장했습니다. 현재 기준을 다시 읽는 중입니다.',
    savedUnverified: '저장을 마쳤지만 현재 기준을 확인할 수 없습니다. 다시 확인하십시오.',
    history: '모델 화면에서 변경 이력 보기',
    historyInTab: '모델 화면에서 변경 이력 보기 (새 탭)',
    save: '저장',
    saving: '저장하는 중입니다.',
    failed:
      '저장 결과를 확인할 수 없습니다. 다시 저장하기 전에 현재 기준과 변경 이력을 확인하십시오.',
    forbidden:
      '변경 권한이 없습니다. 서버 관리자 또는 운영 권한이 있는 프로젝트 소유자에게 문의하십시오.',
  },
  /** 이 유형에서 허용하지 않게 된 자동 합격 예외를 갱신할 때 해제했다는 알림 */
  exceptionWithdrawn: {
    title: '자동 합격 예외를 해제했습니다',
    held: (count: number) =>
      count > 0
        ? `해제한 뒤 합격 후보로 보류되어 사람의 확인을 기다리는 사진이 ${num(count)}장 있습니다.`
        : '해제한 뒤 합격 후보로 보류되어 확인을 기다리는 사진은 아직 없습니다.',
    /** 서버를 올릴 때 해제한 자동 합격 허용(예외·허용 기록·시작 조건)의 수 */
    releases: (count: number) =>
      count > 0
        ? `서버를 올릴 때 해제한 자동 합격 설정(예외, 허용 기록, 시작 조건)은 ${num(count)}개입니다.`
        : '',
  },
  /** 서버를 올리거나 기록을 복원할 때 기본값보다 느슨한 목표를 되돌렸다는 알림 */
  missTargetReset: {
    title: '놓친 불량 비율 목표를 기본값으로 되돌렸습니다',
    values: (previous: string, now: string) => `저장되어 있던 값 ${previous} → 지금 값 ${now}.`,
  },
  /** 서버를 올릴 때 30장보다 적게 저장된 최소 불량 장수를 30장으로 올렸다는 알림 */
  minimumReset: {
    title: '최소 불량 장수를 30장으로 올렸습니다',
    values: (previous: number, now: number) =>
      `저장되어 있던 값 ${num(previous)}장 → 지금 값 ${num(now)}장. 최소 불량 장수는 30장보다 적게 정할 수 없습니다.`,
  },
  /** 되돌리기 전의 느슨한 기준에서 자동 합격으로 나간 판정: 설정 화면에서 판정 번호를 본다 */
  passedEarlier: (count: number) =>
    count > 0
      ? `되돌리기 전 기준에서 자동 합격으로 나간 판정이 ${num(count)}건 있습니다. 프로젝트 설정에서 판정 번호를 보고 다시 확인하십시오.`
      : '',
  /** 담당자가 위 알림을 읽었다고 기록하는 단추 */
  /** 저장된 내용이 손상되어 대기열에서 뺀 통보와 메일. 무엇에 관한 것이었는지 서버가 다시 알려 줄 수 없다. */
  unreadNotices: {
    title: '읽을 수 없는 통보가 있어 보내지 못했습니다',
    body: (n: number) =>
      `저장된 내용을 읽을 수 없는 통보 ${num(n)}건을 대기열에서 뺐습니다. 뒤의 통보는 계속 보냅니다. 아래 번호와 시각으로 수신 서버의 기록을 대조하고, 해당 부품의 현재 판정을 결정 기록에서 확인하십시오.`,
    listLabel: '보내지 못한 통보',
    item: (channel: 'webhook' | 'mail', id: number, about: string, at: string) =>
      `${channel === 'mail' ? '메일' : '웹훅'} #${id} · ${about} · ${at}`,
    decision: (id: string) => `판정 번호 ${id}`,
    unknown: '종류 미확인',
    more: (n: number) => `그 밖에 ${num(n)}건이 더 있습니다.`,
  },
  /** 복원 전의 사진과 복원 뒤 첫 검사 때 폴더에 있던 사진 가운데 사람이 다시 판정할 때까지 합격이나 분류 결과의 통보나 판정별 사본을 보류한 것 */
  backgroundFailures: {
    title: '서버에서 처리하지 못한 작업이 있습니다',
    retry: '서버가 자동으로 다시 시도합니다. 계속되면 관리자에게 알리십시오.',
    since: (date: string) => `${date}부터`,
  },
  restoredPasses: {
    title: '복원 뒤 합격을 보류했습니다',
    listLabel: '합격을 보류한 사진',
    expand: (n: number) => `보류한 사진 ${num(n)}건 더 보기`,
    item: (name: string | null, id: string) =>
      name ? `${name} · 판정 번호 ${id}` : `판정 번호 ${id}`,
    more: (n: number) => `그 밖에 ${num(n)}건이 더 있습니다.`,
  },
  upgradeNotices: {
    openAll: '업데이트 알림을 모두 펼치면 한 번에 확인을 기록할 수 있습니다.',
    acknowledge: '위 알림을 확인했습니다',
    askManager: '알림은 담당자나 서버 관리자가 확인했다고 기록할 때까지 남습니다.',
    failed: '확인 기록을 저장하지 못했습니다. 다시 시도하십시오.',
  },
  /** 라인 PC의 시운전 기간이 열려 있다는 알림: 그동안의 판정은 운영 기록에 남지 않는다 */
  lineCommissioning: {
    title: '라인 시운전이 진행 중입니다',
    body: (line: string | null, until: string | null) =>
      `${line ? `${line} 라인 키로 ` : ''}시운전 기간이 열려 있습니다${until ? ` (${until}까지, 시운전 도구가 연장)` : ''}. 이 기간에 시운전 표시가 있는 요청은 운영과 같은 기준으로 판정하지만 운영 기록, 현장 근거, 재검 목록, 통계에 넣지 않습니다. 시운전이 끝나면 기간이 닫히고, 그 뒤 시운전 표시가 있는 요청은 모두 재검입니다.`,
  },
  /** 서버를 올릴 때 저장된 현장 확인 결과를 다시 세어 자동 합격을 닫았다는 알림 */
  fieldRecount: {
    title: '현장 확인 결과를 다시 세어 자동 합격을 닫았습니다',
    units: (count: number) => `다시 센 검사 조건은 ${num(count)}개입니다.`,
  },
  receiverReentry: {
    title: '판정 통보 수신 주소 재등록 필요',
    body: (message: string, held: number, admin: boolean) =>
      `${message} 새 통보는 보내지 않고 보관하며, 등록하면 접수한 순서대로 보냅니다. 보관 중 ${num(held)}건.${admin ? '' : ' 서버 관리자에게 등록을 요청하십시오.'}`,
    link: '통보 주소 등록',
  },
  returnedInherited: {
    title: '이어받은 판정 일부를 재검으로 되돌렸습니다',
    body: (count: number, when: string | null) =>
      `업데이트하면서 이어받은 판정 ${num(count)}건을 재검으로 되돌렸습니다${when ? ` (${when})` : ''}. 이 판부터 합격은 이어받지 않으므로 이전 버전에서 이어받은 합격은 원래 판정과 관계없이 재검으로 돌렸습니다. 이어받은 불합격은 원래 검사에서 판정이 바뀌었거나 취소되었고, 또는 같은 사진에 사람이 내린 판정이 서로 달랐던 경우입니다. 해당 사진을 다시 판정하십시오.`,
    listLabel: '재검으로 되돌린 사진',
    /** 이전 버전이 수만 세었거나, 검사를 삭제했거나, 목록보다 많은 사진 */
    more: (count: number) => `목록에 없는 ${num(count)}건은 검사 목록에서 확인하십시오.`,
    link: '검사 목록 보기',
  },
  pendingReturns: {
    title: '바뀐 판정을 아직 반영하지 못한 검사가 있습니다',
    body: (count: number) =>
      `원래 판정이 바뀌어 재검으로 되돌려야 하는 이어받은 판정 ${num(count)}건을 해당 검사에 아직 반영하지 못했습니다. 그 검사의 결과를 내려받는 중이거나 다른 작업이 쓰고 있을 수 있습니다. 집계와 재검 목록에는 이미 재검으로 반영했고, 서버가 계속 다시 시도합니다. 반영을 마칠 때까지 해당 검사는 열리지 않습니다.`,
  },
  upgradedLine: {
    title: '이전 버전의 라인 합격을 다시 확인했습니다',
    body: (withdrawn: number, unverified: number, tracked: number, when: string | null) =>
      `업데이트하면서 이전 버전에서 사람의 판정을 이어받아 라인에 합격으로 답한 기록을 원래 판정과 대조했습니다${when ? ` (${when})` : ''}. 원래 판정이 바뀌었거나 같은 사진의 판정이 서로 달라 재검으로 바꾼 기록 ${num(withdrawn)}건, 원래 판정을 확인할 수 없어 재검으로 바꾼 기록 ${num(unverified)}건, 그대로 유지한 기록 ${num(tracked)}건입니다. 재검으로 바꾼 기록은 합격으로 세지 않으며 아래 목록에서 다시 판정하십시오.`,
  },
  legacyHistory: {
    title: '이전 버전의 판정 기록 일부를 재검으로 보았습니다',
    body: (photos: number, lines: number, when: string | null) =>
      `업데이트하면서 이전 버전이 남긴 판정 기록을 다시 읽었습니다${when ? ` (${when})` : ''}. 되돌린 확정이 무엇이었는지 기록에 남지 않은 검사 사진 ${num(photos)}장과 라인 기록 ${num(lines)}건은 이전 화면의 판정을 그대로 두되 합격으로 세지 않습니다. 합격이었던 기록은 재검으로 바꾸었으므로 검사 목록과 라인 재검 목록에서 다시 판정하십시오.`,
    link: '검사 목록 보기',
  },
  unlinkedReject: {
    title: '어느 사진의 것인지 확인할 수 없는 불합격 기록이 있어 합격을 내보내지 않습니다',
    body: (count: number) =>
      `저장된 기록이 손상되었거나 없어져 불합격 기록 ${num(count)}건을 해당 사진과 연결할 수 없습니다. 같은 부품이 합격으로 나갈 수 있으므로, 아래 기록을 모두 해결할 때까지 이 프로젝트의 합격은 재검으로 표시하고 알림과 사본에서도 합격으로 내보내지 않습니다.`,
    listLabel: '확인할 불합격 기록',
    previous: '이전',
    next: '다음',
    range: (start: number, end: number, total: number) =>
      `목록 ${num(total)}건 중 ${num(start)}–${num(end)}건`,
    item: (name: string | null, run: string | null, photoId: number | null) =>
      `${name ?? '이름을 알 수 없는 사진'}${run ? ` · 검사 ${formatShortId(run)}` : ' · 라인 기록'}${photoId ? ` · 사진 ${num(photoId)}번` : ''}`,
    why: {
      picture: '원본 사진을 확인할 수 없음',
      record: '결정 기록과 검사 파일을 읽을 수 없음',
      line: '라인 결정 기록을 읽을 수 없음',
      lineLost: '라인 결정 기록을 읽을 수 없고 다시 판정할 수 없음',
      moved: '사진 번호에 다른 사진이 저장되어 있음',
    },
    todo: {
      picture:
        '해당 부품을 따로 보관하고 서버 관리자에게 원본 사진의 복원을 요청하십시오. 검사를 삭제하면 이 기록에 따른 프로젝트 전체의 합격 보류가 풀리며 같은 파일 이름의 합격 보류도 풀릴 수 있습니다.',
      record:
        '서버 관리자에게 이 검사의 백업 복원을 요청하십시오. 복원한 뒤 서버를 다시 시작하면 다시 대조합니다.',
      line: '부품을 확인한 뒤 이 기록을 다시 판정하십시오. 불합격을 유지하려면 서버 관리자에게 결정 기록의 백업 복원을 요청하십시오.',
      moved:
        '불합격으로 판정한 사진 파일을 다시 검사하십시오. 불합격이 그 사진에 연결되고 이 안내가 없어집니다. 사진 파일이 없으면 부품을 따로 보관하고 담당자에게 알리십시오. 검사를 삭제하면 이 기록에 따른 프로젝트 전체의 합격 보류가 풀립니다.',
      lineLost:
        '이 기록은 다시 판정할 수 없습니다. 서버 관리자에게 결정 기록의 백업 복원을 요청하십시오.',
    },
    openRun: '검사 열기',
    openLine: '다시 판정',
    more: (count: number) => `그 밖에 ${num(count)}건이 더 있습니다.`,
  },
  checkWithoutAccounts: {
    title: '두 사람 확인을 마칠 수 없는 설정입니다',
    body: '두 사람 확인이 켜져 있지만 로그인 없이 쓰는 설치에서는 사람을 구분할 수 없습니다. 사람이 합격으로 확정한 사진은 모두 재검으로 남습니다. 팀 서버로 설치해 사람마다 계정을 만들거나, 한 사람의 합격으로 확정하려면 프로젝트 설정에서 두 사람 확인을 끄십시오.',
    link: '두 사람 확인 설정 열기',
  },
  singleLine: {
    title: '한 사람의 판정으로 합격이 된 라인 사진이 있습니다',
    body: (count: number, when: string | null) =>
      `두 사람 확인 대상인데 한 사람의 판정만으로 합격이 된 라인 기록이 ${num(count)}건 있습니다${when ? ` (${when} 확인)` : ''}. 업데이트 전에 내린 판정이어서 기록은 바꾸지 않았습니다. 목록의 부품을 확인하십시오. 지금부터 두 사람 확인 대상인 라인 사진의 합격은 다른 사람이 확인할 때까지 재검으로 남습니다.`,
    listLabel: '한 사람이 합격으로 판정한 라인 사진',
    item: (
      name: string | null,
      part: string | null,
      reviewer: string | null,
      when: string | null,
    ) =>
      `${name ?? '이름 없는 사진'}${part ? ` · 부품 번호 ${part}` : ''}${reviewer ? ` · 판정한 사람 ${reviewer}` : ''}${when ? ` · ${when}` : ''}`,
    more: (count: number) => `그 밖에 ${num(count)}건이 더 있습니다.`,
  },
  /** 업그레이드나 설정 변경 한 번으로 여러 기록의 합격이 바뀐 경우 (passesChanged) */
  passesChanged: {
    mixed: '업그레이드와 프로젝트 설정에 따라 합격이 바뀐 기록이 있습니다',
    source: { upgrade: '업그레이드', setting: '프로젝트 설정' },
    summary: (ended: number, standing: number) =>
      [ended && `합격 → 재검 ${num(ended)}건`, standing && `재검 → 합격 ${num(standing)}건`]
        .filter(Boolean)
        .join(' · '),
    title: (upgrade: boolean) =>
      upgrade
        ? '업그레이드한 기준으로 합격이 바뀐 기록이 있습니다'
        : '프로젝트 설정에 따라 합격이 바뀐 기록이 있습니다',
    /**
     * told: 바뀐 기록 가운데 통보한 건수. null이면 통보한 적이 있는 기록만 견준 수라서 그렇게 적는다
     * (업그레이드는 기록마다 통보하지 않으므로 undefined).
     */
    body: (
      ended: number,
      standing: number,
      lines: number,
      when: string | null,
      told?: number | null,
    ) =>
      [
        ended
          ? `합격${told === null ? '으로 통보한' : '이던'} 기록 ${num(ended)}건이 재검으로 바뀌었습니다.`
          : '',
        standing
          ? `재검${told === null ? '으로 통보한' : '이던'} 기록 ${num(standing)}건이 합격으로 확정되었습니다.`
          : '',
        typeof told === 'number' ? `이 가운데 ${num(told)}건은 통보 주소에 보냅니다.` : '',
        lines ? `이 가운데 라인 기록은 ${num(lines)}건입니다.` : '',
        when ? `(${when})` : '',
      ]
        .filter(Boolean)
        .join(' '),
    upgradeNote:
      '통보 주소와 메일에는 기록마다 알리지 않고 건수와 목록의 위치를 한 번 알립니다. 이미 합격으로 내보낸 부품이 있는지 목록에서 확인하십시오.',
    settingNote: '통보 주소에는 기록마다 통보하고, 메일에는 건수와 목록을 한 통으로 알립니다.',
    listLabel: '합격이 바뀐 기록',
    item: (name: string | null, part: string | null, verdict: string) =>
      `${name ?? '이름 없는 사진'}${part ? ` · 부품 번호 ${part}` : ''} · 지금 ${verdict}`,
    all: (count: number) => `전체 ${num(count)}건 보기`,
  },
  withdrawnLine: {
    title: '라인에 합격으로 답한 부품을 확인하십시오',
    body: (count: number) =>
      `라인에 합격으로 답한 사진 ${num(count)}장의 근거가 된 사람의 판정이 바뀌었거나, 같은 사진에 사람이 내린 판정이 서로 달라졌거나, 이전 버전에서 이어받은 원래 판정을 확인할 수 없거나, 장비가 합격을 전달하지 못했다고 알렸거나, 변화 감지가 자동 합격을 보류하기 전의 합격을 담당자가 다시 확인하도록 보냈습니다. 라인이 이미 받은 답은 바꿀 수 없으므로 해당 부품이 다음 공정으로 넘어갔을 수 있습니다. 부품을 확인한 뒤 사진을 다시 판정하십시오. 집계에서는 합격이 아닌 재검으로 셉니다. 판정이 확정될 때까지 이 목록에 남습니다. 두 사람 확인을 사용하면 두 번째 확인까지 마쳐야 확정됩니다.`,
    listLabel: '다시 판정할 라인 사진',
    item: (name: string | null, part: string | null, when: string | null) =>
      `${name ?? '이름 없는 사진'}${part ? ` · 부품 번호 ${part}` : ''}${when ? ` · ${when}` : ''}`,
    reasons: {
      source_decision_changed: '원래 판정 변경',
      conflicting_decisions: '판정이 서로 다름',
      unverified_source: '원래 판정 확인 불가',
      not_delivered: '장비에 전달하지 못함',
      drift_recheck: '변화 감지로 다시 확인',
      same_photo_other_part: '다른 부품 번호의 같은 사진',
      carried_pass_ended: '이어받은 합격 종료',
      record_damaged: '결정 기록 손상',
    } as Record<string, string>,
    link: '다시 판정',
    noPhoto: '사진이 보관되지 않은 기록입니다. 부품을 직접 확인한 뒤 판정하십시오.',
    more: (count: number) => `그 밖에 ${num(count)}장이 더 있습니다.`,
  },
  /** 서버가 시작하지 못했거나 읽을 수 없는 프로젝트, 읽을 수 없는 검사 (stopped). 할 일은 서버 문장이 말한다 */
  /** 지금 결과를 저장할 수 없어 기다리는 검사: 운영 현황과 검사 화면 */
  waits: {
    title: {
      locked: '검사 결과를 저장하지 못하고 있습니다: 검사 파일 사용 중',
      full: '검사 결과를 저장하지 못하고 있습니다: 서버 저장 공간 부족',
    },
  },
  /** 불합격으로 판정한 사진의 번호에 다른 사진이 저장된 기록: 운영 현황과 검사 화면 */
  /** 저장된 판정 기록을 대조할 수 없어 스스로 재검이 된 합격 */
  unmatchedPass: {
    title: '판정 기록을 대조할 수 없는 합격이 있습니다',
    body: (count: number) =>
      `합격 판정 ${num(count)}건의 기록에 해석할 수 없는 항목이 있거나 검사 이력과 내용이 달라 재검으로 표시합니다. 아래 사진을 다시 판정하십시오. 합격을 저장할 수 없으면 서버 관리자에게 기록 점검을 요청하십시오.`,
    listLabel: '판정 기록을 대조할 수 없는 사진',
  },
  displacedReject: {
    title: '사진 번호가 다른 사진으로 바뀐 불합격 기록이 있습니다',
    body: (count: number) =>
      `검사 파일이 이전 상태로 돌아간 뒤 불합격으로 판정한 사진 ${num(count)}장의 번호에 다른 사진이 저장되었습니다. 이 불합격은 그대로 유지되어, 같은 사진은 어느 검사에서도 합격으로 처리하지 않습니다. 불합격을 해제하려면 그 판정을 한 사람이 같은 사진을 다시 검사하여 합격으로 판정하십시오.`,
    /** 운영 현황에서만: 판정한 사람이 더는 판정할 수 없을 때 (한계 문서의 27번과 같다) */
    closedAccount:
      '판정한 사람의 계정을 사용 중지했으면 그 계정을 다시 사용 허용해 판정하게 하거나, 부품을 다시 촬영해 검사하십시오.',
    listLabel: '번호가 바뀐 불합격 사진',
    item: (name: string | null, run: string | null, photoId: number, at: string) =>
      `${name ?? '이름을 알 수 없는 사진'}${run ? ` · 검사 ${formatShortId(run)}` : ''} · 사진 ${num(photoId)}번 · ${at} 판정`,
  },
  stopped: {
    title: {
      project_settings_unreadable: '프로젝트 설정을 읽을 수 없습니다',
      project_not_started: '서버가 시작하지 못한 프로젝트입니다',
      inspections_unreadable: '읽을 수 없는 검사가 있습니다',
      project_summary_unavailable: '프로젝트 요약을 읽을 수 없습니다',
    },
    body: (message: string, since: string | null) =>
      since ? `${message} (${since}부터)` : message,
    inspections: (ids: readonly string[]) =>
      `검사 번호 ${ids.slice(0, 3).join(', ')}${ids.length > 3 ? ` 외 ${num(ids.length - 3)}건` : ''}`,
    /** 이 프로젝트에서 일하는 사람인지 서버가 지금 알 수 없을 때 */
    unnamed: '이름을 확인할 수 없는 프로젝트',
  },
  /** 판정별 복사 폴더가 확인되지 않아 사본이 기다린다: 오늘, 실시간 검사의 시작과 결과 화면 */
  copyHold: {
    tag: '사본 대기',
    reason: {
      no_answer:
        '판정별 복사 폴더가 응답하지 않아 사본을 넣지 않고 미뤄 둡니다. 서버 관리자에게 폴더 연결 확인을 요청하십시오.',
      unconfirmed:
        '판정별 복사 폴더를 아직 확인하지 않아 사본을 넣지 않고 미뤄 둡니다. 서버 관리자가 관리 → 서버 폴더에서 복사 폴더 확인을 눌러야 합니다.',
      missing:
        '판정별 복사 폴더에 서버가 넣은 확인 파일이 없어 사본을 넣지 않고 미뤄 둡니다. 등록한 폴더가 맞으면 서버 관리자가 관리 → 서버 폴더에서 복사 폴더 확인을 눌러야 합니다.',
      other:
        '판정별 복사 폴더의 경로에 다른 폴더가 연결되어 있어 사본을 넣지 않고 미뤄 둡니다. 원래 폴더를 다시 연결하거나 서버 관리자가 폴더를 다시 등록해야 합니다.',
    },
    openFolders: '서버 폴더 열기',
    openStatus: '운영 현황 보기',
  },
  passCopy: {
    title: '합격을 거둔 사진의 사본을 확인하십시오',
    titleMissingFolder: '합격 폴더를 찾지 못했습니다. 다시 연결한 뒤 사본을 확인하십시오',
    titleMissingUnknown: '합격 폴더에서 사본을 찾지 못했습니다. 폴더 연결과 부품을 확인하십시오',
    checking: '사본 수 확인 중',
    refreshFailed: (when: string | null) =>
      `뒤 목록을 다시 읽지 못해 ${when}에 읽은 사본 목록을 표시합니다.`,
    checkingBody: '사본 수를 다시 확인하고 있습니다.',
    stateMissingFolder: '합격 폴더를 찾지 못함',
    stateMissingUnknown: '합격 폴더에서 사본을 찾지 못함',
    missingFolder: (count: number) =>
      `합격 판정을 거둔 사진의 사본 ${num(count)}개는 합격 폴더를 찾지 못해 위치를 확인하지 못했습니다. 다시 연결하면 사본이 그 안에 있을 수 있습니다. 사본이 있으면 직접 꺼내고 해당 부품을 확인하십시오.`,
    missingUnknown: (count: number) =>
      `합격 판정을 거둔 사진의 사본 ${num(count)}개를 합격 폴더에서 찾지 못했습니다. 폴더가 연결되지 않았다면 다시 연결해 확인하고 사본이 있으면 직접 꺼내십시오. 폴더가 연결되어 있었다면 다음 공정에서 이미 가져갔을 수 있으니 해당 부품을 확인하십시오.`,
    acknowledgeUnlocated: (count: number) => `찾지 못한 사본 ${num(count)}개 한꺼번에 기록`,
    titleUnclear: '합격 사본이 만들어졌는지 확인하십시오',
    /** 합격을 거둔 사본은 없고, 서버가 폴더를 확인하다가 합격 폴더에서 합격 기록이 없는 사본을 찾았을 때 */
    titleFound: '합격 폴더에 합격 기록이 없는 사본이 있었습니다',
    titleElsewhere: '합격 사진의 사본이 합격 폴더에 없습니다',
    /** 사본의 이름으로 합격 폴더에 있던 파일이 판정한 사진이 아니어서 밖으로 옮겼을 때 */
    titleReplaced: '합격 폴더에 판정한 사진과 내용이 다른 파일이 있었습니다',
    /** 기록에 없는 사본이나 사진과 내용이 다른 파일이 합격 폴더에 있을 때 */
    titleUnlisted: '합격 폴더에 기록과 맞지 않는 파일이 있습니다',
    titleNotCompared: '판정별 복사 폴더의 사본을 아직 확인하지 못했습니다',
    /** 없어진 사본은 없고, 판정에 맞는 폴더로 옮기지 못한 사본만 있을 때 */
    titleWaiting: '현재 판정의 폴더로 옮기지 못한 사본이 있습니다',
    /** 옮길 사본은 없고, 합격 폴더의 파일이 서버가 저장한 사본과 다를 때 */
    titleChanged: '합격 폴더의 파일이 서버가 저장한 사본과 다릅니다',
    /** 없어진 사본도 옮기지 못한 사본도 없고, 폴더에서 사람이 볼 파일만 있을 때 */
    titleNoted: '판정별 복사 폴더에서 확인할 파일이 있습니다',
    /** 프로젝트 설정을 읽을 수 없어 합격 사본을 모두 재검 폴더로 옮겼을 때 */
    titleUnread: '프로젝트 설정을 읽을 수 없어 합격 사본을 재검 폴더로 옮겼습니다',
    unread: (since: string | null) =>
      `${since ? `${since}부터 ` : ''}프로젝트 설정을 읽을 수 없어 합격 폴더의 사본을 재검 폴더로 옮겼습니다. 관리자는 사용 설명서의 ‘관리자 안내 → 백업과 다른 경로·서버로 복구’를 참고하여 백업에서 프로젝트 설정을 복원하십시오. 서버가 1분마다 다시 확인하며, 설정을 다시 읽으면 합격인 사진의 사본은 합격 폴더로 돌아갑니다.`,
    /**
     * 서버가 세는 것은 합격이 끝난 사진의 사본 가운데 합격 폴더에서 옮긴 것이 확인되지 않은 것이다. 거기에 있다고 말하지 않는다.
     * 틀의 제목이 이 수를 적지 않는 때에만 알림의 첫 줄에 나온다.
     */
    inPassFolder: (count: number) =>
      `합격이 아니게 된 사진의 사본 ${num(count)}개는 옮긴 것이 확인되지 않아 합격 폴더에 남아 있을 수 있습니다.`,
    missing: (count: number) =>
      `합격 판정을 거둔 사진의 사본 ${num(count)}개가 판정별 복사 폴더의 합격 폴더에 없습니다. 다음 공정에서 이미 가져갔을 수 있으니 해당 부품을 확인하십시오. 서버가 합격 폴더 밖으로 옮긴 파일일 수도 있으니 재검 폴더와 불합격 폴더에 이름에 ‘합격에서_옮김’이 들어 있는 파일이 있는지도 확인하십시오.`,
    waiting: (count: number) =>
      `사본 ${num(count)}개를 현재 판정의 폴더로 아직 옮기지 못했습니다. 판정은 저장되었습니다. 판정별 복사 폴더에 연결하고 쓸 수 있는지 확인하십시오. 서버가 1분마다 다시 시도합니다.`,
    folderChanged: (count: number) =>
      `옮기지 못한 사본 가운데 ${num(count)}개는 사본을 넣었던 폴더가 아닌 폴더가 연결되어 있어 사본이 있는지 확인하지 못했습니다. 원래의 판정별 복사 폴더를 다시 연결하십시오. 부품이 이미 다음 공정으로 넘어갔을 수 있으니 해당 부품도 확인하십시오. 원래 폴더를 확인하기 전에는 확인 내용을 기록할 수 없습니다.`,
    released: (count: number) =>
      `합격 판정을 거둔 사진의 사본 ${num(count)}개를 서버가 옮길 수 없습니다. 판정별 복사 폴더의 등록이 해제되었습니다. 다음 공정은 합격 폴더의 파일을 양품으로 읽으므로 아래 파일을 합격 폴더에서 직접 꺼내고 해당 부품을 확인하십시오. 같은 폴더를 다시 등록하면 서버가 1분 안에 옮깁니다.`,
    unconfirmed: (count: number) =>
      `합격 판정을 거둔 사진의 사본 ${num(count)}개는 이전 버전의 기록만으로 어느 폴더에 넣었는지 알 수 없습니다. 지금 연결된 폴더의 합격 폴더에 사본이 있으면 서버가 현재 판정의 폴더로 옮깁니다. 사본을 넣었던 폴더가 따로 있으면 그 합격 폴더에서 아래 파일을 직접 꺼내고, 해당 부품을 확인한 내용을 기록하십시오.`,
    unclear: (count: number) =>
      `합격 사진의 사본 ${num(count)}개는 넣는 도중에 문제가 생겨 합격 폴더에 들어갔는지 알 수 없습니다. 다음 공정에서 이미 가져갔을 수 있으므로 서버가 다시 복사하지 않습니다. 해당 부품이 어디에 있는지 확인한 내용을 기록하십시오.`,
    found: (count: number) =>
      `판정별 복사 폴더를 확인하다가 합격 폴더에서 합격 기록이 없는 사본 ${num(count)}개를 찾아 합격 폴더 밖으로 옮깁니다. 옮기기 전에 다음 공정에서 이미 가져갔을 수 있으니 해당 부품을 확인하십시오.`,
    elsewhere: (count: number) =>
      `합격 사진의 사본 ${num(count)}개가 합격 폴더가 아닌 폴더에 있습니다. 복원한 기록에 없는 판정에 따라 옮긴 것일 수 있어 서버가 합격 폴더로 되돌리지 않습니다. 사진과 부품을 확인하고 합격이 맞으면 검사 결과에서 그 사진을 다시 합격으로 확정하십시오. 사람이 이미 합격으로 확정한 사진은 확정한 사람이 먼저 확정을 되돌려야 합니다. 다른 사람이 처리하려면 다른 의견으로 기록한 뒤 담당자의 이견 정리와 다른 한 사람의 합격 확인이 필요합니다. 두 사람 확인을 켰으면 두 번째 사람까지 확인해 판정이 합격이 된 뒤에 서버가 사본을 합격 폴더로 옮깁니다. 옮길 필요가 없으면 확인한 내용을 기록하십시오.`,
    unlisted: (count: number) =>
      `합격 폴더에 기록에 없는 사본이 있는 곳이 ${num(count)}곳입니다. 백업한 뒤에 만들어 복원한 기록에 없는 사본일 수 있습니다. 서버가 어느 사진의 사본인지 알 수 없어 옮기지 않습니다. 아래 파일을 합격 폴더 밖의 따로 정한 곳으로 옮기고 해당 부품을 확인한 뒤 확인한 내용을 기록하십시오.`,
    foreign: (count: number) =>
      `등록한 폴더가 아닌 폴더가 연결되어 있고, 그 합격 폴더에 사본과 이름이 같지만 사진과 내용이 다른 파일이 ${num(count)}개 있습니다. 서버가 만든 사본이 아니어서 그대로 두었습니다. 폴더 연결과 파일을 확인하고 확인한 내용을 기록하십시오.`,
    replaced: (count: number) =>
      `합격이 아닌 사진의 사본 이름으로 합격 폴더에 있던 파일 ${num(count)}개는 내용이 판정한 사진과 다릅니다. 서버가 이 파일을 합격 폴더 밖으로 옮겼고, 판정한 사진의 사본은 합격 폴더에서 찾지 못했습니다. 다른 프로그램에서 사본을 다시 저장했거나, 다음 공정에서 사본을 가져간 뒤 다른 파일이 들어왔을 수 있습니다. 아래 파일과 해당 부품을 확인하고 확인한 내용을 기록하십시오.`,
    notCompared: (since: string | null) =>
      `${since ? `${since}부터 ` : ''}아래 내용을 확인하지 못해 사본과 기록을 모두 비교하지 못했습니다. 합격이 아닌 사진의 사본이 합격 폴더에 남아 있을 수 있습니다. 서버가 1분마다 다시 확인합니다.`,
    notComparedLabel: '확인하지 못한 폴더와 검사',
    notComparedFolder: (
      folder: string,
      reason: 'no_answer' | 'unconfirmed' | 'missing' | 'other',
    ) =>
      `${folder}: ${
        {
          no_answer: '폴더가 응답하지 않습니다. 폴더 연결을 확인하십시오.',
          unconfirmed:
            '관리자가 아직 확인하지 않은 폴더입니다. 서버 관리자가 관리 → 서버 폴더에서 복사 폴더 확인을 누르기 전에는 사본을 새로 넣지 않습니다.',
          missing:
            '서버가 넣은 확인 파일이 없습니다. 공유 폴더 연결을 확인하십시오. 등록한 폴더가 맞으면 서버 관리자가 관리 → 서버 폴더에서 복사 폴더 확인을 눌러야 합니다.',
          other:
            '등록한 폴더가 아닌 다른 폴더가 연결되어 있습니다. 원래 폴더를 다시 연결하거나, 서버 관리자가 등록을 해제하고 다시 등록해야 합니다.',
        }[reason]
      }`,
    notComparedRuns: (count: number) =>
      `검사 ${num(count)}건: 사본의 기록을 읽지 못했습니다. 저장 공간의 연결 상태를 확인하십시오.`,
    moved: (count: number) => `그 밖에 사본 ${num(count)}개는 현재 판정의 폴더로 옮겼습니다.`,
    listLabel: '사본을 확인할 사진',
    stateMissing: '합격 폴더에 없음',
    stateWaiting: '옮기지 못함',
    stateFolderChanged: '원래 복사 폴더가 연결되지 않음',
    stateReleased: '등록 해제한 폴더에 남음',
    stateUnconfirmed: '사본을 넣었던 폴더인지 알 수 없음',
    stateUnclear: '합격 폴더에 들어갔는지 알 수 없음',
    stateFound: '합격 기록 없이 합격 폴더에 있던 사본',
    stateElsewhere: '합격 사진의 사본이 다른 폴더에 있음',
    stateForeign: '사진과 내용이 다른 파일',
    stateReplaced: '판정한 사진과 내용이 다른 파일',
    noted: (count: number) =>
      `판정별 복사 폴더에서 직접 확인할 항목이 ${num(count)}건 있습니다. 서버는 직접 만들지 않은 파일을 덮어쓰거나 지우지 않습니다.`,
    stateNoted: '파일 확인 필요',
    /** 옮기지 못한 까닭. 여기에 없는 까닭은 적지 않는다 */
    why: {
      copy_not_on_record: '서버가 만든 사본인지 확인하지 못해 옮기지 않음',
      copy_name_taken: '옮길 폴더에 이름이 같은 다른 파일이 있음',
      folder_changed: '사본을 만든 폴더가 아닌 다른 폴더가 연결되어 있음',
      folder_changed_name_taken:
        '사본을 만든 폴더가 아닌 다른 폴더가 연결되어 있고, 그 합격 폴더에 이름이 같은 다른 파일이 있음. 파일을 먼저 확인하십시오',
      replaced: '옮기는 동안 같은 이름으로 다른 파일이 저장되어 그 파일을 그대로 둠',
      copy_replaced_moved:
        '옮기는 동안 같은 이름으로 다른 파일이 저장되어 사본 대신 그 파일이 옮겨짐. 두 폴더의 파일을 확인하십시오',
      timeout: '폴더가 응답하지 않음',
      PermissionError: '폴더를 읽거나 쓸 권한이 없음',
    } as Record<string, string>,
    /** 합격인 사진의 사본이 있어야 할 합격 폴더에 내용이 다른 파일이 있음. 서버는 그 파일을 건드리지 않는다 */
    changedFile:
      '합격 폴더에 있는 같은 이름의 파일이 서버가 저장한 사본과 다름. 서버는 이 파일을 옮기거나 지우지 않으니 파일을 확인하십시오',
    /** 합격 폴더에서 다른 이름으로 옮긴 사본과, 그 이름을 이미 쓰고 있던 파일 */
    beside: (path: string | null | undefined, taken: string | null | undefined) =>
      `이름이 같은 다른 파일(${taken})이 있어 합격 폴더의 사본을 다른 이름으로 옮김${path ? `: ${path}` : ''}`,
    stage: (path: string | null | undefined) =>
      `중단된 판정별 복사의 준비 폴더(${path})에 서버가 만들지 않은 파일이 있어 지우지 않음`,
    stateUnlisted: '기록에 없는 합격 사본',
    /** 합격 폴더로 옮기지 못하는 까닭 */
    cause: {
      name_taken: '합격 폴더에 이름이 같고 내용이 다른 파일이 있음',
      other_file: '파일의 내용이 판정한 사진과 다름',
      not_comparable: '판정한 사진의 내용을 알 수 없어 파일과 비교할 수 없음',
    },
    file: (path: string, file: string) => `합격 폴더의 파일: ${path} · ${file}`,
    /** 서버가 폴더를 확인하다가 찾은 사본이 지금 있는 자리 */
    lies: (folder: string, file: string) => `파일 위치: ${folder} · ${file}`,
    /** 이름이 같지만 내용이 다른 파일이 옮길 폴더에 이미 있어 둘 다 남겼을 때 */
    other: (file: string) =>
      `같은 폴더에 이름이 같고 내용이 다른 파일이 있어 둘 다 남겼습니다: ${file}`,
    /** 합격 폴더 밖으로 옮긴 파일이 합격 폴더에서 쓰던 이름 */
    wasNamed: (file: string) => `합격 폴더에서의 이름: ${file}`,
    foundMoved: (folder: string) => `합격 폴더에서 ${folder} 폴더로 옮김`,
    foundInPlace: '아직 합격 폴더에 있음',
    foundGone: '옮기기 전에 합격 폴더에서 없어짐',
    elsewhereWay: (folder: string) => `지금 ${folder} 폴더, 기록에는 합격 폴더`,
    /** 옮기지 못한 사본이 지금 있는 폴더와 옮길 폴더. 아직 찾아보지 못했으면 지금 있는 폴더를 모른다 */
    way: (place: string | null | undefined, target: string) =>
      place ? `지금 ${place} 폴더, 옮길 곳 ${target} 폴더` : `옮길 곳 ${target} 폴더`,
    /** 합격 폴더에 남아 있을 수 있다고 서버가 세었지만 지금 있는 자리는 모르는 사본 */
    placeUnknown: (target: string | null | undefined) =>
      `지금 있는 자리를 알 수 없음. 합격 폴더에 남아 있을 수 있음${target ? ` · 옮길 곳 ${target} 폴더` : ''}`,
    item: (name: string | null, folder: string, when: string | null) =>
      `${name ?? '이름 없는 사진'} · ${folder}${when ? ` · ${when}` : ''}`,
    itemFolder: (folder: string, when: string | null) => `${folder}${when ? ` · ${when}` : ''}`,
    more: (count: number) => `그 밖에 ${num(count)}건이 더 있습니다.`,
    next: '다음 목록 보기',
    nextFailed: '다음 목록을 불러오지 못했습니다. 잠시 후 다시 시도하십시오.',
    link: '검사 보기',
    acknowledged: (count: number) =>
      `직접 확인해야 하는 항목 가운데 ${num(count)}건은 담당자가 확인한 내용을 기록했습니다.`,
    acknowledge: '확인 내용 기록',
    acknowledgeShown: (count: number) => `합격 폴더에 없는 사본 ${num(count)}개 한꺼번에 기록`,
    acknowledgeRemoval: '사본을 꺼냈음을 기록',
    removalLabel: '이 사본을 합격 폴더에서 꺼냈거나, 합격 폴더에 없는 것을 직접 확인했습니다.',
    removalRequired: '사본을 꺼냈는지 확인한 뒤 표시하십시오.',
    askManager:
      '해당 부품을 확인한 뒤 프로젝트 담당자 또는 서버 관리자에게 확인 내용 기록을 요청하십시오. 기록하기 전에는 이 알림이 남습니다.',
    askManagerNoted:
      '표시된 부품과 파일을 확인한 뒤 프로젝트 담당자 또는 서버 관리자에게 확인 내용 기록을 요청하십시오. 기록하기 전에는 이 알림이 남습니다.',
    formLabel: '확인 내용 기록',
    unnamed: '이름 없는 사진',
    target: (names: string[], count: number) =>
      count === 1
        ? `${names[0]}의 사본에 대해 확인한 내용을 기록합니다.`
        : `${names.slice(0, 3).join(', ')}${count > 3 ? ' 등' : ''}의 사본 ${num(count)}개에 대해 확인한 내용을 기록합니다.`,
    /** 서버가 만든 사본이라고 할 수 없는 행이 있는 때. 사본이라고 하지 않고 행에 보이는 파일을 말한다. */
    targetFiles: (things: string[]) =>
      `${things.slice(0, 3).join(', ')}${things.length > 3 ? ' 등' : ''}${
        things.length > 1 ? ` 항목 ${num(things.length)}건` : ''
      }에 대해 확인한 내용을 기록합니다.`,
    thing: {
      copy: (name: string) => `${name}의 사본`,
      file: (file: string) => `파일 ‘${file}’`,
      unlisted: (place: string) => `‘${place}’에 있는 기록에 없는 파일`,
      stage: (place: string) => `준비 폴더 ‘${place}’에 있는 파일`,
      beside: (file: string, other: string) => `이름이 같았던 두 파일 ‘${file}’, ‘${other}’`,
    },
    noteLabel: '확인한 내용',
    noteHint:
      '해당 부품이나 파일을 어떻게 조치했는지 입력하십시오. 입력한 사람과 시각이 프로젝트 접근 이력에 함께 남으며, 기록하면 이 항목은 알림에서 빠집니다.',
    noteRequired: '확인한 내용을 입력하십시오.',
    submit: '기록',
    saved: '확인한 내용을 기록했습니다.',
    cancel: '취소',
    saving: '기록하는 중입니다.',
    failed: '확인 내용을 기록하지 못했습니다. 잠시 후 다시 시도하십시오.',
    changed: '항목의 상태가 달라졌습니다. 목록을 다시 읽었으니 확인한 뒤 다시 기록하십시오.',
  },
  upgradedCopies: {
    title: '업데이트하면서 합격 폴더의 사본을 정리했습니다',
    body: (counts: { moved: number; missing: number; waiting: number }, when: string | null) =>
      [
        `업데이트하면서 재검으로 되돌린 사진 가운데 이전 버전이 합격 폴더에 복사해 둔 사본은 ${num(counts.moved + counts.missing + counts.waiting)}장입니다${when ? ` (${when})` : ''}.`,
        `${num(counts.moved)}장은 재검 폴더로 옮겼습니다.`,
        ...(counts.missing
          ? [`${num(counts.missing)}장은 합격 폴더에 없었습니다. 해당 부품을 확인하십시오.`]
          : []),
        ...(counts.waiting ? [`${num(counts.waiting)}장은 아직 옮기지 못했습니다.`] : []),
      ].join(' '),
  },
  inspectionFallback: {
    title: '검사 판정 장치 변경',
    body: (since: string, message: string) => `${since}부터 ${message}`,
  },
  backupSchedule: {
    title: '백업 예약의 자동 실행 설정을 확인하지 못했습니다.',
    off: '백업 예약이 꺼져 있습니다.',
    offAdmin: '시범 운영 전에 저장 공간의 안내에 따라 예약을 켜고 다음 백업 시각을 확인하십시오.',
    body: '시범 운영을 시작하기 전에 서버 관리자에게 예약 설정과 다음 백업 시각 확인을 요청하십시오.',
    admin:
      '시범 운영 전에 서버에서 백업 타이머와 다음 실행 시각을 확인하십시오. 예약이 꺼져 있으면 켜십시오.',
    link: '백업 및 복구 확인',
  },
  retryReceipts: {
    loading: '재전송 기록을 읽는 중입니다.',
    unreadable: '재전송 기록을 읽지 못했습니다.',
    unknown: '새 전송 결과를 확인할 수 없습니다.',
    waiting: '새 전송 결과를 아직 확인하지 못했습니다. 5초마다 다시 확인합니다.',
    received: '수신 서버가 통보를 받았습니다.',
    lastKnown: '마지막으로 읽은 전송 상태입니다. 다시 읽은 뒤 조치하십시오.',
    attempts: (n: number) => (n ? `이번 차례 ${num(n)}회 시도` : '이번 차례 시도 전'),
    pending: (n: number) => `재전송 대기 ${num(n)}건`,
    others: (n: number) => `그 밖의 재전송 대기 ${num(n)}건`,
    held: (n: number) => `전송 보류 ${num(n)}건`,
    more: (n: number) => `나머지 ${num(n)}건 보기`,
    check: '한 번 이상 전송에 실패했습니다. 최근 전송 시도에서 같은 번호의 결과를 확인하십시오.',
    report: '한 번 이상 전송에 실패했습니다. 서버 관리자에게 전송 번호를 알려 주십시오.',
    relayed: '중계 서버가 메일을 받았습니다. 받은 편지함에서 확인하십시오.',
    number: (id: number) => `#${id}`,
  },
  deliveryFailures: {
    title: '웹훅 통보 전송 실패',
    /** 프로젝트 설정을 읽지 못해 보내지도 고치지도 않고 기다리는 합격 통보 */
    heldTitle: '보류한 합격 통보',
    heldNotices: (n: number) => `보류한 합격 통보 ${ko(n)}건`,
    retried: '웹훅 통보 전송 실패 후 재전송',
    retrying: '웹훅 재전송 대기',
    blocked: '웹훅 전송 보류',
    configure:
      '웹훅 통보가 꺼져 있습니다. 수신 주소를 저장한 뒤 같은 전송 번호의 결과를 확인하십시오.',
    disabled:
      '웹훅 통보가 꺼져 있습니다. 서버 관리자에게 전송 번호를 알리고 수신 주소 설정을 요청하십시오.',
    lead: '웹훅 수신 서버의 응답을 확인한 뒤 다시 전송하십시오.',
    request: '웹훅 수신에 실패했습니다. 관리자에게 전송 번호를 알려 다시 전송을 요청하십시오.',
    settings: '웹훅 설정 확인',
    unknown: '운영 알림',
    types: {
      input_stopped: '검사 입력 중지',
      watch_behind: '폴더 감시 지연',
      frozen_camera: '카메라 멈춤 의심',
      backup_failed: '예약 백업 실패',
      designation_removed: '운영 모델 지정 해제',
      model_files_changed: '운영 모델 파일 변경',
      backup_overdue: '백업 기한 초과',
      low_disk_space: '저장 공간 부족',
      daily_rejections: '오늘 검사 불합격 비율 높음',
      inspection_on_cpu: '검사 판정 장치 변경',
      certificate_ending: '서버 인증서 만료',
      drift_alert: '현장 판정 변화 감지',
      drift_watch: '사진 변화 감지',
      reject_suspended: '자동 불합격 중지',
      pass_copy_missing: '거둔 합격의 사본 없음',
      line_pass_withdrawn: '라인 합격의 근거 판정 변경',
      passes_changed: '여러 기록의 합격 변경',
      copies_confirm: '검사 사본 정리 확인 필요',
      copies_not_written: '검사 사본 저장 대기',
      backups_unreadable: '최근 백업을 읽을 수 없음',
    },
    delivery: (id: number) => `전송 번호 ${id}`,
    detail: (at: string, attempts: number, zone: string) =>
      `마지막 실패 (${zone}) ${at} · ${num(attempts)}회 시도`,
    retry: '다시 전송 요청',
    retryFailed: '다시 전송을 요청하지 못했습니다.',
    queued: '다시 전송을 요청했습니다.',
  },
  alerts: {
    storage: {
      backup_failed: '예약 백업이 실패했습니다. 백업 로그를 확인하십시오.',
      designation_removed:
        '승인된 사전 학습 파일 사용을 확인할 수 없어 운영 모델 지정이 해제되었습니다.',
      model_files_changed: modelFilesNotice,
      backup_overdue: '예정된 시간 안에 백업이 완료되지 않았습니다.',
      low_disk_space: '데이터 디스크의 여유 공간이 부족합니다.',
      backups_unreadable: '가장 최근 백업을 끝까지 읽을 수 없습니다.',
    },
    copyQuestion: (name: string, count: number) =>
      `출력 폴더 ‘${name}’의 사본 정리가 확인을 기다립니다. 지울 사본 ${num(count)}장. 관리자가 관리 → 저장 공간에서 답해야 합니다.`,
    copiesWaiting: (
      name: string,
      cause: 'full' | 'unavailable',
      count: number,
      stopReason?: string | null,
    ) => {
      const prefix = `출력 폴더 ‘${name}’에 검사 사본을 쓰지 못했습니다.`;
      const waiting = `기다리는 사본 ${num(count)}장.`;
      if (cause === 'unavailable' && stopReason?.startsWith(prefix)) return waiting;
      const remedy =
        cause === 'full'
          ? '출력 폴더가 있는 디스크의 여유 공간이 부족합니다.'
          : '출력 폴더를 열거나 쓸 수 없습니다. 폴더 경로와 공유 연결, 서비스 계정의 쓰기 권한을 확인하십시오.';
      return `${prefix} ${remedy} ${waiting}`;
    },
    resumeLine: '라인 입력 재개',
    resumeFailed: '검사 입력을 재개하지 못했습니다.',
    resumeUnknown: '입력 재개 결과를 확인하지 못했습니다.',
    resumeStopped: '현재 상태 · 중지. 중지 사유를 확인하십시오.',
    resumeRunning: '현재 상태 · 중지 해제. 사진의 판정은 결정 기록에서 따로 확인하십시오.',
    resumePaused: '현재 상태 · 일시 정지.',
    resumeUnread: '현재 상태를 확인할 수 없습니다. 입력 상태를 다시 읽으십시오.',
    readInput: '입력 상태 다시 읽기',
    closeResume: '재개 안내 닫기',
    beforeResume: '운영 모델을 확인한 뒤 입력을 재개할 수 있습니다.',
    lineResumeHint: '운영 모델을 확인한 뒤 라인 입력을 재개하십시오.',
    checkLine: '키 번호와 운영 모델을 확인한 뒤 해당 장비의 입력을 재개하십시오.',
    askManager: '입력 재개는 프로젝트 담당자나 서버 관리자에게 요청하십시오.',
    stale: '마지막으로 읽은 입력 경고입니다. 현재 상태를 다시 확인하십시오.',
    namedKey: (name: string, number: string) => `${name} (키 번호 ${number})`,
    resumeWatch: '검사 다시 시작',
    watch: '실시간 검사',
    line: '라인',
    stopped: '예상 시간 안에 사진이 들어오지 않았습니다. 장비가 사진을 보내고 있는지 확인하십시오.',
    frozen: (n: number) =>
      `카메라가 멈췄을 수 있습니다. 같은 사진이 ${ko(n)}장 연속 들어왔습니다. 장비를 확인하고 해당 부품을 다시 촬영해 검사하십시오.`,
    frozenEarlier: (at: string) =>
      `${at}에 같은 사진이 3장 연속 들어왔습니다. 운영 기록에서 건너뛴 파일과 해당 부품을 확인하십시오.`,
    watchStopped: (seconds: number) =>
      `예상 간격(${ko(seconds)}초) 안에 사진을 접수하지 못했습니다. 장비의 저장 상태와 입력 폴더를 확인하십시오.`,
    stoppedSolo:
      '예상 시간 안에 사진이 들어오지 않았습니다. 혼자 쓰는 설치에서는 장비의 사진을 받을 수 없습니다. 장비를 연결한 팀 서버에서 사진 도착을 확인하십시오.',
    keySettings: '라인 키 관리',
    lastPhoto,
    mismatch: '현재 운영 모델과 검사 모델이 다릅니다.',
    model: (name: string) => `검사 모델 · ${name}`,
  },
  today: {
    title: '오늘 검사',
    humanPasses: '사람이 준 합격',
    withoutEnlargement: '확대 없이 합격',
    unknownScale: '필요한 배율을 알 수 없음',
    zone: (zone: string, legacy: boolean) =>
      legacy ? `이전 서버 · 브라우저 시간대 ${zone}` : `현장 시간대 ${zone}`,
    since: (day: string, zone: string, legacy: boolean) =>
      `${day} 00:00부터 · ${legacy ? '이전 서버 · 브라우저' : '현장'} 시간대 ${zone}`,
    inspected: '검사',
    pass: '합격',
    fail: '불합격',
    waiting: '재검 판정',
    confirmed: '사람이 확정',
    sorted: '종류 분류',
    count: (n: number) => `${ko(n)}장`,
    atLeast: (n: number) => (n > 0 ? `${ko(n)}장 이상` : '확인 불가'),
    loading: '오늘 판정을 읽는 중입니다.',
    method: '세는 방법',
    methodLines: [
      '표시된 날짜의 실시간 검사와 폴더 검사를 셉니다. 삭제한 검사의 결정 기록도 포함합니다.',
      '‘사람이 확정’은 사람이 확정하거나 고친 판정이 남은 사진입니다. 합격·불합격에도 들어 있으므로 더하지 마십시오. 되돌리거나 이어받은 판정은 뺍니다.',
    ],
    /** 라인 연동을 제공하는 버전에서만 덧붙인다 */
    methodLine:
      '라인 판정도 셉니다. 라인 재검에는 시간 초과 등으로 판정하지 못한 사진도 들어갑니다. ‘지금 할 일’의 라인 재검은 전체 기간 중 직접 확인할 수 있는 사진입니다.',
    quick: (n: number) => `이 중 ${ko(n)}장은 사진이 나온 지 1초 안에 판정했습니다.`,
    trial: (n: number) => `비운영 검사 ${ko(n)}장은 세지 않았습니다.`,
    capped: (n: number) =>
      `처음 ${ko(n)}장까지만 읽어 확인한 최소 수량을 표시합니다. 검사·합격·불합격·확인 대기의 하루 합계는 운영 추이에서 ‘표로 보기’를 펼쳐 확인하십시오.`,
    unverified:
      '오늘 불러온 결정 기록만 표시합니다. 전체 기간에 빠진 기록이 있는지는 아직 확인하지 못했습니다.',
    incomplete: '읽지 못한 기록이 있어 확인한 최소 수량만 표시합니다. 현장 기록과 대조하십시오.',
    minimum: (n: number) =>
      `전체 기간의 결정 기록 ${ko(n)}건을 읽지 못해 오늘 확인한 최소 수량만 표시합니다. 수량을 알 수 없는 항목은 ‘확인 불가’로 표시합니다.`,
    partialTrial: (n: number) => `읽은 기록 중 비운영 검사 ${ko(n)}장을 제외했습니다.`,
    empty: '오늘 기록된 판정이 없습니다.',
    failed: '오늘 판정을 불러오지 못했습니다.',
    unreadable: (n: number) =>
      `결정 기록 ${ko(n)}건의 일부를 읽지 못했습니다. 불합격 판정은 불합격으로 셌습니다. 아래 기록을 확인하십시오.`,
    keptReject: '불합격',
    unreadableList: '판정 이력을 해석할 수 없는 사진의 결정 번호',
    /** 판정, 시각이나 번호를 확인할 수 없는 기록은 어느 수에도 넣지 않는다 */
    uncounted: (n: number) =>
      `내용을 확인할 수 없는 결정 기록 ${ko(n)}건을 아래 수에 넣지 않았습니다. 서버 관리자에게 결정 번호를 알려 기록 점검을 요청하십시오.`,
    uncountedList: '집계에 넣지 않은 결정 번호',
    unavailable: '이 서버는 결정 기록을 제공하지 않아 오늘의 판정 수를 표시할 수 없습니다.',
    records: '기록 보기',
  },
  drift: {
    title: '변화 감지',
    lead: '운영 모델의 현장 판정이 평소와 달라졌는지 날마다 봅니다.',
    open: '변화 감지 보기',
  },
} as const;

export const records = {
  title: '결정 기록',
  unavailable: '이 서버는 결정 기록을 제공하지 않습니다.',
} as const;

export const operatingModel = {
  title: '운영 모델',
  lead: '모델을 비교하고 운영 모델을 지정하거나 되돌립니다.',
  compareLead: '모델별 검증 결과를 비교하고 운영 모델의 지정 이력을 확인합니다.',
  historyLead: '운영 모델이 언제, 왜 바뀌었는지 지정 이력에서 확인합니다.',
  readOnly: '운영 모델은 운영 권한이 있는 프로젝트 소유자 또는 관리자가 지정합니다.',
  others: '그 밖의 작업',
  advanced: '고급 설정',
  accelerationLine: '가속 실행의 속도와 결과 차이를 측정합니다. 판정에는 쓰지 않습니다.',
  calibrationLine: '사람이 확인한 첫 현장 사진으로 불합격 기준을 다시 맞춥니다.',
  field: '현장에서 배운 것',
  package: '모델 패키지',
} as const;
