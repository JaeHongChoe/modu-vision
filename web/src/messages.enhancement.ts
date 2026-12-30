import { ruleLimit } from './domain/thresholdText';
import type { EnhancementMethod, EnhancementAudit } from './api/enhancement';
import type { NotRecommendedWhy } from './domain/enhancement';
import { num } from './domain/num';
import { timing } from './messages.timing';

/**
 * 화질 개선의 문구. 어조는 합니다체. 보정이 검사를 좋게 한다고 약속하지 않는다:
 * 측정에서 보정은 대체로 검사를 좋게 하지 못했고, 한 방법이 과검출을 줄이는 동안 놓친 불량이 늘기도 했다.
 * 그 한계는 숨기지 않되, 화면에는 사용자가 기대할 것과 할 일을 한 문장으로만 쓴다.
 */
export const enhancement = {
  /** 모든 화면에 붙는 공통 한계 */
  limits:
    '보정한 사진은 원본이 아닌 파생 사진입니다. 달라 보이는 것만으로 검사 결과가 좋아졌다고 판단할 수 없습니다. 보정은 대체로 도움이 되지 않거나 놓친 불량을 늘립니다. 프로젝트의 검증·시험 사진으로 확인하기 전에는 검사에 쓰지 마십시오.',
  derivedMark: '파생',
  derivedTitle: '보정으로 만든 파생 사진입니다. 원본이 아닙니다.',
  originalMark: '원본',
  showOriginal: '원본 보기',
  showEnhanced: '파생 사진 보기',
  originalNote: '원본은 가져온 그대로 보관되며 보정은 원본을 바꾸지 않습니다.',

  methods: {
    restoration: '사진 쌍 복원',
    denoise: '잡음 제거',
    deblur: '흐림 보정',
    clahe: '국소 대비 보정',
    flat_field: '평탄장 보정',
    illumination: '조명 보정',
    sharpen: '선명화',
    bicubic: '바이큐빅 확대',
    lanczos: 'Lanczos 확대',
    realesrnet: 'RealESRNet 4배 확대',
  } as Record<EnhancementMethod, string>,
  otherMethods: '확대·학습형 방법',
  methodUse: {
    restoration:
      '같은 장면의 복원할 사진과 기준 사진 쌍으로 이 프로젝트에서 직접 학습한 복원 모델입니다.',
    denoise: '사진의 잡음을 줄입니다. 잡음이 없는 사진은 오히려 흐려질 수 있습니다.',
    deblur: '흐려진 정도를 알 때 되돌립니다. 잡음이 있으면 잡음도 커집니다.',
    clahe: '밝기의 국소 대비를 키웁니다. 놓친 불량과 재검이 늘 수 있습니다.',
    flat_field: '렌즈·조명의 밝기 불균일을 평평하게 맞춥니다. 카메라의 교정 값이 필요합니다.',
    illumination: '감마가 1보다 작으면 밝아지고 크면 어두워집니다.',
    sharpen: '경계를 또렷하게 합니다. 잡음도 함께 커집니다.',
    bicubic: '사진을 확대합니다. 검사 전처리로는 분류에만 쓸 수 있습니다.',
    lanczos: '사진을 확대합니다. 검사 전처리로는 분류에만 쓸 수 있습니다.',
    realesrnet: '미리 학습된 모델로 4배 확대합니다. 검사 전처리로는 분류에만 쓸 수 있습니다.',
  } as Record<EnhancementMethod, string>,
  params: {
    strength: '강도',
    sigma: '흐림 크기 (σ)',
    regularization: '규제',
    clipLimit: '대비 제한',
    gamma: '감마',
    scale: '배율',
  } as Record<string, string>,
  scaleNote:
    '검출과 분할은 좌표와 마스크의 크기를 그대로 유지해야 하므로 사진을 확대하는 방법을 쓸 수 없습니다.',
  learnedMark: '학습형',
  learnedNote: '학습형 보정은 자동으로 합격·불합격을 정하지 않고 재검으로 보냅니다.',
  installed: '설치됨',
  notInstalled: '이 서버에 설치되어 있지 않습니다',
  engineNeeded: '학습 환경이 없습니다',
  licenceCode: '코드',
  licenceWeight: '가중치',
  licenceNone: '가중치 없음',
  range: (lo: number, hi: number, exclusiveMin = false) =>
    exclusiveMin ? `${ruleLimit(lo, '초과')} 초과 ${ruleLimit(hi, '이하')} 이하` : `${lo} ~ ${hi}`,
  gridLegend: '평탄장 교정 밝기 (3×3, 1~255)',
  gridHint:
    '카메라로 균일한 면을 찍어 잰 9칸의 밝기입니다. 왼쪽 위부터 오른쪽 아래까지 차례로 입력합니다.',
  gridCell: (n: number) => `교정 밝기 ${n}번째 칸`,
  nameLabel: '설정 이름',
  nameHint: '비워 두면 방법 이름을 씁니다.',
  restorationModel: '복원 모델',
  restorationNotInstalled:
    '복원 모델이 없습니다. 관리자에게 사진 복원 학습 환경 설치를 요청하십시오.',
  restorationModelNone:
    '이 프로젝트에서 학습한 복원 모델이 없습니다. ‘사진 쌍 복원 학습’에서 먼저 학습하십시오.',

  // 만들기 화면
  trainTitle: '화질 개선',
  trainLead: '방법을 골라 원본과 나란히 미리 보고, 검사 전처리로 쓸지 정합니다.',
  restorationTrainLead:
    '같은 장면의 복원할 사진과 기준 사진을 짝지어 복원 모델을 학습합니다. 만든 사진은 모두 파생 사진으로 표시됩니다.',
  tabRecipe: '전처리·미리보기',
  tabPairs: '사진 쌍 복원 학습',
  backToTrain: '학습으로 돌아가기',
  openFromTrain: '화질 개선 열기',
  openFromTrainLead: '검사 전에 사진을 보정할지 정합니다. 기본은 끔입니다.',
  catalogueTitle: '방법과 미리보기',
  catalogueFailed: '방법 목록을 읽지 못했습니다.',
  photoLabel: '미리볼 사진',
  noPhotos: '미리볼 사진이 없습니다. 먼저 사진을 올리십시오.',
  previewButton: '미리보기',
  previewing: '보정하는 중…',
  previewFailed: '미리보기를 만들지 못했습니다.',
  sideBySide: '나란히',
  slider: '슬라이더',
  fit: '화면에 맞추기',
  enlarge: '크게 보기',
  viewMode: '비교 방식',
  sliderLabel: '원본과 파생 사진의 경계',
  sliderHelp: '왼쪽이 원본, 오른쪽이 파생 사진입니다.',
  originalFigure: '원본',
  enhancedFigure: '보정한 사진 (파생)',
  previewServerLabel: (label: string) => `표시: ${label}`,
  previewIsDerived: '이 사진에는 파생 표시가 붙어 있어 가져오기와 검사에 쓸 수 없습니다.',

  // 검사 전처리
  recipeTitle: '검사 전처리',
  recipeLead: '설정하면 다음 학습부터 모델에 고정되고, 검사에도 같은 보정이 적용됩니다.',
  recipeOff: '꺼짐',
  recipeOffDefault: '꺼짐 (기본)',
  recipeOn: '켜짐',
  recipeCurrent: '지금 설정',
  recipeNone: '다음 학습부터는 보정을 쓰지 않습니다. 원본을 그대로 검사합니다.',
  recipeInUse: '이미 이 방법과 값으로 설정되어 있습니다.',
  recipeMismatch: '저장 응답이 요청과 달라 설정을 다시 읽었습니다. ‘지금 설정’을 확인하십시오.',
  recipeLearnedOffReason:
    '학습형 보정은 보정이 만든 얼룩과 실제 불량을 구별할 수 없어 자동 판정을 내리지 않고 재검으로 보냅니다.',
  recipeSet: '이 방법을 검사 전처리로 설정',
  recipeSetting: '설정하는 중…',
  recipeChange: '다른 방법으로 바꾸기',
  recipeTurnOff: '검사 전처리 끄기',
  recipeTurningOff: '끄는 중…',
  recipeSaved: '검사 전처리를 설정했습니다. 다음 학습부터 적용됩니다.',
  recipeOffSaved: '검사 전처리를 껐습니다. 다음 학습부터 원본을 씁니다.',
  recipeBusy: '학습이나 검사가 진행 중이면 바꿀 수 없습니다. 끝난 뒤에 바꾸십시오.',
  recipeExisting: '이미 학습한 모델은 학습할 때의 설정을 계속 씁니다.',
  recipeCheck: '설정하기 전에 검사 영향 확인에서 양품으로 본 불량이 늘지 않는지 보십시오.',
  openImpact: '검사 영향 확인 열기',
  recipeReadFailed: '지금 설정된 검사 전처리를 읽지 못했습니다.',
  modelsFailed: '복원 모델 목록을 읽지 못했습니다.',
  jobMissing: '마지막 복원 학습 기록이 없습니다. 사진 쌍을 확인한 뒤 새로 학습할 수 있습니다.',
  jobFailed: '복원 학습 상태를 확인하지 못했습니다. 서버에서 계속 학습 중일 수 있습니다.',
  cancelFailed: '복원 학습을 멈추지 못했습니다. 학습 상태를 다시 확인하십시오.',
  recipeFailed: '검사 전처리를 바꾸지 못했습니다.',
  unsupportedTask: '검사 전처리는 분류·검출·분할 프로젝트에서 설정합니다.',

  // 사진 쌍 학습
  pairTitle: '사진 쌍 학습',
  pairLead:
    '같은 촬영 장면을 같은 방향과 같은 픽셀 크기로 정렬한 사진이어야 합니다. 장면은 통째로 학습·검증·시험에 나뉩니다.',
  trainOnly: '검사 모델의 학습 사진만 보기',
  splitHint: (n: number, total: number) =>
    `전체 ${total.toLocaleString('ko-KR')}장 중 학습 사진 ${n.toLocaleString('ko-KR')}장입니다. 검사 영향을 확인하려면 검증·시험 사진을 쌍에 넣지 마십시오.`,
  splitPending:
    '검사 영향을 확인하려면 먼저 검사 모델을 학습하십시오. 검증·시험 사진을 제외하고 복원 학습에 쓸 사진을 고를 수 있습니다.',
  splitConflict: (n: number) =>
    `고른 쌍 ${n}개에 검증·시험 사진이 있습니다. 이 사진을 복원 학습에 쓰면 검사 영향을 확인할 수 없습니다.`,
  removeConflict: '검증·시험 사진이 있는 쌍 빼기',
  pairMode: '입력 사진',
  pairModeReal: '실제 입력 사진 (복원할 사진 + 기준 사진)',
  pairModeSynthetic: '기준 사진 + 합성 열화',
  pairModeSyntheticNote:
    '기준 사진만 있으면 흐림·축소·어둡게·잡음을 합성해 입력으로 만듭니다. 합성 열화는 실제 불량·실제 촬영 조건을 대신하지 않습니다.',
  engineMissing:
    '이 서버에는 사진 쌍 복원 학습 환경이 설치되어 있지 않아 학습할 수 없습니다. 관리자에게 문의하십시오.',
  goodPhoto: '기준 사진 (목표)',
  referenceFolder: '기준 사진 폴더',
  inputFolder: '복원할 사진 폴더',
  pickPairFolder: '폴더를 선택하십시오.',
  matchPairs: '같은 이름의 사진 짝짓기',
  matchHelp: '같은 파일 이름의 사진을 짝지으려면 기준 사진과 복원할 사진을 각각 폴더째 올리십시오.',
  matchedPairs: (n: number) => `새 사진 쌍 ${num(n)}개를 추가했습니다.`,
  unmatchedPhotos: '짝을 짓지 못한 사진',
  badPhoto: '복원할 사진 (입력)',
  sceneLabel: '장면 이름',
  sceneHint: '같은 장면의 사진은 같은 이름을 씁니다. 비우면 기준 사진 이름을 씁니다.',
  addPair: '쌍 추가',
  addGood: '기준 사진으로 추가',
  pairsHeading: (n: number, scenes: number) => `고른 쌍 ${num(n)}개 · 장면 ${num(scenes)}개`,
  pairsNone: '고른 쌍이 없습니다.',
  removePair: (name: string) => `${name} 쌍 빼기`,
  clearPairs: '모두 빼기',
  pickMany: '여러 장 한꺼번에 추가',
  pickManyHint: '고른 사진마다 쌍 하나(장면 이름은 사진 이름)를 만듭니다.',
  addSelected: (n: number) => `고른 ${num(n)}장 추가`,
  degradationLegend: '합성 열화',
  blurSigma: '흐림 (σ)',
  noiseSigma: '잡음 (σ)',
  light: '밝기 비율',
  downscale: '축소 배율',
  degradationRanges: '흐림 0~5 · 잡음 0~30 · 밝기 0.2~1 · 축소 1~4',
  trainSettings: '학습 설정',
  epochs: '회차',
  epochsTrained: (n: number) => `${num(n)}회차 학습`,
  learningRate: '학습률',
  seed: '무작위 시작값',
  startTraining: '복원 학습 시작',
  starting: '시작하는 중…',
  startFailed: '복원 학습을 시작하지 못했습니다.',
  trainingState: {
    queued: '대기 중',
    running: '학습하는 중',
    stopping: '멈추는 중',
    stopped: '멈췄습니다',
    done: '학습을 마쳤습니다',
    failed: '학습에 실패했습니다',
  } as Record<string, string>,
  progressLabel: '복원 학습 진행',
  progressNote: '진행률은 표시되지 않습니다. 끝나면 아래 결과에 나타납니다.',
  stop: '학습 멈추기',
  stopping: '멈추는 중…',
  cpuNote: '복원 학습은 CPU에서 실행됩니다. 장면 수에 따라 시간이 걸립니다.',

  // 결과 (복원)
  resultsTitle: '복원 결과',
  modelsTitle: '학습한 복원 모델',
  noEvaluation: '저장된 검증·시험 평가가 없습니다.',
  noModels: '아직 학습한 복원 모델이 없습니다.',
  modelLabel: (when: string, number: string) => `복원 모델 · ${when} · 번호 ${number}`,
  modelMissing: '선택한 복원 모델을 찾을 수 없습니다. 결과 확인에서 사용할 모델을 다시 고르십시오.',
  selectAgain: '모델 다시 고르기',
  previewSynthetic:
    '합성 열화로 학습했습니다. 미리보기에서는 열화를 합성하지 않고 고른 사진을 그대로 입력합니다.',
  inputFallback: '평가에 쓴 입력 사진을 찾지 못했습니다. 미리볼 사진을 고르십시오.',
  toResult: '결과 확인으로 이동',
  resultsFailed: '복원 결과를 읽지 못했습니다.',
  resultsLoading: '결과를 읽는 중…',
  beforeAfter: '복원 전 → 복원 후',
  beforeHeading: '복원 전',
  afterHeading: '복원 후',
  metric: '지표',
  validation: '검증',
  test: '시험',
  photosN: (n: number) => `사진 쌍 ${num(n)}개`,
  psnr: '목표와의 근접도 (PSNR, dB)',
  ssim: 'SSIM',
  sharpness: '선명도',
  psnrNote: '높을수록 목표 사진에 가깝습니다.',
  ssimNote: '1에 가까울수록 구조가 같습니다.',
  sharpnessNote: '잡음이 늘어도 커집니다. 선명해졌다는 뜻으로 읽지 마십시오.',
  metricsLimit:
    '이 수치는 이 프로젝트의 검증·시험 사진에서 목표 사진과 얼마나 가까운지를 잰 것이며, 검사 정확도를 뜻하지 않습니다.',
  degradationTrained: '합성 열화로 학습했습니다',
  realTrained: '실제 입력 사진으로 학습했습니다',
  trainedOnlyHere:
    '밝기 저하를 학습한 모델은 밝기 저하가 없는 흐림·잡음만의 사진에서 오차가 크게 늘 수 있습니다.',
  perPhoto: '사진별 복원 전후',
  perPhotoToggle: '사진별 수치 보기',
  usePackage: '복원 모델의 파일과 예제 실행은 모델 패키지에서 받습니다.',
  openPackage: '모델 패키지 열기',
  packageLead:
    '선택한 복원 모델과 실행 예제를 zip으로 내려받아 다른 Python 환경에서 사진을 복원합니다. 학습 사진은 포함하지 않습니다.',
  packageBody:
    '원본과 다른 파일 이름을 지정해 파생 사진을 저장하십시오. 사진 복원은 합격·불합격을 판정하지 않습니다.',
  previewRestored: '복원한 사진 미리보기',
  previewTry: '사진에 직접 써 보기',
  previewTryLead: '이 복원 모델을 올린 사진에 적용해 원본과 비교해 봅니다.',

  // 사진과 이름표 (복원 프로젝트)
  dataTitle: '사진과 이름표',
  dataLead:
    '복원에 쓸 사진을 올립니다. 이름표는 없고, 쌍을 짓는 일은 학습 단계에서 합니다. 올린 사진은 원본 그대로 보관됩니다.',
  dataCount: (n: number) => `올린 사진 ${num(n)}장`,
  dataEmpty: '아직 올린 사진이 없습니다.',
  dataNext: '다음: 학습에서 사진 쌍을 고릅니다',
  dataPairsAt:
    '사진 쌍은 같은 장면의 복원할 사진과 기준 사진을 같은 방향·같은 크기로 정렬해 준비하십시오. 두 폴더(예: 기준, 입력)에 같은 파일 이름으로 넣어 폴더째 올리면 사진 이름 앞에 폴더 이름이 붙어(기준_장면01.png, 입력_장면01.png) 쌍을 고르기 쉽습니다.',
  dataLoading: '사진을 읽는 중…',
  dataFailed: '사진 목록을 읽지 못했습니다.',

  // 검사 영향 확인
  impactTitle: '검사 영향 확인',
  impactLead:
    '학습한 검사 모델이 검증·시험 사진을 보정 없이 판정할 때와 보정해서 판정할 때를 비교합니다. 모델과 검사 기준은 그대로 두고 전처리만 바꿉니다.',
  impactBack: '결과 확인',
  impactOpen: '검사 영향 확인',
  impactModel: '비교할 검사 모델',
  impactModeUnknown: '이 모델로 양품과 불량을 판정할 수 있는지 확인하지 못했습니다.',
  impactConfirm: (name: string, count: number) =>
    `‘${name}’ 모델로 시험 사진 ${num(count)}장을 보정 전후에 각각 판정합니다.`,
  impactEvidence: '시험 결과를 보고 보정 방법을 정했다면 새 사진으로 최종 성능을 확인하십시오.',
  impactSorting:
    '이 모델은 사진을 종류별로 분류합니다. 양품과 불량을 판정하지 않아 보정 전후의 불량 오분류와 과검출을 비교할 수 없습니다.',
  impactModelNone: '비교할 검사 모델이 없습니다. 먼저 학습하십시오.',
  impactModelUsed: '운영 모델',
  impactLatest: '최근 학습 · 운영 모델 미지정',
  impactRecipe: '비교할 보정',
  impactMethod: '보정 방법',
  compareLabel: '원본과 파생 사진 비교',
  impactRecipeFromProject: '프로젝트에 설정한 보정',
  impactRecipeOther: '다른 방법 고르기',
  impactRecipeNone:
    '비교할 보정이 없습니다. 방법을 고르거나 화질 개선에서 검사 전처리를 설정하십시오.',
  impactRun: '검사 영향 확인 실행',
  impactChecking: '검사 영향 확인 중…',
  impactRunning: '검증·시험 사진을 보정 전후로 판정하는 중… 사진 수에 따라 시간이 걸립니다.',
  impactFailed: '검사 영향을 확인하지 못했습니다.',
  impactTooFew: (validation: number, test: number) =>
    `이 모델은 검증 사진 ${num(validation)}장, 시험 사진 ${num(test)}장으로는 비교할 수 없습니다. 검증과 시험에 각각 양품과 불량 사진이 필요합니다.`,
  impactFirstSplit:
    '다른 모델을 고르거나 새 프로젝트의 첫 학습 전에 ‘학습 방식’에서 ‘학습·검증·시험 비율 정하기’를 선택하십시오. 첫 학습 뒤에는 비율을 바꿀 수 없습니다.',
  impactMorePhotos:
    '다른 모델을 고르거나 양품과 불량 사진을 더 모아 다시 학습하십시오. 분류 기본 설정은 이름표가 있는 사진이 30장 이상일 때 시험 사진을 따로 둡니다.',
  impactFrozen:
    '모델을 학습할 때 정해진 검증·시험 사진만 씁니다. 그 뒤에 사진이나 이름표를 바꿨다면 다시 학습하십시오.',
  impactDescriptors: '시험 사진 수',
  impactTotals: (split: string, total: number, defects: number) =>
    `${split} ${num(total)}장 (불량 ${num(defects)}장)`,
  impactNewTitle: '미검 위험이 커진 불량',
  impactNewLead:
    '보정 후 처음으로 양품으로 오분류하거나 합격 후보로 본 불량입니다. 재검에서 합격으로 바뀐 불량도 포함합니다.',
  impactNewNone: '미검 위험이 커진 불량은 없습니다.',
  impactNewSome: (n: number) => `미검 위험이 커진 불량 ${num(n)}장`,
  impactRecovered: (n: number) => `보정으로 다시 잡힌 불량 ${num(n)}장`,
  impactChanged: (n: number) => `판정이 바뀐 사진 ${num(n)}장`,
  impactActions: (n: number) => `판정이 바뀐 사진 ${num(n)}장 보기`,
  impactPhoto: '판정이 바뀐 사진',
  impactUnknownPhoto: '현재 목록에 없는 사진',
  impactOriginal: '원본 이름표',
  impactDefective: '불량',
  impactNormal: '양품',
  impactVerdict: { OK: '합격', NG: '불합격', REVIEW: '재검' },
  impactMissedReview: '재검(양품으로 본 불량)',
  impactReviewNote:
    '양품으로 본 불량에는 판정 기준을 적용하면 합격 후보가 되는 불량과 양품으로 오분류해 재검으로 보낸 불량을 모두 포함합니다.',
  impactPreview: '보정 전후 보기',
  impactPrev: '이전 사진',
  impactNext: '다음 사진',
  impactPolicy:
    '표는 같은 사진에 보정만 바꿔 적용한 모의 비교입니다. 폴더 검사에는 모델 학습 때 정한 보정을 씁니다.',
  impactLearnedPolicy:
    '표의 재검은 모델이 판정을 보류한 사진 수입니다. 학습형 보정을 적용한 모델로 실제 검사할 때는 모든 사진을 재검으로 보냅니다.',
  impactNoIds:
    '바뀐 사진의 목록은 나오지 않고 장수만 표시됩니다. 폴더 검사에는 해당 모델을 학습할 때 정한 보정이 적용됩니다.',
  impactMissed: '양품으로 본 불량',
  impactMissedHelp: '재검으로 보낸 오분류 포함',
  impactFalse: '과검출 (양품을 불합격)',
  impactFalseHelp: '양품인데 불합격으로 판정한 사진',
  impactReview: '재검',
  impactReviewHelp: '모델이 판정을 보류한 사진',
  impactWithout: '보정 없이',
  impactWith: '보정하여',
  impactChange: '변화',
  previewMismatch:
    '받은 미리보기가 요청한 사진 또는 보정 설정과 다릅니다. 사진과 설정을 확인하고 다시 시도하십시오.',
  impactMismatch:
    '받은 결과가 요청한 모델 또는 보정 설정과 다릅니다. 모델과 설정을 확인하고 검사 영향 확인을 다시 실행하십시오.',
  impactMs: '사진당 평균 시간',
  impactMsValue: (ms: number | null | undefined) =>
    ms == null || !Number.isFinite(ms) || ms < 0
      ? '기록 없음'
      : ms < 0.1
        ? '0.1 ms 미만'
        : timing.ms(ms),
  impactMsUse: '추천 기준에서 제외',
  impactMsContext: ({
    device,
    photoSize,
    photoSizesVary,
    warmupPerMethod,
  }: Pick<EnhancementAudit, 'device' | 'photoSize' | 'photoSizesVary' | 'warmupPerMethod'>) =>
    [
      device ? timing.device(device) : '판정 장치 기록 없음',
      photoSizesVary
        ? '원본 사진 크기가 서로 다름'
        : photoSize
          ? `원본 사진 ${num(photoSize.width)}×${num(photoSize.height)}`
          : '원본 사진 크기 기록 없음',
      warmupPerMethod && warmupPerMethod > 0
        ? `보정 전후 각각 준비 판정 ${num(warmupPerMethod)}장 제외`
        : '준비 판정 기록 없음',
    ].join(' · '),
  impactMsNote:
    '서버에서 사진을 읽기 시작해 판정을 마칠 때까지 잰 시간입니다. 서버 부하에 따라 달라집니다.',
  worse: '늘었습니다',
  better: '줄었습니다',
  same: '같습니다',
  verdictRecommended:
    '이 검증·시험 사진에서는 양품으로 본 불량·과검출·재검이 늘지 않고 일부 줄었습니다',
  verdictRecommendedNote:
    '이 결과는 이 프로젝트의 검증·시험 사진에서만 확인했습니다. 새 사진에서도 같다는 보장은 없습니다.',
  verdictNot: '이 보정을 추천하지 않습니다',
  why: {
    incomplete:
      '보정 전후의 검사 장수가 빠졌거나 서로 맞지 않아 양품으로 본 불량을 확인할 수 없습니다. 이 보정을 적용하지 말고 검사 영향 확인을 다시 실행하십시오.',
    missed_increased: '양품으로 본 불량이 늘었습니다. 한 장이라도 늘면 추천하지 않습니다.',
    new_misses:
      '보정 후 미검 위험이 커진 불량이 있습니다. 양품으로 본 불량의 전체 장수가 같아도 이런 사진이 있으면 추천하지 않습니다.',
    learned: '학습형 보정은 추천 대상이 아닙니다. 자동 판정 대신 재검으로 보냅니다.',
    no_benefit:
      '검증·시험에서 양품으로 본 불량·과검출·재검 중 하나라도 늘거나 모두 그대로이면 추천하지 않습니다.',
    server_declined: '이 보정은 추천 조건을 채우지 못했습니다.',
  } as Record<NotRecommendedWhy, string>,
  contradiction: '서버의 추천이 검사 기준과 달라 추천으로 표시하지 않습니다.',
  /** 지원 문의용. 화면에는 보이지 않고 title 속성으로만 붙는다. */
  reasonCode: (code: string) => `사유 코드 ${code}`,
  impactLimit:
    '추천은 보정을 켜도 된다는 허가가 아니라, 이 사진들에서 나빠지지 않았다는 확인입니다. 학습형 보정은 추천 대상이 아닙니다.',
  stableOriginals: '이 비교에서는 원본 사진과 모델에 저장된 보정 설정을 바꾸지 않습니다.',
};

