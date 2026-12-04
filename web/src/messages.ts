/**
 * 화면에 보이는 모든 문구. 어조는 합니다체이고, 버튼·제목은 짧은 명사구로 쓴다.
 * 용어: 양품 / 불량, 합격 / 불합격 / 재검, 학습 / 검증, 정확도, 확신도, 오판정.
 *
 * 용어집 — 같은 것은 한 이름으로만 부른다. 새 문구는 오른쪽 이름을 쓰고, 왼쪽은 쓰지 않는다.
 *   불량 종류      ← 결함 종류, 클래스, 라벨 (분류의 폴더 이름은 이름표). 내보내기·패키지 형식 설명에서만 `클래스(불량 종류)`
 *   박스           ← 상자, 바운딩 박스, bbox (그리는 사각형). 문자 읽기의 읽을 자리는 영역
 *   불량 없음      ← 결함 없음 (사진 상태, 버튼)
 *   이름표 내보내기 ← 라벨 내보내기
 *   사용할 모델로 지정 ← 이 모델 사용, 모델 바꾸기
 *   놓친 불량 / 과검출 ← 문장 안의 미검 / 미검출 / 놓침 / 과검. 표 머리와 짧은 배지에서만 `미검` / `과검` 허용.
 *                  `미검률`은 담당자 설정의 `목표 미검률` 한 곳에서만 쓴다 (작업 화면은 "놓친 불량")
 *   재검           ← 확인 목록, 확인 필요, 확인할 사진 (사람에게 보낸 사진). 그 목록은 `재검 목록`
 *   따로 확인한 불량 ← 독립 불량, 독립 검증 (학습과 따로 둔 검증의 불량)
 *   오늘           ← 처음 화면, 시작 화면 (첫 화면의 이름)
 *   날짜·시각       ← 화면마다 다른 형식. 모두 domain/format의 formatDateTime·formatUnix("2026-12-02 15:07")
 *   번호           ← 화면마다 다른 길이. 줄여 보일 때는 formatShortId(앞 6자리)
 *   학습률         ← 학습 속도 (실험 설정 이름). 무작위 시작값 ← 시드
 *   기준 리더      ← 부모 리더 (문자 읽기)
 * 화면 문장에는 내부 문서의 말(저장소·실측 이력·서버 사유 코드·영문 식별자·이용 허락 URL)을 쓰지 않는다.
 * 한계는 사용자가 기대할 것과 할 일 한 문장으로 쓰고, 부연은 자세히 접힘(Fold)이나 title 속성에 둔다.
 * 화면·도메인·어댑터가 모두 이 파일에서 가져온다. i18n 라이브러리는 쓰지 않는다.
 * 사용자가 입력한 값(프로젝트 이름, 이름표, 파일명)은 여기에 두지 않는다.
 */

import { ro } from './messages.access';
import { allowance, record } from './messages.record';

export const common = {
  loading: '불러오는 중…',
  cancelled: '취소했습니다.',
  soon: '준비 중',
  cancel: '취소',
  back: '이전',
  retry: '다시 시도',
  home: '오늘로',
  photoCount: (n: number) => `${n}장`,
  /** 서버에 아직 없는 기능의 이름 뒤에 붙는 문장 */
  notAvailable: (what: string) => `${what}은(는) 준비 중입니다.`,
  /** 준비 중인 기능의 버튼 이름 */
  buttonSoon: (label: string) => `${label} · 준비 중`,
  serverUnreachable: '서버에 연결하지 못했습니다. 잠시 후 다시 시도하십시오.',
  serverFailed: '서버가 요청을 처리하지 못했습니다.',
  loadFailedTitle: '불러오지 못했습니다',
  projectLoadFailed: '프로젝트를 불러오지 못했습니다.',
  projectNotFound: '프로젝트를 찾을 수 없습니다.',
  jobNotFound: '학습 작업을 찾을 수 없습니다.',
  labelNotFound: '이름표를 찾을 수 없습니다.',
  photoNotFound: '사진을 찾을 수 없습니다.',
  inspectionNotFound: '검사를 찾을 수 없습니다.',
} as const;

