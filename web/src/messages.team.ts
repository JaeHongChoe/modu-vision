/**
 * 팀 시작과 계정 화면의 문구: 사용자 추가 때 정하는 프로젝트 역할, 프로젝트 머리글의 설정 입구,
 * 첫 로그인의 비밀번호 바꾸기, 역할에 따라 줄인 오늘 화면, 비밀번호 없는 계정, 연결된 사내 계정.
 * 어조와 용어는 messages.ts 머리의 용어집을 따른다. 사용자 이름·프로젝트 이름은 인자로만 받는다.
 */
import { particle } from './domain/josa';

const n = (value: number) => value.toLocaleString('ko-KR');

/** 사용자 관리의 새 사용자 양식: 프로젝트 역할을 함께 정한다 */
export const newUser = {
  keepValue: '이전 값 유지',
  nameTooLong: (username: boolean, count: number) =>
    `${username ? '로그인 아이디가' : '표시 이름이'} ${n(count)}자입니다. 80자 이내로 줄이십시오.`,
  singleLine: (field: string) =>
    `${field}에 줄바꿈이나 제어 문자가 있어 입력하지 않았습니다. 한 줄로 다시 입력하십시오.`,
  rolesTitle: '프로젝트 역할',
  roleLimit: '사용자를 추가할 때는 프로젝트 500개까지 개별 역할을 정할 수 있습니다.',
  roleLimitCheck:
    '‘정하지 않음’으로 바꾸면 ‘적용할 역할’에서 기본 역할이나 접근 불가 여부를 확인하십시오.',
  requestSize:
    '한 번에 보낼 수 있는 용량을 넘었습니다. 역할은 유지하고 임시 비밀번호를 더 짧게 정하십시오.',
  roleFormat:
    '계정을 추가하지 않았습니다. 설치 관리자에게 서버와 화면의 버전을 확인해 달라고 요청하십시오.',
  chooseRoles: (count: number) => `프로젝트별 역할 선택 · 프로젝트 ${n(count)}개`,
  rolesLead:
    '역할을 정하지 않으면 팀 전체에 열린 프로젝트에서는 기본 역할을 받습니다. 지정한 사람만 허용하는 프로젝트는 열 수 없습니다. 나중에 프로젝트 설정에서 역할을 바꿀 수 있습니다.',
  rolesNone:
    '이 서버에 프로젝트가 없습니다. 프로젝트를 만든 뒤 프로젝트 설정에서 역할을 정하십시오.',
  rolesLoading: '프로젝트 목록을 불러오는 중…',
  rolesFailed: '프로젝트 목록을 불러오지 못했습니다. 역할을 확인한 뒤 사용자를 추가하십시오.',
  noRoleSetup: '이 서버에서 프로젝트 역할을 설정할 수 없습니다. 설치 관리자에게 문의하십시오.',
  removed:
    '목록에서 사라진 프로젝트가 있습니다. 그 프로젝트의 선택을 해제한 뒤 남은 역할을 확인하십시오.',
  dropRemoved: '사라진 프로젝트 선택 해제',
  remaining: (kept: number, missing: number) =>
    `남은 프로젝트 ${n(kept)}개 · 사라진 프로젝트 ${n(missing)}개`,
  colProject: '프로젝트',
  colRole: '역할',
  colEffective: '적용할 역할',
  findProject: '역할을 정할 프로젝트 찾기',
  expandRoles: '역할 표 전체 펼치기',
  shrinkRoles: '역할 표 높이 줄이기',
  byNameOrId: '프로젝트 이름 또는 번호',
  clearSearch: '전체 프로젝트 보기',
  found: (count: number, total: number) =>
    count ? `전체 ${n(total)}개 중 ${n(count)}개 표시` : '일치하는 프로젝트가 없습니다.',
  outside: (count: number) => `검색 결과 밖에서 정한 역할 ${n(count)}개`,
  changesFirst: (count: number) =>
    `추가되거나 변경된 프로젝트 ${n(count)}개를 표 맨 위에 표시했습니다.`,
  lost: (count: number) => `목록에서 사라진 프로젝트 ${n(count)}개가 있습니다.`,
  individual: (role: string) => `개별 역할 · ${role}`,
  inherited: (role: string) => `기본 역할 · ${role}`,
  excluded: '접근 불가',
  roleCount: (role: string, count: number) => `${role} ${n(count)}개`,
  defaultCounts: (counts: string) => `기본 역할 · ${counts}`,
  guide: '역할별 권한 보기 (새 탭)',
  openProject: (project: string, id: string) =>
    `‘${project}’ 프로젝트 번호 ${id} · 프로젝트 접근 보기 (새 탭)`,
  changed: '변경됨',
  changedLead:
    '프로젝트 목록이나 접근 설정이 바뀌었습니다. 새 사용자를 추가하기 전에 적용할 역할을 다시 확인하십시오.',
  checked: '적용할 역할 확인 완료',
  unavailable:
    '프로젝트 접근 설정을 확인할 수 없어 사용자를 추가할 수 없습니다. 다시 시도한 뒤에도 확인할 수 없으면 설치 관리자에게 문의하십시오.',
  /** 역할을 정하지 않은 선택지: 팀 전체 접근이면 기본 역할, 지정한 사람만이면 열 수 없음 */
  keepDefault: '정하지 않음 (프로젝트 접근 설정을 따름)',
  roleAria: (project: string) => `‘${project}’ 역할`,
  chosen: (count: number) => (count ? `역할을 정한 프로젝트 ${n(count)}개` : ''),
  accessReceipt: (username: string, summary: string) =>
    summary ? `‘${username}’ 추가 시 확인한 권한 · ${summary}.` : `로그인 아이디 · ${username}`,
  done: (count: number) =>
    count
      ? `사용자를 추가하고 프로젝트 ${n(count)}개의 역할을 정했습니다. 비밀번호는 임시 비밀번호이며, 사용자가 처음 로그인할 때 새 비밀번호로 바꿉니다.`
      : '사용자를 추가했습니다. 비밀번호는 임시 비밀번호이며, 사용자가 처음 로그인할 때 새 비밀번호로 바꿉니다.',
  /** 역할을 저장하지 못하면 서버가 계정도 만들지 않는다 (역할 일부만 가진 계정은 생기지 않는다) */
  rolesNotSaved:
    '프로젝트 역할을 저장하지 못해 사용자를 추가하지 않았습니다. 잠시 뒤 다시 시도하십시오.',
  /** 계정이 없는 사람이 소유자로 기록된 프로젝트. 소유자에게는 개별 역할을 지정하지 않는다 (access.reserve_roles) */
  ownerRole: (project: string) =>
    `이 로그인 아이디가 ‘${project}’의 소유자로 기록되어 있어 사용자를 추가하지 않았습니다. 소유자에게는 개별 역할을 지정할 수 없습니다. 이 프로젝트의 역할을 정하지 않음으로 두고 다시 추가하십시오.`,
  unknownProject:
    '역할을 정한 프로젝트 가운데 지워졌거나 찾을 수 없는 프로젝트가 있어 사용자를 추가하지 않았습니다. 프로젝트 목록과 역할을 확인한 뒤 다시 추가하십시오.',
} as const;

