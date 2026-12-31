/**
 * 검사 화면(실시간 검사, 검사 결과, 한 장씩 확인)과 라인 연동 카드의 문구.
 * 어조와 용어는 messages.ts 머리말의 용어집을 따른다 (합격/불합격/재검, 재검토 필요, 판정별 복사 폴더).
 */
import { num } from './domain/num';
import { particle } from './domain/josa';
import type { KeyRow } from './messages.editor';

/** 합격을 기록하는 단추의 이름 (두 사람 확인은 이름이 다르다) */
export const PASS_BUTTON = '합격으로 확정';
/**
 * 한 번 더 확인하는 합격을 기록하는 말. 합격 키와 다른 키(Enter)로만 확정한다: 박자를 타고 같은 키를 두 번 누른 것은
 * 다시 본 것이 아니다. 단추는 마우스·터치로 다시 누를 수 있다. button은 그 화면에서 합격을 기록하는 단추의 이름이다.
 */
export const passAgain = (button: string = PASS_BUTTON) =>
  `양품이 확실할 때만 Enter 키를 누르거나 ‘${button}’ 단추를 한 번 더 누르십시오.`;

/**
 * 재검은 언제나 현재 판정이 재검인 사진 전체의 수다. 그 가운데 첫 판정만 가리킬 때는 전체에서 떼어 낸 수임을 밝힌다
 * (나머지는 두 번째 사람의 확인만 남은 합격).
 */
export const recheckPart = (first: number, total: number) =>
  first === total
    ? `재검 ${num(total)}장`
    : `재검 ${num(total)}장 가운데 첫 판정이 필요한 ${num(first)}장`;

export const watchHistory = {
  title: '운영 모델 및 검사 기준 변경 기록',
  period: (n: number) => `구간 ${num(n)}`,
  unknown: '구간 확인 불가',
  empty: '접수 없음',
  admitted: '감시에 적용한 모델',
  latest: (n: number) => `마지막 구간의 판정 기준 · 구간 ${num(n)}`,
  scope:
    '검사 도중 적용 기준이 바뀌었습니다. 사진별 구간과 모델 번호는 목록에서, 이전 구간의 판정 기준은 검사 보고서에서 확인하십시오.',
  previous: (normal: string | null) =>
    normal
      ? `이 사진의 양품 이름표는 ‘${normal}’입니다. 마지막 구간과 다릅니다.`
      : '이 사진에 적용한 양품 이름표를 확인할 수 없습니다. 어떤 부품이 양품인지 프로젝트 담당자에게 확인한 뒤 사진을 보고 판정하십시오.',
  passAgain: (button?: string) =>
    `양품 이름표가 바뀐 검사입니다. 사진과 기준을 확인한 뒤 ${passAgain(button)}`,
  entireImage: '이 구간의 위치 검출 성능을 확인할 수 없습니다. 사진 전체를 확인하십시오.',
  suspended: '이 구간을 시작할 때 자동 불합격이 중지되어 있었습니다.',
  previousRules:
    '각 사진은 판정할 때의 기준을 따릅니다. 자동 불합격을 중지하면 이후의 불합격 후보도 사람이 확인합니다.',
  permitted: '이 구간을 시작할 때 자동 합격을 허용했습니다.',
  held: (n: number) => `전체 구간에서 자동 합격 보류로 재검에 보낸 사진 ${num(n)}장`,
  heldPhoto: '자동 합격을 보류해 재검으로 보낸 사진입니다.',
  heldReject: '자동 불합격을 중지해 재검으로 보낸 사진입니다.',
  processed: (n: number) => `현재까지 ${num(n)}장 처리`,
  boundary: (last: number) => (last === 0 ? '첫 사진부터' : `사진 ${num(last + 1)}번부터`),
  model: (id: string) => `모델 ${id}`,
  sameModel: '지정 상태 또는 검사 기준 변경',
  normal: (before: string | null | undefined, after: string | null | undefined) =>
    before === after
      ? '양품 이름표 변경 후 복귀'
      : `양품 이름표 ${before ? `‘${before}’` : '지정 안 함'} → ${after ? `‘${after}’` : '지정 안 함'}`,
  region: '검사 영역 변경',
} as const;

