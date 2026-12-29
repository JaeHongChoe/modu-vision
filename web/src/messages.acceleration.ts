import { exactThreshold, exactThresholdPercent } from './domain/thresholdText';
import { num } from './domain/num';
/**
 * 운영 → 모델 → 검사 실행 가속. 어조는 합니다체, 버튼·제목은 짧은 명사구.
 * 용어: 기준 실행(지금까지 판정에 쓴 ONNX Runtime 실행), 가속 실행(TensorRT·OpenVINO), 동등성 확인(평가 사진으로
 * 두 실행의 판정을 비교하는 일), 완화(불합격→재검·합격, 재검→합격), 엄격(그 반대). messages.ts의 용어집을 따른다.
 */

const ms = (value: number | null | undefined) =>
  value === null || value === undefined
    ? '—'
    : `${value >= 100 ? Math.round(value).toLocaleString('ko-KR') : value.toFixed(1)} ms`;

const score = (value: number | null | undefined) =>
  value == null
    ? '—'
    : value > 0 && value < 0.000001
      ? value.toLocaleString('ko-KR', { maximumSignificantDigits: 17, useGrouping: false })
      : exactThreshold(value, 4);
const difference = (value: number | null | undefined) => {
  if (value == null) return '—';
  const text = value.toLocaleString('ko-KR', { maximumSignificantDigits: 4, useGrouping: false });
  return Number(text) === value ? text : `약 ${text}`;
};
const speedWarning = (ratio: number | null | undefined) => {
  if (ratio == null) return '처리 속도를 비교할 수 없습니다.';
  if (ratio < 1) return '이번 확인에서는 가속 실행이 기준 실행보다 느렸습니다.';
  if (ratio === 1) return '표시한 자릿수에서는 두 실행의 처리 속도가 같습니다.';
  return null;
};
const speedup = (x: number | null | undefined) =>
  x == null ? '—' : `기준 실행 대비 ${x < 0.01 ? '0.01배 미만' : x.toFixed(2) + '배'}`;