/** 서버가 화질 개선 경로에서 주는 code → 화면 문장 */
export const enhancementErrors: Record<string, string> = {
  enhancement_graph_unavailable:
    '이 보정에 필요한 모델 파일이 서버에 없습니다. 관리자에게 문의하십시오.',
  enhancement_engine_unavailable:
    '이 서버에는 화질 개선(사진 쌍 복원) 학습 환경이 설치되어 있지 않습니다. 관리자에게 문의하십시오.',
  enhancement_engine_conflict:
    '선택한 모델이나 학습 설정은 화질 개선 전처리와 함께 쓸 수 없습니다. 전처리를 끄거나 일반 모델로 바꾸십시오.',
  enhancement_geometry:
    '검출과 분할은 사진 크기를 바꾸는 보정을 쓸 수 없습니다. 크기를 유지하는 방법을 고르십시오.',
  enhancement_failed: '사진을 보정하지 못했습니다. 사진 파일을 확인하십시오.',
  enhancement_split_changed:
    '모델이 학습한 때의 분할과 지금의 사진·이름표가 다릅니다. 이 모델로는 확인할 수 없으니 다시 학습하십시오.',
  enhancement_split_overlap:
    '검증·시험 사진이 복원 학습에 쓰였습니다. 같은 사진으로 복원을 학습하고 검사 영향을 확인할 수 없습니다.',
  enhancement_audit_labels: '검증과 시험에 각각 양품과 불량 사진이 있어야 비교할 수 있습니다.',
  enhancement_audit_failed:
    '검증·시험 사진에서 판정 비교를 끝내지 못했습니다. 사진 파일이 바뀌었는지 확인하십시오.',
  enhancement_mismatch: '학습 기록과 모델 파일의 화질 개선 설정이 달라 판정하지 않았습니다. 모델 담당자에게 다시 학습해 달라고 요청하십시오.',
  invalid_restoration_pair: '같은 장면의 서로 다른 입력 사진과 목표 사진을 지정하십시오.',
  scene_conflict:
    '같은 사진이나 같은 부품이 서로 다른 장면에 들어 있습니다. 한 장면으로 묶으십시오.',
  too_few_scenes: '학습·검증·시험으로 나누려면 서로 다른 장면이 6개 이상 필요합니다.',
  unsupported_model:
    '일반 분류·검출·분할 모델을 고르십시오. 패치 모델은 이 비교를 지원하지 않습니다.',
  normal_label_required:
    '불량 오분류와 과검출을 비교하려면 양품과 불량을 판정하는 모델이 필요합니다.',
  model_not_ready: '복원 모델 파일을 찾을 수 없습니다.',
  enhancement_options_required: '사진 쌍 복원 설정을 확인하십시오.',
};