/** 프로젝트 머리글의 설정 입구 */
export const projectHeader = {
  settingsAria: (project: string) => `‘${project}’ 프로젝트 설정`,
} as const;

/** 첫 로그인: 로그인에서 넘겨받은 임시 비밀번호로 바로 새 비밀번호를 정한다 */
export const firstLogin = {
  resume:
    '비밀번호를 계속 바꾸려면 로그인할 때 쓴 비밀번호를 임시 비밀번호 칸에 다시 입력하십시오.',
  carriedLead:
    '관리자가 정한 임시 비밀번호이거나 지금의 비밀번호 기준에 맞지 않는 비밀번호로 로그인했습니다. 본인만 아는 새 비밀번호를 정하십시오. 방금 입력한 비밀번호는 다시 입력하지 않아도 됩니다.',
  carriedNote: (username: string) =>
    `로그인 아이디 ${username} · 방금 입력한 비밀번호로 확인합니다.`,
  /** 넘겨받은 비밀번호가 맞지 않을 때(다른 곳에서 비밀번호가 바뀐 경우) 칸을 다시 보인다 */
  carriedRefused: '방금 입력한 비밀번호로 확인하지 못했습니다. 임시 비밀번호를 직접 입력하십시오.',
} as const;

/** 역할에 따라 줄인 오늘 화면 */
export const limitedHome = {
  noCreate:
    '이 계정은 검사자·라벨러·보기 전용 역할만 받아 프로젝트를 만들 수 없습니다. 새 프로젝트가 필요하면 담당자나 관리자에게 요청하십시오.',
  /** 단일 사용자 설치: 맡기 없이 바로 확인한다 */
  start: '확인 시작',
  startAria: (kind: string, project: string) =>
    `‘${project}’ ${kind.replace(/ 확인$/, '')} 확인 시작`,
} as const;