/** 카드마다 설명서의 절이 다른 화면의 카드 제목 옆 링크 */
export const cardHelp = {
  text: '설명서',
  label: (section: string) => `설명서의 '${section}' 절을 새 탭에서 엽니다 (이 카드에서 F1)`,
} as const;

/** 서버 폴더: 등록 이름과 판정별 복사 폴더 */
export const serverFolders = {
  selected: '선택한 폴더',
  /** 판정별 복사 폴더에 따로 정한 표시 이름이 없을 때: 등록 이름만 쓰면 입력 폴더와 구별되지 않는다 */
  outputFallback: (name: string) => `${name} · 판정별 복사 폴더`,
  /** 관리 → 서버 폴더: 등록할 수 있는 경로가 하나도 없을 때 */
  noRoots:
    '등록할 수 있는 경로가 없어 새 폴더를 등록할 수 없습니다. 아래 ‘등록할 수 있는 경로’에서 허용할 폴더의 절대 경로를 추가하십시오. 서버를 다시 시작하지 않아도 됩니다. 설치 설정으로 고정하려면 서버를 시작하는 환경에 지정합니다.',
  exampleLabel: '설정 예',
  example: 'MODU_INSPECTION_ROOTS=/srv/vision/incoming:/srv/vision/sorted',
  exampleNote:
    'Linux 서버에서 여러 경로를 지정할 때는 콜론(:)으로 구분합니다. 입력 폴더와 판정별 복사 폴더는 각각 허용한 경로 안에 있어야 합니다.',
} as const;

/**
 * 재검토 필요: 이전 검사에서 사람이 내린 판정(또는 영역 확인)이 있었지만 이번 검사의 근거가 달라 이어받지 않은 사진.
 * 그 판정을 화면이 알 때만 "이어받지 않았다"고 말한다.
 */
