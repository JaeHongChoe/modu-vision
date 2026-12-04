/** 회전 박스(검출). 어조는 합니다체이고 용어는 회전 박스·머리 방향(방향 있음)·축 정렬로 통일한다. */
export const rotated = {
  // 편집기
  shapeLabel: '박스 모양',
  shapeAxis: '축 정렬',
  shapeRotated: '회전 박스',
  shapeNote: {
    axis: '사진의 가로·세로에 맞춘 박스를 그립니다.',
    rotated:
      '끌어서 그리면 기울기 0°의 박스가 생기고, 위쪽 손잡이를 끌거나 키보드·숫자로 돌려 부품에 맞춥니다.',
  },
  boxTag: (angle: number) => `회전 ${Math.round(angle * 10) / 10}°`,
  title: '선택한 박스의 회전',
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
  directionTitle: '방향 있음',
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
  axisBoxesLeft: (n: number) => `축 정렬 박스 ${n}개가 남아 있습니다.`,

  // 학습 모델 카탈로그
  rfdetrMissing:
    '이 서버에 회전 박스 학습 환경이 없어 이 모델은 지금 학습할 수 없습니다. 관리자에게 문의하십시오.',
  modelLimits: {
    oriented_yolox_tiny:
      '확인한 박스가 모두 회전 박스여야 합니다. 부품이 하나뿐인 단색 배경 사진에 잘 맞고, 여러 부품이 붙어 있으면 겹친 부품을 놓칠 수 있습니다.',
    rfdetr_nano_obb:
      '회전 박스 후보를 작업자가 검토하는 용도입니다. 글자 하나만 잘라 찍은 사진에서는 잘 찾지만 여러 단어가 있는 사진에서는 대부분 놓칩니다.',
  } as Record<'oriented_yolox_tiny' | 'rfdetr_nano_obb', string>,
  // 결과: 각도 오차 지표
  metricsTitle: '회전 박스 지표',
  metricsLead: (photos: number, boxes: number) =>
    `시험 사진 ${photos}장의 회전 박스 정답 ${boxes}개로 잰 값입니다.`,
  metricsBudget: '사진당 허용한 오검출',
  metricsPointing: '위치 적중',
  metricsIou50: '회전 IoU 0.5 재현율',
  metricsMeanIou: '평균 회전 IoU',
  metricsAngleMedian: '각도 오차 중앙값',
  metricsAngleP90: '각도 오차 90번째 백분위',
  metricsAngleCount: (n: number) => `${n}쌍`,
  metricsBudgetValue: (n: number) => `${n}개 이하`,
  metricsNone: '–',
  metricsNote:
    '각도 오차는 위치가 맞은 후보 중 정답의 축이 정의된 쌍(긴 변이 짧은 변의 1.05배 초과)에 대해 180° 주기로 잰 값입니다. 위치 적중은 후보 중심이 정답 안에 있거나 회전 IoU가 0.1 이상인 경우입니다. 후보는 검사 정책의 점수 하한을 통과한 것만 셉니다. 사진당 오검출 예산마다 시험 곡선 위의 한 점이며, 배포 기준을 고정했을 때의 현장 성적과 다릅니다.',
  metricsNoAngles: '각도를 잴 수 있는 쌍이 없습니다.',
  overlayLegend:
    '회전한 박스로 표시합니다. 파랑은 정답, 빨강 점선은 잘못 찾은 후보, 주황 점선은 놓친 정답(외접 사각형)입니다. 화살표는 머리 방향입니다.',
  // 새 사진 판정: 축 정렬과 정방향
  judgeTitle: '회전 박스 판정',
  alignTitle: '축 정렬',
  alignLead:
    '사진의 부품 하나를 긴 변이 수평이 되도록 맞춘 원본 해상도 이미지입니다. 머리와 꼬리는 구별하지 않으므로 정방향이 아닙니다.',
  aligned: '정렬됨',
  alignReview: '재검',
  alignFacts: (angle: number | null, confidence: number | null) =>
    [
      angle === null ? null : `축 각도 ${Math.round(angle * 100) / 100}°`,
      confidence === null ? null : `확신 ${Math.round(confidence * 100)}%`,
    ]
      .filter(Boolean)
      .join(' · '),
  alignReason: {
    one_part_required:
      '사진에서 부품 하나를 찾아야 합니다. 찾은 후보가 없거나 둘 이상이거나 사진 가장자리에서 잘렸습니다.',
    ambiguous_axis: '축이 분명하지 않습니다. 정사각형에 가깝거나 확신이 기준보다 낮습니다.',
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
    one_part_required: '사진에서 부품 하나를 찾지 못해 정방향도 만들 수 없습니다.',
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
