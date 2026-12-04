/** 생산 라인: 실시간 검사(폴더 감시), API 키, 결정 기록과 통보. 어조는 합니다체. */

type Err = string | ((server: string, details?: Record<string, unknown>) => string);

/**
 * 통보 주소를 저장하거나 보낼 때 서버가 거절한 이유. 서버는 네 가지를 문장으로 구별해 준다
 * (형식, 서버 자신·금지 대역, 사내망 주소, 이름을 찾지 못함). 허용 목록은 설치 관리자가 서버 설정에서 관리한다.
 */
export const webhookRefusal = {
  format:
    'HTTPS 주소여야 하고, 주소에 사용자 이름이나 암호를 넣을 수 없습니다. 주소를 확인하십시오.',
  allowlist:
    '사내망(공인 주소가 아닌) 주소라서 보낼 수 없습니다. 이 서버를 설치한 관리자가 이 수신 주소를 서버의 통보 허용 목록에 등록하고 서비스를 다시 시작해야 합니다. 등록을 요청한 뒤 다시 저장하십시오. 등록 방법은 배포 안내의 "통보 수신처 허용"에 있습니다.',
  forbidden:
    '이 서버 자신(127.0.0.1·localhost 등)이거나 통보를 보낼 수 없는 주소 대역입니다. 허용 목록에 등록해도 쓸 수 없으므로 다른 컴퓨터의 수신 주소를 입력하십시오.',
  unresolved:
    '수신 주소의 이름을 찾지 못했거나 연결할 주소를 확인할 수 없습니다. 주소의 철자와 서버의 이름 조회(DNS)를 확인하십시오.',
  /** 서버가 새 이유를 보내면 그대로 보여 준다 */
  other: (server: string) => `서버가 이 주소를 받지 않았습니다. 이유: ${server}`,
  /** 거절된 주소를 알려 주는 머리 문장 */
  head: (url: string) => `${url} 을(를) 저장하지 못했습니다.`,
};

export const lineErrors: Record<string, Err> = {
  not_watching: '폴더 감시 중인 검사가 아닙니다.',
  overlapping_folders: '입력 폴더와 결과를 복사할 폴더가 겹칩니다. 서로 다른 폴더를 고르십시오.',
  // 서버는 저장할 때 수신 주소의 실제 접속 대역을 확인한다 (security-review.md "웹훅의 내부망 접근")
  invalid_url: (server: string) =>
    server.includes('허용 목록')
      ? webhookRefusal.allowlist
      : server.includes('통보 금지') || server.includes('서버 자체')
        ? webhookRefusal.forbidden
        : server.includes('확인할 수 없')
          ? webhookRefusal.unresolved
          : server.includes('HTTPS') || server === ''
            ? webhookRefusal.format
            : webhookRefusal.other(server),
  // 서버가 거절 사유를 code로 구별해 준다 (api-v2.md 12-4.9). 형식 오류는 위의 invalid_url.
  destination_not_allowed: webhookRefusal.allowlist,
  destination_forbidden: webhookRefusal.forbidden,
  destination_unresolved: webhookRefusal.unresolved,
  invalid_range: '시작과 끝 시각을 확인하십시오.',
  needs_review:
    '재검토가 필요한 사진이 있어 복사할 수 없습니다. 해당 사진을 한 장씩 다시 판정한 뒤 복사하십시오.',
  evidence_changed:
    '이 영역의 판정 근거가 그 사이에 바뀌었습니다. 최신 상태를 다시 불러왔으니 확인한 뒤 다시 시도하십시오.',
  gpu_inventory_unavailable:
    '서버가 GPU 사용 상태를 읽지 못했습니다. 잠시 뒤 다시 시도하고, 계속되면 관리자에게 알려 주십시오.',
  invalid_gpu_indices: 'GPU 번호를 확인하십시오. 같은 번호를 두 번 고를 수 없습니다.',
  invalid_cursor: '다음 쪽을 열 수 없습니다. 처음부터 다시 조회하십시오.',
};