/** 내 계정: 로그인 방법, 비밀번호 없는 계정, 연결된 사내 계정 */
export const account = {
  logoutUnknown: (all: boolean) =>
    `${all ? '모든 기기' : '이 기기'}에서 로그아웃했는지 확인하지 못했습니다. 공용 기기에서는 화면을 잠그십시오.`,
  passwordUnknown: '비밀번호 변경 결과를 확인하지 못했습니다.',
  passwordCheck:
    '다른 기기의 로그인이 끝났는지 알 수 없습니다. 별도 브라우저에서 새 비밀번호로 로그인해 확인하십시오.',
  passwordCheckAfterSpace:
    '공간을 확보한 뒤 별도 브라우저에서 새 비밀번호로 로그인해 확인하십시오. 다른 기기의 로그인이 끝났는지 알 수 없습니다.',
  passwordOver: (names: string[]) =>
    `‘${names.join('’, ‘')}’ 칸에는 ${names.length > 1 ? '각각 ' : ''}1,024자까지 입력할 수 있습니다.`,
  passwordSize: '한 번에 보낼 수 있는 용량을 넘었습니다. 새 비밀번호를 더 짧게 정하십시오.',
  trySignOut: '서버 연결과 로그인 상태를 확인한 뒤 다시 로그아웃하십시오.',
  signOutWhenReady: '공간을 확보한 뒤 다시 로그아웃하십시오.',
  loggedOutInput: '종료 요청 전에 입력한 비밀번호는 지웠습니다.',
  signingOut: '로그아웃하는 중입니다.',
  signingOutEverywhere: '모든 기기에서 로그아웃하는 중입니다.',
  unlinking: '사내 계정 연결을 해제하는 중입니다.',
  checkSession: '로그인 상태 확인',
  sessionSpace:
    '서버 저장 공간이 부족해 로그인 상태를 확인하지 못했습니다. 서버 관리자에게 공간 확보를 요청한 뒤 다시 시도하십시오.',
  sessionUnknown: '로그인 상태를 확인하지 못했습니다. 연결을 확인하고 다시 시도하십시오.',
  expires: (minutes: number, hours: number) =>
    `로그인 최대 시간(${hours}시간)이 ${minutes}분 뒤 끝납니다.`,
  methodsTitle: '로그인 방법',
  username: '로그인 아이디',
  passwordRow: '비밀번호',
  passwordOn: '사용',
  passwordOff: '없음',
  ssoRow: (name: string) => name,
  ssoLinked: (identity: string | null | undefined) =>
    identity ? `연결됨 · ${identity}` : '연결됨',
  ssoNotLinked: '연결 안 됨',
  pending: '관리자가 승인한 뒤에 사내 계정으로 로그인할 수 있습니다.',
  ssoLinkHint: (name: string) =>
    `계정 메뉴의 ‘${name} 연결’에서 연결합니다. 연결할 때 이 계정의 비밀번호와 ${name} 로그인을 다시 확인합니다.`,
  noPasswordTitle: '이 계정에는 비밀번호가 없습니다',
  detached:
    '사내 계정을 사용할 수 없어 다시 로그인할 방법이 없습니다. 작업을 저장하고 관리자에게 임시 비밀번호를 요청하십시오.',
  noPasswordBody: (name: string) =>
    `${name}${particle(name, '으로/로')} 처음 로그인해 만든 계정이라 비밀번호가 없고, 바꿀 비밀번호도 없습니다. 로그인은 ${name}${particle(name, '으로/로')} 합니다.`,
  noPasswordAsk:
    '비밀번호로도 로그인해야 하면 관리자에게 임시 비밀번호를 요청하십시오. 임시 비밀번호로 처음 로그인할 때 본인만 아는 비밀번호로 바꿉니다.',
  home: '오늘로',
  passwordNotSet:
    '이 계정에는 비밀번호가 없습니다. 비밀번호 로그인이 필요하면 관리자에게 임시 비밀번호를 요청하십시오.',
} as const;

