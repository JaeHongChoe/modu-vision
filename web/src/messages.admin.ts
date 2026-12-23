import { particle } from './domain/josa';
function folderRename(name: string, copy: boolean) {
  const to = particle(name.normalize('NFC'), '으로/로');
  if (to === '로' || to === '으로')
    return copy
      ? `판정별 복사 폴더 표시 이름을 '${name}'${to} 바꿨습니다.`
      : `이름을 '${name}'${to} 바꿨습니다.`;
  return copy ? `판정별 복사 폴더의 새 표시 이름은 '${name}'입니다.` : `새 이름은 '${name}'입니다.`;
}

export const admin = {
  title: '관리',
  eyebrow: '관리자',
  nav: '관리 구역',
  forbiddenTitle: '관리자만 볼 수 있는 화면입니다',
  forbidden:
    '이 화면은 관리자 계정으로만 열 수 있습니다. 필요한 설정이 있으면 관리자에게 요청하십시오.',
  home: '오늘로',
  link: '관리',
  groups: {
    server: '서버',
    line: '생산 라인',
    people: '사용자',
    assistant: '도우미',
  },
  storage: '저장 공간',
  folders: {
    nav: '서버 폴더',
    lead: '폴더 검사와 실시간 검사가 읽는 서버 폴더입니다. 등록한 폴더는 모든 프로젝트의 검사 화면에서 이름으로 고릅니다. 등록을 해제해도 실제 폴더와 파일은 그대로 남습니다.',
    roots: '등록할 수 있는 경로',
    listTitle: '등록한 폴더',
    jumpToForm: '폴더 등록으로 이동',
    jumpToList: '등록 목록으로 돌아가기',
    search: '등록 폴더 찾기',
    searchHint: '이름, 표시 이름 또는 경로',
    showAll: '전체 보기',
    noMatches: '검색 조건에 맞는 폴더가 없습니다.',
    total: (total: number) => `전체 ${total}개`,
    found: (found: number) => `검색 결과 ${found}개`,
    problems: (count: number) => `확인 필요 ${count}개`,
    shownProblems: (count: number) => `검색 결과 안에 확인 필요 ${count}개`,
    hiddenProblems: (count: number) => `검색 결과 밖에 확인 필요 ${count}개`,
    removeTarget: (name: string) => `'${name}' 등록 해제`,
    empty: '등록한 폴더가 없습니다. 폴더를 추가하려면 아래에 이름과 경로를 입력하십시오.',
    unconfigured: '등록한 폴더가 없습니다. 먼저 서버에서 등록할 수 있는 경로를 지정하십시오.',
    loading: '등록 폴더를 읽는 중입니다.',
    failed: '서버 폴더 목록을 읽지 못했습니다.',
    listChanged: '읽는 동안 서버 폴더 등록이 바뀌었습니다. 목록을 다시 확인하십시오.',
    accepted: '서버에서 요청을 처리했습니다.',
    mismatch: '요청한 내용이 현재 등록 목록과 다릅니다. 이름과 경로를 다시 확인하십시오.',
    previousName: (name: string) => `요청한 등록 이름 · ${name}`,
    previousCopy: (name: string) => `요청한 표시 이름 · ${name}`,
    previousInput: '요청한 입력 폴더',
    previousOutput: '요청한 판정별 복사 폴더',
    currentCopy: (name: string) => `현재 표시 이름 · ${name}`,
    currentName: (name: string) => `현재 등록 이름 · ${name}`,
    sameName: '해제한 폴더와 같은 이름의 다른 등록이 있습니다.',
    replaced: '같은 이름의 다른 등록이 있습니다.',
    sameCopy: '같은 표시 이름을 쓰는 다른 판정별 복사 폴더가 있습니다.',
    checkPath: '사용하기 전에 경로를 확인하십시오.',
    checkEach: '여러 등록의 경로를 각각 확인하십시오.',
    missing:
      '요청한 내용이 현재 등록 목록과 다릅니다. 이 폴더를 다시 등록하기 전에 다른 관리자가 등록을 해제했는지 확인하십시오.',
    seeFolder: '목록에서 확인',
    refresh: '상태 새로 고침',
    refreshing: '다시 읽는 중…',
    reload: '목록 다시 읽기',
    changed: '다른 곳에서 서버 폴더 등록을 바꿨습니다. 목록을 다시 확인하십시오.',
    unknown:
      '요청이 처리되었는지 확인하지 못했습니다. 다시 요청하기 전에 등록 목록을 확인하십시오.',
    editLost: '목록을 다시 읽으면 입력한 이름이 저장된 이름으로 바뀝니다.',
    unverified: '상태 미확인',
    invalidName: '이름에는 빗금(/), 역빗금(\\), 제어 문자를 쓸 수 없습니다.',
    unsafeName:
      '이름에는 연속 공백이나 보이지 않는 문자를 쓸 수 없습니다. 공백은 한 칸만 넣으십시오.',
    nameLength: '등록 이름과 판정별 복사 폴더 표시 이름은 각각 120자까지 입력할 수 있습니다.',
    missingName: '이름 확인 필요',
    duplicateName: '같은 이름의 등록 폴더가 있습니다. 다른 이름을 입력하십시오.',
    duplicateDestination: '같은 이름의 판정별 복사 폴더가 있습니다. 다른 표시 이름을 입력하십시오.',
    newName: '새 이름',
    actions: '작업',
    colName: '이름',
    colInput: '입력 폴더',
    colOutput: '판정별 복사 폴더',
    colState: '상태',
    none: '없음',
    ok: '사용 가능',
    issue: (kind: string, text: string) => `${kind}: ${text}`,
    kindInput: '입력',
    kindOutput: '판정별 복사',
    rename: '이름 변경',
    renameAria: (name: string) => `'${name}' 이름 변경`,
    renameInput: (name: string | null) => (name ? `'${name}'의 새 이름` : undefined),
    save: '저장',
    cancel: '취소',
    remove: '등록 해제',
    removeAria: (name: string) => `'${name}' 등록 해제`,
    removeTitle: (name: string | null) =>
      name ? `'${name}' 등록을 해제하시겠습니까?` : '이 폴더의 등록을 해제하시겠습니까?',
    removeBody:
      '검사 화면에서 이 폴더를 더 고를 수 없습니다. 서버의 실제 폴더와 파일은 지우지 않습니다. 실시간 검사가 이 폴더를 쓰는 중이면 서버가 거절합니다.',
    removeKeep: '취소',
    removeYes: '등록 해제',
    removed: (name: string | null) =>
      name ? `'${name}' 등록을 해제했습니다.` : '선택한 폴더의 등록을 해제했습니다.',
    copyRenamed: (name: string) => folderRename(name, true),
    copyReset: (name: string) =>
      `판정별 복사 폴더의 기본 표시 이름 '${name}'${particle(name, '을/를')} 다시 사용합니다.`,
    bothRenamed: '등록 이름과 판정별 복사 폴더 표시 이름을 바꿨습니다.',
    unchanged: '변경한 이름이 없습니다.',
    renamed: (name: string) => folderRename(name, false),
    addTitle: '폴더 등록',
    addLead:
      '서버에 이미 있는 폴더의 절대 경로를 입력합니다. 서버에서 입력 폴더의 읽기 권한과 판정별 복사 폴더의 읽기·쓰기 권한을 확인한 뒤 등록합니다.',
    name: '이름',
    namePlaceholder: '예: 2라인 입고',
    input: '입력 폴더 경로',
    inputPlaceholder: '허용한 경로 안에 있는 폴더의 절대 경로',
    pathSpace:
      '경로 앞뒤의 공백을 확인하십시오. 폴더 이름이 공백으로 끝나면 마지막 공백 뒤에 /를 붙이십시오.',
    pathLine: '경로는 제어 문자 없이 한 줄로 입력하십시오.',
    pathLength: '경로는 4,096자까지 입력할 수 있습니다.',
    output: '판정별 복사 폴더 경로 (선택)',
    outputName: '판정별 복사 폴더 표시 이름 (선택)',
    outputHint: '검사가 끝난 사진을 판정별로 복사할 폴더입니다. 입력 폴더와 겹치면 안 됩니다.',
    add: '등록',
    adding: '등록하는 중…',
    added: (name: string) => {
      const object = particle(name.normalize('NFC'), '을/를');
      return `'${name}'${object === '을' || object === '를' ? object : ' 폴더를'} 등록했습니다.`;
    },
    failedAction: '요청을 처리하지 못했습니다.',
  },
  /** 관리 → 서버 폴더: 서버가 읽을 수 있는 경로(허용 경로). 다시 시작하지 않고 바로 적용된다. */
  allowed: {
    title: '등록할 수 있는 경로',
    lead: '폴더 등록, 폴더 검사, 서버 폴더에서 가져오기가 읽을 수 있는 서버 경로입니다. 추가하거나 해제하면 서버를 다시 시작하지 않고 다음 요청부터 적용되며, 실행 중인 검사는 멈추지 않습니다.',
    colPath: '경로',
    colSource: '구분',
    colState: '상태',
    actions: '작업',
    pending: '승인 대기',
    approve: '다시 승인',
    fixed: '설치 설정',
    fixedNote:
      '설치 설정(MODU_INSPECTION_ROOTS)으로 정한 경로입니다. 이 화면에서 해제할 수 없습니다.',
    fixedAction: '해제할 수 없음',
    added: (who: string, when: string) => `${who} · ${when}`,
    /** 계정이 없는 설치나 서버의 자동화 토큰으로 추가한 경로 */
    byServer: '로그인 없는 관리',
    ok: '읽기·쓰기 가능',
    readOnly: '읽기만 가능',
    readOnlyNote:
      '입력 폴더로만 쓸 수 있습니다. 판정별 복사 폴더로 쓰려면 서비스 계정에 쓰기 권한을 주고, 상시 서비스이면 쓰기 허용 경로(ReadWritePaths)에 추가한 뒤 서비스를 다시 시작하십시오.',
    unverified: '상태 미확인',
    empty: '등록할 수 있는 경로가 없습니다. 아래에 서버 폴더의 절대 경로를 추가하십시오.',
    addTitle: '경로 추가',
    addLead:
      '서버에 이미 있는 폴더의 절대 경로를 입력합니다. 심볼릭 링크는 실제 경로로 바꿔 저장하고, 사용할 때마다 다시 확인합니다. 운영체제 폴더, 제품의 데이터 폴더와 설치 폴더, 이미 허용한 경로와 겹치는 경로는 허용하지 않습니다.',
    path: '허용할 폴더 경로',
    pathPlaceholder: '예: /srv/vision/line2',
    password: '본인 확인 비밀번호',
    passwordHint:
      '서버 파일에 접근하는 범위를 넓히므로 로그인한 계정의 비밀번호를 다시 입력합니다.',
    add: '경로 추가',
    adding: '추가하는 중…',
    addedNotice: (path: string, writable: boolean) =>
      `'${path}' 경로를 추가했습니다. ${writable ? '이제 이 경로 안의 폴더를 등록할 수 있습니다.' : '이제 이 경로 안의 폴더를 입력 폴더로 등록할 수 있습니다. 쓰기 권한이 없어 판정별 복사 폴더로는 쓸 수 없습니다.'}`,
    resolved: (entered: string, path: string) =>
      `입력한 '${entered}'는 심볼릭 링크를 거치므로 실제 경로 '${path}'로 저장했습니다.`,
    remove: '허용 해제',
    removeAria: (path: string) => `'${path}' 허용 해제`,
    removeTitle: '이 경로의 허용을 해제하시겠습니까?',
    removeBody:
      '이 경로 안의 폴더는 더 등록하거나 검사할 수 없습니다. 서버의 실제 폴더와 파일은 지우지 않습니다. 이 경로를 쓰는 등록 폴더나 실행 중인 검사가 있으면 서버가 요청을 거절하고 목록을 표시합니다.',
    removeKeep: '취소',
    removeYes: '허용 해제',
    removed: (path: string) => `'${path}' 경로의 허용을 해제했습니다.`,
    inUseTitle: '이 경로를 쓰는 곳이 있어 허용을 해제하지 않았습니다.',
    inUseFolders: '등록 폴더',
    inUseRuns: '대기 중이거나 실행 중인 작업',
    inUseRun: (project: string, watch: boolean, folders: string, importing?: boolean) =>
      `프로젝트 '${project}' · ${importing ? '이름표 가져오기' : watch ? '실시간 검사' : '폴더 검사'} (${folders})`,
    inUseNext: '검사와 가져오기가 끝나면 위 목록의 등록 폴더를 해제한 뒤 다시 시도하십시오.',
  },
  users: '사용자 관리',
  assistant: '도우미 설정',
};
