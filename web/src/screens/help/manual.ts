import type { TaskKind } from '../../api/types';
import { movedFromResult } from '../operation/paths';
import { pages, type ManualSlug } from '../../messages.help';
import { slugify } from './markdown';

/**
 * 사용 설명서(docs/manual)를 웹 번들에 함께 넣는다. 서버는 화면 파일과 같은 정적 자료로 제공하므로
 * 인터넷 연결 없이 열리고, 설명서와 화면이 같은 판으로 설치된다. 쪽마다 따로 내려받는다.
 */
// 모듈 가져오기가 한 번 실패하면 같은 탭에서 다시 불러올 수 없다. 매번 정적 문서를 요청한다.
const sources = import.meta.glob(
  ['../../../../docs/manual/*.md', '!../../../../docs/manual/verification-findings.md'],
  {
    query: '?url&no-inline',
    import: 'default',
    eager: true,
  },
) as Record<string, string>;

const pictures = import.meta.glob('../../../../docs/manual/images/*.{png,jpg,jpeg,svg}', {
  query: '?url&no-inline',
  import: 'default',
  eager: true,
}) as Record<string, string>;

const fileOf = (key: string) => key.slice(key.lastIndexOf('/') + 1);

/** 설명서 첫 쪽(README)은 slug ''로 연다 */
export async function loadPage(slug: string, signal: AbortSignal): Promise<string> {
  const name = slug ? `${slug}.md` : 'README.md';
  const key = Object.keys(sources).find((k) => fileOf(k) === name);
  const url = key && sources[key];
  if (!url) throw new Error('manual_missing');
  const response = await fetch(url, {
    signal,
    mode: 'same-origin',
    redirect: 'error',
    cache: 'no-cache',
  });
  if (!response.ok) throw new Error('manual_unavailable');
  const source = await response.text();
  // 설치가 바뀌었을 때 이전 주소로 받은 첫 화면 HTML이나 다른 문서를 본문으로 표시하지 않는다.
  const first = source.split(/\r?\n/, 1)[0];
  if (
    slug
      ? first !== `# ${titleOf(slug)}`
      : !first?.startsWith('# ') || !first.endsWith(' ' + titleOf(slug))
  )
    throw new Error('manual_mismatch');
  return source;
}

export function hasPage(slug: string): boolean {
  return slug === '' || pages.some((p) => p.slug === slug);
}

