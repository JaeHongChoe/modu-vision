import { num } from './domain/num';
import { scorePercentText } from './domain/thresholdText';
/** 회전 박스(검출). 어조는 합니다체이고 용어는 회전 박스·머리 방향(방향 있음)·축 정렬로 통일한다. */
export const rotated = {
  // 편집기
  shapeLabel: '새 박스 모양',
  shapeAxis: '축 정렬',
  shapeRotated: '회전 박스',
  shapeNote: {
    axis: '새 박스는 사진의 가로·세로에 맞춰 그립니다.',
    rotated:
      '새 박스는 가로가 길거나 정사각형이면 0°, 세로가 길면 −90°로 시작합니다. 원형 손잡이를 끌거나 각도를 입력해 돌리십시오.',
  },
  boxTag: (angle: number) => `회전 ${Math.round(angle * 10) / 10}°`,
  title: '선택한 박스의 회전',
  appliesToSelected: '사진에서 선택한 박스 하나에 적용합니다.',
  appliesNone: '사진에서 박스를 선택하면 그 박스의 각도와 머리 방향을 바꿀 수 있습니다.',
  toRotated: '회전 박스로 바꾸기',
  toAxis: '축 정렬 박스로 바꾸기',
  toAxisNote: '회전을 지우고 박스의 외접 사각형이 됩니다. 머리 방향도 함께 지워집니다.',
  angleLabel: '각도 (도)',
  angleHint:
    '오른쪽 수평에서 시계 방향, −90° 이상 90° 미만입니다. 긴 변이 기준이라 180° 차이는 같은 박스입니다.',
  angleApply: '적용',
  angleInvalid: '숫자로 입력하십시오.',
  rotateLeft15: '15° 왼쪽으로',
  rotateLeft1: '1° 왼쪽으로',
  rotateRight1: '1° 오른쪽으로',
  rotateRight15: '15° 오른쪽으로',
  handleTitle: '끌어서 돌립니다 (Shift: 15° 단위)',
  keys: '키보드: 박스를 고른 뒤 쉼표(,)·마침표(.)로 1° 왼쪽·오른쪽, Shift를 함께 누르면 15°씩 돌립니다.',
  keysDirection: ' H는 머리 방향을 뒤집습니다.',
  // 방향 있음
  directionTitle: '프로젝트의 머리 방향 설정',
  directionLead:
    '부품의 머리와 꼬리를 구별해야 할 때만 켭니다. 켜면 박스마다 긴 축의 한쪽 끝을 머리로 지정할 수 있고 화살표로 보입니다. 모르는 박스는 비워 둡니다.',
  directionOn: '방향 있음',
  directionSaving: '저장하는 중…',
  directionOffNote:
    '끄면 앞으로 저장하는 박스에서 머리 방향이 빠집니다. 서버는 방향 있음이 꺼진 프로젝트에서 방향을 받지 않습니다.',
  directionLimits:
    '원이나 정사각형에 가까운 박스(긴 변이 짧은 변의 1.05배 이하)와 양 끝이 같은 긴 막대는 머리를 정할 수 없습니다.',
  directionState: {
    unset: '머리 방향: 모름',
    forward: '머리 방향: 지정함 (화살표가 머리 쪽)',
    backward: '머리 방향: 지정함 (화살표가 머리 쪽)',
  },
  directionSet: '머리 방향 정하기',
  directionFlip: '머리 방향 뒤집기',
  directionClear: '머리 방향 지우기',
  directionNoShape: '정사각형에 가까워 머리 방향을 정할 수 없습니다.',
  directionOffBox: '이 프로젝트는 방향 있음이 꺼져 있습니다.',
  headTitle: '화살표가 머리 쪽입니다',
  directionFailed: '방향 있음 설정을 저장하지 못했습니다.',
  // 학습 준비
  trainNeedsAll:
    '회전 박스 모델은 확인한 사진의 모든 박스가 회전 박스여야 합니다. 축 정렬 박스가 남아 있으면 학습할 수 없습니다.',
  axisBoxesLeft: (n: number) => `축 정렬 박스 ${num(n)}개가 남아 있습니다.`,

  // 학습 모델 카탈로그
  rfdetrMissing:
    '이 서버에 회전 박스 학습 환경이 없어 이 모델은 지금 학습할 수 없습니다. 관리자에게 문의하십시오.',
  modelLimits: {
    oriented_yolox_tiny:
      '사전 학습을 지원하지 않아 운영 모델로 지정할 수 없습니다. 확인한 박스가 모두 회전 박스여야 합니다. 부품이 하나뿐인 단색 배경 사진에 잘 맞고, 여러 부품이 붙어 있으면 겹친 부품을 놓칠 수 있습니다.',
    rfdetr_nano_obb:
      '회전 박스 후보를 작업자가 검토하는 용도입니다. 글자 하나만 잘라 찍은 사진에서는 잘 찾지만 여러 단어가 있는 사진에서는 대부분 놓칩니다.',
  } as Record<'oriented_yolox_tiny' | 'rfdetr_nano_obb', string>,
  // 결과: 각도 오차 지표
  metricsTitle: '회전 박스 지표',
  metricsLead: (split: string, photos: number, boxes: number) =>
    `${split} 사진 ${num(photos)}장의 회전 박스 정답 ${num(boxes)}개로 측정한 값입니다.`,
  metricsBudget: '사진당 평균 오검출 한도',
  metricsPointing: '위치 적중',
  metricsIou50: '회전 IoU 0.5 재현율',
  metricsMeanIou: '위치 적중 쌍의 평균 회전 IoU',
  metricsAngleMedian: '각도 오차 중앙값',
  metricsAngleP90: '각도 오차 90번째 백분위',
  metricsAngleCount: (n: number) => `${num(n)}쌍`,
  metricsBudgetValue: (n: number) => `${num(n)}개 이하`,
  metricsNone: '–',
  belowPointOne: '0.1% 미만',
  overNinetyNine: '99.9% 초과',
  metricsNote:
    '각 행은 사진당 평균 오검출이 한도 이내가 되도록 점수 기준을 바꿔 계산했습니다. 운영 검사에서 고정한 기준과 다를 수 있습니다.',
  metricsFloor: '검사 정책의 점수 하한을 통과한 후보만 셉니다.',
  metricsDetails: '위치 적중과 겹침 비율, 각도 오차 계산 방법',
  metricsPointMethod:
    '점수가 높은 후보부터 같은 종류의 정답과 하나씩 짝짓습니다. 후보 중심이 정답 안에 있거나 회전 박스 겹침 비율(IoU)이 0.1 이상이면 위치가 맞습니다. 평균 회전 IoU와 각도 오차는 이 짝으로 계산합니다.',
  metricsStrictMethod:
    '회전 IoU 0.5 재현율은 같은 점수 기준에서 겹침 비율이 0.5 이상인 후보로 다시 짝지어 찾은 정답의 비율입니다. 같은 정답이라도 위치가 맞은 후보와 다른 후보가 짝이 될 수 있습니다.',
  metricsAngleMethod:
    '각도 오차는 위치가 맞고 정답의 긴 변이 짧은 변의 1.05배를 넘는 쌍에서만 측정합니다. 축이 180° 차이 나면 같은 방향으로 봅니다.',
  metricsNoAngles: '각도를 측정할 수 있는 쌍이 없습니다.',
  overlayLegend:
    '회전한 박스로 표시합니다. 파랑은 정답, 빨강 점선은 잘못 찾은 후보, 주황 점선은 놓친 정답(외접 사각형)입니다. 화살표는 머리 방향입니다.',
  // 새 사진 판정: 축 정렬과 정방향
  judgeTitle: '회전 박스 판정',
  alignTitle: '축 정렬',
  alignLead:
    '후보가 하나이고 축이 분명하면 긴 변을 수평으로 맞춘 사진을 원본 해상도로 제공합니다. 머리와 꼬리는 구별하지 않습니다.',
  aligned: '정렬됨',
  alignReview: '재검',
  alignFacts: (angle: number | null, confidence: number | null) =>
    [
      angle === null ? null : `축 각도 ${Math.round(angle * 100) / 100}°`,
      confidence === null ? null : `확신도 ${scorePercentText(confidence)}`,
    ]
      .filter(Boolean)
      .join(' · '),
  onePartRequired: (count: number, limitReached = false) => {
    if (limitReached) return '검출 후보 수가 한도를 넘어 정렬할 부품 하나를 확정할 수 없습니다.';
    if (count === 0)
      return '검출 후보가 없습니다. 사진에 부품 하나가 선명하게 보이는지 확인하십시오.';
    if (count > 1)
      return `검출 후보가 ${num(count)}개입니다. 같은 부품에 박스가 겹쳤는지, 사진에 부품이 둘 이상인지 확인하십시오.`;
    return '정렬할 부품 하나를 확정할 수 없습니다. 사진 전체를 확인하십시오.';
  },
  alignReason: {
    ambiguous_axis: '축이 분명하지 않습니다. 정사각형에 가깝거나 확신도가 기준보다 낮습니다.',
  } as Record<string, string>,
  alignReasonOther: (code: string) => `축을 맞추지 못했습니다. (${code})`,
  cropAlt: '축 정렬 크롭 (수평으로 맞춘 원본 해상도)',
  cropLoading: '축 정렬 크롭을 만드는 중입니다.',
  cropFailed: '축 정렬 크롭을 받지 못했습니다.',
  cropDownload: '축 정렬 크롭 PNG 내려받기',
  cropName: (file: string) => `${file.replace(/\.[^.]+$/, '')}-축정렬.png`,
  uprightTitle: '정방향 (머리·꼬리까지 맞춤)',
  uprightUnavailable: '사용할 수 없음',
  uprightReason: {
    direction_unverified:
      '머리·꼬리 방향을 확인하지 못해 정방향 자동 보정을 쓸 수 없습니다. 사람이 확인하십시오.',
    one_part_required: '정렬할 부품 하나를 확정할 수 없어 정방향을 만들 수 없습니다.',
  } as Record<string, string>,
  uprightReasonOther: (code: string) => `정방향을 만들 수 없습니다. (${code})`,
  uprightOff:
    '이 프로젝트는 방향 있음이 꺼져 있어 정방향은 해당하지 않습니다. 켜더라도 정방향 자동 보정은 아직 승인되지 않았습니다.',
  uprightNever:
    '축 정렬 크롭을 정방향이라고 부르지 않습니다. 정방향은 서버가 검증한 뒤에만 제공합니다.',
  candidatesTitle: '회전 후보',
  candCls: '종류',
  candScore: '검출 점수',
  candAxis: '축 확신도',
  candAngle: '각도',
  candHead: '머리 점수',
  candNote:
    '검출 점수는 확신도이며 각도 오차를 보정한 확률이 아닙니다. 축 확신도도 보정된 확률이 아니고, 머리 점수는 실제 부품에서 검증되지 않았습니다.',
};
