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
    /** 라인 연동을 제공하지 않는 버전에서 같은 묶음의 이름 */
    inspection: '검사와 통보',
    people: '사용자',
    assistant: '도우미',
  },
  storage: '저장 공간',
  folders: {
    nav: '서버 폴더',
    lead: '폴더 검사와 실시간 검사가 읽는 서버 폴더입니다. 등록한 폴더는 모든 프로젝트의 검사 화면에서 이름으로 고릅니다. 등록을 해제해도 실제 폴더와 파일은 그대로 남습니다.',
    readOnly:
      '서버 폴더와 허용 경로는 관리자 계정으로 로그인해야 바꿀 수 있습니다. 지금은 목록만 확인할 수 있습니다. 계정이 없는 서버에서는 설치 설정(MODU_INSPECTION_ROOTS, MODU_INSPECTION_FOLDERS)으로 정한 폴더만 사용합니다.',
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
    emptyReadOnly: '등록한 폴더가 없습니다.',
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
    /** 상태 칸의 표시. 누르면 까닭이 열린다 */
    check: '확인 필요',
    checkAria: (name: string) => `'${name}' 확인 필요, 까닭 보기`,
    issue: (kind: string, text: string) => `${kind}: ${text}`,
    kindInput: '입력',
    kindOutput: '판정별 복사',
    rename: '이름 변경',
    renameAria: (name: string) => `'${name}' 이름 변경`,
    renameInput: (name: string | null) => (name ? `'${name}'의 새 이름` : undefined),
    save: '저장',
    cancel: '취소',
    /** 이전 버전에서 등록했거나 확인 파일이 없어진 판정별 복사 폴더를 관리자가 확인한다 */
    confirm: '복사 폴더 확인',
    confirmAria: (name: string) => `'${name}' 복사 폴더 확인`,
    confirmTitle: '이 경로에 연결된 폴더가 등록한 판정별 복사 폴더입니까?',
    confirmBody:
      '먼저 공유 폴더가 연결되어 있는지 확인하고, 폴더에 지금까지 복사한 사본이 있는지 보십시오. 연결되지 않은 공유 폴더의 자리에는 빈 폴더가 보일 수 있습니다. 확인하면 서버가 이 폴더에 확인 파일을 넣고, 그동안 미뤄 둔 사본을 넣기 시작합니다.',
    confirmYes: '등록한 폴더가 맞음',
    confirmed: (name: string | null) =>
      name ? `'${name}'의 복사 폴더를 확인했습니다.` : '선택한 복사 폴더를 확인했습니다.',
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
    /** 합격을 거둔 사진의 사본이 합격 폴더에 남아 있을 수 있어 해제를 거절했을 때 */
    withdrawn: {
      title: (name: string | null, count: number) =>
        `${name ? `'${name}' 등록을` : '등록을'} 해제하지 않았습니다. 합격을 거둔 사진 ${count.toLocaleString('ko-KR')}장의 사본이 합격 폴더에 남아 있을 수 있습니다.`,
      changed: '합격 폴더에 남은 사본의 목록이 바뀌었습니다. 아래 목록을 다시 확인하십시오.',
      cleared: '합격 폴더에 남은 사본이 더는 없습니다. 비밀번호 없이 등록을 해제할 수 있습니다.',
      why: '다음 공정은 합격 폴더의 파일을 양품으로 읽습니다. 등록을 해제하면 서버가 이 사본을 재검 폴더로 옮길 수 없습니다. 폴더 연결을 복구하면 서버가 1분마다 다시 옮기므로 먼저 연결을 확인하십시오.',
      list: '합격 폴더에 남은 사본',
      project: '프로젝트',
      inspection: '검사와 사진',
      file: '합격 폴더의 파일',
      at: '합격을 거둔 시각',
      override:
        '연결을 복구할 수 없으면 위 파일을 모두 직접 꺼내거나 확인한 뒤 처리 내용을 적고 해제하십시오. 처리 내용과 위 목록은 감사 기록에 남습니다. 해제한 뒤에도 각 프로젝트의 운영 현황에는 담당자가 사본을 꺼냈다고 기록할 때까지 알림이 남습니다.',
      statement: '남은 사본을 처리한 내용',
      statementHint: '누가 어떤 방법으로 사본을 꺼내거나 확인했는지 입력하십시오.',
      password: '본인 확인 비밀번호',
      submit: '처리 내용을 기록하고 등록 해제',
      submitting: '등록을 해제하는 중…',
      close: '닫기',
    },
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
    outsideAllowed: '허용하지 않은 경로입니다. 아래 ‘경로 추가’에서 먼저 허용하십시오.',
  },
  /** 관리 → 서버 폴더: 서버가 읽을 수 있는 경로(허용 경로). 다시 시작하지 않고 바로 적용된다. */
  allowed: {
    title: '등록할 수 있는 경로',
    lead: '폴더 등록, 폴더 검사, 서버 폴더에서 가져오기가 읽을 수 있는 서버 경로입니다. 추가하거나 해제하면 서버를 다시 시작하지 않고 다음 요청부터 적용되며, 실행 중인 검사는 멈추지 않습니다.',
    /** 업그레이드·복원·복사 뒤에 허용 경로를 그대로 두었는지 서버가 마지막으로 확인한 결과 */
    review: (
      result: 'kept' | 'moved' | 'copied' | 'unrecorded',
      when: string,
      kept: number,
      waiting: number,
    ) =>
      `${when} 확인 · 허용 유지 ${kept.toLocaleString('ko-KR')}개, 승인 대기 ${waiting.toLocaleString('ko-KR')}개. ${
        {
          kept: '이 데이터 폴더에서 허용한 경로이므로 업그레이드한 뒤에도 그대로 사용합니다.',
          moved: '백업에서 복원했거나 위치가 바뀐 데이터여서 허용 경로를 승인 대기로 바꿨습니다.',
          copied: '허용 경로를 승인한 데이터 폴더가 아니어서 승인 대기로 바꿨습니다.',
          unrecorded:
            '이전 버전이 허용 경로를 승인한 데이터 폴더를 기록하지 않아 승인 대기로 바꿨습니다.',
        }[result]
      }`,
    reviewWaiting:
      '승인 대기 경로는 등록과 검사에 쓸 수 없습니다. 경로를 확인하고 다시 승인하십시오.',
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
    emptyReadOnly: '등록할 수 있는 경로가 없습니다.',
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
      '이 경로 안의 폴더는 더 등록하거나 검사할 수 없습니다. 서버의 실제 폴더와 파일은 지우지 않습니다. 이 경로를 쓰는 등록 폴더나 실행 중인 검사가 있으면 서버가 거절하고 목록을 보여 줍니다.',
    removeKeep: '취소',
    removeYes: '허용 해제',
    removed: (path: string) => `'${path}' 경로의 허용을 해제했습니다.`,
    inUseTitle: '이 경로를 쓰는 곳이 있어 허용을 해제하지 않았습니다.',
    inUseFolders: '등록 폴더',
    inUseRuns: '대기 중이거나 실행 중인 작업',
    inUseRun: (run: {
      project: string;
      watch: boolean;
      importing?: boolean;
      copying?: boolean;
      folders: string[];
    }) =>
      `${run.project && `프로젝트 '${run.project}' · `}${run.importing ? '이름표 가져오기' : run.copying ? '검사 사본 처리' : run.watch ? '실시간 검사' : '폴더 검사'} (${run.folders.join(', ')})`,
    inUseNext: '검사와 가져오기가 끝나면 위 목록의 등록 폴더를 해제한 뒤 다시 시도하십시오.',
  },
  users: '사용자 관리',
  assistant: '도우미 설정',
};
