import type { LabelExportFormat } from './api/exchange';
import { lifecycleErrors } from './messages.lifecycle';
import { lineErrors } from './messages.line';
import { readingErrors } from './messages.reading';
import { enhancementErrors } from './messages.enhancement';

/** 사이트 기능(사전 박스, 라벨 교환, 보관, 현장 검사, 문자 읽기, 서버 상태)의 문구. 어조는 합니다체. */

type SiteError = string | ((server: string, details?: Record<string, unknown>) => string);

export const siteErrors: Record<string, SiteError> = {
  ...lifecycleErrors,
  ...lineErrors,
  ...readingErrors,
  ...enhancementErrors,
  // 엔진마다 다른 code를 서버가 준다. 어느 환경이 없는지 말한다.
  anomaly_engine_unavailable:
    '서버에 정상 사진으로 이상 영역을 찾는 학습 환경이 준비되어 있지 않습니다. 관리자에게 문의하십시오.',
  patch_engine_unavailable:
    '서버에 패치 모델(실험용) 학습 환경이 준비되어 있지 않습니다. 관리자에게 문의하십시오.',
  rfdetr_engine_unavailable:
    '서버에 회전 박스 학습 환경이 준비되어 있지 않습니다. 회전 박스를 쓰지 않는 모델은 만들 수 있습니다. 관리자에게 문의하십시오.',
  direction_disabled:
    '방향 있음 설정이 꺼져 있어 머리 방향을 저장할 수 없습니다. 사진과 이름표에서 방향 있음을 먼저 켜십시오.',
  missing_rotated_box:
    '확인한 사진의 모든 박스가 회전 박스여야 합니다(회전 박스 모델 학습, DOTA·YOLO OBB·LabelMe 회전 내보내기). 축 정렬 박스를 회전 박스로 바꾸거나 지우십시오.',
  invalid_class:
    '클래스(불량 종류) 이름에 공백이 있어 DOTA로 내보낼 수 없습니다. 이름표에서 공백을 없애십시오.',
  missing_axis:
    '길쭉한 부품(긴 변이 짧은 변의 1.05배보다 긴 박스)의 회전 박스가 학습 사진에 하나 이상 필요합니다.',
  alignment_review:
    '이 사진은 축을 맞출 수 없어 사람이 확인해야 합니다. 부품이 하나이고 길쭉하며 확신이 충분해야 축을 맞춥니다.',
  webhook_disabled: '통보가 꺼져 있어 시험 전송을 보낼 수 없습니다. 주소를 저장해 통보를 켜십시오.',
  prelabel_stale:
    '사진이나 이름표가 다른 곳에서 바뀌었습니다. 최신 사진과 사전 박스를 다시 불러왔습니다. 확인한 뒤 다시 진행하십시오.',
  proposal_decided: '이미 검수한 사전 박스입니다. 최신 상태를 다시 불러왔습니다.',
  operation_conflict: '같은 요청 번호로 다른 검수 동작을 보냈습니다. 사진을 다시 여십시오.',
  calibration_required: '이 모델의 검증 사진으로 예산 보정을 먼저 진행하십시오.',
  insufficient_validation: '검증 사진이 부족해 사전 박스 예산을 계산할 수 없습니다.',
  no_prelabel_photos:
    '사전 박스를 만들 사진이 없습니다. 확인하지 않았고 박스가 없는 사진이 필요합니다.',
  unsupported_detector: '사전 박스는 YOLOX 위치 검출 모델에서만 만들 수 있습니다.',
  detection_required: '사전 박스는 불량 위치 찾기 프로젝트에서만 사용할 수 있습니다.',
  prelabel_unavailable: '사전 박스 작업을 시작하지 못했습니다. 잠시 뒤 다시 시도하십시오.',
  invalid_box: '박스가 사진 범위를 벗어났거나 개수가 한도를 넘었습니다.',
  preview_expired:
    '올려 둔 미리보기 자료가 없습니다(마지막 미리보기에서 30분이 지났거나 다른 곳에서 정리됨). 미리보기를 다시 실행하십시오.',
  preview_changed:
    '사진, 이름표 또는 프로젝트가 미리보기 뒤에 바뀌었습니다. 미리보기를 다시 실행하십시오.',
  invalid_labels: (_server, details) =>
    `이름표의 형식 또는 사진 크기를 확인하십시오.${typeof details?.relativePath === 'string' ? ` 문제가 있는 파일: ${details.relativePath}` : ''}`,
  multiple_image_labels:
    '분류 사진 한 장에는 이름표가 하나만 있어야 합니다. 이름을 하나로 합치거나 건너뛰십시오.',
  invalid_mask_class: '마스크에 사용할 불량 종류가 너무 많습니다.',
  unsupported_task: '이 프로젝트 종류에서는 이름표를 가져올 수 없습니다.',
  too_many_files: '파일이 너무 많습니다. 폴더를 나누어 가져오십시오.',
};

