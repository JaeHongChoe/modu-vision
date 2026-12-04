/**
 * 프로젝트 설정(접근·사람과 역할·두 사람 확인·현장 연결), 오늘의 "내가 확인할 것", 맡은 항목 막대,
 * 역할 때문에 일부만 보이는 화면의 문구. 어조와 용어는 messages.ts 머리의 용어집을 따른다.
 * 사용자 이름·프로젝트 이름·파일 이름은 인자로만 받는다.
 */

/** 낱말 끝소리에 맞춘 조사 '으로/로' (받침이 없거나 ㄹ이면 '로') */
export function ro(word: string): string {
  const code = word.charCodeAt(word.length - 1) - 0xac00;
  if (code < 0 || code > 11171) return word + '(으)로';
  const final = code % 28;
  return word + (final === 0 || final === 8 ? '로' : '으로');
}

export type RoleKey = 'manager' | 'labeller' | 'inspector' | 'viewer' | 'team' | 'admin' | 'none';

/** 역할 이름과 그 역할이 할 수 있는 일 (fake/access.ts의 동작 목록과 같다) */
export const roles: Record<RoleKey, { name: string; can: string }> = {
  manager: { name: '담당자', can: '사진·학습·검사와 이 설정까지 모두 합니다.' },
  labeller: { name: '라벨러', can: '사진에 이름표를 붙이고 확인 요청을 처리합니다.' },
  inspector: { name: '검사자', can: '검사 결과를 확인하고 판정을 확정합니다.' },
  viewer: { name: '보기 전용', can: '사진과 결과를 보기만 합니다.' },
  team: { name: '팀원', can: '이 설정을 뺀 모든 작업을 합니다.' },
  admin: { name: '관리자', can: '모든 프로젝트와 서버 설정을 관리합니다.' },
  none: { name: '역할 없음', can: '이 프로젝트를 열 수 없습니다.' },
};
/** 표에서 고를 수 있는 역할의 순서 */
export const assignable = ['manager', 'labeller', 'inspector', 'viewer'] as const;

