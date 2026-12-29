/**
 * 도움말(설명서 열람)과 처음 로그인한 사용자의 역할별 안내 문구.
 * 용어는 messages.ts 머리말의 용어집을 따른다 (합격/불합격/재검, 이름표, 운영 모델, 자동 합격).
 */
import type { RoleKey } from './messages.access';

/** 설명서 쪽: 파일 이름(확장자 없음)과 첫 제목. 순서는 docs/manual/README.md와 같다. */
export const pages = [
  { slug: 'quick-start', title: '처음 10분' },
  { slug: 'quality', title: '품질 담당자 안내' },
  { slug: 'data-organize', title: '자료 정리: 사진 찾기, 태그, 촬영 정보, 자료 시점 저장' },
  { slug: 'inspector', title: '검사 작업자 안내' },
  { slug: 'auto-pass', title: '자동 합격이 열리기까지' },
  { slug: 'drift-watch', title: '변화 감지와 자동 합격 보류' },
  { slug: 'reports', title: '보고서와 서명' },
  { slug: 'administrator', title: '관리자 안내' },
  { slug: 'limits', title: '가능한 범위와 한계' },
  { slug: 'pilot', title: '시범 운영 안내' },
  { slug: 'capture-guide', title: '촬영 안내' },
  { slug: 'labelling-guide', title: '이름표 기준 안내' },
  { slug: 'glossary', title: '용어집' },
  { slug: 'line-connection', title: '라인 연결' },
  { slug: 'commissioning', title: '라인 시운전 기록' },
  { slug: 'line-response', title: '라인 응답 시간' },
  { slug: 'references', title: '설치와 평가 참고 자료' },
  { slug: 'where-the-model-looked', title: '모델이 본 곳' },
  { slug: 'windows-clients', title: 'Windows PC에서 접속하기' },
  { slug: 'evaluation-sheet', title: '품목 평가표' },
] as const;
export type ManualSlug = (typeof pages)[number]['slug'];

export const help = {
  /** 머리글 단추 */
  button: '도움말',
  buttonLabel: (page: string) => `도움말: ${page} 설명서를 새 탭에서 엽니다 (F1)`,
  /** 도움말 화면 */
  title: '사용 설명서',
  home: '설명서 처음',
  contents: '설명서 목차',
  onThisPage: '이 쪽의 내용',
  pages: '쪽 목록',
  print: '이 쪽 인쇄',
  printPreparing: '인쇄할 그림을 준비하고 있습니다.',
  cancelPrint: '인쇄 준비 취소',
  printMissing:
    '그림을 모두 읽지 못했습니다. 빠진 그림을 다시 읽은 뒤 인쇄하십시오. 읽은 내용만 인쇄하면 빠진 그림 자리에 안내 문구가 표시됩니다.',
  printTimeout:
    '그림을 읽는 시간이 길어져 인쇄 준비를 중단했습니다. 연결을 확인하고 다시 인쇄하십시오.',
  retryPrint: '빠진 그림 다시 읽고 인쇄',
  findPicture: '빠진 그림으로 이동',
  partialPrint: '읽은 내용만 인쇄',
  loading: '설명서를 여는 중입니다.',
  missing: '이 설명서 쪽을 찾을 수 없습니다.',
  missingLead: '목차에서 다른 쪽을 고르십시오.',
  sectionMissing: '요청한 절을 찾지 못해 이 쪽의 처음을 엽니다. 목차에서 필요한 내용을 고르십시오.',
  failed: '설명서를 읽지 못했습니다. 다시 시도하십시오.',
  retry: '다시 시도',
  /** 저장소의 다른 문서를 가리키는 링크: 화면에서는 열 수 없다 */
  repoDoc: (name: string) => `${name} (설치 문서 · 관리자에게 문의)`,
  external: '외부 사이트, 새 탭',
  imageMissing: (alt: string) => `그림을 표시할 수 없습니다. ${alt}`,
  imageLoading: '그림을 읽는 중입니다.',
  retryImage: '그림 다시 읽기',
  enlarge: '그림 크게 보기',
  view: '그림 보기',
  zoom: '보기 배율',
  fit: '화면에 맞춤',
  pan: '확대한 그림은 스크롤하거나 그림을 선택한 뒤 방향키로 움직이십시오.',
  close: '닫기',
  offline: '설명서는 이 서버에 함께 설치되어 있어 인터넷 연결 없이 열립니다.',
  forScreen: (page: string) => `지금 화면의 설명: ${page}`,
} as const;