export const carryNotice = {
  recheckReason: {
    /** 서버의 opinions_differ 문장과 같다. 누가 어디에서 다른 의견을 기록했어도 이 말 하나다. */
    opinions_differ: '이 사진에 사람들의 의견이 갈려 다시 확인해야 합니다.',
    source_decision_changed: '원래 검사에서 판정이 바뀌었거나 취소되었습니다.',
    conflicting_decisions: '같은 사진에 사람이 내린 판정이 서로 다릅니다.',
    source_decision_waiting:
      '앞선 검사의 판정이 아직 두 사람 확인을 기다리고 있어 이어받지 않았습니다.',
    changed_evidence: '판정 근거가 바뀐 사진입니다.',
    /** 서버의 carried_pass_ended 문장과 같다. 목록, 한 장씩 확인, ‘오늘’이 같은 말을 한다. */
    carried_pass_ended:
      '다른 기록의 합격을 이어받았던 사진입니다. 이 버전부터 합격은 이어받지 않으므로 사람이 다시 판정해야 합니다.',
    undone: '확정이 취소되어 판정 근거를 다시 확인해야 합니다.',
    /** 담당자가 양품으로 정리했지만 불량 의견이 남은 사진·라인 기록 (서버의 settlement_open 문장과 같다) */
    settlement_open:
      '이견 정리(양품)를 저장했습니다. 불량 의견이 남아 있어 아직 합격이 아닙니다. 불량 의견을 낸 사람이 철회한 뒤 다시 합격으로 판정하거나, 다른 한 사람이 양품으로 확인하면 합격이 됩니다.',
    /** 사람이 이 사진의 영역을 불량으로 확인했다 (서버의 region_defect 문장과 같다) */
    region_defect:
      '사람이 이 사진의 영역을 불량으로 확인했습니다. 확인한 사람이 그 영역을 해제한 뒤 다시 합격으로 판정하거나, 다른 사람이 양품으로 판정한 뒤 담당자가 이견을 양품으로 정리할 때까지 합격이 아닙니다.',
    /** 같은 사진을 불합격으로 판정한 검사가 삭제되었거나 그 사진 번호에 다른 사진이 들어왔다 (서버의 deleted_inspection_reject 문장과 같다) */
    deleted_inspection_reject:
      '기록이 바뀐 검사나 삭제한 검사에서 사람이 같은 사진을 불합격으로 판정했습니다. 그 불합격을 판정한 사람이 이 사진을 다시 합격으로 판정해야 합격이 됩니다.',
    /** 판정 기록을 확인할 수 없다 (서버의 record_unmatched 문장과 같다) */
    record_unmatched:
      '판정 기록을 확인할 수 없어 합격으로 두지 않습니다. 해석할 수 없는 항목이 있거나, 검사 이력과 내용이 다르거나, 두 사람 확인을 대조할 수 없는 경우입니다. 사람이 다시 판정해야 합니다. 앞의 두 경우에는 불합격만 저장할 수 있습니다.',
    /** 검사 파일과 결정 기록이 서로 다르다 (서버의 record_behind 문장과 같다) */
    record_behind:
      '검사 파일이 결정 기록보다 오래되었거나 두 기록이 서로 달라 합격으로 두지 않습니다. 판정 이력을 확인한 뒤 사람이 다시 판정해야 합니다.',
    legacy_model_inputs: '학습 또는 평가 사진을 온전히 읽지 못해 모델 판정을 사용할 수 없습니다.',
  },
  unknownReason: '다시 확인해야 하는 구체적인 사유를 확인할 수 없습니다.',
  recheckBody: (reason: string) =>
    `${reason} 이 사진을 다시 판정하기 전에는 검사를 마치거나 결과를 복사할 수 없습니다.`,
  bodyDisagreement:
    '이 사진에 사람들의 의견이 갈렸습니다. 이 사진을 다시 판정하기 전에는 검사를 마치거나 결과를 복사할 수 없습니다.',
  rowDecision: (word: string, run: string) =>
    `이전 검사 ${run}에서 ${word}${particle(word, '으로/로')} 확정했지만 근거가 달라 다시 판정합니다.`,
  rowRegion: (run: string) =>
    `이전 검사 ${run}에서 사람이 확인한 영역이 있지만 근거가 달라 다시 판정합니다.`,
  bodyDecision: (word: string, run: string) =>
    `이전 검사 ${run}에서 ${word}${particle(word, '으로/로')} 확정한 사진입니다. 이번 검사는 사진이나 판정 근거가 달라 그 판정을 그대로 이어받지 않았습니다. 이 사진을 다시 판정하기 전에는 검사가 끝난 것으로 보지 않고 결과를 복사할 수 없습니다. 모델의 판정과 점수는 그대로 남아 있습니다.`,
  bodyRegion: (run: string) =>
    `이전 검사 ${run}에서 사람이 확인한 영역이 있는 사진입니다. 이번 검사는 사진이나 판정 근거가 달라 그 확인을 그대로 이어받지 않았습니다. 이 사진을 다시 판정하기 전에는 검사가 끝난 것으로 보지 않고 결과를 복사할 수 없습니다. 모델의 판정과 점수는 그대로 남아 있습니다.`,
  /** 이어받은 판정의 원래 판정이 바뀌었거나 취소되어 거둔 사진 */
  rowSourceChanged: (word: string, run: string) =>
    `검사 ${run}의 ${word} 확정이 바뀌었거나 취소되어 다시 판정합니다.`,
  bodySourceChanged: (word: string, run: string) =>
    `검사 ${run}에서 ${word}${particle(word, '으로/로')} 확정한 판정을 이어받았던 사진입니다. 그 뒤 원래 검사에서 판정이 바뀌었거나 취소되어 이어받은 판정을 거두었습니다. 이 사진을 다시 판정하기 전에는 검사가 끝난 것으로 보지 않고 결과를 복사할 수 없습니다. 모델의 판정과 점수는 그대로 남아 있습니다.`,
  /** 같은 사진에 사람이 내린 판정이 서로 달라 이어받지 않은 사진. 불합격이 있으면 그 판정을 말한다. */
  rowConflict: (word: string, run: string) =>
    `같은 사진에 사람이 내린 판정이 서로 달라 다시 판정합니다. 검사 ${run}의 판정은 ${word}입니다.`,
  bodyConflict: (word: string, run: string) =>
    `같은 사진에 사람이 내린 판정이 검사마다 서로 다릅니다. 검사 ${run}에서는 ${word}${particle(word, '으로/로')} 확정했습니다. 판정이 서로 다른 동안에는 어느 쪽도 이어받지 않습니다. 이 사진을 다시 판정하기 전에는 검사가 끝난 것으로 보지 않고 결과를 복사할 수 없습니다. 모델의 판정과 점수는 그대로 남아 있습니다.`,
  /** 사람이 확정을 되돌려 모델의 자동 판정으로 돌아가지 않고 다시 판정을 기다리는 사진 */
  rowUndone: '확정을 되돌린 사진이므로 자동 판정으로 돌아가지 않고 다시 판정합니다.',
  /** 모델이 처음부터 재검으로 보낸 사진: 확정을 되돌리면 그 재검으로 돌아온다 */
  rowUndoneRecheck: '사람의 확정을 되돌린 사진이므로 다시 판정합니다.',
  bodyUndone:
    '사람이 내린 확정을 되돌린 사진입니다. 사람이 한 번 판단한 사진은 모델의 자동 판정으로 돌아가지 않습니다. 이 사진을 다시 판정하기 전에는 검사가 끝난 것으로 보지 않고 결과를 복사할 수 없습니다. 모델의 판정과 점수는 그대로 남아 있습니다.',
  rowSettlementOpen:
    '이견 정리(양품)를 저장했습니다. 불량 의견이 남아 있어 아직 합격이 아닙니다. 다시 판정합니다.',
  rowRegionDefect: '사람이 이 사진의 영역을 불량으로 확인했습니다. 다시 판정합니다.',
  rowRecordBehind: '검사 파일과 결정 기록이 서로 달라 다시 판정합니다.',
  /** 이전 버전이 남긴 판정 기록을 읽을 수 없어 다시 판정하는 사진 */
  rowLegacy: '이전 버전의 판정 기록을 확인할 수 없어 다시 판정합니다.',
  bodyLegacy:
    '이전 버전에서 사람이 판정한 사진이지만 그 기록을 확인할 수 없습니다. 기록을 확인할 수 없는 동안에는 합격으로 보지 않습니다. 이 사진을 다시 판정하기 전에는 검사가 끝난 것으로 보지 않고 결과를 복사할 수 없습니다.',
  openPrevious: '이전 검사 열기',
  comparePrevious: '이전 사진과 비교',
  previousPhoto: '이전 검사 사진',
  currentPhoto: '이번 검사 사진',
  sourceLink: '이전 검사 전체 보기 (새 창)',
  photo: (run: string, id: number, previous: boolean) =>
    `${previous ? '이전' : '이번'} 검사 ${run} · 사진 ${num(id)}번`,
  readOnly: '비교 전용 · 긴 변 최대 2,560픽셀',
  runLead: (n: number, invalid = 0, model = 0, changed = 0, waiting = n) =>
    (waiting > n ? `${num(waiting)}장을 확인해야 합니다. ` : '') +
    (invalid > 0
      ? `이전 버전에서 사진 ${num(invalid)}장을 온전히 읽지 못해 기존 판정을 사용할 수 없습니다. 처리 불가 사유를 적어 불합격으로 마감하고, 사진 형식을 바꾼 뒤 다시 검사하십시오. `
      : '') +
    (model > 0
      ? `학습 또는 평가 사진을 온전히 읽지 못한 모델의 사용을 중지했습니다. 이 모델로 검사한 사진 ${num(model)}장은 원본을 직접 확인하고 판정하십시오. `
      : '') +
    (n > invalid + model
      ? waiting > n && changed === n
        ? `이 중 ${num(n)}장은 앞선 판정이 있어 다시 판정합니다. 이번 검사의 판정 근거가 달라졌습니다. `
        : changed === n - invalid - model
          ? `이전 검사에서 사람이 판정한 사진 ${num(changed)}장은 이번 검사의 판정 근거가 달라 다시 판정해야 합니다. `
          : `${waiting > n ? '이 중 ' : '사진 '}${num(n - invalid - model)}장을 다시 판정해야 합니다. 목록에서 사진별 재검토 사유를 확인하십시오. `
      : '') +
    '다시 판정하기 전에는 검사가 끝난 것으로 보지 않습니다.',
} as const;

