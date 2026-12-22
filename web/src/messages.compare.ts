/**
 * 모델 나란히 보기의 사진별 비교: 같은 사진에서 두 모델의 판정·점수·근거를 견준다.
 * 어조는 합니다체. 용어는 messages.ts 머리말의 용어집을 따른다 (합격/불합격/재검, 놓친 불량, 과검출, 확신도).
 */
const ko = (n: number) => n.toLocaleString('ko-KR');

export const comparePhotos = {
  title: '사진별 비교',
  lead: '사진을 누르면 두 모델의 판단과 근거를 크게 볼 수 있습니다.',
  sortingLead: '정답 이름표와 두 모델이 분류한 종류를 비교합니다. 종류가 다른 사진부터 표시합니다.',
  anomalyLead:
    '이상 점수가 클수록 학습한 양품과 차이가 큽니다. 점수의 크기는 모델마다 다를 수 있습니다.',
  firstTruth: (model: string) =>
    `정답은 ${model}의 학습 당시 이름표입니다. 같은 사진과 정답으로 비교할 수 없어 사진별 오판정 표시는 생략합니다.`,
  disagreeSorting: '분류한 종류가 다른 사진만',
  sortDiff: (n: number) => `분류한 종류가 다른 사진 ${ko(n)}장`,
  noneSorting: '두 모델이 모두 같은 종류로 분류했습니다.',
  incorrect: '오분류',
  verdictNote:
    '판정 차이는 자동 합격 보류 전의 모델 판단으로 셉니다. 보류한 합격 후보는 재검으로 표시합니다.',
  pickA: '모델 A',
  pickB: '모델 B',
  disagreeOnly: '판정이 다른 사진만',
  errorsOnly: (n: number) => `모델 A가 양품으로 오분류한 불량만 (${ko(n)}장)`,
  count: (shown: number, total: number) => `목록에 표시한 사진 ${ko(shown)} / ${ko(total)}장`,
  disagreements: (n: number) => `판정이 다른 사진 ${ko(n)}장`,
  colPhoto: '사진',
  colTruth: '정답',
  verdict: { OK: '합격 후보', NG: '불합격', REVIEW: '재검' } as Record<string, string>,
  noCall: '판정 없음',
  held: '합격 후보 → 재검',
  boxScore: (p: string) => `최고 박스 확신도 ${p}`,
  areaScore: (p: string) => `최고 영역 확률 ${p}`,
  score: (p: string) => `분류 확신도 ${p}`,
  patchLead:
    '원본 패치 모델은 사진 점수로 판정합니다. 위치 후보 안의 최고 점수와 다를 수 있습니다.',
  patchRule: (model: string, threshold: string) =>
    `${model}는 사진 점수가 ${threshold} 이상이면 불합격입니다.`,
  patchPhoto: (score: string) => `사진 점수 ${score}`,
  patchPeak: (peak: string) => `위치 후보 · 최고 점수 ${peak}`,
  patchCandidates: (count: number, limited: boolean) =>
    count === 0 ? '위치 후보 없음' : `${limited ? '표시한 ' : ''}위치 후보 ${ko(count)}개`,
  distance: (n: string) => `이상 점수 ${n}`,
  distanceUnknown: '이상 점수 기록 없음',
  noBoxes: '박스 없음',
  noRegions: '영역 없음',
  prediction: (label: string) => `판단 ${label}`,
  boxes: (n: number) => (n >= 20 ? '표시한 박스 20개' : `박스 ${ko(n)}개`),
  regions: (n: number) => `영역 ${ko(n)}개`,
  miss: '놓친 불량',
  over: '과검출',
  truthDefect: '불량',
  truthGood: '양품',
  truthUnknown: '정답 구분 없음',
  open: (name: string) => `${name} 크게 보기`,
  none: '두 모델의 판정이 다른 사진이 없습니다.',
  unavailable:
    '이 비교 결과에는 사진별 판정이 없습니다. 이전에 저장한 비교입니다. 모델을 다시 골라 비교하면 사진별로 볼 수 있습니다.',
  more: (n: number) => `${ko(n)}장 더 보기`,
  boxLegend: '모델 A는 빨간 실선, 모델 B는 주황색 파선입니다.',
  boxPick: '표시할 박스',
  boxPickAll: '두 모델 모두',
  original: '원본만 보기',
  boxModel: (who: string, n: number) => `모델 ${who}만 (${ko(n)}개)`,
  boxItem: (who: string, n: number, detail: string) =>
    `${who} ${ko(n)}번${detail ? ' · ' + detail : ''}`,
  boxUnavailable: '사진 크기 기록이 없어 검출 위치를 표시할 수 없습니다.',
  caption: (a: string, b: string) => `A ${a} · B ${b}`,
  sameModel: '서로 다른 두 모델을 고르십시오.',
} as const;