export const settings = {
  title: '프로젝트 설정',
  lead: '이 프로젝트의 자동 합격 기준, 접근 권한, 확인 규칙과 현장 연동을 정합니다.',
  back: '오늘',
  backToResult: '확인하고 쓰기로 돌아가기',
  backToResultAfterSave: '확인하고 쓰기에서 결과 보기',
  saving: '저장 중…',

  access: {
    title: '프로젝트 접근',
    legend: '프로젝트를 열 수 있는 사람',
    current: '지금 설정',
    team: {
      label: '팀 전체',
      body: '로그인한 팀원 모두가 이 프로젝트에서 작업합니다.',
      effect: '역할을 지정하지 않아도 됩니다.',
    },
    assigned: {
      label: '지정한 사람만',
      body: '역할을 받은 사람과 관리자만 이 프로젝트를 엽니다.',
      effect: '역할이 없는 팀원에게는 이 프로젝트가 보이지 않습니다.',
    },
    previewTitle: '바꾸기 전에 확인하십시오',
    losing: (n: number) => `바꾸면 ${n}명이 이 프로젝트를 열 수 없게 됩니다.`,
    losingNone: '바꿔도 이 프로젝트를 열 수 없게 되는 사람은 없습니다.',
    losingHint: '계속 작업할 사람에게는 먼저 아래 표에서 역할을 지정하십시오.',
    widening: '바꾸면 로그인한 팀원 모두가 이 프로젝트를 열 수 있습니다.',
    confirmAssigned: '지정한 사람만 허용',
    confirmTeam: '팀 전체로 바꾸기',
    cancel: '취소',
    saved: (label: string, time: string) => `접근을 ${ro(label)} 바꿨습니다 · ${time}`,
  },

  people: {
    title: '사람과 역할',
    teamNote: '작은 팀은 역할을 지정하지 않아도 모두 작업할 수 있습니다.',
    assignedNote: '역할이 없는 사람은 이 프로젝트를 열 수 없습니다.',
    name: '이름',
    role: '역할',
    can: '할 수 있는 일',
    roleLabel: (name: string) => `${name} 역할`,
    noneTeam: '역할 없음 (팀원)',
    noneAssigned: '역할 없음',
    adminFixed: '관리자 (서버)',
    search: '이름으로 찾기',
    noMatch: (q: string) => `‘${q}’에 맞는 사람이 없습니다.`,
    empty: '이 서버에 등록된 사람이 없습니다.',
    count: (n: number) => `${n.toLocaleString('ko-KR')}명`,
    range: (a: number, b: number, n: number) => `${a}–${b} / ${n.toLocaleString('ko-KR')}명`,
    prev: '이전',
    next: '다음',
    saved: (name: string, role: string, time: string) =>
      `${name}의 역할을 ${ro(role)} 바꿨습니다 · ${time}`,
  },

  second: {
    summary: '두 사람 확인',
    note: '다른 사람이 한 번 더 확인합니다',
    lead: '정한 비율만큼의 사진을, 먼저 확인한 사람이 아닌 다른 사람이 한 번 더 확인합니다.',
    percent: '다시 확인할 비율',
    hint: '0~100%. 0%이면 두 번째 확인을 하지 않습니다.',
    current: '지금 적용된 비율은 이 화면에 표시되지 않습니다.',
    now: (p: number) => `지금 ${p}%`,
    nowHint: (p: number) => `지금 적용된 비율은 ${p}%입니다.`,
    apply: '비율 적용',
    saved: (p: number, time: string) => `${p}%로 적용했습니다 · ${time}`,
    disagreements: '판정이 갈린 사진',
    when: '날짜',
    first: '먼저 확인한 사람',
    second: '다시 확인한 사람',
    comment: '의견',
    noComment: '의견 없음',
    empty: '판정이 갈린 사진이 없습니다. 두 번째 확인에서 판정이 다르면 여기에 표시됩니다.',
  },

  claims: {
    summary: '맡은 확인',
    note: '누가 언제부터 맡았는지',
    noteCount: (n: number) => `${n.toLocaleString('ko-KR')}건 맡음`,
    lead: '맡은 지 30분이 지나면 자동으로 풀립니다. 담당자와 관리자는 다른 사람이 맡은 항목을 넘겨받거나 풀 수 있습니다.',
    free: '맡기 해제',
    freeAria: (kind: string, who: string) => `${who}님이 맡은 ${kind} 맡기 해제`,
    freed: (who: string, kind: string, time: string) =>
      `${who}님이 맡은 ${kind}을(를) 풀었습니다 · ${time}`,
    what: '확인할 일',
    target: '대상',
    who: '맡은 사람',
    since: '맡은 때',
    until: '자동 해제',
    me: '나',
    sinceValue: (time: string, minutes: number) =>
      minutes < 1 ? `${time} · 방금` : `${time} · ${minutes}분 전`,
    photo: (id: string) => `사진 ${id}`,
    run: (id: string) => `검사 ${id}`,
    photoNamed: (name: string) => name,
    runNamed: (run: string, photo: string | null) => (photo ? `${run} · ${photo}` : run),
    take: '넘겨받기',
    takeAria: (kind: string, who: string) => `${who}님이 맡은 ${kind} 넘겨받기`,
    noteLabel: '메모',
    noteHint: '선택. 넘겨받는 이유는 접근 이력에 함께 남습니다.',
    confirm: '넘겨받기',
    cancel: '취소',
    taken: (who: string, kind: string, time: string) =>
      `${who}님이 맡은 ${kind}을(를) 넘겨받았습니다 · ${time}`,
    open: '확인 시작',
    empty: '지금 맡은 사람이 있는 확인이 없습니다.',
    failed: '맡은 확인을 불러오지 못했습니다.',
  },

  connections: {
    summary: '현장 연결',
    note: '라인 키 · 결정 통보',
    what: '연결',
    state: '상태',
    who: '설정한 사람',
    keys: '라인 키',
    keysOn: (n: number) => `사용 중 ${n}개`,
    hook: '결정 통보',
    on: '켜짐',
    off: '없음',
    whoUnknown: '기록 없음',
    lead: '생산 라인이 이 프로젝트의 모델을 쓰는 연결입니다. 만들고 바꾸는 일은 관리 화면에서 합니다.',
    manage: '관리 화면에서 바꾸기',
  },

  refused: {
    title: '프로젝트 설정은 담당자가 바꿉니다',
    body: (role: string) =>
      `이 프로젝트에서 내 역할은 ‘${role}’입니다. 접근이나 역할을 바꿔야 하면 프로젝트 담당자나 관리자에게 요청하십시오.`,
    back: '오늘로',
  },
} as const;

