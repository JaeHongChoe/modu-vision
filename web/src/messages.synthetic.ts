import type { DefectKind } from './domain/synthesis';

/** 결함 생성(양품 합성). 어조는 합니다체. 합성은 보조 수단이며 실제 불량을 대신한다고 말하지 않는다. */
export const synthetic = {
  openExperiment: '합성 학습 설정',
  onlyGood:
    '먼저 불량 사진을 추가하십시오. 기본 학습에는 실제 불량 사진이 필요합니다. 추가할 수 없으면 합성 불량으로 실험할 수 있습니다.',
  needClass:
    '실제 불량 영역을 칠하거나, 양품만으로 합성을 실험하려면 ‘불량 종류 추가’로 합성할 불량의 이름을 정하십시오.',
  needNormal:
    '양품 사진만 있으면 먼저 불량 사진을 추가하십시오. 기본 학습에는 이름표가 두 개 이상 필요합니다. 추가할 수 없어 합성 불량으로 실험하려면 양품 이름표를 지정하십시오.',
  /** 양품만 있는 사진 화면의 머리말. 불량 사진 → 이상 영역 찾기(설치된 서버만) → 합성 실험 순서로 안내한다. */
  goodOnlyLead: (confirmed: boolean) =>
    (confirmed
      ? '확인한 사진이 모두 양품입니다. 먼저 불량 사진을 추가하십시오.'
      : '이름표가 한 종류뿐입니다. 양품과 불량 사진을 모두 추가하십시오.') +
    ' 불량 사진이 있어야 모델이 놓치는 불량을 확인할 수 있습니다.',
  goodOnlyAnomaly: '양품 사진만 구할 수 있으면 실험용 유형으로 새 검사를 만들 수 있습니다.',
  goodOnlyAnomalyLink: '양품 사진으로 이상 영역 찾기 시작',
  /** 사진을 넣기 전에 알린다. 불량으로 검증해 근거를 채우기 전에는 자동 합격이 열리지 않는다. */
  anomalyChecked:
    '불량을 놓치는지는 불량 사진으로만 확인할 수 있습니다. 합격 후보는 사람이 확인합니다.',
  prepareTitle: '양품만으로 합성 학습을 실험합니다',
  prepareFirst: '위에서 합성 전용을 선택하거나 사진과 이름표에서 실제 불량 사진을 추가하십시오.',
  prepareNote:
    '실제 불량 사진이 없어 놓친 불량 수를 확인할 수 없습니다. 운영 검사에 쓰기 전에 실제 불량 사진으로 평가하십시오.',
  prepareOnly: (name: string) => `${name} · 합성 전용 선택`,
  chooseOther: '다른 모델을 선택하면 입력한 학습 설정이 초기화됩니다.',
  noModel:
    '합성 학습에 쓸 수 있는 모델이 없습니다. 아래 모델의 학습 환경과 사전 학습 파일을 확인하십시오.',
  kinds: {
    scratch: '긁힘',
    crack: '균열',
    spot: '반점',
    stain: '얼룩',
    chip: '깨짐',
    dent: '눌림',
    discolouration: '변색',
    particle: '이물',
  } as Record<DefectKind, string>,
  kindsNote:
    '선·다각형·타원과 그 흐림, 명암·색 변화로 외관을 흉내 냅니다. 깨짐과 이물은 같은 다각형 근사를 씁니다. 재료의 물리 모델이나 형상 모델은 쓰지 않습니다.',
  mark: '합성',
  markLong: '합성 사진입니다. 실제 사진이 아닙니다.',

  // 사진과 이름표의 패널
  panelTitle: '불량 사진 합성',
  panelOpen: '불량 사진 합성 열기',
  panelClose: '닫기',
  panelLead:
    '확인한 양품 사진 위에 불량을 합성해 미리 봅니다. 합성 사진은 사진 목록·이름표·내보내기에 들어가지 않고 이름표로 세지 않습니다.',
  limits:
    '합성은 학습을 보조하는 실험이며 실제 불량을 대신하지 않습니다. 내부 평가에서 합성 불량만으로 학습한 모델은 자동 출하 기준을 충족하지 못했습니다. 실제 불량은 모두 표시했지만 양품도 모두 거부했고, 표시한 위치도 대부분 실제 불량과 맞지 않았습니다.',
  noGood: '확인한 양품이 없습니다. 사진과 이름표에서 양품을 확인한 뒤 다시 여십시오.',
  normalRequired: (manage: boolean) =>
    manage
      ? '양품에 해당하는 이름표를 지정하지 않았습니다. 양품과 불량을 구분하는 검사라면 이 창을 닫고 ‘양품 이름표’에서 양품에 해당하는 이름표를 고르십시오. 종류만 분류할 때는 합성할 수 없습니다.'
      : '양품에 해당하는 이름표를 지정하지 않았습니다. 양품과 불량을 구분하는 검사라면 프로젝트 관리자에게 양품 이름표 지정을 요청하십시오. 종류만 분류할 때는 합성할 수 없습니다.',
  sourceSearch: '원본 이름 검색',
  sourcePlaceholder: '사진 이름의 일부를 입력하십시오.',
  sourceLoading: '합성에 쓸 양품을 확인하는 중입니다.',
  sourceFailed: '양품 사진 목록을 불러오지 못했습니다.',
  sourceEmpty: '이름이 일치하는 양품 사진이 없습니다.',
  sourceHeld: '검증·시험용',
  sourcePrevious: '이전 쪽',
  sourceNext: '다음 쪽',
  sourceRange: (start: number, end: number, total: number) =>
    `${total.toLocaleString('ko-KR')}장 중 ${start.toLocaleString('ko-KR')}–${end.toLocaleString('ko-KR')}번째`,
  sourceCount: (good: number, matched: number, available: number, filtered: boolean) =>
    `확인한 양품 ${good.toLocaleString('ko-KR')}장${filtered ? ' · 검색 결과 ' + matched.toLocaleString('ko-KR') + '장' : ''} · 합성 가능 ${available.toLocaleString('ko-KR')}장 · 검증·시험용 ${(matched - available).toLocaleString('ko-KR')}장`,
  heldPage: '이 쪽은 검증·시험용 사진뿐입니다. 이전 쪽에서 고르십시오.',
  heldSearch: '검색한 양품은 모두 검증·시험용입니다. 다른 이름으로 검색하십시오.',
  heldAll: '모든 양품이 검증·시험용입니다. 학습용 양품을 추가하십시오.',
  goodHelp: '학습용 양품만 선택할 수 있습니다. 이전에 검증·시험용으로 나눈 사진은 제외합니다.',
  photo: '양품 사진',
  kindsLegend: '만들 불량 종류',
  size: '크기 (원본 픽셀)',
  sizeHint: '합성 캔버스의 한 변입니다. 실제로 달라지는 픽셀의 지름은 더 작을 수 있습니다. 3~1024.',
  contrast: '명암 대비',
  contrastHint: '0.01~1',
  blur: '흐림',
  blurHint: '0~16',
  orientation: '방향 (도)',
  orientationHint: '−360~360',
  roi: '관심 영역 (사진 크기 대비 비율)',
  roiHint: '왼쪽·위·오른쪽·아래. 이 안에서만 만듭니다.',
  roiParts: ['왼쪽', '위', '오른쪽', '아래'],
  min: '최소',
  max: '최대',
  seed: '무작위 시작값',
  seedHint: '사진과 시작값, 설정이 같으면 결과도 같습니다.',
  seedInvalid: '시작값은 0부터 2,147,483,647까지의 정수로 입력하십시오.',
  seedNext: '다른 시작값',
  make: '미리보기 만들기',
  making: '만드는 중…',
  range: '범위를 확인하십시오',
  invalid: {
    kinds: '불량 종류를 하나 이상 고르십시오.',
    size: '크기는 3~1024 사이의 정수이고 최소가 최대보다 클 수 없습니다.',
    contrast: '명암 대비는 0.01~1 사이이고 최소가 최대보다 클 수 없습니다.',
    blur: '흐림은 0~16 사이이고 최소가 최대보다 클 수 없습니다.',
    orientation: '방향은 −360~360 사이이고 최소가 최대보다 클 수 없습니다.',
    roiFraction: '관심 영역은 0~1 사이이고 왼쪽<오른쪽, 위<아래여야 합니다.',
    syntheticPerGood: '양품당 생성 수는 0 초과, 상한 이하여야 합니다.',
    targetClass: '합성한 불량에 붙일 이름표를 고르십시오.',
    realFraction: '실제 불량 사용 비율은 0~1 사이입니다.',
    pasteFraction: '붙여넣기 비율은 0~1 사이이고 혼합 모드에서만 쓸 수 있습니다.',
  } as Record<string, string>,
  previewTitle: '합성 미리보기',
  previewAlt: '합성한 불량이 들어간 미리보기 (SYNTHETIC 표시)',
  showMask: '달라진 픽셀 보이기',
  resolution: (width: number, height: number) =>
    `원본 ${width.toLocaleString('ko-KR')}×${height.toLocaleString('ko-KR')}픽셀`,
  changed: (count: number) => `달라진 픽셀 ${count.toLocaleString('ko-KR')}개`,
  zoomChanged: '달라진 부분 확대',
  showWhole: '전체 미리보기로 돌아가기',
  maskAlt: '합성 사진에 달라진 픽셀을 표시한 모습',
  maskNote: '합성 사진에서 실제로 달라진 픽셀을 붉게 표시합니다. 내려받은 마스크에서는 흰색입니다.',
  imageFailed: '미리보기 사진을 불러오지 못했습니다.',
  downloadFailed: 'PNG 파일을 내려받지 못했습니다. 다시 시도하십시오.',
  maskLoading: '마스크를 겹치는 중입니다.',
  maskFailed: '합성 사진과 마스크를 겹쳐 볼 수 없습니다. 표시를 해제한 뒤 다시 선택하십시오.',
  pasted: '실제 불량 조각을 붙여넣었습니다.',
  notPasted: '붙여넣지 않고 생성만 했습니다.',
  downloadImage: '원본 크기 PNG',
  downloadMask: '마스크 PNG',
  provenance:
    '내려받은 PNG에는 합성 출처가 들어 있어 일반 사진 가져오기는 거절합니다. 다른 도구가 다시 인코딩해 출처를 지우면 파일만으로 합성 여부를 보증할 수 없습니다.',
  notCounted: '이 미리보기는 사진 수, 이름표 수, 확인한 사진 수에 세지 않습니다.',
  failed: '미리보기를 만들지 못했습니다.',

  // 고급 학습
  trainTitle: '불량 사진 합성 학습 (실험)',
  trainLead: '양품 사진에 불량을 합성해 학습에 더합니다. 실제 불량 사진으로도 성능을 확인하십시오.',
  patchTraining: '원본 패치 모델은 불량 종류를 구분하지 않고 불량 여부와 위치 후보를 확인합니다.',
  patchTarget: '학습 자료에 기록할 불량 이름표',
  patchTargetHint:
    '확인한 사진에 불량 영역이 없어 합성할 불량의 이름을 기록합니다. 이름표별로 학습하지는 않습니다.',
  ruleDetailNoPaste: '혼합 학습에서는 학습용 실제 불량도 함께 씁니다.',
  modeMixedNoPaste: '직접 학습에 쓸 실제 불량의 비율을 정합니다.',
  patchRecordTarget: '기록용 이름표',
  patchRecordNote: '원본 패치 모델은 이름표별로 불량을 구분하지 않습니다.',
  rule: '합성 전용으로 학습하면 실제 불량은 기본적으로 평가에만 쓰입니다.',
  ruleDetail:
    '합성 전용에서는 학습용 실제 불량을 학습과 조각 제공에서 제외합니다. 혼합에서는 학습용 실제 불량을 직접 쓰거나 양품에 붙여넣을 수 있습니다.',
  modeOff: '사용 안 함 (기본)',
  modeOffHelp: '양품과 실제 불량으로만 학습합니다.',
  modeOnly: '합성 전용',
  modeOnlyHelp: '양품에 합성한 불량으로만 학습합니다. 실제 불량은 평가에만 씁니다.',
  modeMixed: '혼합',
  modeMixedHelp:
    '학습 분할의 실제 불량 일부를 직접 학습에 쓰고, 합성에 실제 불량을 붙여넣을 수도 있습니다.',
  perGood: '양품 타일 하나당 생성 수',
  perGoodHint: (max: number) =>
    `0 초과 ${max} 이하. 확률 설정과 실제로 쓴 건수는 다를 수 있습니다.`,
  maskMinimum:
    '0보다 크고 1보다 작아도 조건에 맞는 학습용 양품 타일이 있으면 한 번 이상 합성을 시도합니다.',
  realFraction: '학습 분할 실제 불량을 직접 쓸 확률',
  pasteFraction: '합성에 실제 불량을 붙여넣을 확률',
  pasteNeeds: '붙여넣기에는 검토한 분할 마스크가 필요하므로 영역 분할에서만 씁니다.',
  targetClass: '합성할 불량의 이름표',
  targetClassHint: '영역 분할(SegNeXt)은 합성한 불량에 이 프로젝트의 이름표를 붙입니다.',
  targetNone: '이름표를 고르십시오',
  independent:
    '합성 실험은 이어 학습이나 일부 층 풀기와 함께 쓸 수 없고 독립된 학습으로 시작해야 합니다.',
  summary: (mode: string, kinds: number) => `${mode} · 불량 ${kinds}종`,

  // 설정과 결과의 기록
  recordTitle: '불량 사진 합성 기록',
  recordMode: { syntheticOnly: '합성 전용', mixed: '혼합' } as Record<string, string>,
  recordNone: '불량 사진 합성을 쓰지 않고 학습했습니다.',
  recordModeLabel: '학습 방식',
  recordSize: '합성 캔버스 한 변 (원본 픽셀)',
  recordArea: '관심 영역 (왼쪽·위·오른쪽·아래)',
  recordWhole: '사진 전체',
  failedCounts: '실패한 후보의 설정입니다. 실제로 합성한 불량 수는 확인할 수 없습니다.',
  recordKinds: '생성 설정의 모양',
  recordTarget: '생성 설정의 이름표',
  recordMissing: '학습 방식 기록 없음',
  recordPerGood: '양품 타일당 생성 수 설정',
  recordReal: '실제 불량 직접 사용 확률',
  recordPaste: '붙여넣기 확률',
  countsTitle: '학습에 쓴 사진',
  countsLead: '학습할 때 실제로 센 수입니다.',
  mixedNote: '혼합 학습에 직접 쓰거나 붙여넣는 실제 불량은 학습용 사진에서만 가져옵니다.',
  recordLoading: '불량 사진 합성 기록을 확인하고 있습니다.',
  good: '양품 원본',
  realDefects: '실제 불량',
  synthDefects: '합성한 불량',
  pastedOf: '그중 실제 불량을 붙여넣은 것',
  regions: '영역',
  noRegions: '영역을 모르는 사진',
  unit: { photos: '장', defects: '개' },
  countsNote: '합성한 불량은 이름표나 실제 불량으로 세지 않습니다. 평가는 실제 사진으로만 합니다.',
  countsUnknown: '이 모델에는 합성한 불량 수가 기록되어 있지 않습니다.',
  recordFailed: '불량 사진 합성 기록을 읽지 못했습니다.',
};
