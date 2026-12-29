import { scorePercentText } from './domain/thresholdText';
import type { LabelExportFormat } from './api/exchange';
import { lifecycleErrors } from './messages.lifecycle';
import { lineErrors } from './messages.line';
import { readingErrors } from './messages.reading';
import { enhancementErrors } from './messages.enhancement';
import { num } from './domain/num';

/** 사이트 기능(사전 박스, 라벨 교환, 보관, 현장 검사, 문자 읽기, 서버 상태)의 문구. 어조는 합니다체. */

type SiteError = string | ((server: string, details?: Record<string, unknown>) => string);

const tooManyFiles =
  '사진과 이름표 파일을 합해 5,000개까지 가져올 수 있습니다. 사진과 이름표의 짝을 맞춰 폴더를 나누십시오.';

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
    '회전 박스 모델을 학습하려면 확인한 사진의 모든 박스가 회전 박스여야 합니다. DOTA나 YOLO OBB로 내보내려면 내보낼 박스가 모두 회전 박스여야 합니다. 축 정렬 박스도 함께 내보내려면 LabelMe나 COCO를 고르십시오.',
  invalid_class:
    '클래스(불량 종류) 이름에 공백이 있어 DOTA로 내보낼 수 없습니다. 이름표에서 공백을 없애십시오.',
  missing_axis:
    '길쭉한 부품(긴 변이 짧은 변의 1.05배보다 긴 박스)의 회전 박스가 학습 사진에 하나 이상 필요합니다.',
  alignment_review:
    '이 사진은 축을 맞출 수 없어 사람이 확인해야 합니다. 부품이 하나이고 길쭉하며 확신이 충분해야 축을 맞춥니다.',
  webhook_disabled: '통보가 꺼져 있어 시험 전송을 보낼 수 없습니다. 주소를 저장해 통보를 켜십시오.',
  prelabel_stale:
    '사진이나 이름표가 다른 곳에서 바뀌었습니다. 최신 사진과 사전 박스를 다시 불러왔습니다. 확인한 뒤 다시 진행하십시오.',
  proposals_pending: '확인 대기 중인 제안을 채택하거나 제외한 뒤 사진 확인을 완료하십시오.',
  proposal_decided: '이미 검수한 사전 박스입니다. 최신 상태를 다시 불러왔습니다.',
  operation_conflict: '같은 요청 번호로 다른 검수 동작을 보냈습니다. 사진을 다시 여십시오.',
  calibration_required: '이 모델의 검증 사진으로 사전 박스 기준을 먼저 계산하십시오.',
  insufficient_validation: '검증 사진이 부족해 사전 박스 기준을 계산할 수 없습니다.',
  no_prelabel_photos:
    '사전 박스를 만들 사진이 없습니다. 확인하지 않았고 박스가 없는 사진이 필요합니다.',
  unsupported_detector: '사전 박스는 YOLOX 위치 검출 모델에서만 만들 수 있습니다.',
  detection_required: '사전 박스는 불량 위치 찾기 프로젝트에서만 사용할 수 있습니다.',
  prelabel_unavailable: '사전 박스 작업을 시작하지 못했습니다. 잠시 뒤 다시 시도하십시오.',
  invalid_box: '박스가 사진 범위를 벗어났거나 개수가 한도를 넘었습니다.',
  duplicates_only: '중복 사진을 제외하면 가져올 사진이 없습니다.',
  label_staging_full:
    '이 프로젝트의 미리보기 임시 보관 한도(256 MiB)를 넘습니다. 이전 자료의 마지막 미리보기에서 30분이 지난 뒤 다시 시도하거나 서버에 등록된 폴더를 사용하십시오.',
  preview_expired:
    '이 설정으로 미리 본 지 30분이 지났거나 임시 보관한 자료가 없습니다. 미리보기를 다시 실행하십시오.',
  preview_changed:
    '사진, 이름표 또는 프로젝트가 미리보기 뒤에 바뀌었습니다. 미리보기를 다시 실행하십시오.',
  invalid_labels: (_server, details) =>
    details?.reason === 'name_conflict'
      ? _server
      : details?.reason === 'unsupported_format'
        ? exchange.unsupportedLabel
        : details?.reason === 'file_too_large'
          ? `사진과 이름표 파일은 각각 50 MiB까지 가져올 수 있습니다.${typeof details.relativePath === 'string' ? ` 한도를 넘는 파일은 ‘${details.relativePath}’입니다.` : ''}`
          : `이름표의 형식 또는 사진 크기를 확인하십시오.${typeof details?.relativePath === 'string' ? ` 문제가 있는 파일: ${details.relativePath}` : ''}`,
  multiple_image_labels:
    '분류 사진 한 장에는 이름표가 하나만 있어야 합니다. 이름을 하나로 합치거나 건너뛰십시오.',
  invalid_mask_class: '마스크에 사용할 불량 종류가 너무 많습니다.',
  unsupported_task: '이 프로젝트 종류에서는 이름표를 가져올 수 없습니다.',
  label_spellings:
    '같게 보이는 이름표가 있어 가져오지 않았습니다. 각 철자의 새 이름을 정하거나 건너뛴 뒤 미리보기를 다시 실행하십시오.',
  too_many_files: tooManyFiles,
};

