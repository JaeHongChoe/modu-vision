/**
 * 운영 현황의 변화 감지 칸: 최근 사진이 운영 모델의 평가 사진과 달라졌는지 한 상태로 알린다.
 * 상태는 정상 · 주의 · 자동 합격 보류 세 가지이며, 판단할 사진이 모자라면 판단 전으로 둔다.
 * 용어는 messages.ts의 용어집을 따른다 (운영 모델, 재검, 합격 후보, 자동 합격 보류).
 */
import { num } from './domain/num';

type Key =
  'score' | 'brightness' | 'contrast' | 'sharpness' | 'pixels' | 'reviewRate' | 'rejectRate';

const pct = (v: number) => `${Math.round(v * 100).toLocaleString('ko-KR')}%`;

export const driftWatch = {
  title: '변화 감지',
  daily: '변화 감지',
  manual: '설명서',
  loading: '변화 감지 상태를 불러오는 중입니다.',
  /** 읽은 상태가 지금 운영 모델의 것이 아님 */
  changed: '운영 모델이 바뀌어 상태를 다시 확인하고 있습니다.',
  failed: '변화 감지 상태를 불러오지 못했습니다.',
  retry: '다시 불러오기',
  dailyFailed:
    '변화 감지의 7일 집계를 불러오지 못했습니다. 허용 범위를 벗어난 날이 있는지 확인할 수 없습니다.',
  states: {
    normal: '정상',
    incomplete: '확인 필요',
    /** 변화 감지 화면의 허용 범위를 벗어난 항목이 있음 */
    out: '범위 벗어남',
    caution: '주의',
    held: '자동 합격 보류',
    collecting: '판단 전',
    no_reference: '비교 기준 없음',
    no_model: '운영 모델 없음',
  } as Record<string, string>,
  issues: {
    calculation: '변화 감지가 최근 사진을 확인하지 못했습니다. 자동으로 다시 시도합니다.',
    missing:
      '일부 항목의 기준이나 최근 측정값이 부족합니다. 자세히에서 항목별 사진 수를 확인하십시오.',
    notice: '알림 등록이 지연되고 있습니다. 자동으로 다시 시도합니다.',
    unscored: (n: number | null) =>
      `판정하지 못한 사진${n === null ? '' : ` ${num(n)}장`}을 비교에서 제외했습니다. 입력을 확인하십시오.`,
  },
  headline: {
    unknown:
      '보류 원인이 된 항목의 범위 복귀 여부를 판단할 수 없습니다. 보류를 유지하고 측정 상태를 확인하십시오.',
    incomplete: '정상 여부를 판단할 수 없습니다. 다음 검사 주기에 다시 확인합니다.',
    /** 일부 항목만 견줄 수 있을 때: 견준 항목의 결론은 그대로 말한다 */
    partial: '비교한 항목은 평가 사진과 같은 범위에 있습니다.',
    /** 앞의 말은 변화 감지 화면의 제목과 같다 */
    out: (sentence: string, names: readonly string[]) => `${sentence} (${names.join(', ')}).`,
    normal: (n: number) => `최근 사진 ${num(n)}장이 평가 사진과 같은 범위에 있습니다.`,
    /** 입력마다의 문장이 장수와 두 조건을 함께 말할 때 */
    gathering: '변화를 판단할 사진을 모으고 있습니다.',
    collecting: (n: number, required: number) =>
      `판단에 필요한 사진 ${num(required)}장 중 ${num(n)}장을 받았습니다. 그 전에는 판단하지 않습니다.`,
    noReference:
      '이 운영 모델에는 비교 기준이 없습니다. 기준은 운영 모델을 지정할 때 평가 결과로 만듭니다.',
    smallReference:
      '평가 사진이 적어 비교할 수 없습니다. 양품 평가 사진이 30장 이상인 모델을 지정하십시오.',
    noModel: '운영 모델을 지정하면 그 모델의 평가 사진과 최근 사진을 비교합니다.',
    recovered:
      '측정값은 평가 사진의 범위로 돌아왔습니다. 원인을 확인했다면 담당자가 보류를 해제하십시오.',
  },
  /** 무엇이 달라졌는지: 화면의 한 문장 */
  measure: {
    names: {
      score: '모델 점수',
      brightness: '밝기',
      contrast: '대비',
      sharpness: '선명도',
      pixels: '사진 크기',
      reviewRate: '재검 후보 비율',
      rejectRate: '불합격 후보 비율',
    } as Record<Key, string>,
    score: (n: number, up: boolean) =>
      `최근 사진 ${num(n)}장의 모델 점수가 평가 때와 달라졌습니다. ${up ? '불량 쪽으로 옮겨 갔습니다.' : '양품 쪽으로 옮겨 갔습니다.'}`,
    input: (
      name: string,
      n: number,
      outside: number,
      share: number,
      up: boolean,
      source: 'training' | 'evaluation' | null,
    ) =>
      `최근 사진 ${num(n)}장 중 ${num(outside)}장(${pct(share)})의 ${name}가 ${source === 'training' ? '학습' : source === 'evaluation' ? '평가' : '기준'} 사진의 범위를 벗어났습니다. 대부분 ${up ? '높아졌습니다' : '낮아졌습니다'}.`,
    rate: (name: string, n: number, rate: number, reference: number) =>
      `최근 사진 ${num(n)}장의 ${name}이 ${pct(rate)}로, 평가 때의 ${pct(reference)}보다 높습니다.`,
  },
  /** 입력마다 따로 비교한다: 올린 사진, 등록한 폴더(실시간·일회 공통), 라인 키 */
  inputs: {
    run: '올린 사진',
    watch: '실시간 검사',
    folder: (name: string | null) => (name ? `폴더 ${name}` : '등록을 해제한 폴더'),
    unknown: '출처를 확인할 수 없는 사진',
    line: (name: string | null) => (name ? `라인 ${name}` : '라인'),
    shown: (name: string) => `${name}의 최근 사진을 비교한 결과입니다.`,
    cause: (names: string) =>
      `보류의 원인이 된 입력: ${names}. 운영 모델을 쓰는 모든 입력의 합격 후보를 사람이 확인합니다.`,
    unscored: (n: number | null) =>
      n === null ? '판정하지 못한 사진 수 미확인' : `판정하지 못한 사진 ${num(n)}장`,
    table: '입력별 상태',
    input: '입력',
    state: '상태',
    photos: '비교한 사진',
    count: (n: number) => `${num(n)}장`,
    last: '마지막 사진',
    pass: '비교 진행',
    cleared: '마침',
    clearing: (n: number, window: number) => `${num(n)}/${num(window)}장`,
    states: {
      normal: '정상',
      caution: '주의',
      severe: '큰 변화',
      collecting: '판단 전',
      incomplete: '확인 필요',
      no_reference: '비교 기준 부족',
    } as Record<string, string>,
  },
  /** 지정하거나 해제한 뒤 입력마다 처음 200장을 비교하는 동안 */
  earning: {
    people: '합격 후보는 사람이 확인합니다.',
    drift_no_reference: '비교 기준이 없어 최근 사진이 달라졌는지 판단할 수 없습니다.',
    drift_calculation_failed:
      '변화 감지가 최근 사진을 아직 확인하지 못했습니다. 자동으로 다시 확인합니다. 계속되면 서버 관리자에게 알리십시오.',
    stop_unconfirmed: '최근 사진이 평가 사진과 달라져 자동 합격 보류를 저장하는 중입니다.',
    /** required장부터 변화를 판단하고, window장을 확인할 때까지 비교를 계속한다 */
    count: (name: string, n: number, required: number, window: number) =>
      `${name}: 사진 ${num(n)}장을 비교했습니다. 변화는 ${num(required)}장부터 판단하고, ${num(window)}장을 확인할 때까지 비교를 계속합니다.`,
    /** 입력이 여럿이면 장수만 따로 적고 두 조건은 한 번만 적는다 */
    counted: (name: string, n: number) => `${name} ${num(n)}장`,
    counts: (inputs: string, required: number, window: number) =>
      `입력마다 비교한 사진: ${inputs}. 변화는 ${num(required)}장부터 판단하고, ${num(window)}장을 확인할 때까지 비교를 계속합니다.`,
    range: (name: string, window: number) =>
      `${name}: 최근 사진 ${num(window)}장 중 평가 사진의 범위를 벗어난 사진이 있어 비교를 계속합니다.`,
    none: (required: number, window: number) =>
      `입력마다 변화는 사진 ${num(required)}장부터 판단하고, ${num(window)}장을 확인할 때까지 비교를 계속합니다.`,
  },
  since: (at: string) => `${at}부터 이 상태입니다.`,
  numberLost:
    '보류 번호를 읽을 수 없어 자동 합격을 보류했습니다. 보류 중에 받은 사진을 가려낼 수 없으니, 최근의 자동 합격을 확인한 뒤 해제하십시오.',
  heldSince: (at: string, n: number | null) =>
    `${at}에 자동 합격을 보류했습니다${n ? ` (판단한 사진 ${num(n)}장)` : ''}. 합격 후보는 사람이 확인합니다.`,
  window: (from: string, to: string) => `비교한 사진: ${from} ~ ${to}`,
  next: {
    label: '다음 할 일',
    camera: '카메라 위치, 렌즈의 오염, 조명과 노출이 기준 사진을 촬영할 때와 같은지 점검하십시오.',
    size: '사진 크기가 기준 사진과 다릅니다. 카메라나 저장 설정에서 해상도를 되돌리십시오. 새 크기를 계속 쓰려면 그 크기로 찍은 사진을 더해 다시 학습한 모델을 운영 모델로 지정하십시오.',
    collect: '최근 사진을 모아 이름표를 붙이고, 운영 모델이 맞게 판정하는지 확인하십시오.',
    retrain:
      '최근 사진에 이름표를 붙여 학습에 더한 뒤 다시 학습하고, 새 모델을 운영 모델로 지정하십시오.',
    reference:
      '저장된 평가 사진으로 비교 기준을 만드십시오. 운영 모델을 지정하거나 보류를 해제한 뒤 받은 사진부터 비교하며, 200장을 확인할 때까지 비교를 계속합니다.',
    wait: '검사를 계속하십시오. 사진이 모이면 자동으로 판단합니다.',
    none: '할 일이 없습니다.',
    unread: '변화 감지의 7일 집계를 다시 불러와 벗어난 날이 있는지 확인하십시오.',
    evidence: '벗어난 날의 근거 사진을 확인하십시오.',
    evidenceLink: '근거 사진',
    /** 조치할 권한이 없는 사람 */
    tell: '담당자에게 알리십시오.',
    cameraLink: '촬영 안내',
    collectLink: '현장에서 배운 것',
    retrainLink: '학습',
  },
  chart: {
    title: (name: string) => `${name}의 구간별 사진 비율`,
    reference: '기준 사진',
    recent: '최근 사진',
    caption:
      '기준 사진을 같은 수로 나눈 구간마다 최근 사진이 얼마나 들어갔는지 보여 줍니다. 막대가 기준선에서 멀수록 많이 달라진 것입니다.',
    low: '낮음',
    high: '높음',
  },
  /** 보류하기 전에 이미 나간 자동 합격: 사람이 정할 때만 재검으로 보낸다 */
  passes: {
    title: '보류하기 전의 자동 합격',
    since: (name: string, at: string, estimated: boolean) =>
      estimated
        ? `${name}: ${at}쯤부터 달라진 것으로 보입니다.`
        : `${name}: 언제부터 달라졌는지 추정할 수 없어, 비교한 사진 전체를 ${at}부터 셉니다.`,
    count: (n: number) =>
      `그 뒤 자동으로 합격한 사진 ${num(n)}장은 다시 확인해야 합니다. 이미 다음 공정으로 넘어갔거나 출하한 부품일 수 있으니, 부품이 어디에 있는지 먼저 확인하십시오.`,
    none: '다시 확인할 자동 합격이 남아 있지 않습니다.',
    unavailable: (n: number) =>
      `삭제했거나 파일을 열 수 없는 검사의 합격 ${num(n)}장은 보낼 수 없습니다.`,
    unknown: '이전 버전에서 시작한 보류여서 보류하기 전의 자동 합격을 추릴 수 없습니다.',
    sent: (n: number, actor: string, at: string) =>
      `이 보류에서 재검으로 보낸 합격은 모두 ${num(n)}장입니다. 마지막으로 보낸 때는 ${at}(${actor} 계정)입니다. 보낸 사람마다의 장수는 보류 기록에 있습니다.`,
    list: (n: number) => `사진 ${num(n)}장 보기`,
    listed: (shown: number, total: number) =>
      `최근 ${num(shown)}장만 표시합니다 (전체 ${num(total)}장).`,
    loading: '목록을 불러오는 중입니다.',
    failed: '목록을 불러오지 못했습니다.',
    photo: '사진',
    input: '입력',
    part: '부품 번호',
    at: '합격한 시각',
    open: '모두 재검으로 보내기…',
    body: (n: number) =>
      `합격 ${num(n)}장을 모두 재검 목록으로 보냅니다. 합격 수에서 빠지고 실시간 검사의 복사본은 재검 폴더로 옮깁니다. 이미 내보낸 합격과 이미 움직인 부품은 바뀌지 않습니다. 보낸 사람과 장수를 기록합니다.`,
    confirm: '재검으로 보내기',
    cancel: '취소',
    unsent: (n: number) =>
      `보류하기 전의 자동 합격 ${num(n)}장을 아직 다시 확인하지 않았습니다. 해제하면 이 목록에서 한꺼번에 보낼 수 없습니다.`,
  },
  release: {
    open: '확인하고 보류 해제…',
    title: '변화 감지의 자동 합격 보류 해제',
    body: '원인을 확인한 내용을 적으십시오. 해제는 기록에 남습니다. 해제한 뒤 받은 사진으로 다시 판단하며, 설정한 단계에 이르면 다시 보류합니다. 해제한 뒤에도 입력마다 사진 200장을 확인할 때까지 비교를 계속하며 합격 후보는 사람이 확인합니다. 다른 이유의 자동 합격 보류는 그대로 남습니다.',
    note: '확인한 내용',
    placeholder: '예: 조명을 교체하고 같은 조건으로 다시 촬영함',
    confirm: '보류 해제',
    cancel: '취소',
    done: '보류를 해제했습니다. 해제한 뒤 받은 사진으로 다시 판단하며, 입력마다 200장을 확인할 때까지 비교를 계속합니다. 합격 후보는 사람이 확인합니다.',
    manager: '보류 해제와 보류 시점 변경은 프로젝트 담당자나 관리자만 할 수 있습니다.',
  },
  build: {
    button: '비교 기준 만들기',
    done: '비교 기준을 만들었습니다.',
  },
  details: {
    summary: '자세히',
    table: '항목별 비교',
    measure: '항목',
    recent: '최근 사진',
    reference: '기준 사진',
    judgement: '판단',
    levels: ['범위 안', '주의', '큰 변화'] as const,
    notMeasured: '판단 전',
    measured: (n: number) => ` · 측정 ${num(n)}장`,
    referenceSmall: '평가 사진이 적어 비교하지 않음',
    windowSmall: (n: number, required: number) => `사진 ${num(n)}/${num(required)}장`,
    score: (psi: number, p: number) => `분포 차이 PSI ${psi.toFixed(2)} · 우연일 확률 ${pValue(p)}`,
    share: (share: number, expected: number) =>
      `범위 밖 ${pct(share)} (변화가 없을 때 약 ${pct(expected)})`,
    rate: (rate: number, reference: number) => `${pct(rate)} (평가 때 ${pct(reference)})`,
    method:
      '모델 점수는 평가 사진의 양품을 기준으로 분포 차이(PSI)와 두 표본 검정(콜모고로프-스미르노프)을 함께 봅니다. 밝기·대비·선명도·사진 크기는 기준 사진의 가운데 98% 범위를 벗어난 사진의 비율을, 재검 후보 비율과 불합격 후보 비율은 평가 때 비율과의 차이를 봅니다. 자동 합격을 보류해 재검으로 보낸 합격 후보는 재검 후보로 세지 않으므로, 실제로 재검으로 보낸 비율인 재검률보다 낮을 수 있습니다. 입력마다 따로 비교하며 최근 사진이 100장 미만인 입력은 판단하지 않습니다. 두 비율의 최고 단계는 주의입니다.',
    referenceInfo: (at: string, score: number, input: number, training: boolean) =>
      `비교 기준: ${at}에 만듦 · 양품 평가 사진 ${num(score)}장의 점수 · ${training ? '학습' : '평가'} 사진 ${num(input)}장의 밝기·대비·선명도·크기`,
    history: '보류 기록',
    events: {
      placed: (level: number) => `자동 합격 보류 (${level >= 2 ? '큰 변화' : '주의'})`,
      released: (actor: string, note: string, unsent: number) =>
        `${actor} 계정이 해제: ${note}${unsent ? ` (보류하기 전의 자동 합격 ${num(unsent)}장은 다시 확인하지 않음)` : ''}`,
      rechecked: (actor: string, n: number, unsent: number, interrupted: boolean) =>
        `${actor} 계정이 보류하기 전의 자동 합격 ${num(n)}장을 재검으로 보냄${unsent ? ` (삭제했거나 파일을 열 수 없는 검사의 사진 ${num(unsent)}장은 보내지 못함)` : ''}${interrupted ? ' (도중에 중단됨)' : ''}`,
      restarted: (cause: 'restored' | 'ledger' | 'store' | 'number' | null, backup: string) =>
        cause === 'restored'
          ? `백업에서 복원${backup ? ` (${backup}의 백업)` : ''}: 모든 입력을 처음부터 다시 확인`
          : cause === 'ledger'
            ? '판정 기록이 바뀌었거나 일부가 없어짐: 모든 입력을 처음부터 다시 확인'
            : '변화 감지 기록을 읽을 수 없음: 모든 입력을 처음부터 다시 확인',
      designation_cleared: () => '운영 모델 지정으로 끝남',
    },
  },
  settings: {
    title: '자동 합격을 보류할 때',
    severe: '크게 달라졌을 때 (기본)',
    caution: '주의부터',
    off: '보류하지 않고 알리기만',
    save: '저장',
    saved: '저장했습니다. 이미 보류한 자동 합격은 해제할 때까지 그대로 둡니다.',
    note: {
      severe: '주의 단계는 알리기만 합니다. 큰 변화가 감지되면 자동 합격을 보류합니다.',
      caution: '주의 단계부터 자동 합격을 보류합니다.',
      off: '새로운 변화는 알리기만 합니다. 기존 보류는 그대로 유지합니다.',
    },
  },
} as const;

function pValue(p: number): string {
  if (p < 0.0001) return '0.01% 미만';
  if (p < 0.01) return `${(p * 100).toFixed(2)}%`;
  return pct(p);
}