export const prelabel = {
  title: '사전 박스',
  lead: '학습을 마친 모델이 아직 확인하지 않은 사진에 박스를 미리 그려 둡니다. 제안은 사람이 채택하기 전까지 이름표로 세지 않습니다.',
  noModel: '학습을 마친 모델이 없습니다. 모델을 만든 뒤 사전 박스를 사용할 수 있습니다.',
  loading: '예산을 확인하는 중입니다.',
  loadFailed: '예산을 불러오지 못했습니다.',
  notCalibrated:
    '이 모델은 아직 검증 사진으로 예산을 계산하지 않았습니다. 계산은 검증 사진을 한 번 추론하며 사진이 많으면 몇 분 걸립니다.',
  insufficient: (photos: number, minPhotos: number, defects: number, minDefects: number) =>
    `검증 사진이 부족해 예산을 계산할 수 없으므로 사전 박스를 만들 수 없습니다. 검증 사진 ${photos}장(최소 ${minPhotos}장), 결함이 있는 검증 사진 ${defects}장(최소 ${minDefects}장)입니다. 사진과 박스를 더 확인한 뒤 다시 학습하십시오.`,
  calibrate: '예산 계산',
  calibrating: (done: number, total: number) =>
    total
      ? `검증 사진 ${done} / ${total}장으로 예산을 계산하는 중입니다.`
      : '예산 계산을 준비하는 중입니다.',
  budgetTitle: '사진 한 장에 허용할 잘못된 박스 수',
  budgetHelp:
    '숫자가 작을수록 제안이 적고 정확하지만 놓치는 결함이 늘어납니다. 아래 값은 검증 사진 평균이며 새 사진은 다를 수 있습니다.',
  budgetLabel: (n: number) => `사진당 잘못된 박스 ${n}개`,
  budgetRow: (recall: string, median: number, p90: number) =>
    `결함 위치 적중 ${recall} · 사진당 제안 중앙값 ${median}개, 상위 10% 사진 ${p90}개`,
  budgetNoProposals: () => '이 예산에서는 표시할 제안이 없습니다.',
  budgetMeasured: (fp: number, iou: string) =>
    `검증 사진의 실제 잘못된 박스 평균 ${fp.toFixed(2)}개 · 박스 겹침 0.5 기준 적중 ${iou}`,
  truncated: (n: number) => `제안이 상한에 걸린 사진 ${n}장`,
  start: '사전 박스 만들기',
  startNote:
    '확인하지 않았고 박스가 없는 사진에 만듭니다. 사진을 건너뛰어도 기존 이름표는 바뀌지 않습니다.',
  starting: '시작하는 중입니다.',
  progress: (done: number, total: number) => `사전 박스를 만드는 중입니다. ${done} / ${total}장`,
  cancel: '중지',
  cancelling: '중지하는 중입니다. 지금 처리 중인 사진까지 마치면 멈춥니다.',
  cancelled: '사전 박스 만들기를 중지했습니다. 이미 만든 사진의 제안은 남아 있습니다.',
  failed: '사전 박스를 만들지 못했습니다.',
  done: (n: number) =>
    `사진 ${n}장에 사전 박스를 만들었습니다. 사진을 열어 제안을 확인하십시오. 제안은 채택하기 전까지 이름표로 세지 않습니다.`,
  doneCalibration: '예산 계산을 마쳤습니다. 허용할 잘못된 박스 수를 고르십시오.',
  retry: '다시 시도',

  // 편집기
  proposals: '사전 박스',
  proposalsOf: (pending: number, total: number) => `확인 대기 ${pending}개 / 제안 ${total}개`,
  notCounted: '채택하기 전까지 이름표로 세지 않습니다.',
  certain: '확실',
  ambiguous: '애매',
  noProposals: '이 사진에는 제안이 없습니다. 결함이 없으면 사진 확인을 완료하십시오.',
  noBatch: '이 사진에는 사전 박스가 없습니다.',
  accept: '채택',
  editAccept: '수정 후 채택',
  reject: '제외',
  nextProposal: '다음 제안',
  nextPhoto: '다음 사진',
  confirmPhoto: '사진 확인 완료',
  confirmed: (by: string | null) =>
    by ? `${by}님이 확인을 완료했습니다.` : '확인을 완료했습니다.',
  editing:
    '수정 중입니다. 화살표로 옮기고 Shift와 화살표로 크기를 바꾼 뒤 Enter로 채택하십시오. Esc는 취소입니다.',
  proposalAria: (cls: string, certainty: string, score: number, selected: boolean) =>
    `사전 박스 ${cls}, ${certainty}, 점수 ${score.toFixed(2)}${selected ? ', 선택됨' : ''}`,
  confirmBlocked: '확인 대기 중인 제안을 채택하거나 제외한 뒤 사진 확인을 완료할 수 있습니다.',
  truncatedPhoto: '이 사진은 제안 수가 상한에 걸려 일부가 보이지 않을 수 있습니다.',
  warningTitle: '확인 사항',
  keys: '키보드: A 채택 · E 수정 후 채택 · R 제외 · N 다음 제안 · ]  다음 사진 · C 사진 확인 완료',
  staleReloaded: '최신 사진과 사전 박스를 다시 불러왔습니다.',
  reviewFailed: '검수를 기록하지 못했습니다.',
  activeTime: (ms: string) => `활성 검수 시간 ${ms}`,
  counters: (c: { accepted: number; edited: number; rejected: number; added: number }) =>
    `채택 ${c.accepted}(수정 ${c.edited}) · 제외 ${c.rejected} · 직접 추가 ${c.added}`,
  history: (n: number) => (n > 1 ? `이전 생성 ${n - 1}회 기록이 있습니다.` : ''),
  warnings: {
    large_box: (ratio?: number) =>
      `면적이 넓은 박스가 있습니다${ratio ? ` (사진의 ${Math.round(ratio * 100)}%)` : ''}. 긴 띠 모양의 결함이면 경계를 함께 확인하십시오.`,
    duplicate_across_splits:
      '같은 사진이 학습과 검증에 나뉘어 있습니다. 평가 숫자가 실제보다 좋게 나올 수 있습니다.',
    possible_missing_label:
      '이 사진을 학습에서 제외한 다른 모델 두 개가 같은 위치를 결함으로 봤습니다. 빠진 이름표일 수 있습니다.',
    unknown: '확인할 사항이 있습니다. 사진을 다시 확인하십시오.',
  } as Record<string, string | ((ratio?: number) => string)>,
};