/** 서버 오류 code → 화면 문장. 문장을 정할 수 없는 경우(이름 목록 등)는 서버 문장을 받는 함수로 둔다. */
export const errors = {
  byCode: {
    claim_release_forbidden:
      '다른 사람이 맡은 확인은 프로젝트 담당자나 관리자만 풀 수 있습니다. 맡은 사람에게 해제를 요청하십시오.',
    training_running:
      '이 변경은 학습이 끝나거나 중지된 뒤에 할 수 있습니다. 사진과 이름표 편집은 학습 중에도 됩니다.',
    upload_quota: (_server: string, details?: Record<string, unknown>) =>
      allowance.upload(
        typeof details?.retryAfterSeconds === 'number' ? details.retryAfterSeconds : null,
      ),
    job_quota: allowance.jobs,
    different_split: (_server: string, details?: Record<string, unknown>) =>
      details?.legacyModel ? record.compare.legacy : record.compare.notComparable,
    no_test_photos: record.noTestPhotos,
    import_running:
      '사진 가져오기가 진행 중이어서 지금은 변경할 수 없습니다. 가져오기가 끝난 뒤 다시 시도하십시오.',
    label_exists: '같은 이름의 이름표가 이미 있습니다. 다른 이름을 입력하십시오.',
    label_not_empty:
      '사진이 있는 이름표는 삭제할 수 없습니다. 사진을 다른 이름표로 옮긴 뒤 삭제하십시오.',
    model_not_ready: '학습을 마친 모델이 없습니다. 먼저 학습을 진행하십시오.',
    model_stale: '학습 후 사진이 바뀌어 결과를 다시 계산할 수 없습니다. 다시 학습하십시오.',
    dataset_changed: '학습 후 사진이 바뀌었습니다. 다시 학습하십시오.',
    job_finished: '이미 끝난 작업입니다.',
    import_cancelled: '사진 가져오기를 중지했습니다.',
    import_not_finished: '사진 가져오기가 아직 끝나지 않았습니다. 잠시 후 다시 시도하십시오.',
    photo_integrity:
      '서버에 보관한 사진 원본이 없거나 내용이 달라 학습할 수 없습니다. 관리자에게 사진 폴더 확인과 재색인을 요청하십시오.',
    project_open: '다른 화면에서 열려 있는 프로젝트이므로 삭제할 수 없습니다.',
    project_outside_root: '서버 프로젝트 폴더 밖에 있는 프로젝트이므로 여기서 삭제할 수 없습니다.',
    state_unreadable: '프로젝트의 사진 기록을 읽을 수 없습니다. 관리자에게 문의하십시오.',
    forbidden: '관리자만 할 수 있는 작업입니다.',
    revision_changed: '확인한 뒤 프로젝트가 바뀌었습니다. 내용을 다시 확인하십시오.',
    idempotency_conflict: '같은 업로드를 다른 사진으로 다시 보냈습니다. 폴더를 다시 선택하십시오.',
    invalid_path: '파일 경로가 올바르지 않습니다. 폴더를 다시 선택하십시오.',
    invalid_label: (server: string, details?: Record<string, unknown>) => {
      // 지금 서버: details.label에 거절한 이름, 규칙은 "제어 문자 없이 1~100자" (한글·공백·/ + # 허용).
      // 이전 서버만 문장에서 이름을 읽고 / \ : 를 짚는다.
      const given = details?.label;
      if (typeof given === 'string') {
        const shown = given.trim()
          ? [...given]
              .map((c) => (c.charCodeAt(0) < 32 || c.charCodeAt(0) === 127 ? '·' : c))
              .join('')
          : '';
        return shown
          ? `이름표 '${shown}'은 쓸 수 없습니다. 이름표는 1~100자이고 줄바꿈 같은 제어 문자를 쓸 수 없습니다. 원본 파일(YOLO는 classes.txt나 data.yaml, COCO는 categories)의 그 이름을 고친 뒤 다시 가져오십시오. 클래스 번호를 그대로 두면 박스는 바뀌지 않습니다.`
          : '빈 이름표는 쓸 수 없습니다. 원본 파일의 클래스 이름을 채운 뒤 다시 가져오십시오.';
      }
      const m = /이름표입니다: (['"])(.*)\1\./.exec(server);
      const name = m?.[2];
      if (!name) return '이름표 이름을 확인하십시오.';
      const bad = [...new Set([...name].filter((c) => '/\\:'.includes(c)))];
      return bad.length
        ? `이름표 '${name}'에 쓸 수 없는 글자 ${bad.map((c) => `'${c}'`).join(' ')}가 있어 가져오지 않았습니다. 원본 파일(YOLO는 classes.txt나 data.yaml, COCO는 categories)의 그 이름에서 / \\ : 를 빼거나 -로 바꾼 뒤 다시 가져오십시오. 클래스 번호를 그대로 두면 박스는 바뀌지 않습니다.`
        : `이름표 '${name}'은 쓸 수 없습니다. 비어 있지 않게, 점으로 시작하지 않게, 정해진 길이 안으로 바꾼 뒤 다시 시도하십시오.`;
    },
    invalid_role: (server: string) =>
      server.includes('위치')
        ? '불량 위치가 표시된 사진은 양품으로 옮길 수 없습니다.'
        : '양품 또는 불량을 선택하십시오.',
    invalid_box: '박스의 종류와 위치를 확인하십시오.',
    no_files: '보낼 사진이 없습니다. 사진을 선택하십시오.',
    no_images: '가져올 수 있는 사진이 없습니다. JPG·PNG 사진 파일을 선택하십시오.',
    unreadable: '사진을 열 수 없습니다. 손상되지 않은 이미지 파일인지 확인하십시오.',
    too_large: '사진이 너무 큽니다. 50MB 이하의 사진을 사용하십시오.',
    not_available: '이 검사 유형에서는 아직 제공하지 않는 기능입니다.',
    engine_unavailable: '서버에 학습 환경이 준비되어 있지 않습니다. 관리자에게 문의하십시오.',
    engine_error: '모델이 이 사진을 판정하지 못했습니다. 다른 사진으로 다시 시도하십시오.',
    revision_conflict:
      '다른 곳에서 먼저 바뀌었습니다. 최신 내용을 다시 불러온 뒤 확인하고 다시 시도하십시오.',
    invalid_mask_class:
      '마스크의 불량 종류를 확인하십시오. 배경이라는 이름은 쓸 수 없고 종류는 254개까지입니다.',
    invalid_mask: '마스크의 좌표나 도형이 올바르지 않습니다. 사진 안에서 다시 그리십시오.',
    not_enough_groups:
      '서로 다른 검증·시험 사진이 부족합니다. 서로 다른 사진의 마스크를 더 확인하십시오.',
    invalid_labelme: (server: string, details?: Record<string, unknown>) => {
      const given = details?.relativePath;
      const name = typeof given === 'string' ? given : server.split(': ').at(-1);
      return `LabelMe 파일과 사진이 맞지 않습니다. 사진과 JSON이 같은 폴더에 짝으로 있는지, 사진 크기와 좌표가 맞는지 확인하십시오. 서버는 묶음 전체를 받지 않았습니다. 지적된 파일의 짝을 바로잡거나 그 짝을 뺀 뒤 다시 올리십시오.${name && name !== server ? ` (${name})` : ''}`;
    },
    inspection_active:
      '진행 중인 검사가 있어 지금은 할 수 없습니다. 검사를 중지하거나 끝난 뒤 다시 시도하십시오.',
    already_decided:
      '재검 대기 중인 사진만 확정할 수 있습니다. 이미 확정되었을 수 있으니 최신 상태를 확인하십시오.',
    invalid_decision: '확정할 수 없는 판정입니다. 다시 선택하십시오.',
    policy_changed:
      '판정 기준이 다른 곳에서 바뀌었습니다. 최신 내용을 다시 불러왔으니 확인한 뒤 다시 시도하십시오.',
    limitation_changed:
      '자동 합격 보류 설정이 다른 곳에서 바뀌었습니다. 최신 내용을 다시 불러왔으니 확인한 뒤 다시 시도하십시오.',
    no_decision: '되돌릴 확정이 없습니다. 이미 되돌려졌을 수 있으니 최신 상태를 확인하십시오.',
    processing_failed:
      '처리하지 못한 사진은 합격으로 확정할 수 없습니다. 불합격으로 확정하거나 재검으로 두십시오.',
    memory_unknown:
      'GPU의 남은 메모리를 확인하지 못했습니다. 잠시 후 다시 시도하고, 계속되면 관리자에게 문의하십시오.',
    mask_unreviewed:
      '확인하지 않은 사진의 마스크는 내보낼 수 없습니다. 마스크를 확인하고 저장한 뒤 다시 시도하십시오.',
    labelme_too_complex:
      '마스크가 너무 복잡해 LabelMe 파일로 내보낼 수 없습니다. 마스크 PNG와 불량 종류 순서를 함께 저장하십시오.',
    run_active: '검사가 끝난 뒤에 복사할 수 있습니다.',
    invalid_class_folder: '폴더 이름으로 쓸 수 없는 종류 이름이 있어 복사하지 못했습니다.',
    graph_unavailable:
      '이 모델은 내보낼 수 없습니다. 모델 파일이 없거나 이 모델 종류는 내보낼 수 없습니다. 다시 학습한 뒤 시도하십시오.',
    'http-401': '로그인이 만료되었습니다. 다시 로그인하십시오.',
    'http-403': '이 작업을 할 권한이 없습니다.',
  } as Record<string, string | ((server: string, details?: Record<string, unknown>) => string)>,
  /** 학습 준비 상태의 이유 (서버 code) */
  readiness: {
    not_enough_good_groups:
      '학습용과 기준 설정용으로 나눌 양품 사진이 부족합니다. 서로 다른 부품의 양품 사진을 더 추가하십시오.',
    not_enough_reviewed: '학습하려면 사진을 10장 이상 확인해야 합니다.',
    no_defect_boxes: '학습하려면 확인한 사진 중 불량 박스가 있는 사진이 한 장 이상 필요합니다.',
    not_enough_masks:
      '학습하려면 사진을 10장 이상 확인하고 결함 영역을 칠한 사진이 한 장 이상 필요합니다.',
  } as Record<string, string>,
  /** 서버가 경고에 붙이는 code → 화면 문장 (code가 있으면 서버 문장을 읽지 않는다) */
  warningCodes: {
    no_defect_validation:
      '불량 사진이 없어 판정 기준을 실제 불량으로 확인할 수 없습니다. 불량 사진은 선택 사항이지만, 추가하면 기준을 확인할 수 있습니다.',
    no_valid_defect_scores:
      '검증 사진에 불량이 없어 판정 기준을 실제 불량으로 확인하지 못했습니다.',
  } as Record<string, string>,
  /** 서버가 code 없이 보내는 안내 문장 → 화면 용어 (이전 서버) */
  notices: {
    '실제 불량으로 검증하지 못했습니다.':
      '불량 사진이 없어 판정 기준을 실제 불량으로 확인할 수 없습니다. 불량 사진은 선택 사항이지만, 추가하면 기준을 확인할 수 있습니다.',
    '실제 불량 점수로 검증하지 못했습니다.':
      '검증 사진에 불량이 없어 판정 기준을 실제 불량으로 확인하지 못했습니다.',
  } as Record<string, string>,
} as const;

export const app = {
  skipToMain: '본문으로 건너뛰기',
  brandLink: '모두비전 오늘로',
  brandName: '모두비전',
  accountMenu: (username: string) => `계정 메뉴 (${username})`,
  themeLabel: { auto: '시스템 설정', light: '밝게', dark: '어둡게' },
  themeButton: (label: string) => `화면 밝기: ${label}. 누르면 바뀝니다.`,
  notFoundTitle: '화면을 찾을 수 없습니다',
  notFoundCode: '404',
  notFoundLead:
    '주소가 잘못되었거나 삭제된 프로젝트입니다. 오늘 화면의 이어하기에서 다시 여십시오.',
  crashTitle: '화면을 표시하지 못했습니다',
  crashBody:
    '예기치 않은 오류가 발생했습니다. 사진과 모델은 서버에 그대로 있습니다. 다시 불러오거나 오늘 화면으로 이동하십시오.',
  reload: '다시 불러오기',
  journeyNav: '진행 단계',
  steps: {
    start: '시작',
    data: '사진과 이름표',
    train: '학습',
    result: '확인하고 쓰기',
  },
  /** 좁은 화면의 여정 막대에 남기는 짧은 이름 */
  stepsShort: {
    start: '시작',
    data: '사진',
    train: '학습',
    result: '결과',
  },
  stepRunning: '(진행 중)',
  stepDone: '(완료)',
  stepProgress: '진행',
} as const;

export const tasks = {
  goodbad: {
    title: '양품/불량 분류',
    desc: '양품과 불량을 두 가지로 분류합니다.',
    example: '예: 나사의 긁힘·녹 여부',
  },
  kinds: {
    title: '종류 분류',
    desc: '사진 속 대상의 종류를 분류합니다.',
    example: '예: 나사·너트·와셔 구분',
  },
  anomaly: {
    title: '양품 사진으로 이상 영역 찾기',
    desc: '양품 사진을 바탕으로 새 사진에서 평소와 다른 영역을 찾습니다.',
    example:
      '양품과 불량을 충분히 모았다면 양품/불량 분류를, 불량 사진이 적거나 없다면 이 작업을 선택하십시오.',
  },
  location: {
    title: '불량 위치 검출',
    desc: '불량의 위치를 박스로 검출합니다.',
    example: '예: 브래킷의 찍힘·긁힘 위치',
  },
  segmentation: {
    title: '결함 영역 분할',
    desc: '결함이 있는 영역의 모양을 픽셀 단위로 찾습니다.',
    example: '예: 세라믹의 균열·휨 영역',
  },
  reading: {
    title: '문자 읽기',
    desc: '사진의 정해진 영역에서 로트 번호나 일련번호를 읽고 규칙과 맞는지 확인합니다.',
    example: '예: 제품에 인쇄된 KA-387614 형식의 로트 번호',
  },
  enhancement: {
    title: '사진 복원',
    desc: '같은 장면의 나쁜 사진과 좋은 사진을 짝지어 복원 모델을 학습합니다. 복원한 사진은 파생 사진으로 표시됩니다.',
    example: '예: 흐리거나 어둡게 찍은 부품 사진과 또렷한 사진의 쌍',
  },
} as const;
export const defaultProjectName = (title: string, month: number, day: number) =>
  `${title} ${month}월 ${day}일`;

export const start = {
  eyebrow: '새 프로젝트',
  title: '검사 유형 선택',
  lead: '검사 유형을 하나 선택하십시오. 모델과 설정은 자동으로 지정됩니다.',
  taskGroup: '검사 유형',
  nameLabel: '프로젝트 이름',
  namePlaceholder: '예: 2라인 나사 검사',
  nameHintNoTask: '검사 유형을 먼저 선택하십시오.',
  nameHint: (name: string) => `비워 두면 '${name}'(으)로 저장됩니다.`,
  create: '시작',
  creating: '만드는 중…',
  createFailed: '프로젝트를 생성하지 못했습니다. 잠시 후 다시 시도하십시오.',
  recent: '최근 프로젝트',
  recentEmpty: '프로젝트가 없습니다.',
  recentFailed: '최근 프로젝트를 불러오지 못했습니다.',
  rename: '이름 변경',
  renameAria: (name: string) => `'${name}' 이름 변경`,
  renameInputAria: (name: string) => `'${name}'의 새 이름`,
  save: '저장',
  renamed: (name: string) => `프로젝트 이름을 '${name}'(으)로 변경했습니다.`,
  renameFailed: '프로젝트 이름을 변경하지 못했습니다.',
  delete: '삭제',
  deleteAria: (name: string) => `'${name}' 삭제`,
  deleteTitle: (name: string) => `프로젝트 '${name}'을(를) 삭제하시겠습니까?`,
  deleteBody: '이 프로젝트의 사진과 모델이 서버에서 영구적으로 삭제되며 복구할 수 없습니다.',
  deleteConfirm: '영구 삭제',
  deleted: (name: string, photos: number, models: number) =>
    `프로젝트 '${name}'을(를) 삭제했습니다. (사진 ${photos}장, 모델 ${models}개)`,
  deleteFailed: '프로젝트를 삭제하지 못했습니다.',
  sampleTitle: '샘플로 시작',
  sampleReady: (n: number | string) =>
    `나사 사진 ${n}장이 준비되어 있습니다. 네 단계를 처음부터 끝까지 확인할 수 있습니다.`,
  sampleSoon: '샘플 프로젝트는 제공하지 않습니다. 보유한 사진 폴더로 새 프로젝트를 시작하십시오.',
  sampleButton: '샘플로 시작',
} as const;

export const data = {
  title: '사진과 이름표',
  leadLocation:
    "사진을 추가한 뒤 사진마다 불량 위치에 박스를 그리십시오. 불량이 없는 사진은 '불량 없음'으로 확인합니다. 확인한 사진이 10장 이상이면 학습할 수 있습니다.",
  leadGoodbad:
    "양품 폴더와 불량 폴더를 함께 끌어다 놓으십시오. 폴더 이름이 이름표가 됩니다. 이름표가 잘못된 사진은 골라서 맞는 칸으로 옮기고, 준비되면 '다음: 학습'을 누르십시오.",
  leadKinds:
    "종류별 폴더를 함께 끌어다 놓으십시오. 폴더 이름이 이름표가 됩니다. 이름표가 잘못된 사진은 골라서 맞는 칸으로 옮기고, 준비되면 '다음: 학습'을 누르십시오.",
  emptyTitle: '사진 폴더를 여기에 끌어다 놓으십시오',
  emptyBody:
    'JPG·PNG 사진을 지원합니다. 이름표별 폴더로 구분되어 있으면 폴더 이름이 이름표로 지정됩니다.',
  treeLabel: '폴더 예시',
  pickFolder: '폴더 선택',
  privacy: '사진은 사내 서버에만 저장됩니다.',
  privacyShort: '사내 서버에만 저장',
  errorTitle: '사진을 읽지 못했습니다',
  pickOther: '다른 폴더 선택',
  tree: {
    anomaly: ['부품_사진/', '├ good/', '└ defect/'],
    location: ['브래킷_사진/', '├ IMG_0001.jpg', '└ …'],
    kinds: ['부품_사진/', '├ 나사/', '├ 너트/', '└ 와셔/'],
    goodbad: ['나사_사진/', '├ 양품/', '└ 불량/'],
  },
} as const;

export const lightbox = {
  position: (i: number, n: number) => `${i} / ${n}`,
  close: '크게 보기 닫기',
  prev: '이전 사진',
  next: '다음 사진',
  help: '← → 이전·다음 사진 · Esc 닫기',
  select: '선택',
  moveTo: (name: string) => `${name}(으)로 이동`,
  zoom: (file: string) => `${file} 크게 보기`,
} as const;

export const upload = {
  regionLabel: '사진 업로드',
  running: '사진 업로드 중',
  cancelling: '업로드 취소 중…',
  count: (done: number, total: number | string) => `${done} / ${total}장`,
  cancel: '업로드 취소',
  progressLabel: '업로드 진행',
  current: '보내는 중:',
  preparing: '파일을 확인하는 중입니다.',
  checking: '보낸 사진을 서버가 확인하고 목록에 넣는 중입니다. 사진이 많을수록 오래 걸립니다.',
  failedSoFar: (n: number) => `실패 ${n}개`,
  keepOpen: '업로드가 끝날 때까지 이 화면을 닫지 마십시오. 화면을 떠나면 업로드가 취소됩니다.',
  cancelledTitle: '업로드를 취소했습니다.',
  cancelledBody: (n: number) =>
    n > 0 ? `취소 전에 올라간 사진 ${n}장은 프로젝트에 남아 있습니다.` : '추가된 사진은 없습니다.',
  failedTitle: (n: number) => `${n}개 파일을 보내지 못했습니다.`,
  failedBody: (added: number) =>
    `나머지 사진 ${added}장은 추가되었습니다. 실패한 파일만 다시 보낼 수 있습니다.`,
  more: (n: number) => `외 ${n}개`,
  skippedTitle: (n: number) => `가져오지 않은 파일 ${n}개 — 파일마다 이유를 적었습니다`,
  retryFailed: (n: number) => `실패한 ${n}개 다시 보내기`,
  dismiss: '닫기',
  done: (n: number, skipped?: number, unlabeled?: number) =>
    `사진 ${n}장을 가져왔습니다.` +
    (skipped ? ` (가져오지 않은 파일 ${skipped}개)` : '') +
    (unlabeled ? ` 이름표 없는 사진 ${unlabeled}장은 '이름표 없음' 칸에 있습니다.` : ''),
  doneLabel: (name: string, n: number, skipped?: number) =>
    `'${name}'에 사진 ${n}장을 추가했습니다.` +
    (skipped ? ` (가져오지 않은 파일 ${skipped}개)` : ''),
} as const;

export const board = {
  moved: (n: number, name: string) => `${n}장을 '${name}'(으)로 이동했습니다.`,
  movedUnlabeled: (n: number) => `${n}장의 이름표를 해제했습니다.`,
  summaryLabel: '사진 수',
  summaryTotal: (n: number) => `전체 ${n}장`,
  binAria: (name: string, n: number) => `${name} 칸, 사진 ${n}장`,
  selectedIn: (n: number) => `${n}장 선택`,
  selectBin: '전체 선택',
  unselectBin: '선택 해제',
  selectBinAria: (name: string) => `'${name}' 칸 사진 전체 선택`,
  unselectBinAria: (name: string) => `'${name}' 칸 선택 해제`,
  shownOf: (shown: number, total: number) => `${total}장 중 ${shown}장 표시`,
  showMore: (n: number) => `${n}장 더 보기`,
  showAll: (n: number) => `모두 보기 (${n}장)`,
  selectHelp:
    '사진을 누르면 선택됩니다. Shift를 누른 채 누르면 범위를 선택합니다. 두 번 누르거나 돋보기를 누르면 크게 봅니다.',
  notYet: '아직 학습할 수 없습니다: ',
  moving: (done: number, total: number) => `이동 중… ${done} / ${total}장`,
  movingAria: '사진 이동 진행',
  moveFailed: '사진을 이동하지 못했습니다.',
  dedupeDone: (n: number) => `중복 사진 ${n}장을 삭제했습니다.`,
  dedupeFailed: '중복 사진을 삭제하지 못했습니다.',
  labelCreated: (name: string) => `'${name}' 이름표를 생성했습니다. 사진을 이동하십시오.`,
  labelCreateFailed: '이름표를 생성하지 못했습니다.',
  labelRenamed: (from: string, to: string) => `'${from}' 이름표를 '${to}'(으)로 변경했습니다.`,
  labelRenameFailed: '이름을 변경하지 못했습니다.',
  labelDeleted: (name: string) => `'${name}' 이름표를 삭제했습니다.`,
  labelDeleteFailed: '이름표를 삭제하지 못했습니다.',
  addMoreTitle: '사진 추가',
  addMoreHint: '폴더나 사진을 여기에 끌어다 놓아도 됩니다',
  pickFolder: '폴더 선택',
  unlabeled: '이름표 없음',
  rename: '이름 변경',
  renameAria: (name: string) => `'${name}' 이름 변경`,
  renameInputAria: (name: string) => `'${name}'의 새 이름`,
  delete: '삭제',
  deleteAria: (name: string) => `'${name}' 삭제`,
  save: '저장',
  cancel: '취소',
  moveSelected: (n: number) => `선택한 ${n}장 이동`,
  duplicateFlag: '중복',
  duplicateAria: ', 중복 의심',
  more: (n: number) => `+${n}장`,
  allLabeled: '모든 사진에 이름표가 있습니다.',
  dropHint: '사진을 이 칸으로 끌어다 놓거나, 선택한 후 이동하십시오.',
  newLabelName: '새 이름표 이름',
  newLabelPlaceholder: '예: 재검',
  add: '추가',
  addLabel: '+ 이름표 추가',
  addLabelSoon:
    '이름표 추가는 준비 중입니다. 이름표 폴더를 추가하면 폴더 이름이 이름표로 지정됩니다.',
  checks: '자동 점검',
  normalTitle: '정상 이름표',
  normalBody:
    '양품에 해당하는 이름표를 지정하면 판정 결과가 합격 / 불합격 / 재검으로 표시되고, 이름표에 색이 적용됩니다.',
  normalNone: '지정 안 함',
  normalSet: (name: string) => `'${name}'을(를) 정상으로 판정합니다. 변경할 수 있습니다.`,
  normalUnset: '지정하지 않으면 모델이 판단한 이름표만 표시되며 합격 / 불합격은 표시되지 않습니다.',
  normalFailed: '정상 이름표를 지정하지 못했습니다.',
  splitNote: '학습용과 검증용 분할은 자동으로 수행됩니다.',
  next: '다음: 학습',
  selectedBar: '선택한 사진',
  selectedCount: (n: number) => `${n}장 선택`,
  moveTo: (name: string) => `→ ${name}`,
  remove: '삭제',
  removed: (n: number) => `사진 ${n}장을 삭제했습니다.`,
  removeFailed: '사진을 삭제하지 못했습니다.',
  removeTitle: (n: number) => `선택한 사진 ${n}장을 삭제하시겠습니까?`,
  removeBody: '사진 파일이 서버에서 영구적으로 삭제되며 복구할 수 없습니다.',
  removeConfirm: '영구 삭제',
  clearSelection: '선택 해제',
} as const;

export const checks = {
  duplicatesTitle: (n: number) => `중복 사진 ${n}쌍`,
  duplicatesBody:
    '같은 사진이 중복되면 정확도가 실제보다 높게 측정될 수 있습니다. 중복된 사진에 표시했습니다. 삭제하면 한 장씩만 남습니다.',
  dedupe: '중복 사진 삭제',
  duplicatesConflict: (n: number) =>
    `같은 사진이 서로 다른 이름표에 ${n}쌍 있습니다. 어느 쪽이 맞는지 정하십시오. 정하지 않으면 한 사진이 두 이름표로 학습됩니다.`,
  duplicatesList: '중복 사진 목록',
  duplicatesMore: (n: number) => `외 ${n}쌍은 사진 칸에서 '중복' 표시로 확인하십시오.`,
  pairUnlabeled: '이름표 없음',
  keepIn: (label: string) => `${ro(label)} 정하기`,
  keepInAria: (label: string, drop: string) =>
    `'${label}'이(가) 맞습니다. '${drop}'에 있는 같은 사진은 삭제합니다`,
  keepDone: (label: string) => `'${label}'로 정했습니다. 같은 사진 한 장을 삭제했습니다.`,
  fewTitle: (name: string, n: number) => `'${name}' 사진 ${n}장`,
  fewBody: (recommended: number, min: number, n: number) =>
    `이름표당 ${recommended}장 이상을 권장합니다.${n < min ? ` ${min}장 미만에서는 학습할 수 없습니다.` : ''}`,
  addMore: (name: string) => `'${name}' 사진 추가`,
  imbalanceTitle: '이름표별 사진 수 차이가 큽니다',
  imbalanceBody: (
    most: string,
    mostN: number,
    least: string,
    leastN: number,
    ratio: number,
    defectIsRare: boolean,
  ) =>
    `'${most}' ${mostN}장, '${least}' ${leastN}장으로 약 ${ratio}배 차이입니다. ` +
    (defectIsRare
      ? `이대로 학습하면 불량을 양품으로 판정하기 쉬운 모델이 됩니다. '${least}' 사진을 더 추가하는 것을 권장합니다.`
      : `이대로 학습하면 '${least}'을(를) 놓치기 쉬운 모델이 됩니다. '${least}' 사진을 더 추가하는 것을 권장합니다.`),
  unlabeledTitle: (n: number) => `이름표 없는 사진 ${n}장`,
  unlabeledBody: '이름표가 없는 사진은 학습에 사용되지 않습니다. 해당 이름표 칸으로 이동하십시오.',
  selectAll: '이름표 없는 사진 모두 선택',
  okTitle: '준비 완료',
  okBody: '사진 수와 이름표가 기준을 충족합니다.',
  boxesTitle: (cls: string, n: number) => `'${cls}' 박스 ${n}개`,
  boxesBody: (recommended: number) => `종류당 ${recommended}개 이상을 권장합니다.`,
  unseenTitle: (n: number) => `미확인 사진 ${n}장`,
  unseenBody: "미확인 사진은 학습에 사용되지 않습니다. 불량이 없으면 '불량 없음'을 선택하십시오.",
  needTwoLabels: '이름표가 2개 이상 필요합니다.',
  needMorePhotos: (name: string, min: number) => `'${name}' 사진을 ${min}장 이상 추가하십시오.`,
  readyClassification: (photos: number, labels: number) =>
    `사진 ${photos}장 · 이름표 ${labels}개로 학습할 수 있습니다.`,
  readyDetection: (n: number) => `박스를 확인한 사진 ${n}장으로 학습할 수 있습니다.`,
  needReviewed: (min: number, n: number) => `사진을 ${min}장 이상 확인하십시오 (현재 ${n}장).`,
} as const;

export const detection = {
  conflict:
    '다른 편집자가 사진을 수정했습니다. 최신 박스를 불러왔습니다. 변경 내용을 확인해 주십시오.',
  reloadFailed: '최신 박스를 불러오지 못했습니다. 다시 불러오기를 눌러 주십시오.',
  retryLoad: '다시 불러오기',
  saveError: '변경 내용을 저장하지 못했습니다.',
  saving: '저장 중입니다.',
  addClass: '불량 종류 추가',
  renameClass: '불량 종류 이름 바꾸기',
  deleteClass: '불량 종류 삭제',
  className: '불량 종류 이름',
  saveClass: '저장',
  cancelClass: '취소',
  empty: '검사할 사진을 끌어다 놓으십시오.',
  addPhotos: '사진 더 넣기',
  labeledFolderNote:
    'COCO·YOLO 주석 폴더 가져오기는 제공하지 않습니다. 사진을 올린 뒤 이 화면에서 박스를 직접 그리십시오.',
  fewerBoxes: (cls: string, count: number) =>
    `${cls} 종류에서 확인한 박스가 ${count}개입니다. 15개 이상을 권장합니다.`,
  ready: (count: number) => `확인한 사진 ${count}장으로 학습할 수 있습니다.`,
  resize: '오른쪽 아래 모서리로 크기를 조절합니다.',
  evaluated: (split: string, total: number) =>
    `${split} 사진 ${total}장의 불량 위치를 평가했습니다.`,
  counts: (cls: string, found: number, missed: number, falseCount: number) =>
    `'${cls}': 검출 ${found}곳 · 놓침 ${missed}곳 · 잘못 검출 ${falseCount}곳`,
  mistakeCounts: (missed: number, falseCount: number) =>
    `놓침 ${missed}곳 · 잘못 검출 ${falseCount}곳`,
  selectedSplit: (split: string) =>
    `${split} 사진은 모델을 고르는 데도 사용했습니다. 처음 보는 사진에 대한 시험 성적은 아닙니다.`,
  heldOut: '모델을 학습하거나 고르는 데 사용하지 않은 사진입니다.',
  located: (split: string, defects: number, found: number) =>
    `${split} 불량 사진 ${defects}장 중 ${found}장에서 실제 결함 위치를 찾았습니다`,
  locatedFact: (split: string, defects: number, found: number) =>
    `${split} 불량 사진 ${defects}장 중 ${found}장에서 실제 결함 위치를 찾았습니다.`,
  noDefects: (split: string) => `${split} 사진에 표시된 결함이 없어 위치 성능을 확인할 수 없습니다`,
  passFromField: '자동 합격은 이후 검사자가 따로 확인한 검사 결과로만 열립니다.',
  stale:
    '학습 후 사진이나 박스가 바뀌었습니다. 평가 당시 기록된 누락과 잘못 검출한 위치를 표시합니다.',
  legendTruth: '정답 (실선)',
  legendMissed: '놓친 정답 (파선)',
  legendFalse: '잘못 검출 (점선)',
  mistakes: '놓치거나 잘못 검출한 사진',
  unavailablePhoto: '이 사진을 불러올 수 없습니다.',
  judgmentCount: (count: number) => `불량 후보 ${count}곳을 찾았습니다.`,
  judgmentBox: (cls: string, confidence: number | null) =>
    confidence === null ? cls : `${cls} ${Math.round(confidence * 100)}%`,

  boxDeleted: '박스를 삭제했습니다.',
  markedNone: '불량 없음으로 표시했습니다.',
  photoList: '사진 목록',
  reviewedAria: ', 확인됨',
  stageAria: (file: string) => `${file}. 마우스로 드래그하여 박스를 지정합니다`,
  boxAria: (cls: string, selected: boolean) =>
    `${cls} 박스${selected ? ', 선택됨. 화살표 키로 이동' : ''}`,
  prev: '← 이전 사진',
  next: '다음 사진 →',
  classLabel: '불량 종류',
  classPick: '지정할 불량 종류',
  help: "사진 위에서 드래그하여 박스를 지정합니다. 박스를 끌어 옮기고 오른쪽 아래 모서리로 크기를 조절합니다. 키보드: '박스 추가' 후 화살표로 이동, Shift+화살표로 크기 조절, Delete로 삭제합니다.",
  addBox: '+ 박스 추가',
  none: '불량 없음',
  boxesOfPhoto: (n: number) => `이 사진의 박스 ${n}개`,
  deleteBoxAria: (i: number) => `${i}번 박스 삭제`,
  delete: '삭제',
  noBoxes: '박스 없음',
  reviewedCount: (done: number, total: number) => `확인한 사진 ${done} / ${total}`,
} as const;

export const train = {
  stages: ['사진 정리', '서버 장치 준비', '모델 학습', '검증'],
  stagePhotos: (n: number, train: number, validation: number) =>
    `사진 ${n}장 중 학습 ${train}장, 검증 ${validation}장`,
  stageTraining: (round: number, total: number) =>
    total > 0 ? `${round} / ${total}회차 진행 중` : `${round}회차 진행 중`,
  stageTrainingDone: (total: number) => (total > 0 ? `${total}회차 완료` : '완료'),
  stageValidation: (n: number) => `검증 사진 ${n}장으로 정확도를 측정합니다.`,
  progressLabel: '학습 진행',
  loadFailed: '프로젝트를 불러오지 못했습니다.',
  toastStopped: '학습을 중지했습니다.',
  toastStopping: '중지 요청을 전달했습니다. 서버가 중지를 확인하면 알려 드립니다.',
  stopFailed: '중지하지 못했습니다.',
  doneToast: '모델 학습이 완료되었습니다. 결과를 확인하십시오.',
  recapPhotos: '사진',
  recapClasses: (isLocation: boolean) => (isLocation ? '불량 종류' : '이름표'),
  recapCount: (n: number) => `${n}개`,
  recapEstimate: (speed: string) => `예상 시간 (${speed})`,
  recapEstimatePlain: '예상 시간',
  recapEstimateValue: (minutes: number) => `약 ${minutes}분`,
  estimateBasis: (runs: number) =>
    `이 서버에서 같은 조건(사진 수·속도·장치)으로 끝난 학습 ${runs}번의 중앙값입니다.`,
  titleDone: '학습 완료',
  titleStopping: '학습을 중지하는 중',
  titleRunning: '모델 학습 중',
  leadRunning: '완료되면 결과 화면으로 자동 이동합니다.',
  elapsed: '경과 시간',
  movingToResult: '· 결과 화면으로 이동 중…',
  stoppingNote: '중지를 접수했습니다. 서버가 학습 종료와 장치 반납을 확인하는 중입니다',
  minutesLeft: (n: number) => `· 약 ${n}분 남음`,
  minutesLeftEstimate: (n: number) => `· 약 ${n}분 남음 (같은 조건의 지난 학습 기준)`,
  stopButton: '학습 중지',
  stoppingButton: '중지하는 중…',
  confirmTitle: '학습을 중지하시겠습니까?',
  confirmBody: '진행 중인 학습 결과는 저장되지 않습니다. 사진과 이름표는 유지됩니다.',
  confirmKeep: '학습 계속',
  confirmStop: '중지',
  failedTitle: '학습에 실패했습니다',
  failedFallback: '서버에서 학습 중 오류가 발생했습니다.',
  retrain: '다시 학습',
  backToData: '사진과 이름표로 돌아가기',
  stoppedTitle: '학습을 중지했습니다',
  stoppedLead:
    '서버가 학습 종료와 장치 반납을 확인했습니다. 사진과 이름표는 유지되며 언제든 다시 시작할 수 있습니다.',
  builtTitle: '학습된 모델이 있습니다',
  readyTitle: '학습 시작',
  builtLead: '결과를 확인하거나, 사진을 수정한 후 다시 학습할 수 있습니다.',
  readyLead: '학습 설정은 사진에 맞게 자동으로 지정됩니다.',
  start: '학습 시작',
  starting: '시작하는 중…',
  blockedTitle: '아직 학습할 수 없습니다',
  viewResult: '결과 보기',
  startHint: '학습 중에도 다른 작업을 할 수 있습니다. 완료되면 결과 화면으로 이동합니다.',
  longRun:
    '학습에는 수 분 이상 걸릴 수 있습니다. 이 화면을 닫아도 서버에서 학습은 계속 진행됩니다.',
  startFailedTitle: '학습을 시작하지 못했습니다',
  startFailed: '학습을 시작하지 못했습니다. 잠시 후 다시 시도하십시오.',
  advancedSummary: '학습 방식',
  advancedNote: '— 학습 강도·사진 크기·장치. 바꾸지 않아도 됩니다',
  precision: '학습 강도',
  precisionHint: '꼼꼼하게: 시간이 더 걸리는 대신 정확도가 다소 높아질 수 있습니다.',
  serverDecides: '사진 크기와 사용할 장치는 서버가 자동으로 지정합니다.',
  imageSize: '사진 크기',
  imageSizeOptions: ['자동 (권장: 640)', '320 — 빠름', '1024 — 작은 불량용'],
  device: '사용할 장치',
  deviceOptions: ['자동 (GPU 1 · 사용 가능)', 'GPU 2 · 다른 사용자가 사용 중', 'CPU — 느림'],
  moreSettings: "모델 종류·학습 횟수 등 세부 설정은 아래의 '고급 학습'에서 정합니다.",
  speeds: { fast: '빠르게', normal: '보통', precise: '꼼꼼하게' },
} as const;

export const result = {
  loadFailed: '결과를 불러오지 못했습니다.',
  loading: '결과를 불러오는 중…',
  backToResult: '결과로 돌아가기',
  justDone: '학습 완료',
  accuracyCaption: '정확도',
  tallyCaption: '검증 사진 정답',
  confusionCaption: '행: 정답, 열: 모델 판정',
  confusionCorner: '정답 \\ 판정',
  wrongTitle: '오판정 사진',
  wrongLead: '정답과 모델 판정을 한 문장으로 표시합니다. 사진을 누르면 크게 볼 수 있습니다.',
  noWrong: '검증 사진을 모두 맞혔습니다.',
  groupTitle: {
    missed: '놓친 불량 (불량을 양품으로 판정)',
    falseAlarm: '과검출 (양품을 불량으로 판정)',
    other: '오판정',
  },
  groupBody: {
    missed: '불량품이 그대로 출하될 수 있는 오류입니다. 가장 먼저 확인하십시오.',
    falseAlarm: '양품을 버리거나 다시 검사하게 되는 오류입니다.',
    other: '',
  },
  setNormalForOrder:
    '정상 이름표를 지정하면 놓친 불량(불량을 양품으로 판정한 사진)을 먼저 보여 드립니다.',
  setNormalLink: '사진과 이름표에서 지정',
  wrongShown: (shown: number, total: number) => `${total}장 중 ${shown}장 표시`,
  wrongShowAll: (n: number) => `모두 보기 (${n}장)`,
  detailSummary: '상세 수치',
  tester: '단일 사진 판정',
  testerDrop: '사진을 여기에 끌어다 놓으십시오',
  testerNote: '즉시 판정합니다. 이 사진은 학습에 사용되지 않습니다.',
  testerPick: '사진 선택',
  orSample: '또는 예시 사진:',
  sampleAria: (i: number) => `예시 사진 ${i}로 판정`,
  judging: '판정 중…',
  judgeFailed: '판정하지 못했습니다. 다시 시도하십시오.',
  judgedPhoto: '판정한 사진',
  seconds: (s: number) => `${s}초`,
  confidence: (word: string, pct: number) => `${word} (${pct}%)`,
  wrongAria: (i: number) => `오판정 사진 ${i}`,
  suspect: '이름표 의심',
  truth: '정답',
  model: '모델',
  confidenceTail: (pct: number) => `(확신도 ${pct}%)`,
} as const;

/** 판정 한 단어 (서버의 OK/NG/REVIEW) */
export const verdictWord = { OK: '합격', NG: '불합격', REVIEW: '재검' } as const;

export const confidenceWord = { high: '확실', mid: '다소 확실', low: '불확실' } as const;

export const server = {
  /** 서버가 이름으로 주는 건너뜀 이유 */
  skipReason: {
    hidden: '숨김 파일입니다',
    not_image: '사진이 아닙니다',
    too_large: '50MB를 초과합니다',
    unreadable: '사진이 손상되었거나 읽을 수 없는 형식입니다',
    unpaired_json: '같은 폴더에 같은 이름의 사진이 없는 JSON입니다',
    other: '제외되었습니다',
  } as Record<string, string>,
  skipLine: (name: string, reason: string) => `\`${name}\`: ${reason}.`,
  monthDay: (m: number, d: number) => `${m}월 ${d}일`,
  madeOn: (day: string) => ` · ${day} 생성`,
  status: {
    training: (made: string) => `모델 학습 중${made}`,
    trainingBadge: '학습 중',
    trained: (made: string) => `모델 완성${made}`,
    trainedBadge: '결과 보기',
    cancelled: (made: string) => `학습 중지됨${made}`,
    resumeBadge: '이어서 진행',
    arranging: (n: number, made: string) => `사진 ${n}장 정리 중${made}`,
    noPhotos: (made: string) => `사진 추가 필요${made}`,
  },
  deviceChosen: (device: string) => `서버 지정 장치: ${device}`,
  deviceByServer: '장치는 서버가 지정합니다.',
  deviceQueued: '다른 프로젝트가 장치를 사용 중이어서 대기 중입니다.',
  waitReasons: {
    no_free_gpu: '모든 GPU를 다른 학습이 쓰고 있어 대기 중입니다. 하나가 끝나면 시작합니다.',
    insufficient_gpu_memory:
      '쓸 수 있는 GPU의 남은 메모리가 이 학습에 모자라 대기 중입니다. 다른 작업이 메모리를 풀면 시작합니다.',
    gpu_concurrency_limit:
      '관리자가 정한 동시 학습 수에 이르러 대기 중입니다. 진행 중인 학습이 끝나면 시작합니다.',
    gpu_inventory_unavailable:
      '서버가 GPU 상태를 읽지 못해 대기 중입니다. 관리자에게 알려 주십시오.',
  } as Record<string, string>,
  deviceStopping: '중지를 요청했습니다. 서버가 중지를 확인하는 중입니다.',
  splitWord: (split: 'val' | 'test') => (split === 'test' ? '시험' : '검증'),
  confusionAll: (name: string, n: number) => `'${name}' 사진 ${n}장 모두 정답`,
  confusionSome: (name: string, n: number, hit: number, wrong: string) =>
    `'${name}' 사진 ${n}장 중 ${hit}장 정답. ${wrong} 오판정`,
  confusionWrong: (v: number, name: string) => `${v}장은 '${name}'(으)로`,
  staleAdvice:
    '학습 뒤 사진이나 이름표가 바뀌었습니다. 아래 숫자와 오판정 사진은 학습할 때 고정한 자료 기준이며, 바뀐 것은 다음 학습부터 반영됩니다.',
  usedForSelection: (word: string) =>
    `이 ${word} 사진은 모델 선택에도 사용되었습니다. 따라서 이 수치는 처음 보는 사진에 대한 시험 성적이 아닙니다.`,
  heldOut: '모델 선택에 사용하지 않은 시험 사진으로 확인한 결과입니다.',
  fewSamples: (n: number) => `평가 사진이 ${n}장뿐이어서 수치가 크게 변동할 수 있습니다.`,
  nextWithWrong:
    "오판정 사진의 이름표가 맞는지 확인하고, 현장 사진으로 '단일 사진 판정'도 수행하십시오.",
  nextNoWrong: "현장 사진으로 '단일 사진 판정'을 수행하십시오.",
  relabelAction: (prediction: string) => `이름표를 '${prediction}'(으)로 변경`,
  resolvedRelabel: (prediction: string) => `'${prediction}'(으)로 이동 · 다음 학습에 반영`,
  factSimple: (word: string, total: number, correct: number) =>
    `${word} 사진 ${total}장 중 ${correct}장 정답`,
  noEvaluation: '평가할 사진이 없습니다',
  headline: (word: string, total: number, correct: number) =>
    `${word} 사진 ${total}장 중 ${correct}장 정답`,
  metricAccuracyTerm: '정확도',
  metricAccuracy: (word: string) => `${word} 사진 중 정답 비율`,
  metricCorrectTerm: '정답 수',
  metricCorrectDesc: '정답 사진 / 평가 사진',
  metricSelectionValue: { yes: '예', no: '아니요' },
  metricSelectionDesc: '모델 선택에도 사용된 사진인지 여부',
  metricSelectionTerm: '모델 선택에 사용',
  noConfusion: '이 결과에는 정답·판정별 표가 없습니다.',
  judgeBase: (prediction: string, confidence: number | null) =>
    `모델 판정: '${prediction}'.${confidence === null ? '' : ` 확신도 ${confidence}%.`}`,
  judgeVerdictOk: '합격',
  judgeVerdictBad: '불합격',
  judgeVerdictReview: '재검',
  judgeReview: '확신도가 기준 미만이므로 재검으로 판정했습니다. 작업자가 다시 확인하십시오.',
  judgeNormal: (prediction: string, ok: boolean, verdict: string) =>
    `'${prediction}'은(는) 정상 이름표${ok ? '이므로' : '가 아니므로'} '${verdict}'으로 판정했습니다.`,
  blankPhotoName: '대표 사진',
  coverFile: '대표 사진',
  errors: {
    modelNotReady: '학습된 모델이 없습니다. 먼저 학습을 진행하십시오.',
    noFiles: '가져올 폴더나 사진을 먼저 선택하십시오.',
    importEmpty: 'JPG·PNG 등 사진 파일이 들어 있는 폴더를 선택하십시오.',
    importNone: '사진을 한 장도 가져오지 못했습니다.',
    importAllFailed: (n: number) =>
      `${n}개 파일을 모두 보내지 못했습니다. 서버 연결을 확인한 후 다시 시도하십시오.`,
    movePartial: (moved: number, total: number, why: string) =>
      `${total}장 중 ${moved}장을 이동한 후 중단되었습니다. ${why}`,
    unsupportedSpeed: (speed: string) => `'${speed}'은(는) 아직 선택할 수 없습니다.`,
    projectBusy:
      '이 변경은 학습이나 가져오기가 끝난 뒤에 할 수 있습니다. 사진과 이름표 편집은 학습 중에도 됩니다.',
    judgeNoFile: '판정할 사진을 끌어다 놓으십시오.',
  },
  soonNames: {
    location: '불량 위치 검출',
    sample: '샘플 프로젝트',
    save: '박스 저장',
    thisAction: '이 처리',
  },
} as const;

export const accounts = {
  login: '로그인',
  logout: '로그아웃',
  logoutEverywhere: '모든 기기에서 로그아웃',
  logoutEverywhereNote: '다른 브라우저와 기기의 로그인도 함께 끝납니다.',
  username: '로그인 아이디',
  displayName: '표시 이름',
  displayNameInvalid: '표시 이름은 제어 문자 없이 1~80자로 입력하십시오.',
  saveDisplayName: '이름 저장',
  lastAdministrator: '마지막 관리자의 사용을 중지할 수 없습니다.',
  unknownUser: '그 사용자를 찾을 수 없습니다. 목록을 새로 읽었으니 다시 확인하십시오.',
  password: '비밀번호',
  users: '사용자 관리',
  add: '사용자 추가',
  reset: '비밀번호 재설정',
  disable: '사용 중지',
  enable: '사용 재개',
  error: '요청을 처리할 수 없습니다. 입력 내용과 접속 상태를 확인하십시오.',
  invalid: '로그인 아이디와 비밀번호를 확인하십시오.',
  loading: '접속 상태를 확인하는 중…',
  loginLead: '사내 계정으로 로그인하십시오. 계정은 관리자가 만듭니다.',
  passwordHelp: '비밀번호는 12자 이상 입력하십시오.',
  usernameHelp:
    '로그인 아이디: 로그인과 기록에 쓰며 나중에 바꿀 수 없습니다. 영문자, 숫자와 _ . @ - 만 써서 3~80자로 정하십시오. 한글과 띄어쓰기는 쓸 수 없습니다. 예: inspector-kim',
  displayNameHelp:
    '표시 이름: 화면에서 사람을 부르는 이름입니다. 한글과 띄어쓰기를 쓸 수 있고 1~80자입니다. 관리자가 나중에 바꿀 수 있고, 비워 두면 로그인 아이디를 씁니다. 예: 김검사',
  usernameInvalid:
    '이 로그인 아이디는 쓸 수 없습니다. 영문자, 숫자와 _ . @ - 만 써서 3~80자로 정하십시오. 한글과 띄어쓰기는 표시 이름에 쓰십시오.',
  usernameTaken: '이미 있는 로그인 아이디입니다. 다른 아이디를 정하십시오.',
  accountInvalid:
    '로그인 아이디와 비밀번호 형식을 확인하십시오. 비밀번호는 12자 이상이어야 합니다.',
  newPassword: '새 비밀번호',
  done: '변경 사항을 저장했습니다.',
  usersLead: '이 서버를 쓰는 사용자 계정을 추가하고, 비밀번호를 재설정하거나 사용을 중지합니다.',
  addTitle: '새 사용자',
  listTitle: '사용자 목록',
  colName: '사용자',
  colRole: '역할',
  colState: '상태',
  colActions: '관리',
  roleAdmin: '관리자',
  roleMember: '구성원',
  stateActive: '사용 중',
  stateDisabled: '사용 중지됨',
  resetAria: (name: string) => `${name}의 새 비밀번호`,
  forbidden: '관리자만 볼 수 있는 화면입니다.',
  creator: (name: string) => `프로젝트 생성자 ${name}`,
  jobCreator: (name: string) => `학습 요청자 ${name}`,
  trainer: (name: string) => `최근 학습 요청자 ${name}`,
};

/** 도우미 패널과 설정 화면. 서버가 보내는 사건 문구(plan·final 등)는 서버가 정한 그대로 보인다. */
export const assistant = {
  name: '도우미',
  toggleOpen: '도우미 열기',
  toggleClose: '도우미 접기',
  toggleWaiting: '도우미 열기 (확인이 필요한 항목이 있습니다)',
  toggleRunning: '도우미 열기 (작업 중)',
  panelLabel: '도우미',
  timelineLabel: '도우미가 한 일',
  announceLabel: '도우미 진행 알림',
  intro:
    '하려는 일을 문장으로 적으면 도우미가 이 제품의 작업을 대신 진행합니다. 하는 일은 모두 아래에 표시되며 언제든 멈출 수 있습니다.',
  rules:
    '사진 파일 자체는 도우미에게 전달되지 않습니다. 사진이나 프로젝트를 삭제하는 작업은 사용자가 승인한 뒤에만 실행합니다. 요청에 현장 기밀을 적지 마십시오.',
  inputLabel: '도우미에게 요청',
  inputPlaceholder: '예: 이 폴더의 사진으로 양품/불량 검사 모델을 만들어 주십시오.',
  inputHint: 'Enter로 보내고, Shift+Enter로 줄을 바꿉니다.',
  send: '보내기',
  sending: '보내는 중…',
  starters: '이렇게 요청해 보십시오',
  starterSets: {
    start: [
      { text: '이 폴더의 사진으로 양품/불량 검사 모델을 만들어 주십시오.', photos: true },
      { text: '지금 있는 프로젝트를 알려 주십시오.', photos: false },
    ],
    data: [
      { text: '사진과 이름표 현황을 알려 주십시오.', photos: false },
      { text: '이 폴더의 사진을 가져오고 정상 이름표를 지정해 주십시오.', photos: true },
      { text: '학습을 시작해 주십시오.', photos: false },
    ],
    train: [
      { text: '학습을 시작하고 끝나면 결과를 알려 주십시오.', photos: false },
      { text: '지금 학습 진행 상황을 알려 주십시오.', photos: false },
    ],
    result: [
      { text: '검증 결과를 요약해 주십시오.', photos: false },
      { text: '이 사진 한 장을 판정해 주십시오.', photos: true },
    ],
  },
  followLabel: '단계가 끝날 때마다 해당 화면으로 안내해 주십시오',
  followHint:
    '선택하지 않으면 화면은 바뀌지 않고, 단계가 끝날 때 이동 링크만 보여 드립니다. 입력 중이거나 방금 작업했다면 선택해도 이동하지 않습니다.',
  attachTitle: '사진 첨부',
  attachLead:
    '도우미는 사용자의 컴퓨터를 읽을 수 없습니다. 사진을 미리 첨부하거나, 도우미가 요청할 때 첨부하십시오.',
  attachFolder: '폴더 선택',
  attachPhotos: '사진 선택',
  attachDrop: '폴더나 사진을 여기에 놓을 수도 있습니다.',
  attachSummary: (files: number, megabytes: number) => `사진 ${files}장 · ${megabytes}MB 첨부`,
  attachSkipped: (n: number) => `사진이 아니거나 너무 큰 파일 ${n}개는 제외했습니다.`,
  attachNone: '사진 파일이 없습니다. 폴더 안에 사진(png, jpg 등)이 있는지 확인하십시오.',
  attachTooMany: (max: number) =>
    `한 번에 첨부할 수 있는 양을 넘었습니다. 사진을 ${max}장 이하로 나누어 첨부하십시오.`,
  attachRemove: '첨부 지우기',
  attachPurposeTrain: '학습용 사진',
  attachPurposeJudge: '판정할 사진 한 장',
  attachPredictOne: '판정할 사진은 한 장만 첨부할 수 있습니다. 첫 번째 사진만 사용합니다.',
  uploading: (mb: number, total: number) => `사진을 서버에 올리는 중 ${mb}MB / ${total}MB`,
  uploadCancel: '올리기 취소',
  uploadFailed: '사진을 올리지 못했습니다. 다시 시도하십시오.',
  uploadCancelled: '사진 올리기를 취소했습니다. 요청은 보내지 않았습니다.',
  startFailed: '요청을 보내지 못했습니다. 첨부한 사진이 만료되었다면 다시 첨부하십시오.',
  startRejected:
    '요청에 파일 경로나 긴 문자열, 키처럼 보이는 내용이 있어 보내지 않았습니다. 해당 부분을 빼고 다시 적으십시오.',
  loadingRun: '요청을 접수하는 중입니다…',
  stop: '도우미 멈추기',
  stopping: '멈추는 중…',
  stopNote:
    '멈춰도 이미 접수된 학습은 서버에서 계속됩니다. 학습은 단계 안의 버튼으로 따로 중지합니다.',
  newRequest: '새 요청',
  retry: '같은 요청 다시 보내기',
  you: '요청',
  planHeading: '계획',
  runLabel: '요청 내용',
  statusRunning: '진행 중',
  statusDone: '완료',
  statusFailed: '실패',
  statusDenied: '거절됨',
  stepOn: (name: string) => `대상: 프로젝트 '${name}'`,
  stepOnNew: '대상: 새로 만든 프로젝트',
  projectQuoted: (name: string) => `프로젝트 '${name}'`,
  stepOnUnknown: '대상: 이 요청의 프로젝트',
  stepAnnounceDone: (title: string) => `${title}을(를) 마쳤습니다.`,
  stepAnnounceFailed: (title: string) => `${title}을(를) 마치지 못했습니다.`,
  stepAnnounceStart: (title: string) => `${title}을(를) 시작합니다.`,
  tool: {
    anomaly_heatmap: '이상 영역 이미지 확인',
    anomaly_auto_ok: '자동 합격 허용 변경',
    list_projects: '프로젝트 목록 확인',
    create_project: '프로젝트 만들기',
    get_project: '프로젝트 확인',
    patch_project: '프로젝트 설정 변경',
    delete_project: '프로젝트 삭제',
    import_photos: '사진 가져오기',
    list_photos: '사진과 이름표 확인',
    photo_thumbnail: '사진 미리보기 확인',
    patch_photo: '사진 이름표 변경',
    delete_photo: '사진 삭제',
    delete_photos: '선택한 사진 삭제',
    create_label: '이름표 만들기',
    rename_label: '이름표 이름 변경',
    delete_label: '이름표 삭제',
    start_training: '모델 학습 시작',
    get_job: '작업 진행 확인',
    cancel_job: '작업 중지',
    model_results: '검증 결과 확인',
    predict: '새 사진 판정',
    put_annotation: '검토 결과 저장',
    detection_original: '원본 사진 확인',
    put_mask: '결함 마스크 저장',
    get_mask: '결함 마스크 확인',
    mask_overlay: '분할 결과 이미지 확인',
    inspection_folders: '등록 폴더 확인',
    inspect_uploaded: '첨부 사진 검사',
    inspect_folder: '등록 폴더 검사',
    list_inspections: '검사 기록 확인',
    inspection_status: '검사 진행 확인',
    cancel_inspection: '검사 중지',
    inspection_results: '사진별 검사 결과 확인',
    inspection_image: '검사 사진 확인',
    review_inspection: '재검 사진 판정 확정',
    inspection_csv: '검사 결과 파일 내려받기',
    copy_inspection: '판정별 폴더로 사진 복사',
    download_model_package: '모델 패키지 내려받기',
    training_preflight: '학습 시작 전 GPU 메모리 점검',
    candidate_training_estimate: '후보 학습 시간 어림',
    describe_model: '모델 이름·메모 변경',
    undo_inspection: '재검 확정 되돌리기',
    mask_labelme: '결함 마스크 LabelMe 내보내기',
  } as Record<string, string>,
  jobImport: '사진 가져오기 진행',
  jobTraining: '모델 학습 진행',
  unknownTool: '서버 작업',
  labelAlias: (n: number) => `이름표 ${n}`,
  results: {
    projects: (n: number) => `프로젝트 ${n}개를 확인했습니다.`,
    created: '새 프로젝트를 만들었습니다.',
    project: (photos: number, models: number, labels: number) =>
      `사진 ${photos}장 · 모델 ${models}개 · 이름표 ${labels}개`,
    normalLabel: (label: string) => `정상 이름표: ${label}`,
    deleted: '삭제했습니다.',
    accepted: '서버가 요청을 접수했습니다.',
    photos: (total: number, unlabeled: number) =>
      `사진 ${total}장 · 이름표 없는 사진 ${unlabeled}장`,
    split: (train: number, val: number, test: number) =>
      `학습 ${train}장 · 검증 ${val}장 · 시험 ${test}장`,
    modelDescribed: '모델의 이름과 메모를 저장했습니다.',
    labelMe:
      '마스크를 LabelMe 형식으로 받았습니다. 파일은 도우미가 아니라 브라우저에서 내려받습니다.',
    preflight: (status: string | null) =>
      status === 'fits'
        ? '시작 전 점검: GPU 메모리에 들어갑니다. 학습은 시작하지 않았습니다.'
        : status === 'insufficient'
          ? '시작 전 점검: GPU 메모리가 모자랍니다. 학습은 시작하지 않았습니다.'
          : status === 'cpu'
            ? '시작 전 점검: 이 서버는 CPU로 학습하므로 점검할 것이 없습니다.'
            : '시작 전 점검: 이 모델은 메모리를 미리 계산하지 않습니다.',
    candidateEstimate: (seconds: number | null) =>
      seconds === null
        ? '같은 조건으로 끝난 학습 기록이 없어 시간을 어림하지 않았습니다.'
        : `같은 조건으로 끝난 학습 기록으로 어림하면 약 ${Math.max(1, Math.round(seconds / 60))}분입니다.`,
    labelCount: (label: string, n: number) => `${label} ${n}장`,
    boxes: (reviewed: number, total: number) => `확인한 사진 ${reviewed}장 / ${total}장`,
    boxCount: (label: string, n: number) => `${label} 박스 ${n}개`,
    accuracy: (correct: number, total: number, pct: number) =>
      `검증 사진 ${total}장 중 ${correct}장을 맞혔습니다 (${pct}%).`,
    mistakes: (n: number) => `틀린 사진 ${n}장`,
    selectionUsed: '모델 선정에 쓴 검증 사진이므로 실제보다 좋게 보일 수 있습니다.',
    detectFound: (label: string, found: number, missed: number, wrong: number) =>
      `${label}: 찾음 ${found} · 놓침 ${missed} · 잘못 찾음 ${wrong}`,
    verdict: { OK: '합격', NG: '불합격', REVIEW: '재검' } as Record<string, string>,
    judged: (verdict: string, label: string | null, confidence: number | null) =>
      `판정 ${verdict}${label ? ` · '${label}'` : ''}${confidence === null ? '' : ` · 확신도 ${Math.round(confidence * 100)}%`}`,
    done: '완료했습니다.',
    maskSaved: '결함 마스크를 저장했습니다.',
    inspection: {
      folders: (input: number, output: number) => `등록 폴더: 입력 ${input}개 · 보관 ${output}개`,
      list: (n: number) => `검사 기록 ${n}건을 확인했습니다.`,
      started: '검사를 시작했습니다. 진행은 검사 화면에서 볼 수 있습니다.',
      progress: (state: string, processed: number, total: number) =>
        `${state} · ${total}장 중 ${processed}장 처리`,
      review: (n: number) => `재검 대기 ${n}장`,
      counts: (label: string, n: number) => `${label} ${n}장`,
      rows: (n: number) => `검사 결과 ${n}장을 확인했습니다.`,
      decided: '재검 사진의 판정을 확정해 기록했습니다.',
      undone: '확정을 되돌렸습니다. 이 사진은 다시 재검 대기이며, 되돌린 기록이 남았습니다.',
      stopped: '검사를 중지했습니다.',
      copied: '판정별 폴더로 복사했습니다.',
      download:
        '내려받을 파일을 준비했습니다. 파일은 브라우저에서 내려받고, 도우미는 내용을 보지 않습니다.',
      state: {
        accepted: '접수됨',
        running: '검사 중',
        stopping: '중지하는 중',
        completed: '완료',
        aborted: '중지됨',
        failed: '실패',
      } as Record<string, string>,
    },
    saved: '저장했습니다.',
    seen: '서버 안에서 사진을 확인했습니다. 사진 자체는 도우미에게 전달되지 않습니다.',
    failed: (status: number | null) =>
      status === null
        ? '서버가 요청을 처리하지 못했습니다.'
        : status === 403
          ? '이 작업은 허용되지 않아 실행하지 않았습니다.'
          : status === 404
            ? '대상을 찾을 수 없었습니다.'
            : status === 409
              ? '다른 작업과 겹쳐 실행하지 못했습니다.'
              : status === 412
                ? '확인한 뒤 대상이 바뀌어 실행하지 않았습니다.'
                : status === 422
                  ? '요청 내용이 올바르지 않아 실행하지 못했습니다.'
                  : `서버가 요청을 처리하지 못했습니다 (오류 ${status}).`,
  },
  stage: {
    waiting: '대기 중',
    preparing: '준비 중',
    training: '학습 중',
    indexing: '결과 정리 중',
    finishing: '마무리 중',
  } as Record<string, string>,
  jobState: {
    queued: '대기 중',
    running: '진행 중',
    stopping: '중지하는 중',
    stopped: '중지됨',
    done: '완료',
    failed: '실패',
  } as Record<string, string>,
  progressLabel: '작업 진행',
  epochs: (round: number, total: number) => `${round} / ${total}회차`,
  longJobNote:
    '서버에서 계속 진행됩니다. 이 패널을 접거나 다른 화면으로 이동해도 되고, 끝나면 이 목록에 결과가 표시됩니다.',
  stopTraining: '학습 중지',
  stoppingTraining: '중지 요청 중…',
  stopTrainingFailed: '학습을 중지하지 못했습니다. 학습 화면에서 확인하십시오.',
  open: {
    data: '사진과 이름표 보기',
    train: '학습 진행 보기',
    result: '결과 보기',
  },
  navigated: (screen: string) => `${screen} 화면으로 이동했습니다.`,
  files: {
    heading: '사진이 필요합니다',
    lead: (purpose: 'import_photos' | 'predict') =>
      purpose === 'predict'
        ? '도우미가 판정할 사진 한 장을 요청했습니다. 사진을 선택하면 서버로 올린 뒤 작업을 이어 갑니다.'
        : '도우미가 프로젝트에 넣을 사진을 요청했습니다. 폴더나 사진을 선택하면 서버로 올린 뒤 작업을 이어 갑니다.',
    send: '첨부하고 계속',
    sending: '올리는 중…',
    attached: '사진을 첨부했습니다. 도우미가 작업을 이어 갑니다.',
    attachedCount: (n: number) => `사진 묶음 ${n}개를 첨부했습니다.`,
    sendFailed:
      '사진을 첨부하지 못했습니다. 요청이 만료되었거나 실행이 끝났을 수 있습니다. 다시 시도하십시오.',
  },
  question: {
    heading: '도우미가 묻습니다',
    answerLabel: '답변',
    send: '답변 보내기',
    choices: '이름표에서 고르기',
    answered: (text: string) => `답변: ${text}`,
    sendFailed: '답변을 보내지 못했습니다. 이미 처리되었거나 실행이 끝났을 수 있습니다.',
  },
  approval: {
    heading: '승인이 필요합니다',
    lead: '아래 작업은 되돌릴 수 없을 수 있어 사용자의 승인이 있어야 실행됩니다.',
    approve: '승인하고 실행',
    reject: '거절',
    approved: '승인했습니다.',
    rejected: '거절했습니다. 이 작업은 실행하지 않았습니다.',
    sendFailed: '결정을 보내지 못했습니다. 이미 처리되었거나 실행이 끝났을 수 있습니다.',
    inspectionCancel:
      '진행 중인 검사를 중지합니다. 처리한 사진의 결과는 남고, 나머지 사진은 판정되지 않습니다.',
    inspectionCopy:
      '검사 결과를 판정별 폴더로 복사합니다. 요청마다 새 하위 폴더를 만들고 이전 사본은 그대로 둡니다.',
    projectDelete: (photos: number | null, models: number | null) =>
      `프로젝트 전체를 삭제합니다. 사진 ${photos ?? '?'}장과 모델 ${models ?? '?'}개가 함께 사라집니다.`,
    photosDelete: (n: number, total: number | null) =>
      `선택한 사진 ${n}장을 삭제합니다${total === null ? '' : ` (프로젝트 사진 ${total}장 중)`}.`,
    photoDelete: (total: number | null) =>
      `사진 1장을 삭제합니다${total === null ? '' : ` (프로젝트 사진 ${total}장 중)`}.`,
    labelDelete: (label: string, total: number | null) =>
      `이름표 '${label}'을(를) 삭제합니다${total === null ? '' : ` (프로젝트 사진 ${total}장에 영향을 줄 수 있습니다)`}.`,
    jobCancel: '진행 중인 학습 작업을 중지합니다.',
    generic: (title: string) => `${title} 작업을 실행합니다.`,
    irreversible: '삭제한 뒤에는 복구할 수 없습니다.',
    scope: (project: string) => `대상: ${project}`,
    pending: '결정을 기다리는 중입니다.',
    goTo: (n: number) => `확인이 필요한 항목 ${n}건으로 이동`,
  },
  final: {
    heading: '도우미의 답변',
    tokens: (n: number) => `사용한 토큰 ${n.toLocaleString('ko-KR')}개`,
  },
  endings: {
    cancelled: {
      title: '도우미를 멈췄습니다',
      body: '이미 접수된 작업은 서버에서 계속될 수 있습니다. 학습 화면에서 확인하십시오.',
    },
    budget: {
      title: '실행 한도에 도달했습니다',
      memberBody:
        '관리자가 정한 단계·토큰·시간 한도에 도달해 멈췄습니다. 한도를 바꾸려면 관리자에게 요청하십시오.',
      adminBody:
        '설정한 단계·토큰·시간 한도에 도달해 멈췄습니다. 설정 화면에서 한도를 조정할 수 있습니다.',
    },
    interrupted: {
      title: '서버가 다시 시작되어 중단되었습니다',
      body: '접수된 작업의 결과를 화면에서 확인한 뒤 새 요청을 보내십시오.',
    },
    session: {
      title: '로그인이 끝나 도우미가 멈췄습니다',
      body: '다시 로그인한 뒤에도 이 기록은 그대로 보입니다. 이미 접수된 작업은 서버에서 계속될 수 있으니 확인한 뒤 새 요청을 보내십시오.',
    },
    rejected: {
      title: '승인하지 않아 멈췄습니다',
      body: '거절한 작업은 실행하지 않았습니다. 데이터는 그대로입니다.',
    },
    stale: {
      title: '대상이 바뀌어 실행하지 않았습니다',
      body: '승인을 기다리는 동안 프로젝트가 바뀌었습니다. 현재 상태를 확인한 뒤 새로 요청하십시오.',
    },
    forbidden: {
      title: '허용되지 않는 작업입니다',
      body: '이 계정의 권한이나 이 요청의 범위를 벗어나 실행하지 않았습니다.',
    },
    conflict: {
      title: '다른 작업과 겹쳐 멈췄습니다',
      body: '진행 중인 작업이 끝난 뒤 다시 요청하십시오.',
    },
    invalid: {
      title: '요청을 수행할 수 없습니다',
      body: '도우미가 만든 작업 내용이 올바르지 않았습니다. 요청을 더 구체적으로 적어 다시 보내십시오.',
    },
    provider: {
      title: '도우미 연결에 문제가 생겼습니다',
      body: '도우미 공급자와 통신하지 못했거나 응답을 받지 못했습니다. 잠시 후 다시 시도하십시오. 계속되면 관리자에게 알리십시오.',
    },
    other: {
      title: '요청을 수행할 수 없어 멈췄습니다',
      body: '이미 진행된 단계는 위 목록에서 확인할 수 있습니다.',
    },
  },
  unconfigured: {
    title: '도우미가 아직 설정되지 않았습니다',
    adminBody:
      '회사 API 키를 연결해야 도우미를 쓸 수 있습니다. 설정 화면에서 키를 저장하거나, 서버 환경 변수로 키를 공급하십시오.',
    memberBody:
      '관리자가 회사 API 키를 연결해야 도우미를 쓸 수 있습니다. 관리자에게 설정을 요청하십시오.',
    openSettings: '도우미 설정 열기',
  },
  connection: {
    lost: '서버와 연결이 끊겼습니다. 다시 연결하는 중입니다. 서버에서 진행 중인 작업은 계속됩니다.',
    resumed: '서버와 다시 연결했습니다.',
    gone: '이 실행 기록을 찾을 수 없습니다.',
  },
  past: {
    title: '지난 요청',
    empty: '아직 요청한 기록이 없습니다.',
    open: '열기',
    openLabel: (text: string) => `지난 요청 열기: ${text}`,
    current: '현재 보는 기록',
    states: {
      running: '진행 중',
      question: '답변 대기',
      approval: '승인 대기',
      done: '완료',
      budget: '한도 도달',
      cancelled: '멈춤',
      failed: '중단',
      interrupted: '서버 재시작으로 중단',
    } as Record<string, string>,
    viewing: '지난 기록을 보고 있습니다.',
    back: '현재로 돌아가기',
    more: '더 보기',
    loadFailed: '지난 요청을 불러오지 못했습니다.',
  },
  settingsLink: '도우미 설정',
  settings: {
    title: '도우미 설정',
    lead: '도우미가 사용할 회사 API 연결과 한도를 정합니다. 관리자만 바꿀 수 있습니다.',
    forbidden: '관리자만 볼 수 있는 화면입니다.',
    loadFailed: '설정을 불러오지 못했습니다.',
    back: '오늘로',
    status: '연결 상태',
    configured: '키가 설정되어 있습니다.',
    configuredModel: (model: string) => `키가 설정되어 있습니다. 사용 모델: ${model}`,
    notConfigured: '키가 설정되어 있지 않습니다. 도우미를 쓸 수 없습니다.',
    keyTitle: '회사 API 키',
    keyLabel: '새 API 키',
    keyHelp:
      '저장하면 서버에만 보관되고 다시 표시되지 않습니다. 교체하려면 새 키를 입력해 저장하십시오. 비워 두고 저장하면 기존 키를 그대로 씁니다.',
    keyPlaceholder: '키를 붙여 넣으십시오',
    keyEnvNote: '서버 환경 변수로 키를 공급한 경우에는 저장한 키가 없어도 연결됩니다.',
    modelTitle: '모델',
    modelLabel: '사용할 모델',
    modelHelp: '서버가 허용한 모델만 고를 수 있습니다.',
    budgetTitle: '실행 한도',
    budgetHelp: '한 번의 요청이 이 한도에 닿으면 도우미가 멈춥니다.',
    steps: '최대 단계 수',
    tokens: '최대 토큰 수',
    seconds: '최대 시간(초)',
    privacyTitle: '외부로 나가는 정보',
    filenames: '사진 파일명을 도우미 공급자에게 보낼 수 있게 허용',
    filenamesHelp:
      '기본은 허용하지 않으며, 파일명은 [사진]으로 바꿔 전달합니다. 사진 파일 자체는 어떤 설정에서도 전달되지 않습니다.',
    save: '설정 저장',
    saving: '저장하는 중…',
    saved: '설정을 저장했습니다.',
    keySaved: '설정과 키를 저장했습니다. 키는 다시 표시되지 않습니다.',
    saveFailed: '설정을 저장하지 못했습니다. 값의 범위를 확인하십시오.',
    range: (min: number, max: number) => `${min}~${max}`,
    usageTitle: '사용량',
    usageLead:
      '전체 사용자의 도우미 실행 수와 공급자가 보고한 토큰 수입니다. 연결 시험에 쓴 토큰은 포함하지 않습니다.',
    usageLoading: '사용량을 불러오는 중…',
    usageFailed: '사용량을 불러오지 못했습니다.',
    usageEmpty: '아직 도우미를 사용한 기록이 없습니다.',
    usageTotal: (runs: number, tokens: number) =>
      `실행 ${runs.toLocaleString('ko-KR')}회 · 토큰 ${tokens.toLocaleString('ko-KR')}개`,
    usageByUser: '사용자별',
    usageByProject: '프로젝트별',
    usageColUser: '사용자',
    usageColProject: '프로젝트',
    usageColRuns: '실행',
    usageColTokens: '토큰',
    usageNoProject: '프로젝트 지정 없음',
    usageDeletedProject: '삭제된 프로젝트',
    testTitle: '연결 시험',
    testLead:
      '저장된 키와 모델로 도구 없이 짧은 요청을 한 번 보내 공급자가 응답하는지 확인합니다. 토큰이 소량 사용됩니다.',
    testButton: '연결 시험',
    testing: '시험 중…',
    testDirty: '먼저 설정을 저장한 뒤 시험하십시오.',
    testOk: (model: string, answer: string, tokens: number | null) =>
      `연결되었습니다. ${model}이(가) "${answer}"(이)라고 응답했습니다${tokens === null ? '' : ` (토큰 ${tokens}개)`}.`,
    testNoKey: '키가 설정되어 있지 않아 시험하지 못했습니다.',
    testFail: '공급자와 통신하지 못했습니다. 키와 네트워크 설정을 확인하십시오.',
    perUser: '사용자별 계정 연결은 지원하지 않습니다. 모든 사용자가 위의 회사 키를 함께 씁니다.',
  },
} as const;
export const anomaly = {
  good: '양품',
  defect: '불량',
  goodRequired: '양품 · 필수',
  defectOptional: '불량 · 선택',
  lead: '양품 사진은 학습에 필요합니다. 불량 사진은 학습에 쓰지 않고 판정 기준 설정과 시험에만 사용합니다.',
  folderHint:
    '양품 폴더 이름은 good 또는 ok, 불량 폴더 이름은 defect 또는 ng로 지정할 수 있습니다.',
  ready: '양품 사진으로 학습할 수 있습니다.',
  notReady: '학습과 기준 설정에 사용할 양품 사진을 추가하십시오.',
  evaluate: '사진마다 이상 점수를 계산하고 판정 기준을 정합니다.',
  trainGood: '학습용 양품',
  stagePhotos: (train: number, calibration: number) =>
    `학습용 양품 ${train}장 · 기준 설정용 양품 ${calibration}장`,
  calibrationGood: '기준 설정용 양품',
  group: '부품 묶음',
  groupHint:
    '같은 부품을 여러 번 찍은 사진에는 같은 이름을 입력하십시오. 비우고 저장하면 묶음이 해제됩니다.',
  saved: '저장했습니다.',
  saveFailed: '변경 내용을 저장하지 못했습니다.',

  /* ----- 결과 화면 ----- */
  eyebrowDone: '학습 완료',
  headline: (defects: number, caught: number) => `시험 불량 ${defects}장 중 ${caught}장 검출`,
  headlineNoDefects: (good: number) => `시험 양품 ${good}장으로 확인`,
  headlineNoTest: '시험 사진 없음',
  factMissedNone: (defects: number) => `시험 불량 ${defects}장을 모두 불합격으로 판정했습니다.`,
  factMissed: (defects: number, missed: number) =>
    `시험 불량 ${defects}장 중 ${missed}장을 합격으로 판정했습니다 (놓친 불량).`,
  factNoDefects: '시험 사진에 불량이 없어 불량을 놓치는지 확인하지 못했습니다.',
  factFlaggedNone: (good: number) => `시험 양품 ${good}장을 모두 합격으로 판정했습니다.`,
  factFlagged: (good: number, flagged: number) =>
    `시험 양품 ${good}장 중 ${flagged}장을 불합격으로 판정했습니다 (과검출).`,
  factFailures: (n: number) => `${n}장은 점수를 계산하지 못해 재검으로 분류했습니다.`,
  /** 시험 수로 말할 수 있는 것. 부품 단위 단측 95% 상한을 평이하게 */
  missNone:
    '시험에 불량 사진이 없으므로, 이 모델이 불량을 얼마나 놓치는지는 아직 알 수 없습니다. 불량 사진을 추가한 뒤 다시 학습하십시오.',
  missUnbounded: (parts: number) =>
    `시험한 불량 부품이 ${parts}개뿐이어서, 이 결과로는 실제로 불량을 놓치는 비율에 대해 판단할 수 없습니다. 현장 적용 전에 더 많은 불량 사진으로 확인하십시오.`,
  missCaught: (parts: number, upper: number) =>
    `시험한 불량 부품 ${parts}개를 모두 찾았습니다. 다만 ${parts}개로 확인할 수 있는 것은 실제로 놓치는 비율이 ${upper}%보다 낮을 가능성이 높다(95% 신뢰)는 정도입니다.`,
  missMissed: (parts: number, missed: number, upper: number) =>
    `시험한 불량 부품 ${parts}개 중 ${missed}개를 놓쳤습니다. 시험 수가 적어 실제로 놓치는 비율은 최대 ${upper}%까지일 수 있습니다(95% 신뢰).`,
  limitation:
    '이상 영역 표시는 양품과 다른 곳을 가리킬 뿐이며 결함의 종류나 크기를 판정하지 않습니다. 실제 결함인지는 원본 사진에서 확인하십시오.',
  retrainNote: '사진을 추가하거나 이름표를 바꾼 뒤에는 다시 학습해야 결과에 반영됩니다.',
  matrixCaption: (threshold: string) => `시험 사진, 기준 ${threshold}`,
  matrixCorner: '정답 \\ 판정',
  matrixPass: '합격',
  matrixFail: '불합격',
  bigCaption: '시험 불량 검출',
  bigCaptionGood: '시험 양품 합격',

  photosTitle: '확인할 사진',
  photosLead:
    '시험 사진과 검증 사진(판정 기준을 정하는 데 쓴 사진)입니다. 사진을 누르면 크게 보고 이상 영역을 겹쳐 볼 수 있습니다.',
  noPhotos: '확인할 시험·검증 사진이 없습니다.',
  groupTitle: {
    missed: '놓친 불량 (불량을 합격으로 판정)',
    falseAlarm: '과검출 (양품을 불합격으로 판정)',
    correct: '맞게 판정한 사진',
  },
  groupBody: {
    missed: '불량품이 그대로 출하될 수 있는 오류입니다. 가장 먼저 확인하십시오.',
    falseAlarm: '양품을 버리거나 다시 검사하게 되는 오류입니다.',
    correct: '',
  },
  splitTest: '시험',
  splitVal: '검증',
  truth: '정답',
  verdictLabel: '판정',
  scoreLine: (score: string, threshold: string) => `이상 점수 ${score} (기준 ${threshold})`,
  scoreMissing: '점수 없음 (처리 실패)',
  originalMissing: '원본 사진이 삭제되어 열 수 없습니다.',
  photoAria: (name: string) => `${name} 크게 보기`,
  shown: (shown: number, total: number) => `${total}장 중 ${shown}장 표시`,
  showAll: (n: number) => `모두 보기 (${n}장)`,

  threshold: '판정 기준',
  thresholdLead:
    '이상 점수는 0~1 사이 값이며 양품 사진과 다를수록 큽니다. 점수가 기준 이상이면 불합격으로 판정합니다.',
  thresholdAuto: (t: string) => `현재 기준 ${t} · 학습 때 검증 사진으로 자동으로 정한 값`,
  thresholdManual: (t: string, auto: string) => `현재 기준 ${t} · 직접 정한 값 (자동 값 ${auto})`,
  thresholdInput: '판정 기준 값',
  stripGood: '양품',
  stripDefect: '불량',
  stripLegend: '채운 점: 시험 사진 · 빈 점: 검증 사진 · 세로선: 판정 기준',
  preview: (defects: number, caught: number, good: number, flagged: number) => [
    { text: `이 기준을 시험 사진에 적용하면 불량 ${defects}장 중 ` },
    { text: `${caught}장`, strong: true },
    { text: `을 불합격으로 판정하고, 양품 ${good}장 중 ` },
    { text: `${flagged}장`, strong: true },
    { text: '을 불합격으로 판정합니다.' },
  ],
  previewNoTest: '시험 사진이 없어 미리 볼 수 없습니다.',
  apply: '기준 적용',
  applying: '적용하는 중…',
  applied: '판정 기준을 적용했습니다.',
  resetAuto: '자동 값으로 되돌리기',
  thresholdLine: (t: number) => `판정 기준 ${t}`,
  outOfRange: '0 이상 1 이하의 값을 입력하십시오.',

  suspended: '자동 합격 보류 중',
  suspendedBody: (reason: string) =>
    `${reason} 그래서 점수가 기준보다 낮은 사진도 합격 대신 재검으로 판정합니다.`,
  overridden: '자동 합격 허용 중',
  overriddenBody: (reason: string) =>
    `${reason} 그런데도 점수가 기준보다 낮은 사진을 합격으로 판정하도록 허용되어 있습니다.`,
  reasons: {
    miss_bound_exceeded: '확인한 불량이 아직 적어 놓치는 비율이 목표 안에 든다고 말할 수 없습니다.',
    independent_defect_missed: '시험에서 놓친 불량이 있습니다.',
    no_independent_defect_check: '시험에 점수를 계산한 불량 사진이 없습니다.',
    calibration_defect_missed: '검증 사진에서 놓친 불량이 있습니다.',
    model_evidence_unavailable: '모델의 평가 기록을 읽을 수 없습니다.',
  },
  enable: '자동 합격 허용',
  disable: '허용 해제',
  confirmTitle: '자동 합격을 허용하시겠습니까?',
  confirm: '허용',
  confirmation: (reason: string, threshold: string) =>
    `${reason} 허용하면 점수가 기준 ${threshold}보다 낮은 사진은 사람의 확인 없이 합격으로 판정되므로 불량이 통과할 수 있습니다. 허용한 계정과 시각이 기록됩니다.`,
  /** at: 화면 공통 형식으로 바꾼 시각 (formatUnix) */
  recorded: (actor: string, at: string) => `${actor} 계정이 ${at}에 허용했습니다.`,

  heatmap: '이상 영역 표시',
  opacity: '표시 진하기',
  heatmapHint: '파랑·청록: 기준 아래의 작은 차이 · 주황·빨강: 기준 이상의 차이',
  heatmapFailed: '이상 영역 이미지를 불러오지 못했습니다.',

  judgeOk: (score: string, threshold: string) =>
    `이상 점수 ${score} · 기준 ${threshold} 미만이므로 합격으로 판정했습니다.`,
  judgeNg: (score: string, threshold: string) =>
    `이상 점수 ${score} · 기준 ${threshold} 이상이므로 불합격으로 판정했습니다.`,
  judgeReview: (score: string, threshold: string) =>
    `이상 점수 ${score} · 기준 ${threshold} 미만이지만 자동 합격이 보류되어 재검으로 판정했습니다.`,
  judgeNoThreshold: '모델의 평가 기록을 읽을 수 없어 재검으로 판정했습니다.',
  processingFailed: '사진을 처리하지 못해 재검으로 판정했습니다. 원본을 직접 확인하십시오.',
  regions: (n: number) => (n === 0 ? '기준 이상의 영역이 없습니다.' : `기준 이상의 영역 ${n}곳`),

  approvalPhotos: (n: number) => `프로젝트 사진 ${n}장`,
  approvalModels: (n: number) => `프로젝트 모델 ${n}개`,
  approvalProject: (id: string) => `대상 프로젝트 ${id}`,
  approvalModel: (id: string) => `대상 모델 ${id}`,
  assistantReadiness: (
    total: number,
    train: number | null,
    calibration: number | null,
    defects: number | null,
  ) =>
    [
      `사진 ${total}장`,
      train === null ? null : `학습용 양품 ${train}장`,
      calibration === null ? null : `기준 설정용 양품 ${calibration}장`,
      defects === null ? null : `불량 ${defects}장`,
    ]
      .filter(Boolean)
      .join(' · '),
  verdict: { OK: '합격', NG: '불합격', REVIEW: '재검' },
};

/** 영역 분할: 사진과 이름표(마스크 편집) */
export const segmentation = {
  exportTitle: '이름표 내보내기',
  exportPng: '마스크 PNG',
  exportLabelMe: 'LabelMe JSON',
  exporting: '내려받는 중…',
  exportNote:
    '이 사진의 서버에 저장된 마스크를 원본 좌표로 내려받습니다. PNG의 픽셀 0은 배경이고 n은 불량 종류 순서의 n번째입니다.',
  exportClasses: (names: string) =>
    `PNG를 다시 가져올 때는 불량 종류 순서(${names})를 함께 보관하십시오.`,
  exportLabelMeNote:
    'LabelMe의 imagePath는 서버에 기록된 사진 파일 이름입니다. 함께 보관하는 사진의 파일 이름과 맞춰 두십시오.',
  exportUnreviewed:
    '확인하지 않은 사진은 내보낼 수 없습니다. 마스크를 저장하거나 불량 없음으로 확인한 뒤 내려받으십시오.',
  exportDirty: '저장하지 않은 획은 내보내지 않습니다. 저장한 뒤 내려받으십시오.',
  exportDone: (name: string) => `${name}을(를) 내려받았습니다.`,
  exportFailed: '이름표를 내려받지 못했습니다.',
  lead: "사진을 올린 뒤 사진마다 결함이 있는 영역을 칠하십시오. 결함이 없는 사진은 '불량 없음'으로 확인합니다. 확인한 사진이 10장 이상이면 학습할 수 있습니다.",
  emptyTitle: '사진 폴더를 여기에 끌어다 놓으십시오',
  emptyBody:
    '사진과 같은 이름의 LabelMe JSON(다각형·사각형)을 같은 폴더에 함께 올리면 칠한 영역으로 가져옵니다. JSON이 없는 사진은 아직 확인하지 않은 사진으로 들어갑니다.',
  tree: ['부품_사진/', '├ IMG_0001.png', '├ IMG_0001.json', '└ …'],
  treeLabel: '폴더 예시',
  addPhotos: '사진 더 넣기',
  importNote:
    'LabelMe JSON은 사진과 같은 폴더에 같은 이름으로 올리십시오. 짝이 없는 JSON은 건너뜁니다.',
  photoList: '사진 목록',
  reviewedAria: ' (확인함)',
  stageAria: (name: string) => `${name} 마스크 편집 영역`,
  toolsLabel: '도구',
  tools: {
    brush: '브러시',
    erase: '지우개',
    polygon: '다각형',
    rectangle: '사각형',
    pan: '이동',
  },
  brushSize: '브러시 크기',
  px: (n: number) => `${n}px`,
  undo: '되돌리기',
  redo: '다시 실행',
  zoomIn: '확대',
  zoomOut: '축소',
  zoomFit: '맞춤',
  zoomValue: (pct: number) => `${pct}%`,
  showMask: '마스크 표시',
  maskOpacity: '진하기',
  classPick: '불량 종류',
  classGroup: '그릴 불량 종류',
  classNone: '불량 종류가 없습니다. 종류를 먼저 추가하십시오.',
  classKey: (n: number, name: string) => `${name} (${n}번 키)`,
  save: '저장',
  saving: '저장하는 중…',
  saved: '저장했습니다.',
  saveNext: '저장하고 다음 사진',
  noDefect: '불량 없음으로 저장',
  noDefectSaved: '불량 없는 사진으로 확인했습니다.',
  unsaved: '저장하지 않은 변경이 있습니다.',
  unsavedMove: '사진을 옮기면 변경을 저장합니다.',
  unsavedNext: '저장하지 않은 변경이 있습니다. 다음 단계로 가면 먼저 저장합니다.',
  reviewedYes: '확인함',
  reviewedNo: '아직 확인하지 않음',
  paintedClasses: (names: string) => `칠한 종류: ${names}`,
  nothingPainted: '칠한 영역이 없습니다.',
  help: [
    'B 브러시 · E 지우개 · P 다각형 · R 사각형 · H 이동',
    '1~9 불량 종류 · [ ] 브러시 크기 · + − 0 확대·축소·맞춤',
    'Ctrl+Z 되돌리기 · Ctrl+Shift+Z 다시 실행 · Ctrl+S 저장',
    '방향키로 십자 표시를 옮기고 Space로 찍습니다. 다각형은 Enter로 닫고 Esc로 취소합니다.',
    'PageUp·PageDown 이전·다음 사진',
  ],
  polygonHint: '꼭짓점을 차례로 누르십시오. 첫 점을 누르거나 Enter를 누르면 닫습니다.',
  rectangleHint: '마주 보는 두 꼭짓점을 누르거나 끌어서 그리십시오.',
  keyboardSummary: '키보드 사용법',
  position: (x: number, y: number) => `십자 표시 위치 ${x}, ${y}`,
  strokeCount: (n: number) => `저장 전 ${n}획`,
  conflict:
    '다른 곳에서 이 사진의 마스크를 먼저 수정했습니다. 최신 마스크를 다시 불러왔습니다. 저장하지 못한 변경은 사라졌으니 확인한 뒤 다시 칠하십시오.',
  reloadFailed: '최신 마스크를 불러오지 못했습니다. 화면을 다시 불러온 뒤 다시 시도하십시오.',
  retryLoad: '다시 불러오기',
  maskLoading: '마스크를 불러오는 중…',
  maskFailed: '마스크를 불러오지 못했습니다.',
  maskRetry: '마스크 다시 불러오기',
  saveFailed: '저장하지 못했습니다.',
  tooManyStrokes: '한 번에 저장할 수 있는 획은 10,000개입니다. 먼저 저장하십시오.',
  reviewedCount: (done: number, total: number) => `확인한 사진 ${done} / ${total}장`,
  ready: (n: number) => `확인한 사진 ${n}장 · 학습할 수 있습니다.`,
  fewer: (cls: string, n: number) =>
    `'${cls}'을(를) 칠한 확인 사진이 ${n}장뿐입니다. 15장 이상이면 더 안정적으로 찾습니다.`,
  prev: '이전 사진',
  next: '다음 사진',
  perClassCount: (cls: string, n: number) => `${cls} ${n}장`,
} as const;

/** 영역 분할: 확인하고 쓰기(결과) */
export const segResult = {
  eyebrowDone: '학습 완료',
  headline: (defects: number, found: number) => `시험 불량 ${defects}장 중 ${found}장 검출`,
  headlineNoDefects: (good: number) => `시험 사진 ${good}장 중 불량이 없습니다`,
  headlineNoTest: '따로 둔 시험 사진이 없습니다',
  headlineValidation: (defects: number, found: number) =>
    `검증 불량 ${defects}장 중 ${found}장에서 결함 영역을 찾았습니다`,
  factValidation: (defects: number, found: number) =>
    `검증 불량 사진 ${defects}장 중 ${found}장에서 실제 결함 영역을 찾았습니다.`,
  validationNote:
    '검증 사진은 모델을 고를 때 썼습니다. 자동 합격은 이후 검사자가 따로 확인한 검사 결과로만 열립니다.',
  bigCaptionValidation: '검증 불량 영역 찾음',
  factMissed: (n: number, missed: number) =>
    `시험 불량 ${n}장 중 ${missed}장은 판정 기준으로는 합격입니다 (놓친 불량).`,
  factMissedNone: (n: number) => `시험 불량 ${n}장을 모두 불합격 또는 재검 기준으로 찾았습니다.`,
  factHeld: (n: number) =>
    `놓친 불량 중 ${n}장은 자동 합격 보류로 재검이 되었습니다. 보류하지 않았다면 합격으로 나갈 사진입니다.`,
  factFlagged: (good: number, flagged: number) =>
    `시험 양품 ${good}장 중 ${flagged}장을 불합격으로 판정했습니다 (과검출).`,
  factFlaggedNone: (good: number) => `시험 양품 ${good}장을 불합격으로 판정하지 않았습니다.`,
  factReview: (n: number) => `재검으로 판정한 시험 사진이 ${n}장 있습니다.`,
  limitation:
    '판정은 모델이 결함으로 분류한 연결 영역의 최대 확률로 합니다. 영역을 놓친 사진은 합격이 되기 쉬우므로 놓친 불량을 가장 먼저 확인하십시오.',
  staleNote:
    '학습 뒤에 사진이나 마스크가 바뀌었습니다. 아래 숫자는 학습할 때의 사진 기준이며, 보이는 정답 마스크는 지금의 마스크입니다. 다시 학습하면 새 기준으로 계산합니다.',
  retrainNote:
    '사진이나 마스크를 고치면 다시 학습해야 결과에 반영됩니다. 기준을 바꾸면 모델의 기존 점수로 판정을 다시 계산합니다.',
  bigCaption: '시험 불량 검출',
  bigCaptionGood: '시험 양품 합격',
  matrixCaption: (pct: string) => `시험 사진 · 판정 기준 ${pct}`,
  matrixCorner: '정답 \\ 판정',
  matrixPass: '합격',
  matrixReview: '재검',
  matrixFail: '불합격',
  good: '양품',
  defect: '불량',
  classTitle: '불량 종류별 결과',
  classLead: '따로 둔 시험 사진 기준입니다. 영역 단위로 찾은 수와 픽셀 겹침(IoU)을 보입니다.',
  classCaption: '불량 종류별 따로 둔 시험 결과',
  classLeadValidation: '모델을 고를 때 사용한 검증 사진의 영역 수와 픽셀 겹침입니다.',
  classCaptionValidation: '불량 종류별 검증 결과',
  colClass: '종류',
  colFound: '찾음',
  colMissed: '놓침',
  colFalse: '잘못 표시',
  colIoU: '픽셀 겹침',
  iouNone: '–',
  iouHelp:
    '픽셀 겹침(IoU)은 칠한 영역과 모델 영역이 겹치는 정도입니다. 1에 가까울수록 모양이 같습니다.',
  suspended: '자동 합격 보류 중',
  suspendedReasons: {
    noValidationDefects:
      '검증 사진에 불량이 없어 합격으로 판정해도 되는지 확인하지 못했습니다. 합격이 될 사진은 모두 재검으로 판정합니다.',
    validationMissed: (n: number) =>
      `검증 불량 ${n}장이 판정 기준 아래의 점수여서 기준이 불량을 놓칠 수 있습니다. 합격이 될 사진은 모두 재검으로 판정합니다.`,
    independentMissed:
      '따로 둔 시험의 불량 중 판정 기준으로는 합격인 사진이 있습니다. 합격이 될 사진은 모두 재검으로 판정합니다.',
  },
  suspendedHow: '이 상태는 서버가 판정한 것이며 화면에서 해제할 수 없습니다.',
  automaticPassOk: (n: number) =>
    `검증 불량 ${n}장을 모두 불합격 또는 재검 기준 이상으로 찾았으므로 서버가 자동 합격을 허용합니다.`,
  zeroMiss: (pct: number) =>
    `검증 불량을 모두 찾았지만, 실제로 놓치는 비율은 최대 ${pct}%까지일 수 있습니다(95% 신뢰). 따로 둔 시험으로 확인하십시오.`,
  photosTitle: '시험·검증 사진',
  photosLead:
    '놓친 불량, 과검출, 재검 순서로 보입니다. 사진을 누르면 정답 영역과 모델의 놓친·잘못 표시한 영역을 겹쳐 볼 수 있습니다.',
  noPhotos: '결과에 표시할 시험·검증 사진이 없습니다.',
  shown: (shown: number, total: number) => `${total}장 중 ${shown}장 표시`,
  showAll: (n: number) => `모두 보기 (${n}장)`,
  groupTitle: {
    missed: '놓친 불량 (판정 기준으로는 합격인 불량)',
    review: '재검 (사람이 확인해야 함)',
    falseAlarm: '과검출 (양품을 불합격으로 판정)',
    missedRegions: '영역을 놓친 사진 (불합격·재검이지만 정답 영역을 못 찾음)',
    correct: '맞게 판정한 사진',
  },
  groupBody: {
    missed:
      '모델이 찾지 못한 불량입니다. 자동 합격을 보류 중이면 재검이 되고, 허용 중이면 합격으로 나갈 수 있습니다. 가장 먼저 확인하십시오.',
    review: '자동 합격을 보류했거나 점수가 애매해 사람이 확인해야 하는 사진입니다.',
    falseAlarm: '양품을 버리거나 다시 검사하게 되는 오류입니다.',
    missedRegions: '불량 사진은 잡았지만 칠해 둔 영역 중 일부를 모델이 찾지 못했습니다.',
    correct: '',
  },
  photoAria: (name: string) => `${name} 크게 보기`,
  splitTest: '시험',
  splitVal: '검증',
  truthDefect: '정답 불량',
  truthGood: '정답 양품',
  verdictLine: (verdict: string) => `판정 ${verdict}`,
  verdictHeld: (raw: string, shown: string) => `기준으로는 ${raw}, 자동 합격 보류로 ${shown}`,
  scoreLine: (pct: number) => `영역 확률 ${pct}%`,
  noRegion: '모델이 찾은 영역이 없습니다.',
  regionCounts: (missed: number, wrong: number) =>
    `놓친 영역 ${missed}곳 · 잘못 표시한 영역 ${wrong}곳`,
  legendTruth: '정답 영역 (칠한 마스크)',
  legendMissed: '놓친 영역',
  legendFalse: '잘못 표시한 영역',
  legendPredictedMask: '모델이 찾은 영역 (예측 마스크)',
  legendFound: '정답에 맞은 영역 (박스)',
  originalOnly: '원본만 보기',
  overlaysAll: '겹침 모두 켜기',
  predictionMissing:
    '이 사진에는 모델이 찾은 마스크가 저장되어 있지 않습니다(이전에 학습한 모델). 놓친·잘못 표시한 영역의 박스만 볼 수 있으며, 다시 학습하면 마스크도 보입니다.',
  legendPredicted: '모델이 찾은 영역',
  opacity: '진하기',
  overlayHint:
    '정답 마스크, 모델이 놓친·잘못 표시한 영역, 모델이 찾은 영역(예측 마스크)을 겹치거나 끌 수 있습니다. 모두 끄면 원본 사진 그대로 보입니다.',
  maskMissing: '정답 마스크를 불러오지 못했습니다.',
  policyTitle: '판정 기준',
  policyLead:
    '모델이 찾은 영역의 최대 확률로 판정합니다. 이 기준은 이 프로젝트의 모든 검사에 쓰입니다.',
  policyBar: (ng: string, review: string) =>
    `${ng} 이상은 불합격, ${review} 이상은 재검, 그보다 낮으면 합격`,
  policyAria: '불합격 기준 (영역 확률)',
  policyValue: '불합격 기준',
  policySave: '기준 저장',
  policySaved: '판정 기준을 저장했습니다.',
  policySaveFailed: '판정 기준을 저장하지 못했습니다.',
  policyPreview: (defects: number, caught: number, good: number, flagged: number) =>
    `이 기준을 시험 사진에 적용하면 불량 ${defects}장 중 ${caught}장을 불합격 또는 재검으로 판정하고, 양품 ${good}장 중 ${flagged}장을 불합격으로 판정합니다.`,
  policyPreviewNone: '시험 사진이 없어 미리 볼 수 없습니다.',
  tester: '새 사진 판정',
  testerDrop: '사진을 여기에 끌어다 놓으십시오',
  testerNote: '모델이 찾은 영역을 사진 위에 칠해 보입니다. 이 사진은 학습에 쓰이지 않습니다.',
  testerPick: '사진 선택',
  judging: '판정 중…',
  judgeFailed: '판정하지 못했습니다. 다시 시도하십시오.',
  judgedPhoto: '판정한 사진',
  judgeRegions: (n: number) => `모델이 찾은 영역 ${n}곳`,
  judgeNone: '모델이 찾은 영역이 없습니다.',
  judgeRegion: (cls: string, pct: number, area: number) =>
    `${cls} · 영역 확률 ${pct}% · ${area.toLocaleString('ko-KR')}픽셀`,
  predictedOverlay: '모델이 찾은 영역 표시',
  exportNone: '영역 분할 모델의 패키지 내보내기는 아직 제공하지 않습니다.',
} as const;

/** 현장 적용 안내(결과 화면 아래) */
export const apply = {
  title: '현장 적용',
  readyLead:
    '폴더의 사진을 한꺼번에 검사하거나, 모델을 독립 실행 패키지로 내려받아 다른 환경에서 쓸 수 있습니다.',
  startInspection: '폴더 검사 시작',
  openPackage: '모델 패키지',
  noModelLead: '학습을 마친 모델이 있어야 현장에 적용할 수 있습니다.',
} as const;

/** 폴더 검사 */
export const inspection = {
  back: '← 결과로 돌아가기',
  backToRuns: '← 검사 목록',
  eyebrow: (name: string) => `현장 적용 · ${name}`,
  title: '폴더 검사',
  lead: '학습을 마친 모델로 사진을 한꺼번에 판정합니다. 판정 기준은 학습 결과 화면에서 정하며, 이 화면에서는 바꾸지 않습니다.',
  loadFailed: '검사 화면을 불러오지 못했습니다.',
  noModelTitle: '학습을 마친 모델이 없습니다',
  noModelBody: '먼저 학습을 진행하십시오. 학습이 끝나면 이 화면에서 폴더를 검사할 수 있습니다.',
  toTrain: '학습으로 이동',
  stepModel: '사용할 모델',
  modelLatest: '가장 최근에 학습한 모델',
  modelNote:
    '모델은 학습 단계의 모델 목록에서 바꿉니다. 지정하지 않으면 가장 최근에 학습한 모델로 검사합니다.',
  modelOnly: (id: string) => `모델 ${id}`,
  stepInput: '검사할 사진',
  sourceGroup: '사진을 가져올 곳',
  sourceFolder: '서버 폴더',
  sourceUpload: '내 컴퓨터의 사진',
  folderLabel: '서버에 등록된 입력 폴더',
  folderNote: '관리자가 서버에 등록한 폴더만 고를 수 있습니다. 하위 폴더의 사진도 검사합니다.',
  folderOnce: '등록 폴더는 시작을 누를 때 한 번 검사합니다.',
  folderRegister: '관리에서 폴더 등록',
  folderNone:
    '등록된 입력 폴더가 없습니다. 관리자에게 서버 폴더 등록을 요청하거나 사진을 올려서 검사하십시오.',
  folderPick: '폴더 선택',
  uploadDrop: '검사할 사진을 여기에 끌어다 놓으십시오',
  uploadNote:
    '한 번에 최대 5,000장, 4GiB까지 검사할 수 있습니다. 사진은 서버에 저장되어 결과 화면에서 다시 볼 수 있습니다.',
  uploadPick: '사진 선택',
  uploadFolder: '폴더 선택',
  uploadChosen: (n: number) => `사진 ${n}장을 선택했습니다.`,
  uploadClear: '선택 해제',
  start: '검사 시작',
  starting: '검사를 시작하는 중…',
  startFailed: '검사를 시작하지 못했습니다.',
  folderNotFound:
    '서버에 등록된 폴더를 찾을 수 없습니다. 폴더가 지워졌거나 등록이 바뀌었을 수 있으니 목록을 다시 불러오십시오.',
  reloadFolders: '폴더 목록 다시 불러오기',
  runsTitle: '검사 기록',
  runsEmpty: '아직 검사한 기록이 없습니다.',
  runsEmptyFiltered: '이 조건에 맞는 검사 기록이 없습니다.',
  archiveFilterLabel: '검사 기록 보기',
  archiveFilter: {
    available: '보관 전 + 보관함',
    active: '보관 전',
    archived: '보관함',
    deleted: '삭제 기록',
  } as Record<string, string>,
  archiveFilterNote: {
    available: '보관하지 않은 검사와 보관한 검사를 함께 보여 줍니다. 삭제한 검사는 빠집니다.',
    active: '아직 보관하지 않은 검사만 보여 줍니다.',
    archived: '보관한 검사 중 사진 판정 파일이 남아 있는 것만 보여 줍니다.',
    deleted: '삭제한 검사의 기록만 보여 줍니다. 사진 판정 파일은 지워져 열 수 없습니다.',
  } as Record<string, string>,
  archivedTag: '보관함',
  deletedTag: '삭제됨',
  archivedAt: (at: string) => `${at}에 보관`,
  deletedAt: (at: string) => `${at}에 삭제`,
  runsFailed: '검사 기록을 불러오지 못했습니다.',
  runName: (id: string) => `검사 ${id}`,
  runOpen: '열기',
  runProgress: (done: number, total: number) => `${done} / ${total}장`,
  needsAttention: (n: number) => `재검·불합격 ${n}장`,
  /* 상태 */
  state: {
    accepted: '접수됨',
    running: '검사 중',
    paused: '일시 정지',
    stopping: '중지하는 중',
    completed: '완료',
    aborted: '중지됨',
    failed: '실패',
    needs_review: '재검토 필요',
  },
  /* 실행 화면 */
  runTitle: {
    accepted: '검사를 시작하는 중입니다',
    running: '검사하는 중입니다',
    stopping: '검사를 중지하는 중입니다',
    done: '검사를 마쳤습니다',
    attention: '검사를 마쳤지만 확인할 사진이 남아 있습니다',
    aborted: '검사를 중지했습니다',
    abortedAttention: '검사를 중지했고 확인할 사진이 남아 있습니다',
    failed: '검사가 중단되었습니다',
    watching: '실시간으로 검사하는 중입니다',
    paused: '실시간 검사를 일시 정지했습니다',
    needsReview: '검사를 마쳤지만 다시 확인할 사진이 있습니다',
  },
  runLead: {
    running:
      '화면을 닫아도 서버에서 검사는 계속됩니다. 처리한 사진부터 아래에서 확인할 수 있습니다.',
    stopping: '진행 중인 사진 한 장까지 기록한 뒤 멈춥니다.',
    done: '모든 사진을 처리했고 재검으로 남은 사진이 없습니다.',
    attention: (n: number) =>
      `재검 ${n}장을 사람이 확인하기 전에는 검사가 끝난 것으로 보지 않습니다. 아래 확인하기에서 한 장씩 판정을 기록하십시오.`,
    watching:
      '화면을 닫아도 서버가 폴더를 계속 지켜봅니다. 불합격과 재검은 아래에서 바로 확인하십시오.',
    paused: '일시 정지를 풀기 전에는 새 사진을 판정하지 않습니다.',
    needsReview: (n: number) =>
      `이전 검사에서 이어받은 판정 중 ${n}장은 판정의 근거가 바뀌었습니다. 사람이 다시 확인하기 전에는 검사가 끝난 것으로 보지 않습니다.`,
    aborted:
      '처리한 사진의 결과는 그대로 볼 수 있습니다. 처리하지 못한 사진은 판정되지 않았습니다.',
    abortedAttention: (n: number) =>
      `처리하지 못한 사진은 판정되지 않았고, 재검 ${n}장은 아직 확인되지 않았습니다.`,
    failed:
      '서버에서 검사가 중단되었습니다. 처리한 사진의 결과는 남아 있지만 모든 사진을 처리하지 못했으므로 합격 수를 신뢰하지 마십시오.',
  },
  progressAria: '검사 진행',
  progressText: (done: number, total: number) => `${total}장 중 ${done}장 처리`,
  unprocessed: (n: number) => `처리하지 못한 사진 ${n}장`,
  cancel: '검사 중지',
  cancelling: '중지하는 중…',
  cancelConfirmTitle: '검사를 중지하시겠습니까?',
  cancelConfirmBody:
    '진행 중인 사진 한 장까지 기록하고 멈춥니다. 처리한 사진의 결과는 남고, 나머지는 판정되지 않습니다.',
  cancelKeep: '계속 검사',
  cancelConfirm: '중지',
  cancelFailed: '검사를 중지하지 못했습니다.',
  runLoadFailed: '이 검사를 불러오지 못했습니다.',
  runNotFound: '이 검사를 찾을 수 없습니다. 검사 목록에서 다시 여십시오.',
  /* 요약 */
  summaryAria: '판정별 사진 수',
  verdict: { OK: '합격', NG: '불합격', REVIEW: '재검' },
  reviewPending: (n: number) => `재검 대기 ${n}장`,
  decided: (n: number) => `확정 ${n}장`,
  policyTitle: '이 검사가 쓴 판정 기준',
  policyModel: (id: string) => `모델 ${id}`,
  policyNg: (pct: number) => `불합격: 영역 확률 ${pct}% 이상`,
  policyReview: (pct: number) => `재검: ${pct}% 이상`,
  policyScore: (score: string) => `불합격: 이상 점수 ${score} 이상`,
  policyMode: {
    inspection: '합격/불합격/재검으로 판정합니다.',
    sorting: '종류를 분류하고, 확신이 낮거나 처리하지 못한 사진은 재검으로 보냅니다.',
  },
  policyUnknown:
    '이 검사에 쓴 판정 기준의 값은 표시할 수 없습니다. 기준은 결과 화면에서 확인하십시오.',
  policyModelAt: (name: string, when: string | null) =>
    `모델 ${name}${when ? ` · ${when}에 학습` : ''}`,
  policyModelMissing: (when: string | null) =>
    `모델 목록에서 이 모델을 찾지 못했습니다${when ? ` (${when}에 학습)` : ''}`,
  policyNormal: (label: string) => `정상 이름표: ${label}`,
  policyPass: (pct: number) => `합격으로 예측한 사진: 확신도 ${pct}% 미만이면 재검`,
  policyPassAll: '합격으로 예측한 사진: 모두 재검으로 보냄 (자동 합격 보류)',
  policyDefect: (pct: number) => `불량으로 예측한 사진: 확신도 ${pct}% 미만이면 재검`,
  policySorting: (pct: number) => `종류 예측: 확신도 ${pct}% 미만이면 재검`,
  policySuspended: '자동 합격 보류 중: 합격이 될 사진도 재검으로 보냅니다.',
  policyAllowed: '자동 합격을 허용한 검사입니다.',
  policyOverride: (actor: string) => `자동 합격 보류를 허용했습니다 (${actor}).`,
  policyFrozen:
    '접수한 시점에 고정된 기준입니다. 이후 결과 화면에서 기준을 바꿔도 이 검사에는 적용되지 않습니다.',
  policyMissing:
    '이 검사는 접수 시점의 판정 기준이 기록되지 않았습니다. 지금의 기준은 결과 화면에서 확인하십시오.',
  runSourceFolder: (folder: string) => `서버 폴더 '${folder}'`,
  runSourceWatch: (folder: string) => `실시간 검사 · 서버 폴더 '${folder}'`,
  runSourceUpload: (n: number) => `올린 사진 ${n}장`,
  thumbHeader: '사진',
  rowFailed: '이 사진을 열 수 없습니다.',
  policyChange: '기준은 결과 화면에서 바꿉니다.',
  policyLink: '결과 화면',
  /* 목록 */
  filterLabel: '판정으로 거르기',
  filterAttention: '재검·불합격',
  filterAll: '전체',
  filterCount: (label: string, n: number) => `${label} ${n}`,
  listTitle: '검사한 사진',
  listLead: '불합격과 재검을 먼저 보입니다. 번호는 서버가 매긴 사진 번호이며 바뀌지 않습니다.',
  listEmpty: '아직 처리한 사진이 없습니다.',
  listEmptyFilter: '이 판정의 사진이 없습니다.',
  listFailed: '검사 결과를 불러오지 못했습니다.',
  loadMore: '더 보기',
  loadingMore: '불러오는 중…',
  shown: (shown: number, total: number) => `${total}장 중 ${shown}장 표시`,
  rowNo: (id: number) => `No. ${id}`,
  rowAria: (id: number, name: string, verdict: string) => `${id}번 ${name}, ${verdict}`,
  decisionDone: (decision: string, who: string | null) =>
    `${decision}으로 확정${who ? ` · ${who}` : ''}`,
  decisionPending: '확정 대기',
  reasonNotice: '이유',
  /* 재검 이유 코드 */
  reasons: {
    low_confidence: '확신이 낮아 재검으로 보냈습니다.',
    too_large: '사진이 너무 커서 판정하지 못했습니다.',
    processing_failed: '모델이 이 사진을 처리하지 못했습니다.',
    unreadable: '사진을 열 수 없습니다.',
    automatic_pass_suspended:
      '실험용 모델은 자동 합격을 보류하므로 불합격 후보가 없는 사진을 재검으로 보냈습니다.',
    unverified_empty_detection: '불량이 없다고 확인할 근거가 부족해 재검으로 보냈습니다.',
    box_limit: '찾은 박스가 너무 많아 재검으로 보냈습니다.',
    independent_defect_missed: '따로 둔 시험의 불량을 합격으로 판정해 자동 합격을 보류합니다.',
    miss_bound_exceeded: '자동 합격 보류 중 · 모델은 양품으로 보았습니다.',
    no_training_pass_cutoff: '합격 기준을 정할 수 없어 자동 합격을 보류하므로 재검으로 보냈습니다.',
    field_confirmation: '현장 확인을 위해 사람이 판정합니다.',
    no_independent_defect_check: '따로 둔 시험의 불량 점수가 없어 자동 합격을 보류합니다.',
    calibration_defect_missed: '기준 설정 사진의 불량을 놓쳐 자동 합격을 보류합니다.',
    model_evidence_unavailable: '모델의 판정 근거를 읽지 못했습니다.',
    engine_error: '모델이 이 사진을 판정하지 못했습니다.',
  } as Record<string, string>,
  reasonUnknown: '확인이 필요한 사진이어서 재검으로 보냈습니다.',
  failClosed:
    '처리하지 못한 사진은 합격으로 세지 않고 재검으로 둡니다. 사람이 확인하기 전에는 검사가 끝난 것으로 보지 않습니다.',
  /* 확인하기 (한 장씩) */
  reviewStart: '확인 시작',
  reviewStartNone: '확인할 사진이 없습니다.',
  reviewTitle: '한 장씩 확인',
  reviewClose: '목록으로',
  reviewPosition: (i: number, n: number) => `${i} / ${n}`,
  reviewOrder: '재검, 불합격, 확정한 재검, 합격 순서입니다. 번호는 바뀌지 않습니다.',
  reviewPrev: '이전',
  reviewNext: '다음',
  reviewKeys:
    '← → 이전·다음 · P 합격으로 확정 · F 불합격으로 확정 · Z 방금 확정 되돌리기 · O 찾은 영역 표시 · Esc 목록',
  reviewKeysSorting:
    '← → 이전·다음 · 1~9 종류로 확정 · Z 방금 확정 되돌리기 · O 찾은 영역 표시 · Esc 목록',
  overlayOn: '찾은 영역 표시',
  overlayOff: '표시를 끄면 원본 사진 그대로 보입니다. 원본은 언제든 같은 크기로 볼 수 있습니다.',
  openOriginal: '원본 크기로 열기',
  candidateTitle: '검사할 위치 후보',
  candidateLine: (n: number, x: number, y: number, w: number, h: number, peak: string) =>
    `후보 ${n}: 가로 ${x}~${x + w}, 세로 ${y}~${y + h} 픽셀 · 가장 높은 점수 ${peak}`,
  candidateNote:
    '후보 박스는 검사할 위치를 좁혀 줄 뿐 결함의 위치를 확정하지 않습니다. 박스 안에 정상 배경이 들어갈 수 있습니다.',
  candidateNone: '표시할 후보가 없습니다.',
  experimentalTag: '실험용',
  experimentalNote:
    '실험용 패치 모델의 결과입니다. 자동 출하나 무인 합격 판정의 근거로 쓰지 말고, 사람이 후보 위치를 확인하는 용도로만 쓰십시오.',
  overlayHint: '불량으로 찾은 위치입니다.',
  decideOk: '합격으로 확정',
  decideNg: '불합격으로 확정',
  decideClass: (cls: string, n: number) => `${cls}(${n})로 확정`,
  decideNote:
    '확정은 누른 즉시 서버에 기록됩니다. 잘못 눌렀다면 되돌릴 수 있으며, 확정과 되돌리기는 모두 누가·언제 했는지 기록으로 남습니다.',
  lastRecorded: (decision: string) => `${decision}으로 확정해 서버에 기록했습니다.`,
  undo: '확정 되돌리기',
  undoHint: '되돌리면 이 사진은 다시 재검 대기가 되고, 되돌린 기록이 남습니다.',
  undoing: '되돌리는 중…',
  dismiss: '닫기',
  undone: '확정을 되돌렸습니다. 이 사진은 다시 재검 대기이며, 되돌린 기록이 남았습니다.',
  recorded: (decision: string) => `${decision}으로 확정해 기록했습니다.`,
  auditTitle: '확정 기록',
  auditLine: (who: string | null, at: string | null) =>
    `${who ?? '알 수 없는 사용자'}${at ? ` · ${at}` : ''}`,
  policyChanged:
    '이 검사의 판정 기준이 다른 곳에서 바뀌어 확정을 기록하지 않았습니다. 최신 내용을 다시 불러왔으니 확인한 뒤 다시 확정하십시오.',
  revisionConflict:
    '이 사진이 다른 곳에서 먼저 확정되거나 되돌려져 기록하지 않았습니다. 최신 내용을 다시 불러왔으니 확인한 뒤 다시 시도하십시오.',
  noDecision: '되돌릴 확정이 없습니다. 이미 되돌려졌을 수 있어 최신 내용을 다시 불러왔습니다.',
  alreadyDecided:
    '이 사진은 이미 확정되었거나 재검 대기 상태가 아닙니다. 최신 상태를 다시 불러왔습니다.',
  decisionFailed: '확정을 기록하지 못했습니다.',
  runChanged: '검사 상태가 바뀌어 최신 내용을 다시 불러왔습니다. 다시 확인하십시오.',
  notReview: '이미 확정한 사진입니다. 바꾸려면 먼저 확정을 되돌리십시오.',
  recording: '서버에 기록하는 중입니다.',
  photoLoadFailed: '사진을 불러오지 못했습니다.',
  /* 결과 파일·복사 */
  outputTitle: '결과 저장',
  csv: '결과 파일(CSV) 내려받기',
  csvNote: 'Excel에서 열 수 있는 UTF-8 파일입니다. 기계 판정과 사람의 확정을 각각 담습니다.',
  copyTitle: '판정별 폴더로 복사',
  copyNote:
    '검사가 끝나거나 중지된 뒤, 현재 판정대로 사진을 합격·불합격·재검 폴더로 복사합니다. 요청마다 새 하위 폴더를 만들고 이전 사본은 그대로 둡니다.',
  copyFolderLabel: '서버에 등록된 보관 폴더',
  copyNone: '등록된 보관 폴더가 없습니다. 관리자에게 서버 폴더 등록을 요청하십시오.',
  copyAction: '복사',
  copying: '복사하는 중…',
  copyActive: '검사가 끝난 뒤에 복사할 수 있습니다.',
  copyDone: (folder: string, snapshot: string) =>
    `'${folder}' 폴더에 복사했습니다. 하위 폴더: ${snapshot}`,
  copyFailed: '복사하지 못했습니다.',
  copyPendingWarn: (n: number) => `재검 ${n}장은 확정 전이어서 재검 폴더로 복사됩니다.`,
  /* 소리 */
  statusLive: (state: string, done: number, total: number) => `${state}: ${total}장 중 ${done}장`,
} as const;

/** 실험용 패치 모델 (원본 해상도에서 결함 위치 후보를 표시하는 고급 모델) */
export const patch = {
  tag: '실험용',
  note: '실험용 패치 모델입니다. 결함이 있을 만한 위치 후보를 보여 주는 용도이며, 실제 사진 시험에서 자동 출하나 무인 합격 판정의 근거를 얻지 못했습니다. 자동 합격은 항상 보류되어, 불합격 후보가 없는 사진도 재검으로 보냅니다.',
  reasons: {
    automatic_pass_suspended:
      '실험용 모델은 자동 합격을 보류하므로 불합격 후보가 없는 사진을 재검으로 판정했습니다.',
    processing_failed: '모델이 이 사진을 처리하지 못했습니다. 원본을 직접 확인하십시오.',
  } as Record<string, string>,
  evidenceTitle: '위치 후보와 점수 분포',
  heatToggle: '점수 분포 (사진 위에 색칠)',
  boxToggle: '검사 후보 박스',
  originalHint: '두 표시를 모두 끄면 원본 사진 그대로 보입니다.',
  openOriginal: '원본 사진 열기',
  candidateCount: (n: number) => `검사할 위치 후보 ${n}개`,
  candidateNone: '표시할 위치 후보가 없습니다.',
  candidateLine: (n: number, x: number, y: number, w: number, h: number, peak: string) =>
    `후보 ${n}: 가로 ${x}~${x + w}, 세로 ${y}~${y + h} 픽셀 · 가장 높은 점수 ${peak}`,
  candidateNote:
    '후보 박스는 검사할 위치를 좁혀 줄 뿐 결함의 위치를 확정하지 않습니다. 박스 안에 정상 배경이 들어갈 수 있습니다.',
  scoreLine: (score: string, threshold: string | null) =>
    `사진 점수 ${score}${threshold ? ` · 기준 ${threshold} 이상이면 불합격` : ''}`,
  noHeatmap: '점수 분포 사진이 없어 후보 박스만 보입니다.',
  /* 결과 화면 */
  eyebrow: (task: string, name: string) => `${task} · ${name} · 실험용 모델의 결과`,
  title: '실험용 모델의 결과입니다',
  headline: (defects: number, flagged: number) =>
    `불량 ${defects}장 중 ${flagged}장을 불합격으로 판정했습니다`,
  basisVal: (n: number) =>
    `검증 사진 ${n}장 기준입니다. 이 사진은 모델을 고르는 데 쓰였으므로 실제 성능보다 좋게 보일 수 있습니다.`,
  basisTest: (n: number) => `시험 사진 ${n}장 기준입니다. 모델을 고르는 데 쓰지 않은 사진입니다.`,
  staleNote:
    '학습한 뒤에 사진이 바뀌었습니다. 숫자는 학습 때의 사진 기준이며, 다시 학습하면 새 사진 기준으로 바뀝니다.',
  defectLine: (defects: number, flagged: number, review: number) =>
    `불량 ${defects}장 중 ${flagged}장을 불합격으로 판정했고 ${review}장은 재검입니다.`,
  goodLine: (good: number, flagged: number, review: number) =>
    `양품 ${good}장 중 ${flagged}장을 불합격으로 판정했고 ${review}장은 재검입니다.`,
  passedDefect: (n: number) => `불량 ${n}장을 합격으로 판정했습니다 (놓친 불량).`,
  thresholdLine: (t: string) => `판정 기준: 사진 점수 ${t} 이상이면 불합격입니다.`,
  noPassNote:
    '이 모델은 자동 합격을 보류하므로 합격으로 판정되는 사진이 없고, 불합격이 아닌 사진은 재검입니다.',
  photosTitle: '판정한 사진',
  photosLead: '불량을 불합격으로 찾지 못한 사진, 양품을 불합격으로 판정한 사진 순으로 보입니다.',
  colPhoto: '사진',
  colName: '파일',
  colTruth: '정답',
  colVerdict: '판정',
  colScore: '점수',
  truthDefect: '불량',
  truthGood: '양품',
  scoreNone: '–',
  splitVal: '검증',
  splitTest: '시험',
  tableCaption: '실험용 모델이 판정한 사진',
  noPhotos: '판정한 사진이 없습니다.',
  evidenceHere:
    '사진별 위치 후보와 점수 분포는 새 사진 판정과 폴더 검사에서 볼 수 있습니다. 이 목록에는 표시되지 않습니다.',
  judgeTitle: '새 사진으로 위치 후보 보기',
  shown: (shown: number, total: number) => `${total}장 중 ${shown}장 표시`,
  showAll: (n: number) => `모두 보기 (${n}장)`,
} as const;

/** 모델 패키지 */
export const modelPackage = {
  back: '← 결과로 돌아가기',
  eyebrow: (name: string) => `현장 적용 · ${name}`,
  title: '모델 패키지',
  lead: '학습을 마친 모델을 모델 파일과 실행 예제가 든 zip 하나로 내려받아, 이 서버 밖의 Python 환경에서 사진을 판정할 수 있습니다. 학습 사진은 포함하지 않습니다.',
  noModelTitle: '학습을 마친 모델이 없습니다',
  noModelBody: '먼저 학습을 진행하십시오. 학습이 끝나면 패키지를 만들 수 있습니다.',
  toTrain: '학습으로 이동',
  loadFailed: '패키지 화면을 불러오지 못했습니다.',
  toInspect: '폴더 검사로 이동',
  idleTitle: '패키지 만들기',
  idleBody:
    '서버가 모델을 패키지로 묶는 동안 기다려야 합니다. 판정 기준과 자동 합격 보류 상태는 내려받는 순간의 값이 담깁니다. 이후 기준을 바꾸면 패키지를 다시 만들어야 합니다.',
  build: '패키지 만들기',
  building: '서버가 패키지를 만드는 중입니다…',
  buildingNote: '모델 파일 크기에 따라 시간이 걸릴 수 있습니다. 이 화면을 벗어나지 마십시오.',
  cancelBuild: '취소',
  buildCancelled: '패키지 만들기를 취소했습니다.',
  readyTitle: '패키지를 만들었습니다',
  readyLead: (name: string, size: string) => `${name} · ${size}`,
  download: 'zip 내려받기',
  downloaded: '내려받았습니다.',
  rebuild: '다시 만들기',
  failedTitle: '패키지를 만들지 못했습니다',
  retry: '다시 시도',
  /* 내용 */
  contentsTitle: '패키지 내용',
  contentsLead: '내려받은 zip에 들어 있는 파일입니다.',
  fileCaption: '패키지에 들어 있는 파일',
  colFile: '파일',
  colSize: '크기',
  colRole: '용도',
  roles: {
    'model.onnx': '모델 파일',
    'metadata.json': '불량 종류 순서, 입력 크기, 판정 기준',
    'LICENCE.txt': '가중치 이용 안내',
    'requirements.txt': '필요한 Python 패키지와 버전',
    'README.txt': '사용 방법',
    'predict.py': '사진 한 장을 판정하는 예제',
    'portable.py': '전처리와 후처리 모듈',
    'patchcore_tiles.py': '타일 처리 모듈',
  } as Record<string, string>,
  roleOther: '기타',
  /* 입력 규격 */
  contractTitle: '입력 규격',
  contractLead: '패키지 안의 metadata.json이 알려 주는 값입니다.',
  contractEngine: '엔진',
  contractInput: '입력 크기',
  contractInputValue: (w: number, h: number) => `${w} × ${h} 픽셀`,
  contractMean: '정규화 평균',
  contractStd: '정규화 표준편차',
  contractClasses: '불량 종류 순서',
  contractNormal: '양품 종류',
  contractThreshold: '판정 기준',
  contractThresholdValue: (pct: number) => `${pct}% (내려받은 순간의 값)`,
  contractSuspend: '자동 합격',
  contractSuspendYes: '보류 중 (합격이 될 사진은 재검으로 판정)',
  contractSuspendNo: '허용',
  contractSplits: '학습에 쓴 사진 수',
  contractSplitValue: (split: string, n: number) => `${split} ${n}장`,
  splitWord: { train: '학습', val: '검증', test: '시험' } as Record<string, string>,
  contractRuntime: '실행 환경',
  contractUnknown: '알려 주지 않음',
  runTitle: '사용 방법',
  runSteps: [
    'zip의 압축을 풉니다.',
    '`python -m pip install -r requirements.txt`를 실행합니다.',
    '`python predict.py photo.jpg`를 실행하면 판정과 점수·불량 종류·위치를 JSON으로 출력합니다.',
  ],
  /* 이용 안내 */
  licenceTitle: '이용 안내 (LICENCE.txt)',
  licenceLead: '패키지에 들어 있는 문서 그대로입니다.',
  licenceNotice:
    '패키지를 내려받는 것은 가중치·학습 사진·제3자 구성요소에 대한 이용 허락을 뜻하지 않습니다. 상업 이용과 재배포 가능 여부는 별도로 확인하십시오.',
  pretrained: '사전학습 가중치를 사용했습니다.',
  pretrainedSource: (src: string) => `가중치 출처: ${src}`,
  pretrainedNo: '사전학습 가중치를 사용하지 않았습니다.',
  size: (bytes: number) =>
    bytes >= 1024 * 1024
      ? `${(bytes / 1024 / 1024).toFixed(1)}MB`
      : bytes >= 1024
        ? `${Math.round(bytes / 1024)}KB`
        : `${bytes}B`,
  parseFailed:
    'zip을 내려받았지만 안의 내용을 읽지 못했습니다. 그래도 파일은 내려받을 수 있습니다.',
} as const;

/** 만들기: 고급 학습, 모델 목록, 후보 시험, 비교 */
export const training = {
  yes: '예',
  no: '아니요',
  advancedTitle: '고급 학습',
  advancedLead:
    '권장 설정의 결과가 만족스럽지 않을 때 쓰는 곳입니다. 모델과 설정을 직접 정해 학습하고, 이미 만든 모델을 비교하고, 몇 가지 조건을 시험할 수 있습니다.',
  advancedEntryNote: '모델과 설정을 직접 정하거나, 만든 모델을 비교하거나, 후보를 시험합니다.',
  advancedOpen: '고급 학습 열기',
  improveTitle: '결과가 만족스럽지 않으면',
  improveLead:
    '먼저 놓친 불량과 비슷한 사진을 더 넣고 다시 학습하십시오. 그래도 부족하면 고급에서 모델과 설정을 직접 정하거나, 만든 모델을 비교하거나, 화질 개선을 시험합니다.',
  improveOpen: '고급',
  tabEnhancement: '화질 개선',
  backToTrain: '학습으로 돌아가기',
  tabsLabel: '고급 학습 구역',
  tabSettings: '설정해서 학습',
  tabModels: '모델 목록과 비교',
  tabSearch: '후보 시험',
  recommended: '권장',
  recommendedNote:
    '권장 설정은 학습 화면의 학습 시작 버튼이 씁니다. 결과가 만족스럽지 않을 때만 바꾸십시오.',
  searchBanner: (runs: number, max: number) =>
    `후보 시험이 진행 중입니다 (시작한 후보 ${runs} / 학습 횟수 ${max}). 끝나거나 중지될 때까지 새 학습을 시작할 수 없습니다.`,
  searchBannerOpen: '진행 보기',
  sectionSettings: '학습 설정',
  sectionContinue: '이전 모델에서 이어 학습',
  sectionModels: '모델 목록',
  sectionSearch: '후보 시험',
  /* 카탈로그 */
  catalogueLoading: '서버의 학습 설정을 불러오는 중…',
  catalogueFailed: '서버의 학습 설정을 불러오지 못했습니다.',
  catalogueEmpty: '이 작업에 쓸 수 있는 모델이 없습니다. 관리자에게 문의하십시오.',
  modelChoice: '모델',
  modelDefault: '기본',
  experimentalTag: '실험용',
  modelUse: (use: string) => `용도: ${use}`,
  modelUntrainable: '이 서버에서는 학습할 수 없습니다.',
  engineMissing: '서버에 학습 환경이 설치되어 있지 않습니다. 관리자에게 문의하십시오.',
  weightsMissing: '서버에 이 모델의 사전학습 파일이 없습니다. 관리자에게 문의하십시오.',
  measurement: (ms: number, mb: string, size: number) =>
    `속도 ${ms}ms/장 · 크기 ${mb} (CPU에서 ${size}픽셀로 잰 값)`,
  measurementNone: '속도·크기 측정값이 없습니다.',
  licenceCode: (name: string | null, status: string) =>
    `코드 이용 허락: ${name ?? '알 수 없음'}${status === 'approved' ? '' : ' (확인 필요)'}`,
  licenceNotice:
    '일부 모델은 학습된 가중치의 이용 허락이 확정되지 않았습니다. 고객에게 쓰거나 재배포하기 전에 관리자에게 확인하십시오.',
  licenceWeight: {
    approved: (name: string | null) => `가중치 허락 확인됨${name ? ` (${name})` : ''}`,
    unresolved: '가중치 허락 확인 필요',
  },
  licenceSource: (source: string) => `출처: ${source}`,
  pretrained: '사전학습 가중치 사용',
  pretrainedHelp: '사진이 적을 때 도움이 될 수 있습니다. 가중치의 이용 허락을 확인해야 합니다.',
  pretrainedOnly: '이 모델은 사전학습 가중치로만 학습합니다.',
  pretrainedOff: '이 서버에서는 사전학습을 쓸 수 없습니다.',
  /* 작은 결함용 타일 학습 (검출·분할) */
  tiles: {
    fold: '작은 결함용 타일 학습',
    foldOff: '기본 끔',
    foldOn: (size: string, overlap: string) =>
      overlap ? `켬 · ${size}px, 겹침 ${overlap}px` : `켬 · ${size}px`,
    lead: '사진을 서로 겹치는 타일로 나눠 학습하고, 검사할 때도 같은 타일로 판정합니다.',
    helps:
      '작은 결함이 많은 사진에서 놓친 불량이 줄어든 경우가 있었지만, 다른 사진에서는 나아지지 않았습니다.',
    costs: '학습은 약 2~3배, 사진 한 장 판정은 약 2~5배 오래 걸립니다.',
    how: '기본은 끔입니다. 켜서 학습했다면 모델 목록에서 끈 모델과 같은 시험 사진으로 비교한 뒤 쓰십시오.',
    toggle: '사진을 타일로 나눠 학습',
    size: '타일 크기(원본 픽셀)',
    overlap: '겹침 폭(원본 픽셀)',
    sizeHelp: '사진 한 장에 타일이 64개를 넘으면 학습할 수 없습니다.',
    overlapHelp: (max: number) => `0 ~ ${max}. 타일보다 작아야 합니다.`,
  },
  /* 설정 */
  settingsFold: '학습 설정 바꾸기',
  experimentalFold: (n: number) => `실험용 모델 ${n}개 보기`,
  settingsLead: '비워 둔 칸은 기본값으로 학습합니다.',
  rangeNote: (lo: number, hi: number) => `허용 범위 ${lo} ~ ${hi}`,
  choiceNote: (values: string) => `허용값 ${values}`,
  defaultPlaceholder: '기본값',
  defaultIs: (v: string) => `기본값 ${v}`,
  defaultUnknown: '자동으로 정함',
  defaultBeside: (v: string) => `기본값: ${v}`,
  settings: {
    inputSize: {
      label: '입력 크기',
      help: '클수록 작은 결함을 볼 수 있지만 느리고 GPU 메모리를 더 씁니다.',
    },
    tileSize: {
      label: '타일 크기',
      help: '큰 사진을 조각으로 나눠 봅니다. 0이면 사진 전체를 한 번에 봅니다.',
    },
    tileOverlap: {
      label: '겹침 폭',
      help: '이웃한 타일이 겹치는 픽셀 수입니다. 경계에 걸린 결함을 놓치지 않게 합니다.',
    },
    epochs: {
      label: '최대 회차',
      help: '학습 횟수의 상한입니다. 검증이 나아지지 않으면 일찍 멈춥니다.',
    },
    patience: {
      label: '기다리는 회차',
      help: '검증이 이 횟수 동안 나아지지 않으면 학습을 멈춥니다.',
    },
    batchSize: {
      label: '한 번에 보는 사진 수',
      help: '클수록 빠르지만 GPU 메모리를 더 씁니다.',
    },
    learningRate: {
      label: '학습률',
      help: '너무 크면 불안정하고 너무 작으면 오래 걸립니다.',
    },
    inputMode: {
      label: '입력 방식',
      help: '사진을 한 장 그대로 볼지, 겹치는 조각(타일)으로 나눠 볼지 정합니다.',
    },
    featureBudget: {
      label: '정상 특징 저장량',
      help: '서버 메모리가 충분하면 양품의 특징을 더 많이 저장하여 정확도를 높입니다. 판정 시간과 메모리 사용이 늘어나므로, 판정 주기가 빠듯한 현장은 기존 저장량을 선택하십시오.',
    },
    augmentation: {
      label: '사진 변형(증강)',
      help: '밝기·대비를 조금씩 바꿔 다양하게 보입니다. 방향과 위치는 바꾸지 않습니다.',
    },
    patchSize: {
      label: '타일 크기(픽셀)',
      help: '클수록 주변을 더 보지만 작은 결함의 위치는 덜 정밀합니다.',
    },
    stride: {
      label: '타일 이동 간격(픽셀)',
      help: '작을수록 촘촘히 읽지만 느립니다. 타일 크기 이하여야 합니다.',
    },
    unfreezeBlocks: {
      label: '함께 조정할 끝 블록 수',
      help: '모델 끝부분을 함께 다듬는 정도입니다. 0이면 조정하지 않습니다.',
    },
    seed: {
      label: '무작위 시작값',
      help: '같은 값이면 사진이 같게 나뉩니다. 한 번 학습한 뒤에는 바꾸지 마십시오.',
    },
    splitRatios: {
      label: '학습·검증·시험 비율',
      help: '같은 부품의 사진은 함께 묶어 나눕니다. 첫 학습 뒤에는 같은 비율을 유지하십시오.',
    },
    classWeights: {
      label: '종류별 가중치',
      help: '클수록 그 종류를 틀리는 것을 더 크게 봅니다. 놓친 불량을 줄이려면 불량의 값을 키울 수 있습니다.',
    },
    warmStart: { label: '이어 학습한 모델', help: '' },
    trainingSeconds: { label: '학습에 걸린 시간', help: '' },
    model: { label: '모델', help: '' },
    pretrained: { label: '사전학습 가중치', help: '' },
  } as Record<string, { label: string; help: string }>,
  /** 이상 영역 입력 방식의 선택지 옆 한 줄 설명 */
  inputModeHints: {
    auto: '사진 크기를 보고 서버가 고릅니다. 대부분 이 값을 권합니다.',
    whole: '사진 전체를 줄여 한 번에 봅니다. 결함이 사진에 비해 클 때 맞습니다.',
    tile: '원본 해상도의 조각으로 나눠 봅니다. 큰 사진의 작은 결함에 맞지만 느립니다.',
    combined: '전체와 조각을 모두 보고 큰 점수를 씁니다. 가장 느립니다.',
  } as Record<string, string>,
  splitLabel: ['학습', '검증', '시험'],
  splitUnit: '%',
  weightFor: (name: string) => `'${name}' 가중치`,
  errors: {
    number: '숫자를 입력하십시오.',
    integer: '정수를 입력하십시오.',
    choice: '허용값 중에서 고르십시오.',
    range: (lo: number, hi: number) => `${lo} ~ ${hi} 사이로 입력하십시오.`,
    split: '비율은 0 이상의 숫자여야 합니다.',
    splitSum: '학습·검증 비율은 0보다 크고 세 비율의 합은 100이어야 합니다.',
  },
  fixErrors: '표시된 칸을 고친 뒤 시작하십시오.',
  /* 시작 */
  startAdvanced: '이 설정으로 학습',
  startAdvancedSummary: (n: number) => `고친 설정 ${n}개로 학습합니다.`,
  startAdvancedDefault: '고친 설정이 없습니다. 기본 버튼과 같은 설정으로 학습합니다.',
  resetSettings: '설정 비우기',
  refusedTitle: '서버가 이 설정으로 학습을 시작하지 않았습니다',
  refusedMemory:
    'GPU 메모리 여유가 부족합니다. 학습은 시작되지 않았고 설정은 그대로 남아 있습니다. 한 번에 보는 사진 수나 입력 크기를 줄이십시오.',
  refusedNote: '학습은 시작되지 않았고 설정은 그대로 남아 있습니다.',
  memoryNote: '시작 전 점검은 GPU 메모리가 모자라지 않는지만 확인하고 학습은 시작하지 않습니다.',
  preflightButton: '시작 전 점검',
  preflighting: '서버가 점검하는 중…',
  preflightStarting: '점검한 뒤 시작하는 중…',
  preflightTitle: '시작 전 점검 결과',
  preflightFailed: '시작 전 점검을 하지 못했습니다. 학습은 시작하지 않았습니다.',
  preflightCpu: (device: string) =>
    `이 서버는 ${device}로 학습하므로 GPU 메모리를 점검할 것이 없습니다.`,
  preflightNotEstimated:
    '이 모델은 메모리를 미리 점검할 수 없습니다. 학습을 시작할 때 서버가 다시 확인합니다.',
  preflightFits: (estimated: string, limit: string) =>
    `GPU 메모리에 들어갑니다. 예상 사용량 ${estimated}, 한도 ${limit}입니다. 학습을 시작할 수 있습니다.`,
  preflightInsufficient: (estimated: string, limit: string) =>
    `GPU 메모리가 모자랍니다. 예상 사용량 ${estimated}가 한도 ${limit}를 넘습니다. 한 번에 보는 사진 수나 입력 크기를 줄인 뒤 다시 점검하십시오.`,
  preflightDevice: (device: string) => `점검한 장치: ${device}`,
  preflightStale: '설정을 바꿨습니다. 시작 전에 다시 점검합니다.',
  /* 이어 학습 */
  continueLead:
    '이미 학습한 모델의 가중치에서 시작합니다. 종류 순서·모델 종류·입력 크기가 같아야 하며, 외부 사전학습과 함께 쓸 수 없습니다.',
  continueNone: '이어 학습할 모델이 없습니다. 먼저 한 번 학습하십시오.',
  continueUnsupported:
    '지금까지 만든 모델은 이어 학습을 지원하지 않습니다. 다시 학습하면 처음부터 새로 만듭니다.',
  continueHidden: (n: number) =>
    `이어 학습을 지원하지 않는 모델 ${n}개(빠른 분류 등)는 목록에서 뺐습니다.`,
  continuePick: '이어 학습할 모델',
  continueOff: '이어 학습하지 않음 (처음부터)',
  continueNoWeights: '이어 학습 불가: 학습 가중치가 없습니다',
  continueSelected: (name: string) => `${name}의 가중치에서 시작합니다.`,
  continueAnomaly: '정상 참조 모델은 이어 학습하지 않고 다시 적합합니다.',
  /* 모델 목록 */
  modelsLead:
    '완료한 모델을 최신 순으로 보입니다. 결과·검사·패키지는 사용 중인 모델을 씁니다. 같은 사진·이름표·분할로 학습한 모델에는 같은 비교 묶음 기호(A, B…)가 붙고, 같은 묶음끼리만 비교할 수 있습니다.',
  modelsLoading: '모델 목록을 불러오는 중…',
  modelsFailed: '모델 목록을 불러오지 못했습니다.',
  modelsEmpty: '완료한 모델이 없습니다.',
  modelsCaption: '완료한 모델',
  colPick: '비교',
  colModel: '모델',
  colMade: '만든 때',
  colSplit: '비교 묶음',
  colState: '상태',
  colMetrics: '기록된 평가',
  candidateTag: '후보',
  candidateTagNote: '후보 시험이 만든 모델입니다. 검증 사진으로만 평가했습니다.',
  hideCandidates: '후보 시험이 만든 모델 숨기기',
  candidatesHidden: (n: number) => `후보 시험이 만든 모델 ${n}개를 숨겼습니다.`,
  metricNone: '기록된 평가 없음',
  metricVal: (n: number) => `검증 ${n}장`,
  metricTest: (n: number) => `시험 ${n}장`,
  metricCorrect: (n: number) => `정답 ${n}`,
  metricWrong: (n: number) => `오분류 ${n}`,
  metricMissed: (n: number) => `미검 ${n}`,
  metricFalse: (n: number) => `과검 ${n}`,
  metricReview: (n: number) => `재검 ${n}`,
  metricFailed: (n: number) => `판정 실패 ${n}`,
  metricNote:
    '숫자는 모델마다 학습할 때 고정한 사진과 이름표로 낸 값이며 그 뒤 이름표를 고쳐도 바뀌지 않습니다. 검증 숫자는 모델을 고르는 데 쓰였습니다.',
  renameOpen: '이름·메모 바꾸기',
  renameTitle: '이름과 메모',
  renameName: '이름',
  renameNote: '메모',
  renameHelp: '이름은 120자, 메모는 2,000자까지입니다. 비우면 지웁니다.',
  renameSave: '저장',
  renameSaving: '저장하는 중…',
  renameSaved: '이름과 메모를 저장했습니다.',
  renameFailed: '이름과 메모를 저장하지 못했습니다.',
  renameCancel: '닫기',
  deleteNote:
    '모델 삭제는 제공하지 않습니다. 사용 중인 모델, 후보 시험의 기록, 이미 시작한 검사와 패키지, 이어 학습이 모델을 참조하므로 서버가 참조 관계를 먼저 정해야 합니다. 쓰지 않는 모델은 이름이나 메모로 표시해 두십시오.',
  modelAria: (name: string) => `${name} 비교에 넣기`,
  modelUnknown: '종류 기록 없음',
  speedWord: { fast: '빠르게', precise: '꼼꼼하게' } as Record<string, string>,
  splitGroup: (letter: string) => `묶음 ${letter}`,
  splitUnknown: '묶음 기록 없음',
  inUse: '사용 중',
  latest: '최근 학습',
  setActive: '사용할 모델로 지정',
  settingActive: '지정하는 중…',
  activeSet: '사용할 모델로 지정했습니다. 결과·검사·패키지가 이 모델을 씁니다.',
  activeFailed: '모델을 지정하지 못했습니다.',
  canContinue: '이어 학습 가능',
  showSettings: '기록된 설정 보기',
  hideSettings: '설정 접기',
  settingsLoading: '기록을 불러오는 중…',
  settingsFailed: '기록을 불러오지 못했습니다.',
  settingsUnknown: '이 모델에는 학습 설정 기록이 없어 알 수 없습니다.',
  recordedTitle: '기록된 학습 설정',
  /** 모델 기록이 알려 준 학습 방식과 걸린 시간 (서버가 기록한 값만) */
  engineFast:
    '빠른 분류: 미리 학습된 특징은 그대로 두고 양품·불량을 가르는 마지막 판단만 맞췄습니다. 이어 학습과 불량 위치 설명은 하지 않습니다.',
  trainedIn: (text: string) => `학습에 걸린 시간 ${text}`,
  recordedNone: '지정하지 않음',
  recordedSource: '학습 때 서버가 기록한 값입니다.',
  recordedRecipe: '서버 권장 설정',
  splitCounts: (train: number, val: number, test: number) =>
    `사진 분할: 학습 ${train}장 · 검증 ${val}장 · 시험 ${test}장`,
  splitCountsUnknown: '사진 분할 기록 없음',
  compare: '선택한 모델 비교',
  comparePick: '비교할 모델을 2~5개 고르십시오. 같은 비교 묶음끼리만 비교할 수 있습니다.',
  compareDifferent: '비교 묶음이 다른 모델은 함께 비교할 수 없습니다.',
  comparing: '비교하는 중…',
  compareSlow:
    '모델마다 사진을 판정해 세는 중입니다. 분할·정상 참조 모델은 따로 둔 시험 결과를 먼저 계산하므로 몇 분 걸릴 수 있습니다.',
  /* 후보 시험 */
  searchLead:
    '후보 설정으로 모델을 차례로 학습하고, 검증 사진에서 놓친 불량·재검·과검출이 적은 후보를 고릅니다. 브라우저를 닫아도 계속되며, 다시 열면 진행을 이어서 보입니다.',
  budgetTitle: '시작하기 전에: 학습 횟수',
  budget: (runs: number) => `후보 ${runs}개를 차례로 학습합니다. 학습 시간이 후보 수만큼 듭니다.`,
  budgetPer: (minutes: number, total: number) =>
    `한 번에 약 ${minutes}분이 걸렸다면 모두 약 ${total}분입니다.`,
  budgetTotal: (minutes: number) =>
    `후보마다 같은 조건으로 끝난 학습 기록으로 어림하면 모두 약 ${minutes}분입니다.`,
  budgetEstimating: '후보별 걸리는 시간을 서버에서 어림하는 중입니다…',
  budgetPartial: '일부 후보는 같은 조건으로 끝난 학습 기록이 없어 총 시간을 어림하지 않습니다.',
  budgetUnknown:
    '걸리는 시간을 미리 알 수 없습니다. 한 번 학습한 시간에 후보 수를 곱해 어림하십시오.',
  budgetBlocked:
    '시험이나 학습이 진행 중이면 시작할 수 없습니다. 끝나거나 중지된 뒤 다시 시도하십시오.',
  maxRuns: '학습 횟수(예산)',
  maxRunsValue: (n: number) => `${n}회`,
  candidateMode: '후보',
  candidateAuto: '서버가 고름 (모델·입력 크기 조합)',
  candidateManual: '직접 지정',
  candidateAutoNote:
    '직접 정하지 않으면 서버가 모델과 입력 크기 조합에서 앞의 후보를 예산만큼 고릅니다.',
  candidateRow: (n: number) => `후보 ${n}`,
  candidateModel: '모델',
  candidateSize: '입력 크기',
  candidateAdd: '후보 추가',
  candidateRemove: '후보 빼기',
  candidateRule: '후보는 2~4개이고 학습 횟수 이하여야 합니다. 분할은 모두 같게 둡니다.',
  searchStart: '후보 시험 시작',
  searchStarting: '시작하는 중…',
  searchFailed: '후보 시험을 시작하지 못했습니다.',
  searchRunning: '후보 시험 진행 중',
  searchStopping: '후보 시험을 중지하는 중',
  searchDone: '후보 시험을 마쳤습니다',
  searchStopped: '후보 시험을 중지했습니다',
  searchFailedTitle: '후보 시험이 중단되었습니다',
  searchRuns: (runs: number, max: number) => `시작한 후보 ${runs} / 학습 횟수 ${max}`,
  searchProgressAria: '후보 시험 진행',
  searchCancel: '후보 시험 중지',
  searchCancelling: '중지하는 중…',
  searchCancelTitle: '후보 시험을 중지하시겠습니까?',
  searchCancelBody:
    '대기 중인 후보는 취소하고, 학습 중인 후보에는 학습 중지를 요청합니다. 이미 끝난 후보의 결과는 남습니다.',
  searchKeep: '계속 진행',
  searchStopConfirm: '중지',
  searchCancelFailed: '중지를 요청하지 못했습니다.',
  searchLoadFailed: '후보 시험의 진행을 불러오지 못했습니다. 잠시 후 다시 시도합니다.',
  searchRecovered: '이전에 시작한 후보 시험입니다.',
  searchNone: '아직 후보 시험을 하지 않았습니다.',
  candidateState: {
    queued: '대기',
    training: '학습 중',
    done: '완료',
    failed: '실패',
    cancelled: '취소됨',
  } as Record<string, string>,
  candidateProgress: (epoch: number, epochs: number) => `${epoch} / ${epochs}회차`,
  candidateStage: {
    waiting: '대기열에서 기다리는 중',
    preparing: '학습을 준비하는 중',
    training: '학습하는 중',
    finishing: '모델을 저장하는 중',
    stopping: '중지하는 중',
    stopped: '중지됨',
    done: '끝남',
    failed: '실패',
  } as Record<string, string>,
  candidateStopping: '서버가 학습 종료를 확인하는 중입니다.',
  candidateValidation: (
    missed: number | null,
    rejects: number | null,
    review: number,
    wrong: number | null,
  ) =>
    missed === null
      ? `검증: 오분류 ${wrong ?? 0} · 재검 ${review}`
      : `검증: 미검 ${missed} · 과검 ${rejects ?? 0} · 재검 ${review}`,
  validationNote:
    '이 숫자는 검증 사진으로 구한 것이며 후보를 고르는 데 쓰입니다. 실제 성능은 시험 사진으로 따로 확인하십시오.',
  selected: '검증에서 고른 후보',
  selectedNote:
    '놓친 불량이 가장 적은 후보를, 같으면 재검이 적은 후보를 고릅니다. 시험 사진은 순위에 쓰지 않았습니다.',
  selectedNone: '고를 수 있는 후보가 없습니다.',
  candidateFailedReason: '실패 이유',
  compareThese: '완료한 후보 비교',
  /* 비교 */
  compareTitle: '모델 비교',
  compareClose: '비교 닫기',
  compareFailed: '비교하지 못했습니다.',
  compareSplitVal: (n: number) =>
    `검증 사진 ${n}장 기준입니다. 이 숫자는 모델을 고르는 데 쓰였으므로 실제 성능보다 좋게 보일 수 있습니다.`,
  compareSplitTest: (n: number) =>
    `시험 사진 ${n}장 기준입니다. 모델을 고르는 데 쓰지 않은 숫자입니다.`,
  comparePolicy:
    '이 작업의 시험 사진은 자동 합격 보류 판단에도 쓰였습니다. 판정 정책의 근거로 이미 사용한 사진입니다.',
  compareAfterChoice:
    '이 비교를 보고 사용할 모델을 고르면, 이 시험 사진은 그 모델의 독립적인 최종 성능 근거로 다시 쓸 수 없습니다.',
  compareCaption: '모델별 비교',
  badgeVal: '검증 사진 기준',
  badgeTest: '시험 사진 기준',
  bannerVal: '검증 사진 기준 (모델을 고르는 데 쓰인 숫자)',
  bannerTest: '시험 사진 기준 (모델을 고르는 데 쓰지 않은 숫자)',
  colMissed: '미검 (불량을 합격)',
  colFalse: '과검 (양품을 불합격)',
  colReview: '재검',
  colWrong: '오분류',
  colMs: '한 장 처리',
  colSize: '크기',
  msValue: (ms: number) => `${ms.toFixed(1)}ms`,
  msNone: '–',
  reviewShareNote: (pct: number) => `전체의 ${pct}%`,
  countOf: (n: number) => `${n}장`,
  compareOwn: (total: number) =>
    `각 칸의 숫자는 그 모델이 판정한 같은 ${total}장 가운데 해당하는 사진 수입니다.`,
  diffTitle: '사용 중인 모델과의 차이 (참고)',
  diffSame: '사용 중과 같음',
  diffLess: (n: number) => `사용 중보다 ${n}장 적음`,
  diffMore: (n: number) => `사용 중보다 ${n}장 많음`,
  diffBaseNote:
    '작은 글자의 “사용 중보다 …”는 사용 중인 모델과 비교한 참고 수치입니다. 모델의 실제 개수는 큰 숫자입니다.',
  reviewMostly: '재검이 대부분이면 놓친 불량이 적어도 사람이 거의 모든 사진을 봐야 합니다.',
  rowBest: '놓친 불량이 가장 적음',
  compareOrder: '놓친 불량이 적은 순서이고, 같으면 재검, 과검출이 적은 순서입니다.',
  compareCommon: (total: number) => `같은 사진 ${total}장으로 모든 모델을 판정했습니다.`,
  compareSameSet: (total: number) => `모든 모델이 같은 사진 ${total}장으로 판정되었습니다.`,
  compareDifferentSet: (totals: string) =>
    `모델마다 판정한 사진의 수나 목록이 서로 달라 숫자를 직접 견줄 수 없습니다 (${totals}). 사진이 바뀐 뒤 학습한 모델이 섞여 있을 수 있습니다.`,
  compareNoHash: '모델들이 같은 사진으로 판정되었는지 확인하지 못했습니다.',
  timeNote: '처리 시간에는 사진 읽기와 판정 정책 처리가 포함됩니다.',
  chooseThis: '사용할 모델로 지정',
} as const;

/** 결과·검사·패키지가 쓰는 모델 */
export const activeModel = {
  label: '사용하는 모델',
  none: '학습을 마친 모델이 없습니다.',
  unknown: '종류 기록 없음',
  chosen: '지정함',
  latest: '가장 최근 학습',
  change: '사용할 모델로 지정',
} as const;