export const prelabel = {
  title: '사전 박스',
  lead: '학습을 마친 모델이 아직 확인하지 않은 사진에 박스를 미리 그려 둡니다. 제안은 사람이 채택하기 전까지 이름표로 세지 않습니다.',
  noModel: '학습을 마친 모델이 없습니다. 모델을 만든 뒤 사전 박스를 사용할 수 있습니다.',
  loading: '사전 박스 기준을 확인하는 중입니다.',
  loadFailed: '사전 박스 기준을 불러오지 못했습니다.',
  notCalibrated:
    '이 모델은 아직 사전 박스 기준을 계산하지 않았습니다. 검증 사진에서 불량 위치를 얼마나 찾는지, 잘못된 박스가 얼마나 생기는지 확인합니다. 사진이 많으면 몇 분 걸립니다.',
  insufficient: (
    photos: number,
    minPhotos: number,
    defects: number,
    minDefects: number,
    needed?: number,
  ) =>
    `검증 사진이 부족해 사전 박스를 만들 수 없습니다. 검증 사진 ${num(photos)}장(최소 ${num(minPhotos)}장), 불량이 있는 검증 사진 ${num(defects)}장(최소 ${num(minDefects)}장)입니다. ${needed ? `지금 분할 비율에서는 확인을 마친 사진이 모두 약 ${num(needed)}장 있어야 검증 사진이 ${num(minPhotos)}장이 됩니다. ` : ''}사진과 박스를 더 확인한 뒤 다시 학습하십시오.`,
  calibrate: '검증 사진으로 사전 박스 기준 계산',
  calibrating: (done: number, total: number) =>
    total
      ? `검증 사진 ${num(done)} / ${num(total)}장으로 사전 박스 기준을 계산하는 중입니다.`
      : '사전 박스 기준 계산을 준비하는 중입니다.',
  budgetTitle: '검증 사진 한 장당 허용할 잘못된 박스 수의 평균',
  budgetHelp:
    '어느 불량의 위치도 짚지 못한 제안만 잘못된 박스로 셉니다. 같은 불량을 여러 번 짚은 제안은 여기에 포함되지 않습니다. 중복, 종류와 모양은 직접 확인하십시오. 허용 개수를 줄이면 불량을 더 놓칠 수 있습니다.',
  budgetLabel: (n: number) => `잘못된 박스 사진당 평균 ${num(n)}개 이하`,
  budgetRow: (recall: string, median: number, p90: number) =>
    `불량 위치를 찾은 비율 ${recall} · 사진당 제안 중앙값 ${num(median)}개, 상위 10% 사진 ${num(p90)}개`,
  budgetNoProposals: () => '이 기준에서는 표시할 제안이 없습니다.',
  budgetMeasured: (fp: number, iou: string) =>
    `검증 사진의 실제 잘못된 박스 평균 ${fp.toFixed(2)}개 · 박스 겹침 0.5 기준 적중 ${iou}`,
  truncated: (n: number) => `제안이 상한에 걸린 사진 ${num(n)}장`,
  start: '사전 박스 만들기',
  startNote:
    '확인하지 않았고 박스가 없는 사진에 만듭니다. 사진을 건너뛰어도 기존 이름표는 바뀌지 않습니다.',
  starting: '시작하는 중입니다.',
  progress: (done: number, total: number) =>
    `사전 박스를 만드는 중입니다. ${num(done)} / ${num(total)}장`,
  cancel: '중지',
  cancelling: '중지하는 중입니다. 지금 처리 중인 사진까지 마치면 멈춥니다.',
  cancelled: (calibrating: boolean, done: number, total: number) => {
    const action = calibrating ? '사전 박스 기준 계산을' : '사전 박스 만들기를';
    const count = total > 0 ? ` 사진 ${num(total)}장 중 ${num(done)}장을 처리했습니다.` : '';
    const kept = !calibrating && done > 0 ? ' 이미 만든 제안은 남아 있습니다.' : '';
    return `${action} 중지했습니다.${count}${kept}`;
  },
  failed: '사전 박스를 만들지 못했습니다.',
  done: (n: number) =>
    `사진 ${num(n)}장에 사전 박스를 만들었습니다. 사진을 열어 제안을 확인하십시오. 제안은 채택하기 전까지 이름표로 세지 않습니다.`,
  doneCalibration: '사전 박스 기준을 계산했습니다. 허용할 잘못된 박스 수를 고르십시오.',
  retry: '다시 시도',

  // 편집기
  proposals: '사전 박스',
  proposalsOf: (pending: number, total: number) =>
    `확인 대기 ${num(pending)}개 / 제안 ${num(total)}개`,
  notCounted: '채택하기 전까지 이름표로 세지 않습니다.',
  overlap: (index: number) =>
    `같은 종류의 ${num(index)}번 박스와 위치가 겹칩니다. 다른 불량을 가리키는지 확인한 뒤 채택하십시오.`,
  certain: '우선',
  ambiguous: '추가',
  groupGuide:
    '우선·추가는 검수 순서입니다. 처음에는 검증 사진에서 잘못된 박스가 사진당 평균 1개 이하인 기준을 충족한 제안을 먼저 표시합니다. 점수는 불량일 확률과 다를 수 있습니다.',
  selectOnly: '선택한 제안만',
  previousProposal: '이전 제안',
  selection: (n: number, cls: string, score: number) =>
    `제안 ${num(n)} · ${cls} · 점수 ${scorePercentText(score)}`,
  noProposals: '이 사진에는 제안이 없습니다. 불량이 없으면 사진 확인을 완료하십시오.',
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
    '제안을 수정 중입니다. 화살표로 이동하고 Ctrl 또는 Alt와 화살표로 크기를 조절하십시오. Shift를 함께 누르면 10픽셀씩 바뀝니다. Enter로 채택하고 Esc로 취소합니다.',
  proposalAria: (cls: string, certainty: string, score: number, selected: boolean) =>
    `사전 박스 ${cls}, ${certainty}, 점수 ${scorePercentText(score)}${selected ? ', 선택됨' : ''}`,
  confirmBlocked: '확인 대기 중인 제안을 채택하거나 제외한 뒤 사진 확인을 완료할 수 있습니다.',
  truncatedPhoto: '이 사진은 제안 수가 상한에 걸려 일부가 보이지 않을 수 있습니다.',
  warningTitle: (count: number) =>
    count > 1 ? `확인 사항 · 같은 경고 ${num(count)}건` : '확인 사항',
  keys: '키보드: A 채택 · E 수정 후 채택 · R 제외 · N 다음 제안 · ]  다음 사진 · C 사진 확인 완료',
  staleReloaded: '최신 사진과 사전 박스를 다시 불러왔습니다.',
  savingReview: '검수 기록을 저장하고 있습니다.',
  reviewFailed: '검수를 기록하지 못했습니다.',
  activeTime: (ms: string) => `활성 검수 시간 ${ms}`,
  counters: (c: { accepted: number; edited: number; rejected: number; added: number }) =>
    `채택 ${c.accepted}(수정 ${c.edited}) · 제외 ${c.rejected} · 직접 추가 ${c.added}`,
  history: (n: number) => (n > 1 ? `이전 생성 ${n - 1}회 기록이 있습니다.` : ''),
  warnings: {
    large_box: (ratio?: number) =>
      `면적이 넓은 박스가 있습니다${ratio ? ` (사진의 ${scorePercentText(ratio)})` : ''}. 긴 띠 모양의 불량이면 경계를 함께 확인하십시오.`,
    duplicate_across_splits:
      '같은 사진이 학습과 검증에 나뉘어 있습니다. 평가 숫자가 실제보다 좋게 나올 수 있습니다.',
    possible_missing_label:
      '이 사진을 학습에 쓰지 않은 서로 다른 두 모델이 같은 위치에 불량을 제안했습니다. 빠진 이름표를 확인하십시오. 같은 위치에 경고가 겹칠 수 있습니다.',
    unknown: '확인할 사항이 있습니다. 사진을 다시 확인하십시오.',
  } as Record<string, string | ((ratio?: number) => string)>,
};