/** 사용자 관리의 사내 계정 칸과 관리자 연결 해제 */
export const userList = {
  loading: '사용자 목록을 불러오는 중입니다.',
  failed: '사용자 목록을 불러오지 못했습니다. 다시 불러온 뒤 계정 상태를 확인하십시오.',
  search: '사용자 찾기',
  filter: '표시 이름 또는 로그인 아이디',
  empty: '검색 조건에 맞는 사용자가 없습니다.',
  count: (all: number, shown: number) => `전체 ${n(all)}명 중 ${n(shown)}명 표시`,
  reload: '목록 새로 고침',
  changeSpace:
    '서버 저장 공간이 부족해 계정 변경 결과를 확인할 수 없습니다. 직접 정리할 수 없으면 설치 관리자에게 공간 확보를 요청하십시오. 공간을 확보한 뒤 ‘목록 새로 고침’으로 계정 상태를 확인하십시오.',
  serverAction: '서버 자동 처리',
  browsers: 'Microsoft Edge 또는 Google Chrome에서 사용하십시오.',
  identityFailed: '로그인한 계정을 확인할 수 없어 변경 요청을 보내지 않았으니 다시 시도하십시오.',
  unknown: '계정 변경 결과를 확인하지 못했습니다. ‘목록 새로 고침’으로 계정 상태를 확인하십시오.',
  target: (name: string) => `대상은 ‘${name}’ 계정입니다.`,
  resetTitle: '본인 계정의 비밀번호를 재설정하시겠습니까?',
  resetOwn: (username: string, local: boolean) =>
    `‘${username}’ 계정은 이 브라우저를 포함해 모든 기기에서 로그아웃됩니다. 저장하지 않은 작업은 사라질 수 있습니다. 새 비밀번호로 다시 로그인해야 합니다.${local ? ' 이 브라우저에서 계속 작업하려면 취소하고 계정 메뉴의 ‘비밀번호 변경’을 이용하십시오.' : ''}`,
  resetDone:
    '비밀번호를 재설정했습니다. 모든 기기에서 로그아웃되었습니다. 새 비밀번호로 다시 로그인하십시오.',
  alreadyDetached: '연결된 사내 계정이 없습니다. ‘목록 새로 고침’으로 로그인 방식을 확인하십시오.',
  review: {
    create: '다시 추가하기 전에 사용자 목록과 프로젝트별 접근 권한을 확인하십시오.',
    rename:
      '‘사용자’에 표시된 이름을 확인하십시오. ‘관리’의 입력란에는 저장하지 않은 이름이 남을 수 있습니다.',
    access: '‘상태’에서 사용 중지나 승인 여부를 확인하십시오.',
    unlink: '‘로그인 방식’에서 사내 계정 연결 여부를 확인하십시오.',
    reset:
      '기존 로그인 종료 여부와 새 비밀번호는 목록에서 확인할 수 없습니다. 사용자를 확인한 뒤 새 임시 비밀번호를 정해 전달하십시오.',
    selfReset:
      '다른 기기의 로그인이 끝났는지 알 수 없습니다. 별도 브라우저에서 새 비밀번호로 로그인해 확인하십시오.',
  },
  refreshed: (name: string) =>
    `사용자 목록만 다시 읽었습니다. 변경을 다시 요청하지 않았습니다. ‘사용자 찾기’에서 ‘${name}’ 계정의 ‘사용자’와 ‘상태’를 확인하십시오.`,
  clearDraft: '입력과 역할 선택 지우기',
  registered:
    '목록에 같은 로그인 아이디가 있습니다. 이 계정의 사용자와 프로젝트별 역할을 확인한 뒤 입력과 역할 선택을 지우십시오.',
  draft: '입력과 역할 선택이 남아 있습니다. 다른 사용자를 추가하기 전에 지우십시오.',
  saving: '변경 사항을 저장하는 중입니다.',
  refreshing: '사용자 목록을 다시 읽는 중입니다.',
};
export const ssoAdmin = {
  title: '사내 계정 로그인',
  help: '설정과 계정 연결 방법',
  provider: (name: string) => `로그인 화면의 표시 이름 ‘${name}’`,
  link: '기존 계정에 연결한 사람만 로그인할 수 있습니다.',
  approve: '처음 신청한 사람은 관리자가 승인한 뒤 로그인할 수 있습니다.',
  inactive: '이 서버에는 사내 계정 로그인이 설정되어 있지 않습니다.',
  loadFailed: '로그인 방법을 불러오지 못했습니다. 사내 계정으로 로그인하려면 다시 시도하십시오.',
  settingsUnknown: '설정 상태를 확인할 수 없습니다. 설치 관리자에게 문의하십시오.',
  identity: (identity: string) => `연결: ${identity}`,
  identityUnknown: '연결된 사내 계정 (이름은 다음 로그인 때 표시)',
  none: '로그인 방법 없음',
  resetRequired: '임시 비밀번호 필요',
  enabled: '사용 허용',
  pending: '사내 계정 승인 대기',
  enabledNote:
    '‘사용 허용’과 ‘사내 계정 승인 대기’가 함께 표시된 계정에서는 승인을 마칠 때까지 사내 계정으로 로그인할 수 없습니다. 비밀번호가 있으면 계속 사용할 수 있습니다. 신청자를 확인한 뒤 ‘승인’을 누르십시오. 계정의 모든 로그인을 종료하고 막으려면 ‘사용 중지’를 누르십시오.',
  confirmTitle: (name: string, user: string) => `${user}의 ${name} 연결을 해제하시겠습니까?`,
  confirmBody: (name: string, identity: string | null | undefined) =>
    `해제하면 ${identity ? `연결된 ${name} ‘${identity}’` : `연결된 ${name}`}${particle(name, '으로/로')} 이 계정에 로그인할 수 없습니다. 그 사내 계정으로 다시 로그인하면 연결되지 않은 계정으로 처리됩니다.`,
  confirmBodyNoPassword:
    '이 계정에는 비밀번호가 없습니다. 해제하면 이 사람은 로그인할 방법이 없으므로, 먼저 임시 비밀번호를 정하거나 해제 뒤에 정하십시오.',
  confirm: '연결 해제',
  keep: '취소',
} as const;

/** 사내 계정 로그인에서 돌아온 이유 중 이번에 더한 것 */
export const ssoErrors: Record<string, string> = {
  sso_reauthentication_required:
    '사내 계정을 연결하려면 사내 계정 로그인 화면에서 아이디와 비밀번호를 다시 입력해야 합니다. 다시 시도하십시오. 같은 안내가 반복되면 관리자에게 사내 계정 서버의 재인증 설정을 확인하도록 요청하십시오.',
};