/** 중지한 검사: 처리하지 못한 사진이 없으면 그 말을 하지 않는다 */
export const stoppedRun = {
  unjudged: '판정하지 않은 사진의 이름 보기',
  unjudgedShown: (shown: number, total: number) =>
    shown < total
      ? `판정하지 않은 사진 ${num(total)}장 중 ${num(shown)}장입니다. 번호는 접수한 순서입니다.`
      : `판정하지 않은 사진 ${num(total)}장입니다. 번호는 접수한 순서입니다.`,
  unjudgedMore: '100장 더 보기',
  unjudgedFailed: '판정하지 않은 사진의 이름을 불러오지 못했습니다.',
  unjudgedAgain:
    '검사는 고른 폴더나 올린 사진 전체를 판정합니다. 판정하지 않은 사진만 다시 검사하려면 아래 이름의 사진만 올리십시오.',
  running: (n: number) => `${num(n)}장 검사 중 · 재검이 더 생길 수 있습니다.`,
  interrupted: '검사 중단',
  stopped: '검사 중지',
  queuedFiles: (n: number) => `미접수 파일 ${num(n)}개`,
  markers: (n: number | null) =>
    n === null ? '완료 표시 대기 수 미확인' : `완료 표시 대기 ${num(n)}개`,
  watchStopped: (markers?: number | null) =>
    (markers === null
      ? '완료 표시 대기 수를 확인하지 못했습니다. '
      : markers
        ? `마지막 폴더 확인 때 완료 표시를 기다리던 파일 ${num(markers)}개는 접수되지 않았습니다. `
        : '') +
    '마지막으로 폴더를 확인한 뒤에 들어온 파일은 대기 수에 포함되지 않습니다. 폴더와 판정 기록을 대조해 빠진 사진을 새 검사에서 확인하십시오.',
  failedSorting:
    '처리한 사진의 결과는 남아 있습니다. 모든 사진의 분류가 끝났는지 확인하고 새 검사를 시작하십시오.',
  noneProcessed:
    '접수한 사진이 없어 판정 결과가 없습니다. 입력 폴더를 확인하고 새 검사를 시작하십시오.',
  allProcessed:
    '검사를 중지했습니다. 접수한 사진의 처리를 마쳤습니다. 결과는 아래에서 볼 수 있습니다.',
  /** 실시간 검사를 멈출 때 폴더에 들어왔지만 아직 판정하지 않은 파일이 있었다 (판정이 없으므로 통과한 것이 아니다) */
  queued: (n: number, review: number, total = review) =>
    `검사를 중지했습니다. 폴더에 들어왔지만 판정하지 않은 파일 ${num(n)}개는 판정 결과가 없으므로 다시 검사하십시오.` +
    (review > 0
      ? ` 접수한 사진 중 ${recheckPart(review, total)}은 아직 확인되지 않았습니다. 아래 '확인 시작'을 눌러 한 장씩 판정을 기록하십시오.`
      : ''),
  attentionAllProcessed: (n: number, total = n) =>
    `검사를 중지했습니다. 접수한 사진 중 ${recheckPart(n, total)}을 확인해야 합니다. 아래 '확인 시작'을 눌러 한 장씩 확인하십시오.`,
} as const;