export const gpu = {
  nav: 'GPU',
  title: '서버 GPU',
  lead: '서버 장비의 GPU와 지금의 사용 상태입니다. 학습은 이 서버 프로그램이 볼 수 있는 장치만 쓰고, 한 건이 GPU 한 장을 씁니다. 빈 장치와 메모리가 있을 때 시작합니다. 5초마다 새로 읽습니다.',
  hiddenAll:
    '이 서버 프로그램에는 GPU가 한 장도 보이지 않습니다. 학습은 CPU로 진행하며, 아래 장치는 서버 장비의 현황일 뿐 학습에 쓰이지 않습니다. GPU 학습이 필요하면 설치 관리자에게 서버 프로그램이 볼 수 있는 GPU를 열어 달라고 요청하십시오.',
  hiddenOne: '이 서버 프로그램에는 보이지 않아 쓸 수 없음',
  loading: 'GPU 상태를 읽는 중입니다.',
  failed: 'GPU 상태를 읽지 못했습니다.',
  none: '서버가 보고한 GPU가 없습니다. 이 서버는 CPU로 학습하거나 GPU 상태 도구가 없습니다.',
  device: (index: number) => `GPU ${index}`,
  logical: (i: number | null) =>
    i === null ? '이 서버 프로세스에는 보이지 않음' : `서버 프로세스의 CUDA 번호 ${i}`,
  memory: '메모리',
  memoryLine: (used: string, total: string, free: string) =>
    `사용 ${used} / 전체 ${total} · 남음 ${free}`,
  heldBy: '쓰고 있는 학습',
  heldNone: '제품의 학습은 쓰지 않음',
  external:
    '제품 밖의 프로세스가 이 GPU를 쓰고 있습니다. 남은 메모리가 그만큼 줄어 학습이 대기할 수 있습니다.',
  allowed: '학습에 사용',
  allowedButHidden: '학습에 쓸 수 없음',
  notAllowed: '학습에서 제외',
  settingsTitle: '관리자 설정',
  settingsLead: '바꾸면 다음에 접수하는 학습부터 적용됩니다. 진행 중인 학습은 그대로 돕니다.',
  allDevices: '보이는 GPU를 모두 사용',
  pickDevices: '고른 GPU만 사용',
  noneSelected:
    '고른 GPU가 없으면 GPU 학습을 접수하지 않습니다. 학습은 GPU가 열릴 때까지 대기합니다.',
  maxJobs: '동시에 돌 학습 수',
  maxJobsHint: '1 ~ 64. 장치마다 학습은 한 건이므로 GPU 수보다 크게 정해도 GPU 수가 상한입니다.',
  maxFromGpus: (n: number) => `정하지 않으면 이 서버의 GPU 수(${n})가 기본값입니다.`,
  invalidMax: '1 이상 64 이하의 정수를 입력하십시오.',
  save: '저장',
  saving: '저장하는 중…',
  saved: '저장했습니다. 다음 학습 접수부터 적용됩니다.',
  saveFailed: '저장하지 못했습니다.',
  rules: '대기 이유',
  waitRules: [
    ['모든 GPU 사용 중', '허용된 장치가 모두 다른 학습을 하고 있습니다.'],
    ['GPU 메모리 부족', '학습에 필요한 메모리만큼 남은 장치가 없습니다.'],
    ['동시 학습 수 제한', '위의 동시 학습 수에 이르렀습니다.'],
    ['GPU 상태 읽기 실패', '서버가 장치 상태를 읽지 못해 접수를 멈췄습니다.'],
  ] as [string, string][],
  queueTitle: '서버의 학습 대기열',
  queueLead:
    '모든 프로젝트에서 접수한 작업 중 실행 중이거나 대기 중인 것입니다. 순번은 우선순위와 지금 점유 상황에 따른 조회 시점의 순서이며 바뀔 수 있습니다. 5초마다 새로 읽습니다.',
  queueLoading: '대기열을 읽는 중입니다.',
  queueFailed: '대기열을 읽지 못했습니다.',
  queueEmpty: '지금 실행 중이거나 대기 중인 작업이 없습니다.',
  queueColPosition: '순번',
  queueColProject: '프로젝트',
  queueColKind: '작업',
  queueColState: '상태',
  queueColGpu: 'GPU',
  queueColReason: '대기 이유',
  queueKind: {
    training: '학습',
    search: '후보 탐색',
    prelabel: '사전 박스',
    import: '가져오기',
  } as Record<string, string>,
  queueState: {
    running: '실행 중',
    queued: '대기 중',
    stopping: '중지하는 중',
  } as Record<string, string>,
  queueNoGpu: '아직 배정되지 않음',
  queueNoPosition: '실행 중',
  waitReasonText: {
    no_free_gpu: '모든 GPU 사용 중',
    insufficient_gpu_memory: 'GPU 메모리 부족',
    gpu_concurrency_limit: '동시 학습 수 제한',
    gpu_inventory_unavailable: 'GPU 상태 읽기 실패',
  } as Record<string, string>,
  heldProject: (name: string | null) => name ?? '학습 작업',
  cpuNote: 'CPU 검사는 학습 대기열과 관계없이 돕니다.',
  forbidden: '관리자만 바꿀 수 있습니다.',
  waitTitle: '학습이 대기 중입니다',
  waitSee: '서버 GPU 보기',
};