export const queue = {
  /** 오늘의 확인 목록은 할 수 있는 일로 나눈다: 검사 사진(재검)이 먼저, 그다음 이름표 */
  titleReview: '재검 확인',
  titleLabels: '이름표 확인',
  claimRule: '맡은 항목은 다른 사람의 목록에서 빠지고, 맡은 지 30분이 지나면 자동으로 풀립니다.',
  filter: '확인할 일',
  all: '전체',
  kinds: {
    photo: '이름표 확인',
    proposal: '제안 확인',
    inspection: '재검',
    blocked: '다시 확인',
    expert: '전문가 확인',
    second: '두 사람 확인',
  },
  count: (n: number) => `${n.toLocaleString('ko-KR')}건`,
  countPhotos: (n: number) => `${n.toLocaleString('ko-KR')}장`,
  mine: (n: number) => (n > 1 ? `내가 맡음 ${n}건` : '내가 맡음'),
  mineSince: (n: number, time: string) =>
    `${n > 1 ? `내가 맡음 ${n}건` : '내가 맡음'} · ${time}부터`,
  open: '맡은 사람 없음',
  firstBy: (who: string) => `${who}님이 먼저 확인함`,
  because: (why: string) => `요청 이유: ${why}`,
  blockedWhy: '판정 기준이 바뀌어 다시 봐야 합니다',
  claim: '맡고 확인 시작',
  resume: '계속 확인',
  release: '맡기 해제',
  claimAria: (kind: string, project: string) => `‘${project}’ ${kind} 맡고 확인 시작`,
  resumeAria: (kind: string, project: string) => `‘${project}’ ${kind} 계속 확인`,
  releaseAria: (kind: string, project: string) => `‘${project}’ ${kind} 맡기 해제`,
  released: '맡기를 해제했습니다.',
  showAll: (n: number) => `모두 보기 (${n}개)`,
  showFewer: '처음 5개만 보기',
  failed: '일부 프로젝트의 할 일을 불러오지 못했습니다.',
} as const;

export const claim = {
  title: '내가 맡은 확인',
  firstBy: (who: string, decision: string) => `${who}님이 먼저 확인한 판정: ${decision}`,
  decisions: { confirmed: '확인 완료', OK: '합격', NG: '불합격' } as Record<string, string>,
  reason: (why: string) => `요청 이유: ${why}`,
  note: '의견',
  noteHint: '선택. 다른 의견이면 이유를 적어 두십시오.',
  agree: '판정에 동의',
  disagree: '다른 의견',
  resolve: '확인 완료',
  release: '맡기 해제',
} as const;

/** 역할 때문에 일부만 보이는 화면 */
export const limited = {
  roleNote: (role: string) => `내 역할: ${role}`,
  train: {
    title: '학습',
    heading: '학습은 담당자와 팀원이 시작합니다',
    body: '이 역할로는 학습을 시작하거나 설정을 바꿀 수 없습니다. 사진과 결과는 볼 수 있습니다.',
    photos: '사진과 이름표 보기',
    result: '확인하고 쓰기',
  },
  photos: {
    title: '사진과 이름표',
    lead: '사진과 이름표를 볼 수 있습니다. 바꾸는 일은 라벨러와 담당자가 합니다.',
    target: '두 번째로 확인할 사진입니다. 위에서 판정에 동의하거나 다른 의견을 남기십시오.',
    label: '이름표',
    noLabel: '이름표 없음',
    empty: '아직 사진이 없습니다. 담당자가 사진을 올리면 여기에 표시됩니다.',
    range: (a: number, b: number, n: number) => `${a}–${b} / ${n.toLocaleString('ko-KR')}장`,
    prev: '이전',
    next: '다음',
  },
  result: {
    title: '확인하고 쓰기',
    model: '학습 결과',
    noModel: '아직 학습한 모델이 없습니다. 담당자가 학습을 마치면 결과가 여기에 표시됩니다.',
    runs: '검사 기록',
    run: '검사',
    source: '사진',
    when: '시작',
    review: '남은 재검',
    open: '열기',
    folder: (name: string) => `폴더 ${name}`,
    uploaded: (n: number) => `올린 사진 ${n}장`,
    noRuns: '아직 검사 기록이 없습니다. 검사를 하면 여기에 표시됩니다.',
    reviewLeft: (n: number) => `${n.toLocaleString('ko-KR')}장`,
    drift: '변화 감지',
    driftLead: '사용 중인 모델의 현장 판정이 평소와 달라졌는지 날마다 봅니다.',
    driftOpen: '변화 감지 보기',
    none: '없음',
  },
  rows: {
    title: '검사 결과',
    back: '확인하고 쓰기',
    photo: '사진',
    verdict: '판정',
    who: '확정한 사람',
    open: '확인',
    openAria: (name: string) => `${name} 확인`,
    more: '더 보기',
    empty: '이 검사에는 사진이 없습니다.',
    claimed: '맡은 검사 사진',
    notFound: '맡은 사진을 이 검사에서 찾을 수 없습니다. 이미 다른 곳에서 확정했을 수 있습니다.',
  },
} as const;