export const acceleration = {
  title: '검사 실행 가속',
  open: '검사 실행 가속',
  back: '모델로',
  lead: '가속 실행이 얼마나 빠르고 어느 사진에서 결과가 달라지는지 측정합니다. 측정 결과는 판정에 쓰지 않습니다. 이번 버전에서는 폴더 검사, 실시간 검사, 라인 판정의 모든 사진을 기준 실행으로 판정합니다.',
  measurement: '측정 기록이며 판정에는 쓰지 않습니다. 모든 사진은 기준 실행으로 판정합니다.',
  sorting: {
    lead: '가속 실행이 얼마나 빠르고 어느 사진에서 고른 이름표가 달라지는지 측정합니다. 측정 결과는 분류에 쓰지 않습니다. 이번 버전에서는 모든 사진을 기준 실행으로 분류합니다.',
    passedBody: (n: number) =>
      `평가 사진 ${num(n)}장에서 고른 이름표가 모두 같고, 확신도가 허용 오차보다 낮아진 사진이 없습니다.`,
    compareCaption: '종류 분류 비교',
    score: '확신도',
    examples: '이름표나 확신도가 달라진 사진',
    reasons: {
      lenient_verdict: '고른 이름표나 분류 결과가 바뀐 사진이 있습니다.',
      score_shift: '확신도가 허용 오차보다 낮아진 사진이 있습니다.',
    } as Record<string, string>,
    rows: { scoreShiftExceeded: '확신도가 허용 오차보다 낮아진 사진' } as Record<string, string>,
    kind: { lenient: '분류 결과 변경', score_shift: '확신도 하락' } as Record<string, string>,
    methodBody: [
      '모델의 시험 사진(없으면 검증 사진)을 두 실행 방식으로 각각 분류합니다.',
      '고른 이름표가 바뀌거나 확신도가 0.001보다 더 낮아지면 한 장이라도 기준 미충족으로 표시합니다. 어느 한쪽에서 결과를 얻지 못해도 같습니다.',
      '기준을 충족해도 비교하지 않은 사진의 결과까지 같다는 뜻은 아닙니다. 측정 결과는 분류에 쓰지 않습니다.',
    ],
  },
  noModelTitle: '운영 모델이 없습니다',
  noModelBody:
    '가속 실행은 운영 모델로 측정합니다. 운영 → 모델에서 검증 결과와 지정 조건을 확인하십시오.',
  unavailable: '이 서버는 가속 실행을 제공하지 않습니다.',
  loadFailed: '가속 실행 상태를 불러오지 못했습니다.',
  latest: (runtime: string) => `최근 확인 · ${runtime}`,
  showLatest: '결과 자세히 보기',
  readOnly:
    '보기 전용입니다. 동등성 확인은 이 프로젝트의 담당자, 팀원 또는 관리자가 시작할 수 있습니다.',
  unsupported: {
    unsupported_task:
      '이 검사 유형은 가속 실행을 지원하지 않습니다. 양품/불량 분류, 이상 영역 찾기, 불량 위치 검출, 불량 영역 분할 모델에서 사용할 수 있습니다.',
    no_onnx_graph:
      '이 모델에는 ONNX 추론 그래프가 없어 가속 실행을 쓸 수 없습니다. 다시 학습하면 그래프가 함께 저장됩니다.',
  } as Record<string, string>,

  current: {
    title: '현재 실행 방식',
    reference: '기준 실행',
    referenceBody: '모든 사진을 기준 실행으로 판정합니다.',
    earlierTitle: '이전 버전에서 적용한 가속 실행은 쓰지 않습니다',
    earlierBody: (runtime: string) =>
      `이번 버전에서는 가속 실행을 판정에 쓰지 않으므로 이전에 적용한 ${runtime} 대신 기준 실행으로 판정합니다. 비교하지 않은 사진에서 불합격이 합격으로 바뀌지 않는다고 확인할 수 없기 때문입니다.`,
    appliedLine: (when: string, who: string, check: string) =>
      `당시 적용 ${when} · ${who} · 확인 번호 ${check}`,
    release: '이전 적용 기록 지우기',
    releaseTitle: '이전 적용 기록을 지우시겠습니까?',
    releaseBody: '판정 방식은 바뀌지 않습니다. 확인 기록과 적용 이력은 남습니다.',
    releaseConfirm: '지우기',
    keep: '취소',
  },

  /** 폴더·실시간 검사에서 모델 실행을 이어 쓰는지 (서버 sessionReuse) */
  session: {
    title: '모델 실행 준비',
    checked: (n: number, when: string | null) =>
      ` 평가 사진 ${num(n)}장을 이어서 두 번, 새로 준비해 한 번 판정해 비교했습니다${when ? ` (${when})` : ''}.`,
    reused: '폴더 검사와 실시간 검사에서 한 번 준비한 모델로 여러 사진을 이어서 판정합니다.',
    differs: (n: number) =>
      `앞서 판정한 사진에 따라 결과가 달라진 평가 사진이 ${num(n)}장 있어, 사진마다 모델을 새로 준비해 판정합니다. 검사 시간이 더 걸릴 수 있습니다.`,
    not_shown: (operators: string[]) =>
      operators.length
        ? `모델에 앞 사진의 영향을 받지 않는다고 확인되지 않은 연산(${operators.join(', ')})이 있어, 사진마다 모델을 새로 준비해 판정합니다.`
        : '모델의 구조에서 앞 사진의 영향을 받지 않는다고 확인할 수 없어, 사진마다 모델을 새로 준비해 판정합니다.',
    insufficient:
      '불량 사진과 양품 사진을 한 장 이상씩 판정해 비교한 기록이 없거나 비교한 사진이 바뀌어, 사진마다 모델을 새로 준비해 판정합니다.',
    unchecked:
      '이어서 판정해도 결과가 같은지 아직 확인하지 않아 사진마다 모델을 새로 준비해 판정합니다.',
    checking:
      '이어서 판정해도 결과가 같은지 확인하고 있습니다. 확인을 마칠 때까지 사진마다 모델을 새로 준비해 판정합니다.',
    always_fresh: '이 검사 유형은 사진마다 모델을 새로 준비해 판정합니다.',
  },

  runtimes: {
    title: '실행 방식',
    lead: '기준 실행은 모든 사진을 판정하는 실행입니다. 가속 실행은 동등성 확인으로 측정만 합니다.',
    caption: '이 서버에서 측정할 수 있는 실행 방식',
    head: { name: '실행 방식', device: '장치', state: '상태', last: '최근 확인', action: '' },
    name: { tensorrt: 'TensorRT', openvino: 'OpenVINO', reference: '기준 실행' } as Record<
      string,
      string
    >,
    kind: { tensorrt: 'NVIDIA GPU 전용', openvino: 'CPU', reference: 'ONNX Runtime' } as Record<
      string,
      string
    >,
    referenceState: '판정에 사용',
    available: '동등성 확인 가능',
    check: '동등성 확인',
    checking: '확인 중…',
    noCheck: '확인 기록 없음',
  },
  device: (d: {
    kind: string;
    name?: string | null;
    cores?: number | null;
    index?: number | null;
  }) =>
    d.kind === 'gpu'
      ? d.index == null
        ? '검사 전용 GPU 미지정'
        : `GPU ${d.index} (CUDA 번호)${d.name ? ` · ${d.name}` : ''}`
      : `CPU${d.name ? ` · ${d.name}` : ''}${d.cores ? ` (${d.cores}스레드)` : ''}`,
  reason: {
    not_installed: '서버에 설치되지 않음',
    no_inspection_gpu: '검사 전용 GPU 미지정',
    unknown_runtime: '지원하지 않는 실행 방식',
  } as Record<string, string>,

  running: {
    title: (runtime: string) => `${runtime} 동등성 확인 중`,
    progress: (done?: number | null, total?: number | null) =>
      !total || done == null
        ? '동등성을 확인하는 중입니다.'
        : `평가 사진 ${total.toLocaleString('ko-KR')}장 중 ${done.toLocaleString('ko-KR')}장 비교`,
    note: '기준 실행과 가속 실행으로 같은 사진을 한 장씩 판정합니다. 첫 사진에서 가속 실행을 준비하는 데 시간이 걸릴 수 있습니다.',
    cancel: '확인 취소',
    busy: '다른 동등성 확인이 진행 중입니다. 끝난 뒤 다시 시도하십시오.',
  },

  report: {
    title: (runtime: string) => `${runtime} 동등성 확인 결과`,
    state: {
      passed: '기준 충족',
      refused: '기준 미충족',
      not_compared: '비교하지 못함',
      failed: '확인 실패',
      cancelled: '취소됨',
      running: '확인 중',
    } as Record<string, string>,
    passedBody: (n: number) =>
      `평가 사진 ${n.toLocaleString('ko-KR')}장에서 불합격이 재검이나 합격으로 바뀐 사진이 없고, 점수가 허용 오차보다 합격 쪽으로 움직인 사진도 없습니다.`,
    refusedBody: '아래 이유로 비교 기준을 충족하지 못했습니다.',
    notComparedBody:
      '아래 이유로 두 실행을 비교하지 못했습니다. 기준을 충족하는지는 확인되지 않았습니다.',
    failedBody:
      '확인을 마치지 못했습니다. 다시 확인하십시오. 계속 실패하면 서버 기록을 관리자에게 전달하십시오.',
    cancelledBody: '확인을 취소했습니다.',
    reasons: {
      criterion_changed: '확인 시작 전에 판정 기준이 바뀌었습니다. 새 기준으로 다시 확인하십시오.',
      model_files_changed: '확인하는 동안 모델 파일이 바뀌었습니다. 다시 확인하십시오.',
      lenient_verdict: '불합격이 재검·합격으로, 또는 재검이 합격으로 바뀐 사진이 있습니다.',
      score_shift: '불량 점수가 허용 오차보다 합격 쪽으로 움직인 사진이 있습니다.',
      reference_failed: '기준 실행에서 결과를 얻지 못한 사진이 있습니다.',
      accelerated_failed: '가속 실행에서 결과를 얻지 못한 사진이 있습니다.',
      runtime_not_used: '가속 실행이 모든 판정 단계에 쓰였는지 확인할 수 없습니다.',
      photos_unavailable: '두 실행의 결과를 비교할 수 있는 사진이 전체 평가 사진의 90% 미만입니다.',
      no_evaluation_photos: '이 모델에는 평가 사진 기록이 없어 비교할 수 없습니다.',
      not_installed: '가속 실행 프로그램이 서버에 설치되어 있지 않습니다.',
      no_inspection_gpu:
        '검사 전용 GPU가 지정되지 않았습니다. 서버 설정에서 검사 전용 GPU를 지정하십시오.',
      initialisation_failed:
        '가속 실행을 시작하지 못했습니다. 실행 프로그램의 설치와 장치 상태를 확인하십시오.',
    } as Record<string, string>,
    reasonOther: (code: string) => `비교 기준을 충족하지 못했습니다 (${code}).`,
    compareCaption: '판정 비교',
    compareHead: { item: '항목', count: '사진 수', rule: '기준' },
    rows: {
      compared: '비교한 사진',
      same: '아래 차이가 없는 사진',
      stricter: '엄격해진 사진 (합격→재검·불합격, 재검→불합격)',
      lenient: '완화된 사진 (불합격→재검·합격, 재검→합격)',
      modelLenient: '모델만으로는 합격이 된 사진',
      referenceFailed: '기준 실행에서 처리하지 못한 사진',
      acceleratedFailed: '가속 실행에서 처리하지 못한 사진',
      scoreShiftExceeded: '점수가 허용 오차보다 합격 쪽으로 움직인 사진',
      labelChanged: '고른 이름표가 바뀐 사진',
      regionCountChanged: '찾은 영역·박스 수가 바뀐 사진',
    } as Record<string, string>,
    rule: {
      allowed: '허용',
      zero: '0장이어야 함',
      reported: '참고',
    },
    comparedPhotos: (n: number) => `비교한 사진 ${num(n)}장`,
    comparedOf: (n: number, total: number) =>
      `${n.toLocaleString('ko-KR')} / ${total.toLocaleString('ko-KR')}`,
    shift: (
      pass: number | null | undefined,
      abs: number | null | undefined,
      tolerance: number,
      sorting = false,
    ) =>
      `가장 큰 ${sorting ? '확신도' : '점수'} 차이 ${difference(abs)} (${sorting ? '하락' : '합격 쪽'} ${difference(pass == null ? null : Math.max(0, pass))}, 기본 허용 오차 ${tolerance})`,
    score,
    threshold: (value: number, asPercent: boolean) => {
      if (!asPercent) return exactThreshold(value, 2);
      return exactThresholdPercent(value);
    },
    noTimings: '비교를 마친 사진이 없어 처리 속도를 계산할 수 없습니다.',
    failedPairs:
      '두 실행에서 모두 결과를 얻은 사진만 비교와 속도 계산에 포함합니다. 서버의 저장 공간과 쓰기 권한, 실행 기록을 확인한 뒤 다시 시도하십시오.',
    failedExamples: '결과를 얻지 못했거나 차이가 있는 사진 (최대 30장)',
    speedCaption: '사진 한 장 처리 시간',
    speedHead: { item: '항목', reference: '기준 실행', accelerated: '가속 실행' },
    speedRows: {
      medianMs: '한 장 처리 (중앙값)',
      p95Ms: '한 장 처리 (95번째 백분위)',
      inferenceMs: '추론만 (평균)',
      prepareMs: '첫 사진 준비',
    } as Record<string, string>,
    speedNote:
      '배수는 기준 실행의 한 장 처리 시간 중앙값을 가속 실행의 중앙값으로 나눈 값입니다. 반올림 전 시간으로 계산합니다. 파일을 읽은 뒤 판정까지 걸린 시간으로, 첫 사진 준비는 제외하며 서버 부하에 따라 달라집니다.',
    speedWarning,
    speedAdvice: '이 모델과 서버에서는 가속 실행으로 빨라지지 않습니다.',
    speedup,
    oldMedian: '한 장 처리 (가운데 표본)',
    previousResult: (n: number) => `평가 사진 ${num(n)}장을 비교한 당시의 결과입니다.`,
    previous:
      '이전 형식의 기록입니다. 확인 당시의 세부 기준과 정확한 중앙값은 기록되지 않았습니다. 현재 조건으로 다시 확인하십시오.',
    ms,
    conditions: '측정 조건',
    cond: {
      device: '가속 실행 장치',
      referenceDevice: '기준 실행 장치',
      photoSize: '사진 크기 (넓이 순 가운데 사진)',
      photos: '평가 사진',
      threshold: '판정 기준',
      thresholds: {
        anomaly: '재검 기준(이상 점수)',
        classification: '판정 기준(양품 확신도)',
        detection: '불합격 기준(박스 확신도)',
        segmentation: '불합격 기준(영역 확신도)',
        patch: '불량 점수 기준',
      } as Record<string, string>,
      rejectConfidence: '불합격 기준(불량 확신도)',
      rejectScore: '불합격 기준(이상 점수)',
      noRejectScore: '자동 불합격 기준 없음',
      versions: '실행 프로그램',
      when: '확인 일시',
      who: '요청한 사람',
      id: '확인 번호',
    },
    split: { test: '시험 사진', val: '검증 사진' } as Record<string, string>,
    photos: (n: number, split: string, unavailable: number) =>
      `${n.toLocaleString('ko-KR')}장 (${split})${unavailable ? ` · 읽지 못한 사진 ${num(unavailable)}장` : ''}`,
    examplesCaption: '판정이나 점수가 달라진 사진',
    examplesHead: {
      name: '사진',
      truth: '정답',
      reference: '기준 실행',
      accelerated: '가속 실행',
      score: '불량 점수',
      kind: '구분',
    },
    kind: {
      lenient: '완화',
      model_lenient: '모델만 합격',
      score_shift: '점수 이동',
      reference_failed: '기준 실행 실패',
      accelerated_failed: '가속 실행 실패',
      both_failed: '두 실행 모두 실패',
      stricter: '엄격',
      label_changed: '이름표 변경',
      region_count_changed: '영역 수 변경',
    } as Record<string, string>,
    verdict: { OK: '합격', NG: '불합격', REVIEW: '재검' } as Record<string, string>,
    noVerdict: '판정 없음',
    outdatedState: '이전 측정 · 조건 변경',
    outdated:
      '측정한 뒤 모델 파일, 실행 환경 또는 판정 기준이 바뀌었거나 이후 확인이 기준을 충족하지 못했습니다. 지금의 결과를 보려면 다시 확인하십시오.',
    method: '확인 방법',
    methodBody: [
      '모델의 시험 사진(없으면 검증 사진)을 지금의 판정 기준으로 기준 실행과 가속 실행에서 각각 판정합니다.',
      '불합격이 재검·합격으로, 재검이 합격으로 바뀐 사진, 자동 합격 보류를 빼면 모델만으로 합격이 되는 사진, 불량 점수가 허용 오차(0.001, 큰 점수는 기준값과 점수 중 큰 값의 0.1%)보다 합격 쪽으로 움직인 사진, 어느 한쪽에서라도 결과를 얻지 못한 사진이 한 장이라도 있으면 기준 미충족으로 표시합니다.',
      '평가 사진 100장까지는 불량 사진부터 두 실행을 새로 준비해 첫 결과도 비교합니다.',
      '합격이 재검이나 불합격으로, 재검이 불합격으로 바뀐 것처럼 엄격해진 판정은 기준 미충족으로 보지 않으며 해당 사진을 모두 결과에 표시합니다.',
      '기준을 충족해도 비교하지 않은 사진의 결과까지 같다는 뜻은 아닙니다. 측정 결과는 판정에 쓰지 않습니다.',
    ],
  },

  history: {
    title: '확인 기록',
    caption: '최근 동등성 확인',
    recent: '최근 동등성 확인 10건을 표시합니다.',
    head: {
      when: '확인 일시',
      runtime: '실행 방식',
      state: '결과',
      compared: '비교한 사진',
      speedup: '처리 속도',
      action: '',
    },
    show: '보기',
    showing: '보는 중',
    none: '아직 확인한 기록이 없습니다.',
    eventsTitle: '이전 버전의 적용 이력',
    eventsCaption: '가속 실행 적용과 해제',
    eventsHead: { when: '일시', actor: '사람', action: '내용', check: '확인 번호' },
    action: { applied: '적용', released: '기준 실행으로 되돌림' } as Record<string, string>,
    eventLine: (action: string, runtime: string | null, stricter?: number | null) =>
      (runtime ? `${runtime} ${action}` : action) +
      (stricter ? ` · 엄격해진 사진 ${num(stricter)}장` : ''),
  },
} as const;