/** 사진과 이름표 제목 줄의 도구 메뉴 */
export const dataTools = {
  tools: '도구',
  importLabels: '이름표 가져오기',
  exportLabels: '이름표 내보내기',
  synthetic: '결함 사진 생성',
  advanced: '고급',
  close: '닫기',
  drawerTitle: {
    import: '이름표 가져오기',
    export: '이름표 내보내기',
    synthetic: '결함 사진 생성',
  },
};

export const exchange = {
  importLead:
    '다른 도구에서 만든 이름표를 사진과 함께 가져옵니다. 미리보기를 확인하고 "가져오기"를 누르기 전까지 아무것도 저장하지 않습니다.',
  importHeading: '이름표 가져오기',
  exportHeading: '이름표 내보내기',
  close: '닫기',
  formats: {
    coco: 'COCO',
    yolo: 'YOLO',
    voc: 'Pascal VOC',
    folders: '폴더 이름',
    labelme: 'LabelMe',
    dota: 'DOTA (회전 박스)',
    yolo_obb: 'YOLO OBB (회전 박스)',
  } as Record<string, string>,
  formatHelp: {
    coco: '사진과 annotations.json을 함께 고릅니다. 다각형과 RLE 마스크를 읽습니다.',
    yolo: '사진, 같은 이름의 .txt와 classes.txt 또는 data.yaml을 함께 고릅니다.',
    voc: '사진과 같은 이름의 .xml을 함께 고릅니다.',
    folders: '폴더 이름이 이름표인 사진 폴더입니다. 분류는 폴더 이름을 이름표로 씁니다.',
    labelme:
      '사진과 같은 이름의 LabelMe .json을 함께 고릅니다. 검출은 꼭짓점 4개의 다각형을 회전 박스로 읽습니다.',
    dota: '사진과 같은 이름의 DOTA .txt(꼭짓점 4개의 좌표, 이름, 난이도)를 함께 고릅니다. 클래스(불량 종류) 이름에는 공백이 없어야 합니다.',
    yolo_obb:
      '사진, 같은 이름의 .txt(이름표 번호와 정규화한 꼭짓점 4개)와 classes.txt 또는 data.yaml을 함께 고릅니다.',
  } as Record<string, string>,
  rotatedImportNote:
    'COCO는 중심·폭·높이·시계 방향 각도의 5개 값 박스와 다각형·마스크를 회전 박스로 읽습니다. 축에 평행한 숫자 네 개의 박스만으로는 내부 물체의 기울기를 알 수 없으므로 축 정렬 박스로 들어옵니다.',
  firstCornerAtHead: '첫 꼭짓점이 머리 쪽이라는 작성 규약을 확인했습니다',
  headCornerOff:
    '이 프로젝트는 방향 있음이 꺼져 있어 머리 방향 없이 가져옵니다. 점 순서만으로 머리를 정하지 않습니다.',
  directionRestore:
    '방향을 보존해 다시 가져오려면 내보낼 때 함께 만들어진 photos.json도 같이 고르십시오(COCO·LabelMe·DOTA·YOLO OBB).',
  rotatedExportNote:
    'DOTA·YOLO OBB·LabelMe(회전)는 모든 박스가 회전 박스일 때만 내보냅니다. 축 정렬 박스가 있으면 내보낼 수 없습니다. COCO는 일반 박스 좌표와 꼭짓점 4개를 함께 기록하고, 머리 방향은 함께 내려받는 photos.json에 남습니다.',
  exportLabel: {
    coco: 'COCO로 내보내기',
    yolo: 'YOLO로 내보내기',
    yolo_obb: 'YOLO OBB로 내보내기',
    dota: 'DOTA로 내보내기',
    labelme: 'LabelMe(회전)로 내보내기',
  } as Record<LabelExportFormat, string>,
  formatLabel: '파일 형식',
  source: '가져올 곳',
  pickFolder: '폴더 고르기',
  pickedFiles: (n: number) => `파일 ${n}개를 골랐습니다.`,
  serverFolder: '서버에 등록된 폴더',
  noServerFolders: '서버에 등록된 입력 폴더가 없습니다. 폴더를 직접 고르십시오.',
  chooseServerFolder: '폴더를 고르십시오',
  reviewedLabel: '가져온 이름표의 상태',
  unreviewed: '확인하지 않은 이름표로 가져오기 (권장)',
  unreviewedHelp: '가져온 뒤에도 사람이 한 장씩 확인해야 학습에 쓰입니다.',
  reviewed: '확인한 이름표로 가져오기',
  reviewedHelp: '검토를 마친 이름표일 때만 고르십시오. 바로 학습에 쓰입니다.',
  preview: '미리보기',
  previewAgain: '매핑을 적용해 다시 미리보기',
  previewing: '자료를 점검하는 중입니다. 아직 아무것도 저장하지 않았습니다.',
  previewTitle: '미리보기 결과',
  nothingSaved: '아직 아무것도 저장하지 않았습니다.',
  photos: (n: number) => `사진 ${n}장`,
  mapTitle: '이름표 정리',
  mapHelp:
    '이름을 바꾸거나, 같은 이름으로 바꿔 합치거나, 건너뛸 수 있습니다. 바꾼 뒤에는 미리보기를 다시 실행하십시오.',
  mapRow: (name: string) => `${name} 이름표`,
  mapCount: (n: number) => `${n}개`,
  mapTarget: (name: string) => `${name}의 새 이름`,
  mapSkip: '건너뛰기',
  mapSkipAria: (name: string) => `${name} 건너뛰기`,
  mapChanged: '매핑을 바꿨습니다. 미리보기를 다시 실행해야 가져올 수 있습니다.',
  resultTitle: '가져온 뒤의 이름표',
  collision: (source: string, existing: string) =>
    `'${source}'은(는) 프로젝트에 이미 있는 '${existing}' 이름표와 같은 이름으로 취급되어 합쳐집니다.`,
  unmatched: (n: number) =>
    `짝을 찾지 못한 파일 ${n}개는 이름표 없이 들어옵니다. 분류에서 이름표가 둘 이상인 사진도 여기에 들어갑니다.`,
  clipped: (n: number, files: number) =>
    `일부가 사진 밖에 있는 도형 ${n}개는 사진 가장자리에서 잘라 가져옵니다 (파일 ${files}개). 확인 상태는 요청한 대로 둡니다.`,
  outside: (n: number, photos: number) =>
    `완전히 벗어나거나 면적이 없는 도형 ${n}개는 가져오지 않습니다 (파일 ${photos}개). 그 사진은 확인 대기로 남습니다.`,
  /** 적용 전 한 줄: 잘라 가져오거나 빼는 도형이 있을 때 */
  geometryBefore: '가져오기 전에 확인하십시오: 사진 밖으로 나간 도형이 있습니다.',
  empty: (n: number) => `이름표가 없는 사진 ${n}장은 이름표 없이 들어옵니다.`,
  duplicates: (n: number) => `이미 있는 사진과 같은 사진 ${n}장이 있습니다. 중복으로 표시됩니다.`,
  showFiles: '파일 이름 보기',
  importButton: '가져오기',
  importing: '가져오는 중입니다.',
  cancel: '취소',
  cancelling: '취소를 요청했습니다. 저장이 시작되기 전이면 아무것도 저장하지 않습니다.',
  cancelled: '가져오기를 취소했습니다. 저장된 것은 없습니다.',
  cancelledLate: '취소가 늦어 가져오기가 이미 끝났습니다.',
  imported: (n: number, reviewed: boolean) =>
    reviewed
      ? `사진 ${n}장을 확인한 이름표로 가져왔습니다.`
      : `사진 ${n}장을 가져왔습니다. 아직 확인하지 않은 이름표이므로 사진마다 확인하십시오.`,
  skipped: (n: number) => `건너뛴 파일 ${n}개`,
  failed: '가져오지 못했습니다.',
  appliedTitle: '가져오기를 마쳤습니다',
  appliedWhere: (task: 'classification' | 'detection' | 'segmentation') =>
    task === 'classification'
      ? '사진은 이름표 칸에 들어갔습니다. 서랍을 닫으면 사진과 이름표 화면에서 볼 수 있습니다.'
      : '사진과 이름표가 프로젝트에 저장되었습니다. 서랍을 닫으면 사진과 이름표 화면에서 볼 수 있습니다.',
  appliedLabels: '들어간 이름표',
  appliedReviewed: '확인한 이름표로 들어갔습니다. 바로 학습에 쓰입니다.',
  appliedUnreviewed: '아직 확인하지 않은 이름표입니다. 사진마다 확인해야 학습에 쓰입니다.',
  appliedAgain:
    '같은 자료를 다시 가져오려면 폴더를 다시 고르고 미리보기부터 하십시오. 이미 있는 사진은 미리보기에서 중복으로 알려 줍니다. 이 화면의 가져오기 단추는 다시 누를 수 없습니다.',
  another: '다른 자료 가져오기',
  skippedFiles: (n: number) => `가져오지 않은 파일 ${n}개`,
  empty_pick: '파일을 먼저 고르십시오.',
  exportLead:
    '이 프로젝트의 이름표를 zip으로 내려받습니다. photos.json이 원래 사진 이름·ID와 교환용 경로를 연결합니다.',
  exportCoco: 'COCO로 내보내기',
  exportYolo: 'YOLO로 내보내기',
  exportNote: {
    classification: '분류는 사진 수준의 이름표로 내보냅니다. YOLO는 이름표별 폴더 경로를 씁니다.',
    detection:
      '검출은 박스를 내보냅니다. 축 정렬 박스는 COCO·YOLO로, 회전 박스는 회전 형식으로 내보냅니다.',
    segmentation:
      '분할의 COCO는 마스크 픽셀을 보존합니다. YOLO는 바깥 윤곽 다각형으로 근사하며 내부 구멍은 채워집니다.',
  } as Record<string, string>,
  exporting: '내보내는 중입니다.',
  exported: (name: string) => `${name}을(를) 내려받았습니다.`,
};