/** 한 장씩 확인: 키보드만으로 확인하는 데 필요한 안내 */
export const reviewKeys = {
  waitingMore: '다음 재검 사진을 읽는 중입니다.',
  waitingReject: '다음 불합격 사진을 읽는 중입니다.',
  /** 단축키 목록(?)의 이 화면 줄에 더한다. 확대·축소(+ − 0)는 사진 보기 줄에 있다. */
  rows: [
    ['↑  ↓  ←  → (확대했을 때)', '확대한 사진 옮기기 (사진 넘기기는 [  ])'],
  ] as readonly KeyRow[],
} as const;

/** 판정별 복사: 마친 뒤 어디에 무엇을 몇 장 복사했는지 화면에 남긴다 (알림은 잠시 뒤 사라진다) */
export const copyResult = {
  done: (folder: string) =>
    `${folder.endsWith('폴더') ? folder : `‘${folder}’ 폴더`}에 판정별 복사를 마쳤습니다.`,
  partial: (folder: string, missing: number) =>
    `‘${folder}’에 일부 사진만 복사했습니다. 저장된 원본이 없는 ${num(missing)}장은 복사하지 못했습니다. 입력 폴더와 검사 기록을 확인하십시오.`,
  /** 복사하지 않은 사진: 서버가 사진마다 까닭을 하나씩 알려 준다 */
  notCopied: (reason: string, names: readonly string[]) =>
    `${reason} ${num(names.length)}장: ${names.slice(0, 3).join(', ')}${
      names.length > 3 ? ` 외 ${num(names.length - 3)}장` : ''
    }`,
  /** 복사하기 전에: 아무도 판정할 수 없어 복사에서 빠질 사진 */
  leavesOut: (count: number) =>
    `사진이 없거나 기록을 읽을 수 없어 판정할 수 없는 ${num(count)}장은 복사하지 않습니다. 복사한 뒤 이름과 까닭을 표시합니다. 해당 부품을 다시 촬영해 검사하십시오.`,
  notCopiedAll: (count: number) => `복사하지 않은 사진 ${num(count)}장 전체 보기`,
  notCopiedOne: (name: string, reason: string) => `‘${name}’ ${reason}`,
  where: (snapshot: string) => `만든 하위 폴더: ${snapshot}`,
  /** 하위 폴더(합격·불합격·재검 또는 종류)마다 복사한 사진 수와 합계 */
  counts: (copied: Readonly<Record<string, number>>) => {
    const parts = Object.entries(copied).map(([label, n]) => `${label} ${num(n)}장`);
    const total = Object.values(copied).reduce((a, b) => a + b, 0);
    return parts.length > 0
      ? `복사 당시 · ${parts.join(' · ')} (모두 ${num(total)}장)`
      : '복사할 사진이 없었습니다.';
  },
  /** 판정 당시의 합격이 지금 검사 영역에서는 합격 근거가 아닌 사진 */
  regionHeld: (count: number) =>
    `검사 영역이 바뀌었거나 가린 곳이 있어, 자동 합격 ${num(count)}장을 합격 폴더 대신 재검 폴더에 넣었습니다.`,
  /** 복원한 서버에서 사람이 다시 판정하기 전의 합격과 분류 결과 */
  restoredHeld: (count: number) =>
    `복원 전의 사진이나 복원 뒤 첫 검사 때 입력 폴더에 있던 사진 ${num(count)}장은 사람이 다시 판정할 때까지 합격이나 분류 결과 대신 재검 폴더에 넣었습니다.`,
} as const;