export const carry = {
  marker: '이전 판정 유지',
  markerTitle: (source: string) => `검사 ${source}의 판정을 이어받음`,
  /** 원래 판정 (이어받은 값) */
  carriedDecision: (word: string) => `이어받은 판정: ${word}`,
  carriedBody: (source: string, who: string | null) =>
    `사진과 판정 근거가 이전 검사와 같아서 검사 ${source}의 판정을 그대로 이어받았습니다${who ? ` (확정한 사람 ${who})` : ''}. 이어받은 판정도 아래에서 다시 판정해 바꿀 수 있고, 바꾼 기록이 남습니다.`,
  openSource: '이전 검사 열기',
  needsReviewTag: '재검토 필요',
  needsReviewTitle: '재검토가 필요한 사진입니다',
  needsReviewBody:
    '이전 검사에서 불합격이었거나 사람이 확인한 영역이 있었는데, 이번에는 사진이나 판정 근거가 달라 이전 판정을 그대로 이어받지 않았습니다. 이 사진을 사람이 다시 판정하기 전에는 검사를 끝난 것으로 보지 않고 결과를 복사할 수 없습니다. 모델의 판정과 점수는 그대로 남아 있습니다.',
  rowBlocked: '이전 판정을 이어받지 못해 다시 판정해야 합니다.',
  rowCarried: (source: string) => `이전 판정 유지 · 검사 ${source}`,
  /** 이어받은 판정의 한 줄: 누가 · 언제 (조용한 표시) */
  carriedLine: (who: string | null, when: string | null) =>
    ['이전 판정을 이어받음', who, when].filter(Boolean).join(' · '),
  carriedLineAria: (source: string) =>
    `검사 ${source}에서 사람이 내린 판정을 그대로 이어받았습니다.`,
  /** 검사 목록의 이어받은 판정 보기 */
  carriedViewLabel: '이어받은 판정',
  carriedView: { with: '함께 보기', without: '빼고 보기', only: '그것만 보기' },
  carriedCount: (n: number) => `불러온 사진 중 이어받은 판정 ${n}장`,
  copyBlocked: (n: number) =>
    `재검토가 필요한 사진 ${n}장을 다시 판정하기 전에는 결과를 복사할 수 없습니다.`,
  regionsTitle: '찾은 영역별 확인',
  regionsLead:
    '영역마다 이전 검사의 확인을 이어받았는지 보고, 이번 검사에서 확인하거나 해제합니다. 근거가 달라진 영역은 확인한 기록이 이어지지 않습니다.',
  regionLine: (n: number) => `영역 ${n}`,
  stateConfirm: '확인함',
  stateDismiss: '해제함',
  stateNone: '아직 정하지 않음',
  fromRun: (source: string) => `검사 ${source}에서 이어받음`,
  direct: '이 검사에서 직접 정함',
  confirm: '확인',
  dismiss: '해제',
  confirmAria: (n: number) => `영역 ${n} 확인`,
  dismissAria: (n: number) => `영역 ${n} 해제`,
  regionNote:
    '영역을 확인하거나 해제해도 사진 판정은 바뀌지 않습니다. 사진의 합격·불합격은 위에서 따로 정합니다.',
  regionFailed: '영역을 기록하지 못했습니다.',
  regionRecorded: '영역의 판정을 기록했습니다.',
};