/** 처음 로그인한 사용자에게 한 번 보이는 역할별 세 줄 안내 */
export const firstGuide = {
  start: '프로젝트 시작',
  projectsFailed: '프로젝트 목록을 읽지 못해 역할을 확인할 수 없습니다.',
  projectsRetry: '프로젝트 목록 다시 읽기',
  title: (role: string) => `처음 오셨습니다 · ${role} 안내`,
  open: '설명서 열기',
  dismiss: '확인했습니다',
  note: 'F1을 누르면 지금 화면의 설명서가 열립니다. 닫은 안내는 도움말에서 ‘처음 안내 다시 보기’로 다시 열 수 있습니다.',
  manageUsers: '사용자 관리 열기',
  /** 업무용 프로젝트가 아직 없는 관리자: 아래의 검사 유형으로 옮겨 간다 */
  startFirst: '첫 모델 만들기',
  /** 도움말 화면의 단추: 닫은 안내를 오늘 화면에 다시 보인다 */
  reopen: '처음 안내 다시 보기',
  roles: {
    admin: {
      lines: [
        '오른쪽 위 계정 메뉴의 관리 → 사용자 관리에서 계정을 만들고, 프로젝트 설정에서 담당자·라벨러·검사자·보기 전용 역할을 정합니다.',
        '관리 → 서버 폴더에서 검사할 폴더를 등록합니다. 장비가 사진을 한 장씩 보낼 때는 관리 → 라인 연동에서 라인 키를 발급합니다.',
        '관리 → 저장 공간에서 예약 백업과 남은 공간을 날마다 확인합니다.',
      ],
      page: 'administrator',
    },
    /** 관리자이지만 업무용 프로젝트가 아직 없을 때. 첫 모델을 먼저, 팀을 여는 일은 그다음에 안내한다. */
    adminFirst: {
      lines: [
        '아래에서 검사 유형을 골라 첫 모델을 만듭니다. ‘샘플로 시작’이 보이면 준비된 사진으로 먼저 연습할 수 있습니다.',
        '결과 확인에서 놓친 불량을 먼저 보고 폴더 검사를 해 봅니다. 운영 모델을 지정하기 전에는 합격 후보도 모두 사람이 확인합니다.',
        '팀이 쓰기 전에 관리 → 사용자 관리에서 계정을 만들고, 관리 → 서버 폴더에서 검사할 폴더를 등록하고, 관리 → 저장 공간에서 예약 백업을 확인합니다.',
      ],
      page: 'quick-start',
    },
    manager: {
      lines: [
        '사진과 이름표에서 양품·불량 사진을 정리하고 학습을 시작합니다.',
        '결과 확인에서 놓친 불량을 먼저 봅니다. 운영 모델은 운영 권한이 있는 프로젝트 소유자나 관리자가 사유를 적어 지정합니다.',
        '운영 → 현황에서 자동 합격 근거를 확인하고, 모델·검사 보고서를 인쇄해 승인받습니다.',
      ],
      page: 'quality',
    },
    team: {
      lines: [
        '오늘에서 이어 할 프로젝트를 열거나 새 프로젝트를 만듭니다.',
        '사진과 이름표에서 사진에 이름표를 붙이고 학습을 시작합니다.',
        '재검 확인에 남은 사진을 한 장씩 확인해 합격·불합격을 확정합니다.',
      ],
      page: 'quick-start',
    },
    labeller: {
      lines: [
        '‘이름표 확인’이 보이면 ‘맡고 확인 시작’을 누릅니다. 목록이 없으면 ‘이어하기’에서 작업할 프로젝트를 엽니다.',
        '불량 정의서의 기준대로 이름표를 붙이고 박스·영역을 그립니다.',
        '제안 확인과 전문가 확인 요청이 오면 같은 기준으로 처리합니다.',
      ],
      page: 'labelling-guide',
    },
    inspector: {
      lines: [
        '‘재검 확인’이 보이면 ‘맡고 확인 시작’이나 ‘계속 확인’을 누릅니다. 검사 기록이 생기면 프로젝트의 ‘운영’에서 봅니다.',
        '한 장씩 확인에서 F는 불합격, P는 합격으로 확정하고, Z로 방금 선택을 되돌립니다.',
        '표본 확인 사진은 기한 안에 확정합니다. 기한을 넘기면 자동 합격이 보류됩니다.',
      ],
      page: 'inspector',
    },
    viewer: {
      lines: [
        '‘이어하기’에서 프로젝트를 엽니다. 학습을 마치기 전에도 사진과 이름표를 볼 수 있습니다.',
        '결과 확인과 운영 → 검사에서 보고서를 만들고 인쇄하거나 PDF로 저장합니다.',
        '판정이나 설정을 바꿔야 하면 프로젝트 담당자에게 역할 변경을 요청합니다.',
      ],
      page: 'reports',
    },
    sample: {
      name: '샘플 연습',
      anchor: '샘플로-먼저-해-보기',
      lines: [
        '이어하기에서 샘플 표시가 있는 프로젝트를 엽니다.',
        '준비된 사진으로 학습과 결과 확인을 연습합니다. 샘플의 결과를 현장 검사에 쓰지 마십시오.',
        '업무용 프로젝트에 참여하려면 관리자나 프로젝트 담당자에게 역할을 요청합니다.',
      ],
      page: 'quick-start',
    },
    none: {
      lines: [
        '아직 열 수 있는 프로젝트가 없습니다.',
        '기존 프로젝트에 참여하려면 관리자나 프로젝트 담당자에게 역할을 요청합니다.',
        '새로 시작하려면 아래에서 검사 유형을 고릅니다. ‘샘플로 시작’이 보이면 준비된 사진으로 연습할 수 있습니다.',
      ],
      page: 'quick-start',
    },
  } satisfies Record<
    RoleKey | 'sample' | 'adminFirst',
    { name?: string; anchor?: string; lines: readonly string[]; page: ManualSlug }
  >,
} as const;