/** 검사 결과 목록: 수백 장을 한꺼번에 그리지 않고 쪽으로 나눈다 */
export const runPages = {
  size: 50,
  group: '검사 결과 목록의 쪽',
  /** total을 모르면(재검토가 필요한 사진이 겹칠 수 있을 때) 더 있다고만 말한다 */
  range: (from: number, to: number, total: number | null) =>
    total === null ? `${from}–${to}번째 (뒤에 더 있음)` : `${total}장 중 ${from}–${to}번째`,
  prev: '이전 쪽',
  next: '다음 쪽',
} as const;

/**
 * 두 사람 확인(검사 사진): 먼저 확정한 사람의 판정에 동의하는지 한 장씩 이어서 묻는다.
 * 첫 확인의 확정 단추·되돌리기·위치를 빌려 쓰지 않는다.
 */
export const secondCheck = {
  heading: '두 사람 확인',
  first: (who: string, decision: string) => `${who}님이 먼저 확정한 판정: ${decision}`,
  question: '이 판정에 동의하십니까?',
  /** 이번에 몇 번째로 보는 사진인지와 이 사진을 포함해 남은 장수 */
  position: (nth: number, left: number) => `${nth}번째 · 남은 ${left}장`,
  positionLabel: '두 사람 확인 위치',
  stale: '첫 판정이 바뀌었거나 확인할 수 없는 항목입니다. 오늘 화면에서 남은 항목을 확인하십시오.',
  agree: '판정에 동의',
  disagree: '다른 의견',
  agreeKey: 'A',
  disagreeKey: 'D',
  disagreeNote:
    '다른 의견을 남기면 첫 판정이 취소됩니다. 이 사진과 그 판정을 이어받은 사진은 재검으로 돌아갑니다.',
  saving: '기록하는 중…',
  tooEarly: '사진이 화면에 나온 직후의 누름은 받지 않았습니다. 사진을 확인한 뒤 다시 누르십시오.',
  opening: '다음 두 사람 확인을 여는 중입니다.',
  nextFailed: '다음 사진을 열지 못했습니다.',
  /** 열린 사진과 다른 검사의 사진: 검사마다 번호가 1부터라 번호만으로는 열린 사진과 같은 사진으로 보인다 */
  otherRun: (no: string) => `다른 검사의 ${no}`,
  /** 본인이 방금 기록한 답 한 줄. 첫 의견과 같은지는 말하지 않는다. */
  recorded: (no: string, action: 'agree' | 'disagree' | 'OK' | 'NG') =>
    `${no} · ${{ OK: '합격으로', NG: '불합격으로', agree: '동의로', disagree: '다른 의견으로' }[action]} 기록했습니다`,
  /** 다음 사진을 먼저 열고 저장하는 중인 답. 저장된 뒤에 recorded로 바뀐다. */
  storing: (no: string) => `${no} · 답을 저장하는 중입니다`,
  /** 되돌리기가 거절된 직후 0.4초 동안의 누름 (S509) */
  afterUndo:
    '되돌리기를 누른 직후의 누름은 받지 않았습니다. 열린 사진을 확인한 뒤 다시 누르십시오.',
  undo: '되돌리기',
  undoing: '되돌리는 중…',
  /** 되돌린 뒤 그 사진을 다시 연 화면의 한 문장 */
  undone: (no: string) => `${no} · 방금 기록한 판정을 되돌렸습니다. 이 사진을 다시 판정하십시오.`,
  /** 다른 사람의 합격과 다른 답을 되돌리면 사진은 재검으로 남고, 두 번째 확인을 기다리던 상태로 돌아가지 않는다. */
  undoneRecheck: (no: string) =>
    `${no} · 방금 기록한 불합격 의견을 되돌렸습니다. 이 사진은 재검으로 남아 있으며, 합격으로 확정하면 다른 사람의 확인이 한 번 더 필요합니다.`,
  undoneOnly: (no: string) =>
    `${no} · 방금 기록한 판정을 되돌렸습니다. 이 사진을 다시 열지 못했습니다. 오늘 화면에서 남은 항목을 확인하십시오.`,
  toToday: '오늘 화면 열기',
  undoGone:
    '이 사진에 다른 기록이 이어져 되돌릴 수 없습니다. 오늘 화면에서 남은 항목을 확인하십시오.',
  /** 첫 확인자의 이름과 의견을 표시하지 않는 설정 (기본): 두 번째 사람이 직접 판정을 고른다 */
  blind: {
    first: '첫 확인자의 이름과 의견은 판정을 저장한 뒤 표시합니다.',
    question: '이 사진을 직접 판정하십시오.',
    pass: '합격',
    reject: '불합격',
    passKey: 'P',
    rejectKey: 'F',
    note: '고른 판정이 첫 의견과 같으면 동의로, 다르면 다른 의견으로 기록합니다. 다른 의견이면 첫 판정이 취소되고 이 사진과 그 판정을 이어받은 사진은 재검으로 돌아갑니다.',
  },
  /** 검사 이력에 해석할 수 없거나 판정 기록과 다른 항목이 있는 사진의 불합격: 서버는 동의만 저장한다 */
  rejectOnlyNote:
    '검사 이력에 해석할 수 없거나 판정 기록과 내용이 다른 항목이 있는 사진이므로 불합격에 대한 동의만 저장할 수 있습니다.',
  retryNext: '다음 사진 다시 열기',
  /** differed: 첫 판정과 다른 답의 수. 어느 사진인지는 말하지 않는다. */
  done: (n: number, differed: number) =>
    `두 사람 확인을 모두 마쳤습니다. 이번에 ${n}장을 확인했습니다. ${differed ? `첫 판정과 다른 답은 ${differed}장입니다.` : '모두 첫 판정과 같습니다.'}`,
} as const;