export function pictureUrl(src: string): string | null {
  const name = src.replace(/^\.\//, '');
  if (!name.startsWith('images/')) return null;
  const key = Object.keys(pictures).find((k) => k.endsWith('/' + name));
  return key ? (pictures[key] ?? null) : null;
}

export const titleOf = (slug: string): string =>
  pages.find((p) => p.slug === slug)?.title ?? '사용 설명서';

export function helpPath(slug: string, anchor = ''): string {
  return `/help${slug ? `/${slug}` : ''}${anchor ? `#${encodeURIComponent(anchor)}` : ''}`;
}

/** 저장소에서 원문을 여는 링크는 제품 안에서는 같은 주제의 오프라인 절을 연다. */
const referenceSections = new Map([
  ['../deploy.md', '서버 설치와 운영'],
  ['../deploy.md#로그인-유지-시간', '로그인 유지 시간 설정'],
  ['../deploy.md#사내-계정-로그인-openid-connect', '사내 계정 로그인 설정'],
  ['../deploy.md#기존-tls-역방향-프록시', '역방향 프록시와 접속 주소'],
  ['../deploy.md#5-서버-폴더-검사-및-도우미', '서버 폴더와 출력 사본 및 도우미'],
  ['../deploy.md#검사-판정-장치gpu', '검사 판정 장치 선택'],
  ['../deploy.md#4-공유-gpu-관리', '공유 GPU 관리'],
  ['../deploy.md#검출분할-사전학습-가중치', '검출과 분할의 사전 학습 파일'],
  ['../deploy.md#사내-mes-웹훅-수신처', '사내 웹훅 수신처 등록'],
  ['../deploy.md#메일-알림-중계-서버', '메일 중계 서버 설정'],
  ['../deploy.md#예약-백업', '예약 백업 타이머'],
  ['../deploy.md#6-백업복구업그레이드', '백업과 복구 및 업그레이드'],
  ['../rebuild/line-gateway.md#라인-pc-sdk', '라인 PC에서 한 장 요청하기'],
  ['../rebuild/line-gateway.md#현장-시운전-체크리스트', 'PLC 연결과 시운전'],
  ['../rebuild/field-evidence.md#원장-대조', '현장 근거와 원장 대조'],
  ['../STATUS.md', '운영 범위와 현장 인수'],
  ['../rebuild/quality-defaults.md', '검사 기본 설정의 검증 범위'],
  ['../rebuild/detection-quality-defaults.md', '수백 장에서의 기본 학습'],
  ['../rebuild/segmentation-real-data.md', '영역 분할의 입력 선택'],
  ['../rebuild/quality-real-data.md', '같은 사진으로 비교한 분류와 검출'],
  ['../rebuild/detection-segmentation-defaults.md', '검출과 분할 기본값의 비교 조건'],
  ['../rebuild/detection-real-data.md', '검출과 사전 박스 측정'],
  ['../rebuild/tiled-training.md', '작은 불량과 타일 학습'],
  ['../rebuild/quality-followup.md', '검사 후속 검증과 재검 순위'],
  ['../research/private-archive-sample.md', '보관 표본의 사용 범위'],
]);
export type Target =
  | { kind: 'page'; slug: string; anchor: string }
  | { kind: 'anchor'; anchor: string }
  | { kind: 'external'; href: string }
  | { kind: 'repository' };

export function resolveLink(href: string): Target {
  if (/^https?:\/\//.test(href)) return { kind: 'external', href };
  if (href.startsWith('#')) return { kind: 'anchor', anchor: decodeURIComponent(href.slice(1)) };
  const section = referenceSections.get(href);
  if (section) return { kind: 'page', slug: 'references', anchor: slugify(section) };
  const m = /^(?:\.\/)?([\w-]+)\.md(?:#(.*))?$/.exec(href);
  if (m) {
    const slug = m[1] === 'README' ? '' : (m[1] ?? '');
    if (hasPage(slug)) return { kind: 'page', slug, anchor: decodeURIComponent(m[2] ?? '') };
  }
  return { kind: 'repository' };
}

/** 실제로 표시한 탭과 제한 화면을 구분한다. 권한 검사는 화면과 서버가 별도로 수행한다. */
export type HelpContext = {
  task?: TaskKind;
  projectUnavailable?: boolean;
  enhancementTab?: 'recipe' | 'pairs';
  search?: string;
  hash?: string;
  teamSettings?: boolean;
  administrator?: boolean;
  manage?: boolean;
  operate?: boolean;
  inspect?: boolean;
  label?: boolean;
  export?: boolean;
};

/** 화면 주소 → 그 화면을 설명하는 설명서 쪽과 절. 위에서부터 처음 맞는 것을 쓴다. */
const SCREENS: [RegExp, ManualSlug | '', string][] = [
  [/^\/p\/[^/]+\/train\/advanced\/search\/?$/, 'quality', '후보-시험'],
  [/^\/p\/[^/]+\/train\/advanced\/models\/?$/, 'administrator', '운영-모델-지정배포'],
  [/^\/p\/[^/]+\/train\/enhancement\/?$/, 'quality', '화질-개선'],
  [/^\/p\/[^/]+\/result\/enhancement\/?$/, 'quality', '검사-영향-확인'],
  [/^\/account\/password\/?$/, 'quick-start', '비밀번호-변경'],
  [/^\/p\/[^/]+\/data/, 'quality', '3-사진과-라벨-등록'],
  [/^\/p\/[^/]+\/train\/advanced/, 'quality', '6-고급-설정을-여는-때'],
  [/^\/p\/[^/]+\/train/, 'quality', '4-학습'],
  [/^\/p\/[^/]+\/result/, 'quality', '5-결과를-읽고-개선'],
  [/^\/p\/[^/]+\/operate\/inspect\/watch\/?$/, 'administrator', '검사-시작'],
  [/^\/p\/[^/]+\/operate\/inspect\/.+/, 'inspector', '2-한-장씩-확인'],
  [/^\/p\/[^/]+\/operate\/inspect/, 'administrator', '3-폴더-검사와-실시간-검사'],
  [/^\/p\/[^/]+\/operate\/model\/acceleration/, 'administrator', '검사-실행-가속'],
  [/^\/p\/[^/]+\/operate\/model\/calibration/, 'auto-pass', '6-첫날-기준-맞춤과-자동-불합격-중지'],
  [/^\/p\/[^/]+\/operate\/model\/evaluation/, 'evaluation-sheet', ''],
  [/^\/p\/[^/]+\/operate\/model\/field/, 'administrator', '현장에서-배운-것'],
  [/^\/p\/[^/]+\/operate\/model\/package/, 'administrator', '모델-패키지'],
  [/^\/p\/[^/]+\/operate\/model/, 'administrator', '운영-모델-지정배포'],
  [/^\/p\/[^/]+\/operate\/records/, 'administrator', '5-결정-기록과-웹훅'],
  [/^\/p\/[^/]+\/operate\/trends/, 'administrator', '운영-추이'],
  [/^\/p\/[^/]+\/operate\/drift/, 'administrator', '변화-감지'],
  [/^\/p\/[^/]+\/operate\/line-response/, 'line-response', ''],
  [/^\/p\/[^/]+\/operate/, 'administrator', '운영-영역'],
  [/^\/p\/[^/]+\/settings\/region/, 'quality', '검사-영역'],
  [/^\/p\/[^/]+\/settings/, 'administrator', '프로젝트-접근'],
  [/^\/p\/[^/]+\/label-quality/, 'labelling-guide', '1-불량-정의서에-적을-항목'],
  [/^\/admin\/users/, 'administrator', '계정'],
  [/^\/admin\/folders/, 'administrator', '2-서버-폴더-등록'],
  [/^\/admin\/line-keys/, 'administrator', '4-라인-api-키와-장비-연결'],
  [/^\/admin\/decisions/, 'administrator', '5-결정-기록과-웹훅'],
  [/^\/admin\/storage/, 'administrator', '7-저장-공간과-보관'],
  [/^\/admin\/upgrade/, 'administrator', '업그레이드-준비'],
  [/^\/admin\/gpus/, 'administrator', 'gpu'],
  [/^\/admin\/pretrained/, 'administrator', '사전-학습-파일-등록'],
  [/^\/admin\/assistant/, 'administrator', '9-도우미-공급자'],
  [/^\/admin/, 'administrator', '6-관리-요약'],
  [/^\/account/, 'quick-start', '1-로그인'],
  [/^\/$/, 'quick-start', ''],
];

/**
 * 오늘 목록에서 맡은 두 사람 확인은 사진 화면과 같은 주소에서 열리므로 주소만으로는 구분되지 않는다.
 * 맡은 일(주소의 state)이 두 사람 확인이면 그 절을 연다: 라벨은 독립 표시와 일치 점수, 검사 판정은 한 장씩 확인.
 */
type HelpTarget = { slug: ManualSlug | ''; anchor: string };
const requestAccess: HelpTarget = { slug: 'quick-start', anchor: '권한-요청' };

function connectionHelp(hash?: string): HelpTarget | undefined {
  if (hash === '#line-key-title' || hash === '#issued-keys-title')
    return { slug: 'administrator', anchor: CARDS.lineKeys[1] };
  if (hash === '#webhook-title') return { slug: 'administrator', anchor: CARDS.webhook[1] };
  if (hash === '#alert-mail-title') return { slug: 'administrator', anchor: CARDS.mail[1] };
}

function projectHelp(
  id: string,
  page: string,
  view: HelpContext,
  state: unknown,
): HelpTarget | undefined {
  if (view.projectUnavailable) return requestAccess;
  if (page === 'operate' && view.hash === '#op-pass-criterion')
    return { slug: CARDS.criterion[0], anchor: CARDS.criterion[1] };
  const claimed = (state as { assignment?: { kind?: string; source?: string } } | null | undefined)
    ?.assignment;
  if (claimed?.kind === 'second' && page === 'data')
    return claimed.source === 'photo'
      ? { slug: 'labelling-guide', anchor: '4-두-사람의-일치' }
      : { slug: 'inspector', anchor: '2-한-장씩-확인' };

  // 이전 버전의 주소도 이동 후에 보이는 화면의 역할과 설명을 따른다.
  if (page.startsWith('result/') && !(view.task === 'enhancement' && page === 'result/package')) {
    const moved = movedFromResult(id, page.slice('result/'.length));
    if (moved) return helpFor(moved, state, view);
  }
  const asked = new URLSearchParams(view.search).get('view');
  const train = page === 'train' || page.startsWith('train/');
  const inspect = page === 'operate/inspect';
  const watch = page === 'operate/inspect/watch';
  const run = page.startsWith('operate/inspect/') && !watch;
  if (
    (view.manage === false && (page === 'settings' || watch)) ||
    (view.operate === false && (train || page === 'operate/model/field')) ||
    (view.export === false && (page === 'operate/model/package' || page === 'result/package'))
  )
    return requestAccess;
  if (page === 'data' && view.label === false)
    return { slug: 'quick-start', anchor: '사진과-라벨-보기' };
  if (view.operate === false) {
    if (inspect || (run && view.inspect === false))
      return { slug: 'inspector', anchor: '검사-기록-열기' };
    if (page === 'operate/model') return { slug: 'administrator', anchor: '지정-이력-보기' };
    if (page === 'result' || page === 'result/enhancement')
      return { slug: 'quick-start', anchor: '학습-결과-보기' };
  }
  if (
    run &&
    view.inspect !== false &&
    claimed?.kind === 'second' &&
    claimed.source === 'inspection'
  )
    return { slug: 'inspector', anchor: '검사-사진의-두-사람-확인' };
  if (page === 'settings' && (view.teamSettings === false || view.hash === '#pass-targets')) {
    if (view.task === 'enhancement' || view.task === 'reading' || view.task === 'kinds')
      return { slug: 'administrator', anchor: '프로젝트-접근' };
    return { slug: 'auto-pass', anchor: '담당자-설정과-각-선택의-대가' };
  }
  // 팀의 담당자만 이 화면에서 라인 키와 알림을 설정한다. 관리자는 별도 연동 화면을 쓴다.
  if (page === 'settings' && view.teamSettings && view.manage && view.administrator === false)
    return connectionHelp(view.hash);
  if (page === 'label-quality' && view.manage !== false) {
    if (asked === 'agreement') return { slug: 'labelling-guide', anchor: '일치-점수' };
    if (asked === 'people') return { slug: 'labelling-guide', anchor: '사람별-작업량' };
  }
  if (view.task === 'reading') {
    if (page === 'data') return { slug: 'quality', anchor: '문자-읽기-읽을-영역' };
    if (page === 'train') return { slug: 'quality', anchor: '리더-만들기' };
    if (page === 'result') return { slug: 'quality', anchor: '문자-읽기-결과' };
  }
  if (view.task === 'enhancement') {
    if (page === 'data') return { slug: 'quality', anchor: '사진-쌍-준비' };
    if (page === 'result') return { slug: 'quality', anchor: '복원-결과' };
    if (page === 'result/package') return { slug: 'quality', anchor: '복원-모델-패키지' };
  }
  if (page === 'train/enhancement' || (page === 'train' && view.task === 'enhancement')) {
    const tab =
      view.enhancementTab ??
      (page === 'train/enhancement' || asked === 'preview' ? 'recipe' : 'pairs');
    return { slug: 'quality', anchor: tab === 'pairs' ? '사진-쌍-복원-학습' : '화질-개선' };
  }
  if (page === 'data' && view.task === 'location')
    return { slug: 'quality', anchor: '박스-그리기' };
  if (page === 'data' && view.task === 'segmentation')
    return { slug: 'quality', anchor: '불량-영역-칠하기' };
  if (page === 'result' && view.hash === '#pass-evidence')
    return { slug: 'auto-pass', anchor: '결과-확인-화면의-자동-합격-카드' };
}

export function helpFor(pathname: string, state?: unknown, view: HelpContext = {}): HelpTarget {
  const path = pathname.replace(/\/+$/, '') || '/';
  if (/^\/admin(?:\/|$)/.test(path)) {
    if (view.administrator === false) return requestAccess;
    if (path === '/admin/storage') {
      if (view.hash === '#backup-title') return { slug: 'administrator', anchor: CARDS.backup[1] };
      if (view.hash === '#originals-title')
        return { slug: 'administrator', anchor: CARDS.originals[1] };
      if (view.hash === '#copy-retention-title')
        return { slug: 'administrator', anchor: CARDS.copyRetention[1] };
      if (view.hash === '#retention-title')
        return { slug: 'administrator', anchor: CARDS.retention[1] };
    }
    if (path === '/admin/line-keys') {
      const selected = connectionHelp(view.hash);
      if (selected) return selected;
    }
  }
  const project = /^\/p\/([^/]+)\/(.+)$/.exec(path);
  if (project) {
    const roleHelp = projectHelp(project[1]!, project[2]!, view, state);
    if (roleHelp) return roleHelp;
  }
  for (const [pattern, slug, anchor] of SCREENS) if (pattern.test(path)) return { slug, anchor };
  return { slug: '', anchor: '' };
}

/** 시험용: 연결표 전체 */
export const screenTable = SCREENS;

/**
 * 한 화면에 여러 카드가 있고 카드마다 설명서의 절이 다를 때(라인 연동: 키, 통보, 메일) 카드별 절.
 * 카드에 data-help로 붙이면 그 카드에 초점이 있거나 포인터가 올라가 있을 때 F1이 그 절을 연다.
 */
export const CARDS = {
  criterion: ['auto-pass', '저장-평가-기준-변경', '저장 평가 기준 변경'],
  backup: ['administrator', '백업과-다른-경로서버로-복구', '백업과 복구'],
  originals: ['administrator', '사진-원본과-재색인', '사진 원본과 재색인'],
  retention: ['administrator', '모델-자동-정리', '모델 자동 정리'],
  linePhotos: ['administrator', '라인-사진-보관', '라인 사진 보관'],
  copyRetention: ['administrator', '검사-출력-사본-보관-기한', '검사 출력 사본 보관 기한'],
  lineKeys: ['administrator', '4-라인-api-키와-장비-연결', '라인 API 키와 장비 연결'],
  webhook: ['administrator', '결정-통보', '결정 통보'],
  mail: ['administrator', '메일-알림', '메일 알림'],
} as const satisfies Record<string, readonly [ManualSlug, string, string]>;
export type CardHelpKey = keyof typeof CARDS;

/** 지금 초점이 있는 카드, 없으면 포인터가 올라간 가장 안쪽 카드의 설명서 주소 */
export function cardHelpHref(doc: Document = document): string | null {
  const focused = doc.activeElement?.closest<HTMLElement>('[data-help]');
  if (focused) return focused.dataset.help ?? null;
  const hovered = doc.querySelectorAll<HTMLElement>('[data-help]:hover');
  return hovered.length ? (hovered[hovered.length - 1]?.dataset.help ?? null) : null;
}