/** 사진과 이름표 제목 줄의 도구 메뉴 */
export const dataTools = {
  tools: '도구',
  importLabels: '이름표 가져오기',
  exportLabels: '이름표 내보내기',
  synthetic: '불량 사진 합성',
  advanced: '고급',
  close: '닫기',
  drawerTitle: {
    import: '이름표 가져오기',
    export: '이름표 내보내기',
    synthetic: '불량 사진 합성',
  },
};

export const exchange = {
  importLead:
    '다른 도구에서 만든 이름표를 사진과 함께 가져옵니다. 미리보기 결과를 확인하고 가져오기를 누르면 프로젝트에 등록합니다.',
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
    coco: '사진과 COCO 이름표 파일(예: annotations.json)이 있는 폴더를 고르십시오.',
    yolo: '사진, 같은 이름의 .txt와 classes.txt 또는 data.yaml을 함께 고릅니다.',
    voc: '사진과 같은 이름의 .xml을 함께 고릅니다.',
    folders: '폴더 이름이 이름표인 사진 폴더입니다. 분류는 폴더 이름을 이름표로 씁니다.',
    labelme:
      '사진과 같은 이름의 LabelMe .json을 함께 고릅니다. 검출은 꼭짓점 4개의 다각형을 회전 박스로 읽습니다.',
    dota: '사진과 같은 이름의 DOTA .txt(꼭짓점 4개의 좌표, 이름, 난이도)를 함께 고릅니다. 클래스(불량 종류) 이름에는 공백이 없어야 합니다.',
    yolo_obb:
      '사진, 같은 이름의 .txt(이름표 번호와 정규화한 꼭짓점 4개)와 classes.txt 또는 data.yaml을 함께 고릅니다.',
  } as Record<string, string>,
  maskFormatHelp:
    '사진과 같은 이름의 LabelMe .json을 함께 고르십시오. 다각형을 불량 영역으로 읽습니다.',
  selectedFolder: (name: string) => `선택한 폴더 ‘${name}’`,
  geometryDetails: '박스와 영역을 읽는 방법',
  cocoMask: '다각형과 RLE 마스크를 읽습니다.',
  rotatedImportNote:
    'COCO는 중심·폭·높이·시계 방향 각도의 5개 값 박스와 다각형·마스크를 회전 박스로 읽습니다. 축에 평행한 숫자 네 개의 박스만으로는 내부 물체의 기울기를 알 수 없으므로 축 정렬 박스로 들어옵니다.',
  firstCornerAtHead: '첫 꼭짓점이 머리 쪽이라는 작성 규약을 확인했습니다',
  headCornerOff:
    '이 프로젝트는 방향 있음이 꺼져 있어 머리 방향 없이 가져옵니다. 점 순서만으로 머리를 정하지 않습니다.',
  directionRestore:
    '방향을 보존해 다시 가져오려면 내보낼 때 함께 만들어진 photos.json도 같이 고르십시오(COCO·LabelMe·DOTA·YOLO OBB).',
  rotatedExportNote:
    'LabelMe는 축 정렬 박스와 회전 박스를 함께 내보낼 수 있습니다. 축 정렬 박스는 직사각형으로, 회전 박스는 꼭짓점 4개의 다각형으로 기록합니다. DOTA와 YOLO OBB는 모든 박스가 회전 박스일 때만 내보낼 수 있습니다. 머리 방향은 photos.json에 남습니다.',
  exportLabel: {
    coco: 'COCO로 내보내기',
    yolo: 'YOLO로 내보내기',
    yolo_obb: 'YOLO OBB로 내보내기',
    dota: 'DOTA로 내보내기',
    labelme: 'LabelMe로 내보내기',
  } as Record<LabelExportFormat, string>,
  formatLabel: '파일 형식',
  source: '가져올 곳',
  pickFolder: '폴더 고르기',
  mixedFolder:
    '사진과 함께 이름표로 보이는 파일이 있습니다. 파일 형식과 확인 상태를 고르고 미리보기를 실행하십시오.',
  photosOnly: '사진만 가져오기',
  pickedFiles: (n: number) => `파일 ${num(n)}개를 골랐습니다.`,
  hiddenFiles: (n: number) => `숨김 파일과 숨김 폴더 안의 파일 ${num(n)}개는 제외했습니다.`,
  noVisibleFiles:
    '숨김 파일과 숨김 폴더를 제외하면 보낼 파일이 없습니다. 사진과 이름표가 있는 폴더를 고르십시오.',
  tooManyFiles,
  oversized: (n: number) =>
    `50 MiB를 넘는 파일이 ${num(n)}개 있습니다. 크기를 줄인 뒤 폴더를 다시 고르십시오.`,
  uploadLimit:
    '파일과 전송 정보를 합쳐 한 번에 256 MiB까지 보낼 수 있습니다. 사진과 이름표의 짝을 맞춰 폴더를 나누거나 서버에 등록된 폴더를 사용하십시오.',
  quotaHint:
    '미리보기 때마다 사진과 이름표 파일을 다시 전송하며, 모두 계정의 파일 수와 용량에 포함됩니다.',
  staging: '미리보기용 원본은 서버에 임시 보관합니다. 미리보기 결과는 30분간 유효합니다.',
  serverFolder: '서버에 등록된 폴더',
  noServerFolders: '서버에 등록된 입력 폴더가 없습니다. 폴더를 직접 고르십시오.',
  chooseServerFolder: '폴더를 고르십시오',
  reviewedLabel: '가져온 이름표의 상태',
  unreviewed: '확인하지 않은 이름표로 가져오기 (권장)',
  unreviewedHelp: '가져온 뒤에도 사람이 한 장씩 확인해야 학습에 쓰입니다.',
  reviewed: '확인한 이름표로 가져오기',
  reviewedHelp: '검토를 마친 이름표일 때만 고르십시오.',
  reviewedCount: (confirmed: number, total: number) =>
    `확인 ${num(confirmed)}장 · 미확인 ${num(total - confirmed)}장`,
  pendingNote: '미확인 사진은 한 장씩 확인해야 학습에 사용할 수 있습니다.',
  emptyRecord: (n: number) => `파일에 불량 표시가 없는 사진 ${num(n)}장`,
  emptyPending: '불량이 없는지 아직 표시하지 않았는지 알 수 없어 미확인으로 둡니다.',
  emptyConfirmed: '이 사진은 불량 없음으로 확인합니다.',
  emptyChoice: (n: number) => `이 사진 ${num(n)}장을 모두 확인했으며 불량이 없습니다.`,
  omitted: (n: number) => `불량 표시를 건너뛴 사진 ${num(n)}장은 미확인으로 둡니다.`,
  importSome: (n: number) => `사진 ${num(n)}장을 가져왔습니다.`,
  preview: '미리보기',
  previewAgain: '매핑을 적용해 다시 미리보기',
  previewSettings: '설정을 적용해 다시 미리보기',
  previewRefresh: '다시 미리보기',
  changedSettings: '가져오기 설정을 바꿨습니다. 미리보기를 다시 실행해야 가져올 수 있습니다.',
  previewing: '자료를 점검하고 있습니다. 아직 프로젝트에 등록하지 않았습니다.',
  previewTitle: '미리보기 결과',
  notApplied: '사진과 이름표를 프로젝트에 아직 등록하지 않았습니다.',
  photos: (n: number) => `사진 ${num(n)}장`,
  mapTitle: '이름표 정리',
  mapHelp:
    '이름을 바꾸거나, 같은 이름으로 바꿔 합치거나, 건너뛸 수 있습니다. 바꾼 뒤에는 미리보기를 다시 실행하십시오.',
  mapRow: (name: string) => `${name} 이름표`,
  mapCount: (n: number) => `${num(n)}개`,
  mapTarget: (name: string) => `${name}의 새 이름`,
  mapSkip: '건너뛰기',
  mapSkipAria: (name: string) => `${name} 건너뛰기`,
  mapReserved:
    '‘background’는 배경에 쓰는 이름입니다. 새 이름을 입력하고 미리보기를 다시 실행하십시오.',
  mapInvalid:
    '새 이름은 제어 문자 없이 1~100자로 입력하십시오. 가져오지 않을 이름표는 건너뛰기를 선택하십시오.',
  mapChanged: '매핑을 바꿨습니다. 미리보기를 다시 실행해야 가져올 수 있습니다.',
  resultTitle: '가져온 뒤의 이름표',
  collision: (source: string, existing: string) =>
    source === existing
      ? `기존 ‘${existing}’ 이름표를 그대로 사용합니다.`
      : `‘${source}’ 이름표를 기존 ‘${existing}’ 이름표와 합칩니다.`,
  /** 공백·대소문자·전각과 반각·유니코드 정규화만 다른 철자. 빈칸은 가운데점(·)으로 보인다. */
  spelling: (source: string, count: number, other: string) =>
    `‘${source}’ 이름표 ${num(count)}개는 ‘${other}’ 이름표와 같게 보입니다.`,
  spellingBlocked:
    '같게 보이는 이름표는 자동으로 합치지 않습니다. 각 철자의 새 이름을 입력하거나 건너뛰기를 선택한 뒤 미리보기를 다시 실행하십시오. 기존 이름표와 합치려면 그 이름을 입력하십시오.',
  unsupportedLabel:
    '이 형식은 지원하지 않습니다. 해당 도구에서 COCO 또는 YOLO로 내보낸 뒤 그 파일을 가져오십시오.',
  unmatched: (n: number) =>
    `짝을 찾지 못한 파일 ${num(n)}개가 있습니다. 분류에서 이름표가 둘 이상인 사진도 여기에 포함됩니다.`,
  clipped: (n: number, files: number) =>
    `일부가 사진 밖에 있는 도형 ${num(n)}개는 사진 가장자리에서 잘라 가져옵니다 (파일 ${num(files)}개). 확인 상태는 요청한 대로 둡니다.`,
  outside: (n: number, photos: number) =>
    `완전히 벗어나거나 면적이 없는 도형 ${num(n)}개는 가져오지 않습니다 (파일 ${num(photos)}개). 그 사진은 확인 대기로 남습니다.`,
  /** 적용 전 한 줄: 잘라 가져오거나 빼는 도형이 있을 때 */
  geometryBefore: '가져오기 전에 확인하십시오: 사진 밖으로 나간 도형이 있습니다.',
  empty: (n: number) => `이름표가 없는 사진 ${num(n)}장은 이름표 없이 들어옵니다.`,
  duplicates: (n: number) => `이미 있는 사진과 같은 사진 ${num(n)}장 (폴더 안의 중복 포함)`,
  duplicateTitle: '중복 사진 처리',
  duplicateSkip: '중복 사진 건너뛰기 (권장)',
  duplicateAttach: '기존 사진에 이름표만 추가',
  duplicateCopy: '중복 사진도 별도 사진으로 추가',
  duplicateHelp: '파일 내용이 같으면 이름이 달라도 모두 건너뜁니다.',
  duplicateUnavailable:
    '사진만 먼저 등록한 경우 파일 이름과 내용이 모두 일치하고 아직 작업하지 않은 사진에만 이름표를 추가할 수 있습니다.',
  duplicateRisk: '같은 사진이 여러 번 들어가면 학습 결과가 달라질 수 있습니다.',
  duplicateMatch:
    '모든 파일이 아직 작업하지 않은 기존 사진과 하나씩 일치합니다. 사진 수는 늘지 않습니다.',
  duplicateNone: '중복 사진을 제외하면 가져올 사진이 없습니다.',
  duplicatePlan: (add: number, skip: number) =>
    `추가할 사진 ${num(add)}장 · 건너뛸 사진 ${num(skip)}장`,
  duplicateSkipped: (n: number) => `중복 사진 ${num(n)}장을 건너뛰었습니다.`,
  mapAll: '원본 이름표 정리 (중복 포함)',
  attachButton: '이름표만 가져오기',
  attached: (n: number) =>
    `기존 사진 ${num(n)}장에 이름표를 저장했습니다. 새로 추가한 사진은 없습니다.`,
  sourceChanged:
    '폴더 내용이 바뀌어 확인 상태와 중복 처리 설정을 초기화했습니다. 다시 확인하십시오.',
  showFiles: '파일 이름 보기',
  filterFiles: '파일 이름 검색',
  firstFiles: '처음',
  lastFiles: '마지막',
  previousFiles: '이전 파일 목록',
  nextFiles: '다음 파일 목록',
  previousPairs: '이전',
  nextPairs: '다음',
  fileRange: (from: number, to: number, total: number, pairs = false) =>
    total
      ? `${num(from)}–${num(to)} / ${num(total)}${pairs ? '쌍' : '개'}`
      : '일치하는 파일이 없습니다.',
  importButton: '가져오기',
  importing: '가져오는 중입니다.',
  cancel: '취소',
  importUnknown:
    '서버에서 등록 결과를 확인하지 못했습니다. 연결이 돌아오면 사진과 이름표 화면을 새로 고쳐 등록 여부를 확인하고 다시 미리 보십시오.',
  checkingImport: '프로젝트 등록 여부를 확인하고 있습니다.',
  cannotCancel:
    '현재 역할로는 가져오기를 시작한 뒤 취소할 수 없습니다. 등록할 사진과 이름표를 먼저 확인하십시오.',
  cancelling: '취소를 요청했습니다. 서버에서 등록 여부를 확인하고 있습니다.',
  cancelled: '가져오기를 취소했습니다. 프로젝트에 사진과 이름표를 등록하지 않았습니다.',
  cancelledLate: '취소가 늦어 가져오기가 이미 끝났습니다.',
  imported: (n: number, reviewed: boolean) =>
    reviewed
      ? `사진 ${num(n)}장을 확인한 이름표로 가져왔습니다.`
      : `사진 ${num(n)}장을 가져왔습니다. 아직 확인하지 않은 이름표이므로 사진마다 확인하십시오.`,
  skipped: (n: number) => `건너뛴 파일 ${num(n)}개`,
  failed: '가져오지 못했습니다.',
  appliedTitle: '가져오기를 마쳤습니다',
  /** 가져오기를 마친 뒤 이름표 보드 첫 줄에 한 번 더 보이는 잘린 도형 수 */
  clippedApplied: (n: number) =>
    `방금 가져온 이름표 중 도형 ${num(n)}개는 사진 밖으로 나간 부분을 잘라 저장했습니다.`,
  appliedWhere: (task: 'classification' | 'detection' | 'segmentation') =>
    task === 'classification'
      ? '사진은 이름표 칸에 들어갔습니다. 이 창을 닫으면 사진과 이름표 화면에서 볼 수 있습니다.'
      : '사진과 이름표가 프로젝트에 저장되었습니다. 이 창을 닫으면 사진과 이름표 화면에서 볼 수 있습니다.',
  photosOnlySaved:
    '사진을 프로젝트에 저장했습니다. 이름표 붙이기를 눌러 사진마다 이름표를 붙이십시오.',
  appliedLabels: '들어간 이름표',
  appliedReviewed: '확인한 이름표로 들어갔습니다. 바로 학습에 쓰입니다.',
  appliedUnreviewed: '아직 확인하지 않은 이름표입니다. 사진마다 확인해야 학습에 쓰입니다.',
  appliedAgain:
    '같은 자료를 다시 가져오려면 폴더를 다시 고르고 미리보기부터 하십시오. 중복 사진은 기본적으로 건너뜁니다. 이 화면의 가져오기 단추는 다시 누를 수 없습니다.',
  toLabels: '이름표 붙이기',
  toConfirm: '이름표 확인하기',
  another: '다른 자료 가져오기',
  skippedFiles: (n: number) => `가져오지 않은 파일 ${num(n)}개`,
  empty_pick: '파일을 먼저 고르십시오.',
  exportLead:
    '이 프로젝트의 이름표를 zip으로 내려받습니다. photos.json이 원래 사진 이름·ID와 교환용 경로를 연결합니다.',
  exportCoco: 'COCO로 내보내기',
  exportYolo: 'YOLO로 내보내기',
  exportNote: {
    classification:
      '분류는 사진마다 이름표를 기록합니다. YOLO 형식에서는 photos.json에 사진 경로(images/파일명)와 이름표 번호(classId)를 기록합니다. 번호는 0부터 시작합니다. classes.txt나 data.yaml에서 이름을 확인하십시오. 이름표별 폴더와 사진별 .txt 파일은 만들지 않습니다.',
    detection:
      'COCO와 YOLO는 축 정렬 박스 좌표를 기록합니다. 회전 박스가 있으면 COCO는 네 꼭짓점도 함께 기록합니다.',
    segmentation:
      '분할의 COCO는 마스크 픽셀을 보존합니다. YOLO는 바깥 윤곽 다각형으로 근사하며 내부 구멍은 채워집니다.',
  } as Record<string, string>,
  exporting: '내보내는 중입니다.',
  exported: (name: string) => `‘${name}’ 파일 내려받기를 시작했습니다.`,
  exportLeftOut: (count: number) =>
    `방향 정보가 있는 사진 ${num(count)}장은 제외했습니다. 이름표의 위치는 바로 세운 사진 기준이어서, 원본 파일을 저장된 방향대로 읽는 프로그램에서는 위치가 어긋납니다. 제외한 사진의 이름은 압축 파일의 ‘제외한 사진.txt’에 있습니다.`,
};