export const line = {
  // 시작 화면
  entry: {
    title: '실시간 검사',
    lead: '카메라나 장비가 폴더에 사진을 계속 저장하는 현장에서 쓰십시오. 폴더를 지켜보다가 새 사진이 들어오면 바로 판정합니다.',
    open: '실시간 검사 시작하기',
  },
  watch: {
    title: '실시간 검사',
    eyebrow: (name: string) => `현장 적용 · ${name}`,
    lead: '서버에 등록된 입력 폴더를 계속 지켜보며 새 사진을 판정합니다. 판정 기준은 학습 결과 화면에서 정하고 이 검사를 접수할 때 고정됩니다.',
    back: '← 검사 목록',
    stepFolder: '지켜볼 폴더',
    folderLabel: '서버에 등록된 입력 폴더',
    folderNone: '서버에 등록된 입력 폴더가 없습니다. 관리자에게 폴더 등록을 요청하십시오.',
    folderNote:
      '하위 폴더의 사진도 모두 지켜봅니다. 원본은 지우거나 옮기지 않습니다. 내용이 같은 사진이 다시 들어오면 새로 판정하지 않고 한 번만 셉니다.',
    stepArrival: '사진이 들어오는 방식',
    arrivalLabel: '사진이 들어오는 방식',
    arrival: {
      settled: {
        label: '기본',
        body: '파일의 크기와 수정 시각이 정해진 시간 동안 바뀌지 않고 사진이 끝까지 열릴 때 판정합니다. 장비를 바꾸지 않아도 되는 방식입니다.',
        caution:
          '열리지 않으면 다음 대기 시간 뒤에 다시 시도하고, 정해진 횟수 안에 열리지 않으면 재검으로 둡니다. 쓰는 도중에도 열리는 일부 형식(여러 장을 이어 쓰는 TIFF 등)은 완성 전 사진을 읽을 수 있으니 장비가 협조할 수 있으면 아래 두 방식을 쓰십시오.',
      },
      rename: {
        label: '이름 바꾸기',
        body: '장비가 임시 이름(예: 사진.jpg.tmp)으로 저장을 마친 뒤 최종 이름으로 바꾸도록 약속한 현장에서 고릅니다. 임시 이름 패턴의 파일은 읽지 않고, 최종 이름이 되면 판정합니다.',
        caution: '장비가 이 약속을 지키지 않으면 완성 전 사진을 읽을 수 있습니다.',
      },
      marker: {
        label: '완료 표시',
        body: '장비가 사진 옆에 완료 표시 파일을 만든 뒤에만 판정합니다. 사진 이름 뒤에 .ready를 붙인 파일(사진.jpg.ready)이나 묶음 전체를 뜻하는 .batch.ready 파일이 사진 이상으로 최신이어야 합니다.',
        caution: '완료 표시가 없는 사진은 판정하지 않고 표시가 생길 때까지 기다립니다.',
      },
    },
    stepOptions: '대기와 재시도',
    quiet: '안정화 대기 시간(초)',
    quietHint: '이 시간 동안 파일이 바뀌지 않아야 판정합니다. 재시도 간격도 같습니다.',
    attempts: '열리지 않을 때 시도 횟수',
    attemptsHint: '마지막 시도까지 열리지 않으면 그 사진은 재검으로 둡니다.',
    pattern: '임시 이름 패턴',
    patternHint: '이 이름과 맞는 파일은 저장 중인 것으로 보고 읽지 않습니다. 예: *.tmp*',
    stepSort: '결과 분류',
    sortLabel: '판정한 사진을 복사할 폴더',
    sortNone: '복사하지 않음',
    sortHint:
      '고르면 원본은 그대로 두고 합격·불합격·재검 하위 폴더로 복사합니다. 입력 폴더와 겹치지 않는 등록 출력 폴더여야 합니다.',
    sortNoOutput: '서버에 등록된 출력 폴더가 없습니다.',
    start: '실시간 검사 시작',
    starting: '시작하는 중…',
    startFailed: '실시간 검사를 시작하지 못했습니다.',
    active: (name: string) => `이미 지켜보는 검사가 있습니다 (${name}).`,
    activeBody: '같은 폴더를 두 번 지켜보면 같은 사진이 두 번 판정될 수 있습니다.',
    open: '열기',
    failClosed:
      '열리지 않거나 판정하지 못한 사진은 합격으로 세지 않고 재검으로 둡니다. 서버가 다시 시작해도 감시는 이어집니다.',
    invalidNumber: '범위 안의 숫자를 입력하십시오.',
  },
  // 검사 화면의 감시 상태
  live: {
    title: '실시간 검사',
    watching: '지켜보는 중',
    paused: '일시 정지',
    stopping: '중지하는 중',
    stopped: '중지함',
    folder: (name: string) => `폴더 ${name}`,
    arrival: (word: string) => `들어오는 방식 ${word}`,
    sorted: (name: string) => `결과 복사 ${name}`,
    notSorted: '결과를 복사하지 않음',
    processed: '판정한 사진',
    queue: '대기 중인 파일',
    queueNote: '안정화·재시도·판정을 기다리는 파일 수입니다.',
    pause: '일시 정지',
    resume: '다시 시작',
    stop: '감시 중지',
    pauseNote:
      '일시 정지하는 동안 들어온 사진은 대기하다가 다시 시작하면 판정합니다. 이미 판정한 사진은 그대로입니다.',
    pausedBody: '새 사진을 판정하지 않습니다. 다시 시작하기 전까지 대기 파일이 늘어날 수 있습니다.',
    stopConfirmTitle: '실시간 검사를 중지하시겠습니까?',
    stopConfirmBody:
      '새 사진을 더 이상 판정하지 않습니다. 이미 판정한 사진과 재검 기록은 그대로 남고, 중지한 뒤에도 확인할 수 있습니다.',
    stopKeep: '계속 지켜봄',
    stopYes: '중지',
    controlFailed: '요청을 보내지 못했습니다.',
    arrivalWord: { settled: '기본', rename: '이름 바꾸기', marker: '완료 표시' },
    runTitle: {
      watching: '실시간으로 검사하는 중입니다',
      paused: '실시간 검사를 일시 정지했습니다',
    },
    runLead: {
      watching:
        '화면을 닫아도 서버가 폴더를 계속 지켜봅니다. 불합격과 재검은 아래에서 바로 확인하십시오.',
      paused: '일시 정지를 풀기 전에는 새 사진을 판정하지 않습니다.',
    },
    tag: '실시간',
  },
  // 관리자: API 키
  keys: {
    title: '라인 API 키',
    lead: '생산 라인의 장비나 프로그램이 사진 한 장씩 판정을 요청할 때 쓰는 키입니다. 키는 지정한 프로젝트의 단일 사진 판정에만 쓸 수 있고 한 키당 분당 120회까지 받습니다. 쿠키와 CSRF 헤더는 필요하지 않습니다.',
    project: '프로젝트',
    projectPick: '프로젝트',
    noProjects: '프로젝트가 없습니다.',
    create: '키 발급',
    creating: '발급하는 중…',
    createFailed: '키를 발급하지 못했습니다.',
    shownOnceTitle: '이 키는 지금 한 번만 볼 수 있습니다',
    shownOnceBody:
      '서버는 키의 원문을 저장하지 않으므로 이 창을 닫으면 다시 볼 수 없습니다. 지금 복사해 장비의 설정에 넣으십시오. 잃어버렸다면 이 키를 회수하고 새로 발급하십시오.',
    keyLabel: '키',
    copy: '복사',
    copied: '복사했습니다.',
    copyFailed: '복사하지 못했습니다. 키를 직접 선택해 복사하십시오.',
    idLabel: '키 번호',
    dismiss: '복사했습니다. 닫기',
    revoke: '회수',
    revokeTitle: '키를 회수하시겠습니까?',
    revokeBody:
      '이 키를 쓰는 장비는 즉시 판정을 받을 수 없게 됩니다. 장비는 응답이 없으면 그 사진을 재검으로 보내야 합니다. 되돌릴 수 없습니다.',
    revokeKeep: '회수하지 않음',
    revokeYes: '회수',
    revoked: '회수했습니다.',
    revokeFailed: '키를 회수하지 못했습니다.',
    revokeNotFound: '이 프로젝트에서 그 번호의 키를 찾을 수 없습니다.',
    issuedTitle: '발급한 키',
    issuedNone: '이 프로젝트에서 발급한 키가 없습니다.',
    issuedNote:
      '서버가 기록한 이 프로젝트의 키 목록입니다. 키 원문은 발급할 때만 볼 수 있어 여기에는 번호만 나옵니다. 회수한 키도 기록으로 남습니다.',
    listLoading: '키 목록을 읽는 중입니다.',
    listFailed: '키 목록을 읽지 못했습니다.',
    colCreated: '발급',
    colLastUsed: '마지막 사용',
    colCount: '사용 횟수',
    colState: '상태',
    neverUsed: '사용한 적 없음',
    unknown: '기록 없음',
    useCount: (n: number) => `${n.toLocaleString('ko-KR')}회`,
    scopeColumn:
      '모든 키의 허용 범위는 같습니다(단일 사진 판정). 마지막 사용 시각과 횟수는 인증을 통과한 호출만 셉니다.',
    scopeTitle: '허용 범위',
    scope: (project: string) =>
      `프로젝트 ${project}의 단일 사진 판정 한 가지입니다. 학습·검사·보고서·설정에는 쓸 수 없습니다.`,
    stateRevoked: '회수함',
    stateActive: '사용 가능',
    examplesTitle: '라인 PC 호출 예 (Python)',
    examplesLead:
      '발급한 키를 라인 PC의 환경 변수 LINE_KEY에 넣고 아래 코드로 사진 한 장의 판정을 받습니다. 응답 기한은 TIMEOUT 한 값으로 정하며 0초 초과 30초 이하입니다.',
    modelNote: (name: string) => `MODEL은 이 프로젝트에서 사용 중인 모델(${name})입니다.`,
    modelNone:
      '이 프로젝트에는 학습을 마친 모델이 없어 MODEL을 비워 두었습니다. 모델을 학습한 뒤 다시 확인하십시오.',
    examplesAfterIssue: '호출 예는 키를 발급한 뒤에 표시합니다.',
    failClosed:
      '전송이 실패하거나 인증이 거절되어 판정 응답을 받지 못하면 라인은 그 사진을 재검으로 보내십시오.',
    limits:
      '단일 사진 판정은 서버에서 한 번에 한 요청만 실행합니다. 분당 120회를 넘으면 429로 거절합니다.',
    forbidden: '관리자만 키를 발급하고 회수할 수 있습니다.',
  },
  // 관리자: 결정 기록
  decisions: {
    title: '결정 기록과 통보',
    lead: '라인과 폴더 검사가 판정한 결과의 기록입니다. 작업자가 확정하거나 되돌려도 원래 시각과 번호는 그대로 남고 수정 이력이 붙습니다.',
    project: '프로젝트',
    projectPick: '프로젝트',
    noProjects: '프로젝트가 없습니다.',
    range: '조회 기간',
    start: '시작일',
    end: '종료일',
    dayPlaceholder: 'yyyy-mm-dd',
    rangeNote: (zone: string) =>
      `날짜는 yyyy-mm-dd 형식으로 입력합니다. 시작일과 종료일을 모두 포함하며 이 브라우저의 시간대(${zone}) 기준입니다.`,
    dayInvalid: '날짜를 yyyy-mm-dd 형식으로 입력하십시오 (예: 2026-12-02).',
    all: '전체 기간',
    rangeReversed: '시작일이 종료일보다 늦습니다.',
    query: '조회',
    loading: '결정 기록을 읽는 중입니다.',
    failed: '결정 기록을 읽지 못했습니다.',
    empty: '이 기간에 기록된 결정이 없습니다.',
    time: '시각',
    name: '사진',
    source: '출처',
    verdict: '판정',
    reasons: '이유',
    photo: '사진 해시',
    noHash: '읽지 못함',
    history: '수정',
    page: (n: number) => `${n}쪽`,
    shown: (n: number) => `이 쪽 ${n}건`,
    prev: '이전',
    next: '다음',
    sourceWord: { watch: '실시간', run: '폴더 검사', api: '라인', line: '라인' } as Record<
      string,
      string
    >,
    editedTimes: (n: number) => `${n}회 수정`,
    exportTitle: '파일로 내보내기',
    exportLead:
      '위 기간의 결정을 최대 1,000건씩 내려받습니다. 한 번에 한 쪽이며 다음 쪽이 있으면 이어서 내려받으십시오.',
    csv: 'CSV로 내려받기',
    jsonl: 'JSON 줄로 내려받기',
    csvNote: 'UTF-8 BOM이 붙은 CSV입니다. 스프레드시트에서 한글이 깨지지 않습니다.',
    jsonlNote: '한 줄에 결정 한 건입니다.',
    exportMore: '이 파일 다음 쪽이 더 있습니다. 이어서 내려받으십시오.',
    exportContinue: '다음 1,000건 내려받기',
    exportDone: (name: string, n: number) => `${name}을(를) 내려받았습니다 (${n}건 이상 표시).`,
    exported: (name: string) => `${name}을(를) 내려받았습니다.`,
    exportFailed: '내려받지 못했습니다.',
    forbidden: '관리자만 볼 수 있는 화면입니다.',
  },
  webhook: {
    title: '통보 주소 (웹훅)',
    lead: '결정과 수정이 생기면 서버가 이 HTTPS 주소로 한 건씩 보냅니다. 서버는 전송 대기열에 먼저 저장한 뒤 별도 작업자가 전달하므로 서버가 다시 시작해도 남아 있습니다.',
    url: '수신 주소',
    urlHint:
      '사용자 이름과 암호가 없는 HTTPS 주소를 입력하십시오. 사내 수신 주소는 설치 관리자가 허용 목록에 등록해야 합니다.',
    save: '저장',
    saving: '저장하는 중…',
    off: '통보 끄기',
    saved: '통보를 켰습니다.',
    savedOff: '통보를 껐습니다.',
    secretTitle: '서명 암호는 지금 한 번만 볼 수 있습니다',
    secretBody:
      '수신자는 받은 JSON 원문 바이트에 이 암호로 HMAC-SHA256을 적용한 16진 문자열과 X-Modu-Signature 헤더를 비교하십시오. 서버는 이 암호를 다시 보여 주지 않습니다.',
    secret: '서명 암호',
    changeNote:
      '주소를 바꾸거나 끄면 이전 주소의 대기열과 암호는 폐기됩니다. 아직 전달하지 못한 통보는 새 주소로 옮겨지지 않습니다.',
    retryNote:
      '2xx 응답이 아니면 2초부터 최대 1시간까지 간격을 늘려 다시 보냅니다. 같은 통보가 두 번 갈 수 있으므로 수신자는 decisionId와 수정 이력을 확인하십시오.',
    statusTitle: '전달 상태',
    statusLoading: '전달 상태를 읽는 중입니다.',
    statusFailed: '전달 상태를 읽지 못했습니다.',
    stateLabel: '통보',
    stateOn: '켜짐',
    stateOff: '꺼짐',
    pending: '전달 대기',
    pendingCount: (n: number) => (n === 0 ? '없음' : `${n.toLocaleString('ko-KR')}건`),
    pendingNote:
      '아직 전달하지 못한 통보가 있습니다. 수신 주소가 응답하지 않으면 간격을 늘려 계속 다시 보냅니다.',
    test: '시험 전송',
    testing: '보내는 중…',
    testNote:
      '실제 판정과 구별되는 시험 본문(type: test)을 같은 서명으로 보냅니다. 결정 기록에는 남지 않습니다.',
    testQueued: '시험 전송을 접수했습니다. 결과는 아래 전달 시도에 곧 나타납니다.',
    testFailed: '시험 전송을 접수하지 못했습니다.',
    attemptsTitle: '최근 전달 시도 (최대 20건)',
    noAttempts: '아직 전달을 시도한 기록이 없습니다.',
    attemptTime: '시각',
    attemptNo: '전달',
    attemptResult: '결과',
    attemptLabel: (id: number, n: number) => `#${id} · ${n}번째 시도`,
    attemptText: (status: number | null, error: string | null) => {
      if (status !== null && status >= 200 && status < 300) return `성공 (HTTP ${status})`;
      if (error === 'timeout') return '실패: 응답 시간이 지났습니다';
      if (error === 'request_failed') return '실패: 수신 주소에 연결하지 못했습니다';
      if (error === 'http_error' || status !== null) return `실패: HTTP ${status ?? '?'} 응답`;
      if (error === 'destination_not_allowed')
        return '실패: 사내망 주소입니다. 설치 관리자가 이 수신 주소를 허용 목록에 등록해야 합니다';
      if (error === 'destination_forbidden')
        return '실패: 이 서버 자신이거나 통보를 보낼 수 없는 주소 대역입니다';
      if (error === 'destination_unresolved')
        return '실패: 수신 주소의 이름을 찾지 못했습니다 (DNS 확인 필요)';
      if (error === 'invalid_url') return '실패: 주소 형식이 올바르지 않습니다';
      if (error?.includes('허용 목록'))
        return '실패: 설치 관리자가 이 수신 주소를 허용 목록에 등록해야 합니다';
      return `실패: ${error ?? '알 수 없음'}`;
    },
    failed: '저장하지 못했습니다.',
    forbidden: '관리자만 바꿀 수 있습니다.',
  },
  nav: { keys: '라인 연동', decisions: '결정 기록' },
  examples: {
    /** 라인 PC에 넣는 Python 예. 응답 기한은 TIMEOUT 하나로 정하고 HTTP 대기는 그보다 조금 길게 둔다. */
    python: (server: string, project: string, model: string) =>
      [
        'import os',
        'import requests',
        '',
        `SERVER = "${server}"`,
        `PROJECT = "${project}"`,
        `MODEL = "${model}"`,
        'TIMEOUT = 5  # 초. 이 안에 판정하지 못하면 서버가 재검으로 응답합니다.',
        '',
        'with open("photo.jpg", "rb") as photo:',
        '    response = requests.post(',
        '        f"{SERVER}/api/v2/projects/{PROJECT}/models/{MODEL}/infer",',
        '        params={"timeoutSeconds": TIMEOUT},',
        '        files={"file": photo},',
        '        headers={"Authorization": "Bearer " + os.environ["LINE_KEY"]},',
        '        timeout=TIMEOUT + 5,',
        '    )',
        'response.raise_for_status()',
        'decision = response.json()',
      ].join('\n'),
  },
};
