/** 생산 라인: 실시간 검사(폴더 감시), API 키, 결정 기록과 통보. 어조는 합니다체. */

import { num } from './domain/num';
import { receiverAddress } from './domain/webhook';
import { inputState } from './messages.inputState';
import { overview } from './messages.operation';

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
  head: (url: string) => `${receiverAddress(url) ?? '입력한 수신'} 주소를 저장하지 못했습니다.`,
};

export const lineErrors: Record<string, Err> = {
  not_watching: '실시간 검사가 아닙니다.',
  // 이미 등록한 다른 폴더와 겹치면 서버가 그 이름을 알려 준다
  overlapping_folders: (server: string) =>
    server.includes('이미 등록한')
      ? server
      : '입력 폴더와 결과를 복사할 폴더가 겹칩니다. 서로 다른 폴더를 고르십시오.',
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
  needs_review: (_, details) =>
    details?.staleDecisionId
      ? '이전 판정을 사용할 수 없습니다. 원래 검사에서 사진을 다시 확인하십시오.'
      : '재검토가 필요한 사진이 있어 복사할 수 없습니다. 해당 사진을 한 장씩 다시 판정한 뒤 복사하십시오.',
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
  lead: '서버의 장치와 대기열을 5초마다 새로 읽습니다. GPU 학습은 허용된 장치에 필요한 메모리가 남아 있고 다른 작업이 예약하지 않았을 때 시작합니다.',
  cpuLead: '서버의 GPU 사용 상태와 학습 대기열을 5초마다 새로 읽습니다.',
  cpuUnused: '학습에 사용하지 않음',
  externalOnly: '제품 밖의 프로세스가 이 GPU를 쓰고 있습니다.',
  hiddenAll:
    '이 서버 프로그램에는 GPU가 한 장도 보이지 않습니다. GPU 학습이 필요하면 설치 관리자에게 장치 접근 설정을 확인해 달라고 요청하십시오.',
  hiddenOne: '이 서버 프로그램에는 보이지 않아 쓸 수 없음',
  loading: 'GPU 상태를 읽는 중입니다.',
  failed: 'GPU 상태를 읽지 못했습니다.',
  none: '서버가 보고한 GPU가 없습니다. 장치 설치 여부와 상태 조회 도구를 확인하십시오.',
  memoryUnknown: '메모리 사용량 미확인',
  hold: '작업 예약',
  holdNote:
    '예약만으로는 이 GPU에서 학습 중인지 알 수 없습니다. 아래 대기열에서 작업 상태를 확인하십시오.',
  unknownDevice: '현재 목록에 없는 장치',
  removeHidden: '사용할 수 없는 선택 해제',
  checkHidden:
    '현재 보이지 않는 GPU가 선택되어 있습니다. 사용할 수 없는 선택을 해제하거나 보이는 GPU를 모두 사용하십시오.',
  blocked: '학습 시작 불가',
  stale: '다른 곳에서 GPU 설정을 바꿨습니다. 저장된 설정을 불러오면 입력한 값이 바뀝니다.',
  reload: '저장된 설정 불러오기',
  edited: '저장하지 않은 변경이 있습니다.',
  staleRead: 'GPU 상태를 다시 읽을 때까지 저장할 수 없습니다.',
  unverified: '장치 확인 필요',
  device: (index: number) => `GPU ${index}`,
  logical: (i: number | null) =>
    i === null ? '이 서버 프로세스에는 보이지 않음' : `서버 프로세스의 CUDA 번호 ${i}`,
  memory: '메모리',
  memoryBasis: '메모리 계산 기준',
  memoryUnit: (value: number) => `${num(value)} MiB`,
  memoryNote:
    '사용은 장치가 보고한 전체에서 남은 양을 뺀 값입니다. 다른 작업과 시스템이 확보한 메모리도 포함될 수 있습니다. GiB 표시는 1,024 MiB 기준으로 반올림합니다.',
  memoryLine: (used: string, total: string, free: string) =>
    `사용·예약 ${used} / 전체 ${total} · 남음 ${free}`,
  heldBy: '쓰고 있는 학습',
  heldNone: '제품의 학습은 쓰지 않음',
  external:
    '제품 밖의 프로세스가 이 GPU를 쓰고 있습니다. 사용이 끝나기 전에는 이 장치에 새 학습을 배정하지 않습니다.',
  allowed: '학습에 사용 허용',
  restricted: '현재 서버 설정에서 제외',
  allowedButHidden: '학습에 쓸 수 없음',
  notAllowed: '학습에서 제외',
  settingsTitle: '관리자 설정',
  settingsLead: '저장한 설정은 다음 GPU 배정부터 적용됩니다. 진행 중인 학습은 계속됩니다.',
  allDevices: '보이는 GPU를 모두 사용',
  pickDevices: '고른 GPU만 사용',
  noneSelected:
    '고른 GPU가 없으면 GPU 배정이 중지됩니다. 허용한 장치가 생길 때까지 학습은 대기열에 남습니다.',
  noneUsable:
    '고른 장치 중 학습에 쓸 수 있는 GPU가 없습니다. 이대로 저장하면 GPU 학습이 대기합니다.',
  maxJobs: '동시에 돌 학습 수',
  maxJobsHint:
    '1~64건으로 설정하십시오. 장치마다 한 번에 한 건만 실행하며, 장치 상태와 다른 작업에 따라 실제 실행 건수는 줄어듭니다.',
  maxFromGpus: (n: number) => `정하지 않으면 이 서버의 GPU 수(${n})가 기본값입니다.`,
  invalidMax: '1 이상 64 이하의 정수를 입력하십시오.',
  save: '저장',
  saving: '저장하는 중…',
  saved: '저장했습니다. 대기 중인 학습을 포함해 다음 GPU 배정부터 적용됩니다.',
  saveFailed: '저장하지 못했습니다.',
  rules: '대기 이유별 조치 보기',
  rulesLead:
    '실제 대기 이유는 작업별로 다릅니다. 표의 대기 이유를 펼치면 해당 조치를 볼 수 있습니다.',
  queueChanged: '읽는 동안 대기열의 순서가 바뀌어 목록을 표시할 수 없습니다.',
  reservation: {
    title: '확인이 필요한 장치 예약',
    lead: '아래는 장치를 예약한 작업입니다. 대기 중인 작업과 프로젝트가 다를 수 있습니다.',
    noDevice: '장치 번호 미확인',
    entire: '모든 장치',
    group: '여러 장치',
    identified: '장치 식별자로 예약',
    reservedDevice: '예약 장치',
    review: '예약 해제 검토',
    heading: '장치 예약 해제',
    state: {
      active:
        '작업 또는 학습 프로세스가 아직 실행 중일 수 있습니다. 종료될 때까지 예약을 유지하십시오.',
      remote: '원격 학습의 예약입니다. 원격 장비 관리자에게 종료 여부와 장치 상태를 확인하십시오.',
      unverified:
        '학습 프로세스 종료를 확인할 수 없습니다. 설치 관리자에게 작업 기록과 장치 상태 점검을 요청하십시오.',
      ready:
        '서버에서 이전 학습 프로세스의 종료를 확인했습니다. 장치를 다른 작업에 배정해도 되는지 확인하십시오.',
    },
    consequence:
      '예약을 해제하면 대기 중인 학습에 장치가 배정될 수 있습니다. 불확실하면 예약을 유지하십시오.',
    reason: '확인 근거',
    reasonLine: '줄바꿈과 보이지 않는 문자를 지우고 한 줄로 입력하십시오.',
    reasonUnreadable: '확인 근거에 읽을 수 있는 문자를 입력하십시오.',
    hint: '확인한 작업 기록과 장치 상태를 3~500자로 입력하십시오. 관리자와 확인 근거가 작업 기록에 남습니다.',
    check: '이 학습이 종료되었고 장치를 다시 배정해도 됨을 확인했습니다.',
    keep: '예약 유지',
    close: '닫기',
    submit: '예약 해제',
    working: '예약을 해제하는 중입니다.',
    changed: '확인한 예약이 바뀌었습니다. 창을 닫고 대기열에서 다시 확인하십시오.',
    readFailed: '예약 상태를 다시 읽지 못했습니다. 창을 닫고 대기열을 다시 읽으십시오.',
    readFailedStorage:
      '예약 상태를 다시 읽지 못했습니다. 공간을 확보한 뒤 창을 닫고 대기열을 다시 읽으십시오.',
    unknown:
      '예약 해제 결과를 확인하지 못했습니다. 다시 요청하기 전에 대기열과 작업 기록을 확인하십시오.',
    done: '예약을 해제했습니다. 다음 배정은 장치 상태와 대기 순서에 따릅니다.',
    partial:
      '예약은 해제했으나 해제 결과를 기록하지 못했습니다. 확인 근거는 남아 있습니다. 설치 관리자에게 알리십시오.',
    outcome: (job: string, text: string) => `작업 번호 ${job} · ${text}`,
  },
  waitRules: {
    priority: ['실행 순서 대기', '앞선 작업의 진행 상태와 이 작업의 순번을 확인하십시오.'],
    project_quota: [
      '프로젝트 동시 작업 수 제한',
      '같은 프로젝트에서 실행 중인 작업이 끝날 때까지 기다리십시오.',
    ],
    capability_mismatch: [
      '실행 조건 불일치',
      '이 작업에 필요한 실행 환경이 서버에 준비됐는지 설치 관리자에게 확인하십시오.',
    ],
    uncertain_reservation: [
      '기존 예약 상태 미확인',
      '‘확인이 필요한 장치 예약’에서 이전 학습의 종료 여부를 확인하십시오. 목록에 없으면 설치 관리자에게 알려 주십시오.',
    ],
    device_reserved: [
      '다른 작업이 장치 예약',
      '장치를 예약한 작업을 확인하고 작업이 끝날 때까지 기다리십시오.',
    ],
    legacy_app_active: [
      '이전 버전 작업 실행 중',
      '이전 버전의 작업이 끝났는지 설치 관리자와 확인하십시오.',
    ],
    external_reservation: [
      '다른 프로그램이 예약',
      '해당 프로그램 담당자에게 장치 사용 일정을 확인하십시오.',
    ],
    reservation_store_unavailable: [
      '장치 예약 내역 조회 실패',
      '설치 관리자에게 예약 저장소의 연결과 접근 권한 점검을 요청하십시오.',
    ],
    reservation_lost: [
      '장치 예약 해제',
      '실행 전에 예약이 풀렸습니다. 장치를 다시 배정받을 때까지 기다리십시오.',
    ],
    no_free_gpu: [
      '배정할 GPU 없음',
      '허용한 장치와 서버의 장치 지정, 검사나 다른 작업의 사용 여부를 확인하십시오.',
    ],
    insufficient_gpu_memory: [
      'GPU 메모리 부족',
      '허용한 장치의 남은 메모리와 실행 중인 작업을 확인하십시오.',
    ],
    gpu_concurrency_limit: [
      '동시 학습 수 제한',
      '현재 예약 건수가 동시 학습 상한에 도달했습니다. 예약한 작업이 끝날 때까지 기다리십시오.',
    ],
    gpu_inventory_unavailable: [
      'GPU 상태 읽기 실패',
      '서버의 장치 상태를 다시 확인하십시오. 계속 실패하면 설치 관리자에게 점검을 요청하십시오.',
    ],
  } as Record<string, readonly [string, string]>,
  queueTitle: '서버의 학습 대기열',
  queueLead:
    '이 서버에 등록된 프로젝트의 작업만 표시합니다. 대기 순번에는 다른 작업 공간의 작업도 포함되며 우선순위와 장치 점유 상황에 따라 바뀔 수 있습니다.',
  queueLoading: '대기열을 읽는 중입니다.',
  queueFailed: '대기열을 읽지 못했습니다.',
  queueEmpty: '지금 실행 중이거나 대기 중인 작업이 없습니다.',
  queueOnlyReservations: '대기열에 표시할 작업이 없습니다. 위의 장치 예약은 별도로 확인하십시오.',
  queueColPosition: '순번',
  queueColProject: '프로젝트',
  queueColKind: '작업',
  queueColState: '상태',
  queueColGpu: 'GPU',
  queueColReason: '대기 이유',
  queueKind: {
    training: '학습',
    search: '후보 시험',
    prelabel: '사전 박스',
    import: '가져오기',
    inspection: '검사',
    report: '보고서',
    export: '내보내기',
  } as Record<string, string>,
  queueOther: '기타 작업',
  queueState: {
    accepted: '접수',
    preparing: '준비 중',
    detached: '작업 연결 해제',
    disconnected: '연결 끊김',
    running: '실행 중',
    queued: '대기 중',
    stopping: '중지하는 중',
  } as Record<string, string>,
  queueNoGpu: '지정 없음',
  queueNoPosition: '—',
  queueUnknown: '미확인',
  noReason: '이유 미확인',
  jobId: '작업 번호',
  jobNumber: (id: string) => (id.length > 12 ? '…' + id.slice(-10) : id),
  heldProject: (name: string | null) => name ?? '프로젝트 미확인',
  cpuNote: 'CPU 검사는 학습 대기열과 별도로 실행됩니다.',
  queueNoReason: '—',
  queueJobNumber: (id: string) => `작업 ${id}`,
  unknownWaitReason: '대기 이유 확인 불가',
  waitReasonText: {
    device_reserved: '장치 배정 대기',
    priority: '배정 순서 대기',
    uncertain_reservation: '장치 사용 여부 확인 중',
    legacy_app_active: '이전 버전 작업 종료 대기',
    external_reservation: '다른 작업의 장치 사용 종료 대기',
    project_quota: '프로젝트의 동시 작업 수 제한',
    capability_mismatch: '실행 조건에 맞는 장치 대기',
    reservation_store_unavailable: '장치 배정 기록 읽기 실패',
    reservation_lost: '장치 재배정 대기',
    no_free_gpu: '모든 GPU 사용 중',
    insufficient_gpu_memory: 'GPU 메모리 부족',
    gpu_concurrency_limit: '동시 학습 수 제한',
    gpu_inventory_unavailable: 'GPU 상태 읽기 실패',
  } as Record<string, string>,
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
    `사진과 판정 근거가 이전 검사와 같아서 검사 ${source}의 판정을 그대로 이어받았습니다${who ? ` (확정한 사람 ${who})` : ''}. 다시 판정한 내역은 기록으로 남습니다.`,
  needsReviewTag: '재검토 필요',
  needsReviewTitle: '재검토가 필요한 사진입니다',
  rowBlocked: '이전 판정을 이어받지 못해 다시 판정해야 합니다.',
  rowCarried: (source: string) => `이전 판정 유지 · 검사 ${source}`,
  /** 이어받은 판정의 한 줄: 누가 · 언제 (조용한 표시) */
  carriedLine: (who: string | null) => ['이전 판정을 이어받음', who].filter(Boolean).join(' · '),
  carriedLineAria: (source: string) =>
    `검사 ${source}에서 사람이 내린 판정을 그대로 이어받았습니다.`,
  /** 검사 목록의 이어받은 판정 보기 */
  carriedViewLabel: '이어받은 판정',
  carriedEmpty: '이어받은 판정 조건에 맞는 사진이 없습니다. 함께 보기를 선택하면 모두 표시합니다.',
  carriedView: { with: '함께 보기', without: '빼고 보기', only: '그것만 보기' },
  carriedCount: (n: number) => `불러온 사진 중 이어받은 판정 ${num(n)}장`,
  copyBlocked: (n: number) =>
    `재검토가 필요한 사진 ${num(n)}장을 다시 판정하기 전에는 결과를 복사할 수 없습니다.`,
  regionsTitle: '찾은 영역별 확인',
  regionsLead:
    '영역마다 이전 검사의 확인을 이어받았는지 보고, 이번 검사에서 불량으로 확인하거나 해제합니다. 근거가 달라진 영역은 확인한 기록이 이어지지 않습니다.',
  regionLine: (n: number, kind?: string) => (kind ? `영역 ${n} · ${kind}` : `영역 ${n}`),
  regionLocate: (n: number, kind?: string) =>
    kind ? `영역 ${n} ${kind} 위치 보기` : `영역 ${n} 위치 보기`,
  regionFocus: '영역을 가리키거나 선택하면 사진에 파란 실선으로 표시합니다.',
  regionHidden: '영역을 확인하거나 해제하려면 ‘찾은 영역 표시’를 켜십시오.',
  regionUnmapped:
    '이 사진에서 영역 번호와 위치를 대조할 수 없어 영역을 불량으로 확인하거나 해제할 수 없습니다.',
  stateConfirm: '불량으로 확인함',
  stateDismiss: '해제함',
  /** 마지막 답은 해제지만 앞서 불량으로 확인한 다른 사람이 아직 해제하지 않은 영역 */
  stateDefectStands: '다른 사람의 불량 확인이 남아 있음',
  /** 마지막 답은 다른 사람의 해제이고 이 사용자의 불량 확인이 남아 있는 영역 */
  stateOwnDefect: '내가 남긴 불량 확인이 유지됨',
  stateNone: '아직 정하지 않음',
  fromRun: (source: string) => `검사 ${source}에서 이어받음`,
  direct: '이 검사에서 직접 정함',
  confirm: '불량 확인',
  dismiss: '해제',
  confirmAria: (n: number) => `영역 ${n} 불량 확인`,
  dismissAria: (n: number) => `영역 ${n} 해제`,
  regionNote:
    '영역을 불량으로 확인하면 그 사진에 대한 불량 의견으로 기록되어, 합격이던 사진은 재검 대기가 됩니다. 불량 확인은 확인한 사람만 해제할 수 있습니다. 사진의 합격·불합격은 위에서 따로 정합니다.',
  regionFailed: '영역을 기록하지 못했습니다.',
  regionRecorded: (n: number, decision: 'confirm' | 'dismiss') =>
    `영역 ${n} ${decision === 'confirm' ? '불량 확인을' : '해제를'} 기록했습니다.`,
  regionMessage: (photo: string, message: string) => `${photo} · ${message}`,
  regionCheckAgain: (n: number) =>
    `영역 ${n}의 위치를 확인한 뒤 같은 단추를 다시 누르십시오. 아직 기록하지 않았습니다.`,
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
    eyebrow: (name: string) => `${name} · 운영 · 검사`,
    lead: '서버에 등록된 입력 폴더를 계속 지켜보며 새 사진을 판정합니다. 자동 합격 여부는 사진을 판정할 때마다 다시 확인합니다.',
    transition:
      '감시 중 운영 모델을 바꾸면 이미 접수한 사진은 이전 모델로 처리합니다. 이후에 접수하는 사진부터 새 모델을 적용하고 변경 기록을 남깁니다.',
    back: '검사 목록',
    toResult: '결과 화면으로',
    stepFolder: '지켜볼 폴더',
    advanced: '고급 설정 (들어오는 방식, 재시도, 판정별 복사 폴더)',
    folderLabel: '서버에 등록된 입력 폴더',
    folderNone: '서버에 등록된 입력 폴더가 없습니다. 관리자에게 폴더 등록을 요청하십시오.',
    folderNoneAdmin: '서버에 등록된 입력 폴더가 없습니다.',
    folderNote:
      '하위 폴더의 사진도 모두 지켜봅니다. 원본은 지우거나 옮기지 않습니다. 내용이 같은 사진은 판정하지 않고 건너뜀으로 기록합니다. 같은 사진이 3장 연속 들어오면 운영 현황에 표시하고 설정한 수신처에 알립니다.',
    stepArrival: '사진이 들어오는 방식',
    arrivalLabel: '사진이 들어오는 방식',
    arrival: {
      settled: {
        label: '기본',
        body: '파일의 크기와 수정 시각이 정해진 시간 동안 바뀌지 않고 사진이 끝까지 열릴 때 판정합니다. 장비를 바꾸지 않아도 되는 방식입니다.',
        caution:
          '정해진 횟수만큼 시도해도 열리지 않으면 재검으로 둡니다. 저장 도중에도 열리는 파일은 아래 두 방식 중 하나를 쓰십시오. 모든 방식에서 사진은 파일 하나에 한 장씩, 채널당 8비트 흑백 또는 RGB로 저장하십시오.',
      },
      rename: {
        label: '이름 바꾸기',
        body: '장비가 임시 이름(예: 사진.jpg.tmp)으로 저장을 마친 뒤 최종 이름으로 바꾸도록 약속한 현장에서 고릅니다. 임시 이름 패턴의 파일은 읽지 않고, 최종 이름이 되면 판정합니다.',
        caution: '장비가 이 약속을 지키지 않으면 완성 전 사진을 읽을 수 있습니다.',
      },
      marker: {
        label: '완료 표시',
        body: '장비가 저장을 마친 뒤 같은 폴더에 완료 표시 파일을 만듭니다. 사진 한 장은 이름 뒤에 .ready를 붙이고(예: 사진.jpg.ready), 한 묶음은 .batch.ready를 씁니다.',
        caution:
          '완료 표시의 수정 시각이 사진과 같거나 더 늦어야 접수합니다. 하위 폴더에는 별도 표시가 필요합니다.',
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
    categoryFolders:
      '원본은 그대로 두고 분류한 사진은 ‘분류 · 이름표’ 폴더에, 재검할 사진은 ‘재검’ 폴더에 복사합니다. 나중에 결과를 고쳐도 기존 사본은 옮기지 않습니다.',
    sortHint:
      '고르면 원본은 그대로 두고 합격·불합격·재검 하위 폴더로 복사합니다. 재검 사진을 사람이 합격이나 불합격으로 확정하면 사본도 그 판정의 폴더로 옮기고, 합격이 취소되면 재검 폴더로 되돌립니다. 두 번째 사람의 확인을 기다리는 사진은 재검 폴더에 둡니다. 관리자가 등록한 판정별 복사 폴더만 고를 수 있습니다.',
    sortNoOutput: '등록된 판정별 복사 폴더가 없습니다. 관리자에게 서버 폴더 등록을 요청하십시오.',
    sortNoOutputAdmin: '등록된 판정별 복사 폴더가 없습니다.',
    start: '실시간 검사 시작',
    starting: '시작하는 중…',
    startFailed: '실시간 검사를 시작하지 못했습니다.',
    active: (name: string) => `선택한 입력 폴더를 사용하는 실시간 검사가 있습니다 (${name}).`,
    checking: '이 폴더를 사용하는 실시간 검사가 있는지 확인하고 있습니다.',
    inUse:
      '이미 실시간 검사에 사용하는 폴더입니다. 기존 검사를 열거나 다른 입력 폴더를 선택하십시오.',
    activeBody: '기존 검사를 열어 상태를 확인하거나 다른 입력 폴더를 선택하십시오.',
    open: '열기',
    failClosed:
      '열리지 않거나 판정하지 못한 사진은 합격으로 세지 않고 재검으로 둡니다. 서버가 다시 시작해도 감시는 이어집니다.',
    invalidNumber: '범위 안의 숫자를 입력하십시오.',
    invalidPattern: '저장 중인 파일을 건너뛰려면 임시 이름 패턴을 입력하십시오. 예: *.tmp*',
  },
  // 검사 화면의 감시 상태
  live: {
    title: '실시간 검사',
    interrupted: inputState.stopped,
    interruptedAction: '원인을 해결한 뒤 ‘다시 시작’을 누르면 같은 검사를 이어 갑니다.',
    interruptedAsk: '운영 담당자에게 원인을 확인하고 검사를 다시 시작하도록 요청하십시오.',
    interruptedBody:
      '새 사진을 판정하지 않습니다. 대기 수는 멈추기 전 마지막으로 폴더를 확인했을 때의 값입니다. 기다리는 사진은 다시 시작하면 이어서 검사합니다. 아래 결과에는 중단 전 처리한 사진만 포함됩니다.',
    paused: inputState.stopped,
    stopping: '중지하는 중',
    stopped: '중지함',
    folder: (name: string) => `폴더 ${name}`,
    arrival: (word: string) => `들어오는 방식 ${word}`,
    sorted: (name: string) => `결과 복사 ${name}`,
    notSorted: '결과를 복사하지 않음',
    processed: '처리한 사진 (재검 포함)',
    duplicateLabel: '같은 내용으로 건너뜀',
    skipped: (n: number) => `같은 내용이라 건너뜀 ${num(n)}장`,
    skippedNote:
      '먼저 들어온 사진과 내용이 같아 판정하지 않았습니다. 처리한 사진과 합격 수에 포함되지 않습니다. 해당 부품을 다시 촬영해 검사하십시오.',
    skippedNames: (n: number) => `최근 건너뛴 파일 ${num(n)}개`,
    skippedVerdict: '건너뜀',
    skipRecords: '이 프로젝트에서 건너뛴 기록 보기',
    replacedLabel: '검사하지 못함 (사진 없음)',
    replaced: (n: number) => `검사하기 전에 바뀌거나 없어진 사진 ${num(n)}장`,
    replacedNote:
      '사본을 만들지 못한 사진이 같은 이름의 새 사진으로 바뀌거나 폴더에서 없어져 해당 부품을 검사하지 못했습니다. 합격이나 불합격으로 세지 않고 재검 수에 포함했습니다. 해당 부품을 다시 촬영해 검사하고, 부품마다 다른 이름으로 저장하도록 카메라를 설정하십시오.',
    replacedNames: (n: number) => `최근 검사하지 못한 사진 ${num(n)}장`,
    replacedLine: (
      name: string,
      received: string | null,
      replaced: string | null,
      removed = false,
      cause: string | null = null,
    ) =>
      `${name} · 처음 확인 ${received ?? '시각 미확인'} · ${removed ? '없어짐' : '바뀜'} ${replaced ?? '시각 미확인'}${cause ? ` · ${cause}` : ''}`,
    /** 서버가 사진의 사본을 만들지 못한 이유 (서버 코드) */
    replacedCause: {
      too_large: '사진이 너무 커서 사본을 만들지 못함',
      no_space: '저장 공간이 부족해 사본을 만들지 못함',
      read_failed: '사진을 읽지 못해 사본을 만들지 못함',
      rewritten: '사본을 만드는 동안 사진이 바뀜',
      changed: '확보한 사본의 내용이 바뀌었거나 사본이 없어짐',
    } as Record<string, string>,
    queue: '검사 대기 중인 파일',
    queueNote: '검사 대기 수에는 안정화·재시도·판정을 기다리는 파일만 포함됩니다.',
    marker: '완료 표시 대기 (미접수)',
    markerNote:
      '완료 표시를 기다리는 파일은 같은 폴더에서 사진이름.ready 또는 .batch.ready의 수정 시각이 사진과 같거나 더 늦은지 확인하십시오.',
    markerUnknown: '완료 표시를 기다리는 파일 수를 확인하지 못했습니다. 입력 폴더를 확인하십시오.',
    lastScan: '마지막 확인 기준',
    pause: '일시 정지',
    resume: '다시 시작',
    stop: '감시 중지',
    stopRequested: '감시 중지를 요청했습니다.',
    pauseNote:
      '일시 정지 중에는 새로 들어온 사진을 확인하지 않습니다. 다시 시작하면 폴더를 읽고 검사를 이어 갑니다.',
    pausedBody:
      '새 사진을 판정하지 않습니다. 대기 수는 마지막으로 폴더를 확인했을 때의 값입니다. 일시 정지 중에 들어온 파일은 다시 시작하면 확인합니다.',
    stopConfirmTitle: '실시간 검사를 중지하시겠습니까?',
    stopQueued: (n: number) => `검사 대기 중인 파일 ${num(n)}개는 판정하지 않습니다.`,
    stopConfirmBody:
      '새 사진을 더 이상 판정하지 않습니다. 마지막 폴더 확인 뒤에 들어온 파일은 대기 수에 포함되지 않습니다. 판정과 재검 기록은 중지한 뒤에도 확인할 수 있습니다.',
    stopKeep: '계속 지켜봄',
    cancelStop: '취소',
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
    title: '라인 키',
    intro: '프로젝트를 선택한 뒤 라인 키와 통보 방식(웹훅, 메일)을 설정하십시오.',
    jumps: '라인 연동 바로가기',
    context: (name: string) => `프로젝트 · ${name}`,
    webhook: '통보(웹훅)',
    mail: '통보(메일)',
    loading: '프로젝트 목록을 읽는 중입니다.',
    failed: '프로젝트 목록을 불러오지 못했습니다.',
    missing: '프로젝트를 찾을 수 없습니다. 목록에서 다시 선택하십시오.',
    choose: '프로젝트 선택',
    lead: '생산 라인의 장비나 프로그램이 사진 한 장씩 판정을 요청할 때 쓰는 키입니다. 키는 지정한 프로젝트의 단일 사진 판정에만 쓸 수 있고 한 키당 분당 120회까지 받습니다.',
    project: '프로젝트',
    projectPick: '프로젝트',
    noProjects: '프로젝트가 없습니다. 오늘 화면의 새 검사에서 프로젝트를 먼저 만드십시오.',
    create: '키 발급',
    /** 키 이름: 어느 장비·공정의 키인지 운영 현황과 경고에서 알아보게 한다 */
    name: '라인 키 이름',
    namePlaceholder: '예: 2라인 상부 카메라',
    nameLine: '줄바꿈과 제어 문자를 지우고 장비 이름을 한 줄로 입력하십시오.',
    nameUnreadable: '장비 이름에 읽을 수 있는 문자를 입력하십시오.',
    /** 이름이 비어 발급 단추가 꺼져 있는 까닭 */
    nameNeeded: '장비나 공정을 알아볼 이름을 입력하면 발급할 수 있습니다.',
    teamRequired:
      '혼자 쓰는 설치에서는 장비의 판정 요청을 받을 수 없습니다. 장비를 연결하려면 HTTPS로 팀 서버에 로그인한 뒤 해당 프로젝트에서 키를 발급하십시오.',
    teamOnly: '팀 서버에서만 사용 가능',
    soloKey:
      '이 창을 닫으면 키 원문을 다시 볼 수 없습니다. 실제 장비에는 팀 서버의 해당 프로젝트에서 발급한 키를 사용하십시오.',
    exampleAddress:
      'LINE_SERVER에 팀 서버의 HTTPS 주소를 설정하십시오. 프로젝트 번호와 운영 모델 번호도 해당 서버에서 확인하십시오.',
    settings: '키 설정',
    rename: '수정할 라인 키 이름',
    monitor: '사진 도착 감시',
    monitorHint: '정기적으로 사진을 보내는 장비에만 감시를 켜십시오.',
    soloMonitor:
      '이 설치에서는 장비의 사진을 받을 수 없습니다. 감시를 켜면 사진이 도착하지 않았다는 경고가 표시됩니다. 장비를 연결한 팀 서버에서 감시를 설정하십시오.',
    monitored: '도착 감시 중',
    unmonitored: '도착 감시 꺼짐',
    saveSettings: '키 설정 저장',
    settingsSaved: '키 설정을 저장했습니다.',
    changed: '키 설정이 바뀌어 저장하지 않았습니다. 입력한 내용을 현재 설정과 대조하십시오.',
    reviewed: (name: string, monitor: boolean) =>
      `현재 설정 · ${name} · ${monitor ? '도착 감시 중' : '도착 감시 꺼짐'}`,
    loadCurrent: '현재 설정 불러오기',
    replaceDraft: '현재 설정을 불러오면 입력한 이름과 감시 설정을 현재 값으로 바꿉니다.',
    versionMissing:
      '키의 설정을 확인하지 못했습니다. 목록을 다시 읽은 뒤 설정을 바꾸거나 회수하십시오.',
    reload: '발급한 키 다시 읽기',
    notRevoked:
      '라인 키의 설정이나 회수 상태가 바뀌어 회수하지 않았습니다. 발급한 키에서 장비 이름과 번호, 사진 도착 감시를 다시 확인하십시오.',
    revoking: '회수 결과를 확인하고 있습니다.',
    settingsFailed: '키 설정을 저장하지 못했습니다.',
    target: (project: string, name: string, id: string) =>
      `프로젝트 ‘${project}’ · ${name} (키 번호 ${id})`,
    unnamed: '이름 없음',
    fullId: '전체 번호 보기',
    issueAfterClose: '다음 키를 발급하려면 이 키를 복사한 뒤 발급 창을 닫으십시오.',
    issueAfterRead: '발급한 키 목록을 다시 읽은 뒤 발급할 수 있습니다.',
    revokedElsewhere:
      '이미 회수한 키이거나 이 프로젝트에 없는 키입니다. 취소한 뒤 발급한 키를 확인하십시오.',
    cancelSettings: '취소',
    creating: '발급하는 중…',
    createFailed: '키를 발급하지 못했습니다.',
    createUnknown:
      '키 발급 결과를 확인하지 못했습니다. 다시 발급하기 전에 발급한 키를 확인하십시오.',
    checkIssued: '발급한 키 확인',
    reviewIssued: (name: string) =>
      `‘${name}’의 발급 시각과 키 번호를 대조하십시오. 원문을 받지 못한 새 키가 있으면 쓰는 장비가 없는지 확인한 뒤 회수하십시오.`,
    issuedChecked: '발급 내역 확인 완료',
    settingsUnknown:
      '키 설정 저장 결과를 확인하지 못했습니다. 입력한 이름과 사진 도착 감시를 현재 설정과 대조하십시오.',
    revokeUnknown:
      '키 회수 결과를 확인하지 못했습니다. 발급한 키에서 위 번호의 상태가 ‘회수함’인지 확인하십시오.',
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
      '장비에 기록한 키 번호와 대조하십시오. 키 원문은 발급할 때만 볼 수 있습니다. 회수한 키도 목록에 남습니다.',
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
    /** 라인 연동을 제공하지 않는 버전에서 이전 버전의 키 */
    stateLeft: '회수하지 않음',
    revokeLeft: '회수한 키는 되돌릴 수 없습니다.',
    /** 그 카드에는 감시 설정이 없으므로 이름과 번호만 대조하라고 한다 */
    leftNotRevoked:
      '라인 키의 회수 상태가 바뀌어 회수하지 않았습니다. 목록에서 키 이름과 번호를 다시 확인하십시오.',
    /** 라인 연동을 제공하지 않는 버전의 머리 문장과 이름 */
    introNotices: '프로젝트를 선택한 뒤 통보 방식(웹훅, 메일)을 설정하십시오.',
    jumpsNotices: '통보 설정 바로가기',
    examplesTitle: '라인 PC 호출 예 (Python)',
    expand: '전체 코드 보기',
    fold: '코드 접기',
    select: '코드 전체 선택',
    examplesLead:
      '라인 PC에서 서버의 HTTPS 주소와 인증서를 확인하고 LINE_KEY에 발급한 라인 키를 설정하십시오.',
    connectionAdvice:
      'HTTP 401·403 또는 연결 오류가 나면 해당 부품을 재검으로 보내십시오. 라인 키와 서버 주소·인증서를 확인하고 재전송 전에 결정 기록을 대조하십시오.',
    requestId:
      'REQUEST_ID에는 사진마다 다른 요청 키를 지정하십시오. 영문 대소문자, 숫자와 ._:- 기호로 1~128자를 입력하십시오. 같은 프로젝트의 다른 장비와 키가 겹치지 않게 하십시오. 장비를 재시작해도 같은 요청을 다시 보낼 때만 같은 키를 씁니다.',
    partId:
      '같은 부품을 여러 장 찍으면 PART_ID에 같은 부품 번호를 넣으십시오. 앞뒤 공백 없이 1~128자를 쓰고, 다른 부품에는 새 번호를 지정하십시오. 번호를 모르면 설정하지 마십시오. 합격 응답에서 부품 번호를 대조할 수 없으면 재검을 표시합니다. 불합격과 재검은 그대로 표시합니다. 번호가 다르거나 판정이 바뀌면 결정 기록에서 부품 번호와 사진 해시를 확인하십시오.',
    retryGuide: '라인 판정 재전송 (새 탭)',
    modelNote: (name: string) =>
      `지금 지정한 운영 모델은 ‘${name}’입니다. 이 예의 MODEL은 해당 번호로 고정됩니다. 지정이 바뀌면 다시 확인하십시오.`,
    modelLoading: '운영 모델을 확인하는 중입니다.',
    modelFailed: '운영 모델을 확인하지 못했습니다. 지정 상태를 확인한 뒤 요청하십시오.',
    modelUndesignated:
      '운영 모델을 먼저 지정하십시오. 예시의 operating은 요청할 때 지정된 모델을 따릅니다.',
    modelNone:
      '학습을 마친 모델이 없습니다. 학습 결과를 확인하고 운영 모델을 지정한 뒤 요청하십시오.',
    examplesAfterIssue: '호출 예는 키를 발급한 뒤에 표시합니다.',
    failClosed:
      'TIMEOUT은 0초 초과 30초 이하로 정하십시오. 응답이 없거나 늦거나 사진과 맞지 않으면 재검으로 보내십시오. 실제 장비에도 별도의 완료 기한을 두십시오.',
    limits:
      '서버는 한 번에 사진 한 장을 판정합니다. 라인 키 하나당 분당 120회를 넘기면 HTTP 429로 거절합니다. 이때 해당 부품은 재검으로 보내십시오.',
    forbidden: '관리자만 키를 발급하고 회수할 수 있습니다.',
  },
  // 관리자: 결정 기록
  decisions: {
    title: '결정 기록과 통보',
    project: '프로젝트',
    projectPick: '프로젝트',
    noProjects: '프로젝트가 없습니다. 오늘 화면의 새 검사에서 프로젝트를 먼저 만드십시오.',
    range: '조회 기간',
    start: '시작일',
    end: '종료일',
    dayPlaceholder: 'yyyy-mm-dd',
    projectUnavailable: '이 프로젝트의 기록을 열 수 없습니다. 프로젝트와 접근 권한을 확인하십시오.',
    dayFailed: '서버의 날짜 기준을 불러오지 못했습니다. 연결을 확인한 뒤 다시 시도하십시오.',
    includesDeleted: '삭제한 검사의 결정 기록도 포함합니다.',
    future: (zone: string, day: string) =>
      `${zone} 기준으로 오늘은 ${day}입니다. 오늘 이후의 날짜에는 결정 기록이 없습니다.`,
    rangeNote: (zone: string) =>
      `날짜는 yyyy-mm-dd 형식으로 입력합니다. 시작일과 종료일을 모두 포함합니다. ${zone} · 매일 0시 기준입니다.`,
    dayInvalid: '날짜를 yyyy-mm-dd 형식으로 입력하십시오 (예: 2026-12-02).',
    all: '전체 기간',
    changePending: '조건을 바꿨습니다. 조회를 누르십시오.',
    fixDates: '시작일과 종료일을 확인한 뒤 조회하십시오.',
    rangeReversed: '시작일이 종료일보다 늦습니다.',
    query: '조회',
    loading: '결정 기록을 읽는 중입니다.',
    failed: '결정 기록을 읽지 못했습니다.',
    stale: '아래에는 마지막으로 읽은 결정 기록을 표시합니다.',
    empty: '이 기간에 기록된 결정이 없습니다.',
    time: '시각',
    name: '사진',
    source: '출처',
    verdict: '판정',
    reasons: '이유',
    photo: '사진 해시',
    noHash: '읽지 못함',
    history: '상세·판정 이력',
    details: '상세 보기',
    detailsTitle: '판정 상세',
    closeDetails: '판정 상세 닫기',
    openDetails: (name: string, id: string) => `${name} · 결정 번호 ${id} · 상세 보기`,
    decisionNumber: '결정 번호',
    noChanges: '이 검사에 사람이 남긴 판정 이력이 없습니다.',
    clock: (zone: string) => `시각은 ${zone} 기준입니다.`,
    openPhoto: '검사 사진 보기',
    openHistory: (name: string, id: string, said: string) =>
      `${name} · 결정 번호 ${id} · ${said} · 이력 보기`,
    editTitle: '판정 이력',
    closeHistory: '판정 이력 닫기',
    firstDecision: '최초 기록',
    /** 상세의 차례: 사진, 자동 판정과 그 이유, 확정한 사람, 나머지 */
    automatic: '자동 판정',
    people: '사람의 판정',
    rest: '기록 정보',
    current: '현재 결과',
    undo: '확정 되돌림',
    /** 다른 사람의 판정에 남긴 다른 의견 (되돌림이 아니다): 두 사람 확인의 다른 의견도 같다 */
    disagreement: '다른 의견 기록 (되돌림 아님)',
    /** 담당자가 서로 다른 판정 중 남길 판정과 사유를 기록했다 */
    settlement: (word: string) => `이견 정리 · ${word}`,
    decision: (word: string) => `${word} 확정`,
    /** 판정에 반영하지 않는 사람의 의견: 사진이 해당 부품의 것임을 증명할 수 없는 라인 기록 */
    goodOpinion: '양품 의견 (판정에 반영하지 않음)',
    settlementOpinion: '이견 정리 · 양품 의견',
    model: '모델',
    noActor: '작업자 기록 없음',
    partCheck: (who: string, when: string) => `부품을 직접 확인함 · ${who} · ${when}`,
    noTime: '시각 기록 없음',
    unknownChange: '판정 내용 기록 없음',
    editOrder: (zone: string) => `기록한 순서대로 표시합니다. 시각은 ${zone} 기준입니다.`,
    page: (n: number) => `${num(n)}쪽`,
    shown: (n: number) => `이 쪽 ${num(n)}건`,
    order: (newestFirst: boolean) => (newestFirst ? '최신 기록부터' : '오래된 기록부터'),
    oldest: '오래된 순으로 보기',
    newest: '최신순으로 보기',
    retryPage: (n: number) => `${num(n)}쪽 다시 불러오기`,
    rangeOfRows: (first: number, last: number) => `${num(first)}–${num(last)}번째 기록`,
    prev: '이전',
    next: '다음',
    sourceWord: { watch: '실시간', run: '폴더 검사', api: '라인', line: '라인' } as Record<
      string,
      string
    >,
    /** 첫 확정은 확인이다. 수정은 사람이 판정을 바꿨을 때만 쓴다. */
    confirmedBy: (who?: string) => (who ? `확인 · ${who}` : '확인'),
    changedTimes: (n: number) => `수정 ${num(n)}회`,
    exportTitle: '파일로 내보내기',
    exportLead:
      '위 기간의 결정을 표와 같은 순서로 처음부터 최대 1,000건씩 내려받습니다. 다음 쪽이 있으면 이어서 내려받으십시오.',
    exportSearchLead:
      '위 기간과 검색 조건에 맞는 기록을 최신순으로 최대 200건씩 내려받습니다. 다음 쪽이 있으면 이어서 내려받으십시오.',
    csv: 'CSV로 내려받기',
    jsonl: 'JSON 줄로 내려받기',
    csvNote: 'UTF-8 BOM이 붙은 CSV입니다. 스프레드시트에서 한글이 깨지지 않습니다.',
    jsonlNote: '한 줄에 결정 한 건입니다. 표본 확인이 끝나기 전까지 모델 판단은 가립니다.',
    exportMore: '남은 기록을 이어서 내려받으십시오.',
    exportedRows: (name: string, count: number | null) =>
      count === null ? name : `${name} · ${num(count)}건`,
    exportContinue: (n: number) => `다음 파일 내려받기 (최대 ${num(n)}건)`,
    exported: (name: string) => `${name} 파일을 내려받았습니다.`,
    exportFailed: '내려받지 못했습니다.',
    forbidden: '관리자만 볼 수 있는 화면입니다.',
  },
  webhook: {
    title: '통보(웹훅)',
    lead: '결정, 수정, 운영 알림을 이 HTTPS 주소로 한 건씩 보냅니다. 서버는 전송 대기열에 먼저 저장한 뒤 별도 작업자가 전송하므로 서버가 다시 시작해도 남아 있습니다.',
    url: '수신 주소',
    urlHint:
      '사용자 이름과 암호가 없는 HTTPS 주소를 입력하십시오. 사내 수신 주소는 설치 관리자가 허용 목록에 등록해야 합니다.',
    save: '저장',
    saving: '저장하는 중…',
    off: '통보 끄기',
    replace: '통보 설정 교체',
    reentryTitle: '수신 주소 재등록 필요',
    reentryBody: (n: number) =>
      `판정 통보 수신 주소가 복원되지 않았습니다. 주소와 서명 암호를 다시 등록해 주십시오. 통보 ${num(n)}건을 보관하고 있으며, 수신 주소를 저장하면 접수한 순서대로 그 주소로 보냅니다. 이 프로젝트에서 통보를 더 이상 보내지 않으면 ‘통보 끝내기’를 누르십시오.`,
    end: '통보 끝내기',
    confirmEnd: '이 프로젝트의 통보를 끝내시겠습니까?',
    confirmEndNote: (name: string, n: number) =>
      `프로젝트 ‘${name}’에 보관한 통보 ${num(n)}건 가운데 결정과 시험 통보를 삭제하고 더 이상 통보를 보내지 않습니다. 처리한 사람과 시각을 접근 기록에 남깁니다.`,
    confirmReentry: '보관한 통보를 이 주소로 보내시겠습니까?',
    confirmReentryNote: (name: string, n: number, target: string) =>
      `프로젝트 ‘${name}’에 보관한 통보 ${num(n)}건을 접수한 순서대로 보냅니다. 새 서명 암호를 발급하므로 저장한 뒤 바로 수신 서버에 등록하십시오. 수신 주소 · ${receiverAddress(target)}`,
    confirmOff: '통보를 끄시겠습니까?',
    confirmChange: '통보 설정을 교체하시겠습니까?',
    confirmSame: '같은 주소의 서명 암호를 교체하시겠습니까?',
    confirmResume: '보류한 운영 알림을 이 주소로 보내시겠습니까?',
    confirmNote: (
      name: string,
      n: number,
      failed: number,
      previous: string | null,
      target: string | null,
    ) => {
      const pending = `프로젝트 ‘${name}’의 전송 대기 ${num(n)}건, 운영 알림 전송 실패 ${num(failed)}건입니다.`;
      const address = target ? receiverAddress(target) : null;
      const destination = address ? ` 수신 주소 · ${address}` : '';
      if (!previous)
        return `${pending} 새 서명 암호를 발급합니다. 전송 대기 중이거나 전에 실패한 운영 알림이 이 주소로 전송될 수 있습니다.${destination}`;
      return `${pending} 이전 서명 암호와 최근 전송 시도 기록을 지웁니다. 대기 중인 결정과 시험 통보를 삭제합니다. 보내지 못한 운영 알림은 남아 다음 수신 주소로 갈 수 있습니다.${destination}`;
    },
    keep: '유지',
    stale:
      '통보 설정이 바뀌었습니다. 현재 설정을 불러와 확인하십시오. 입력 중인 내용은 사라집니다.',
    reload: '현재 설정 불러오기',
    closeSecret: '서명 암호 닫기',
    saved: '통보를 켰습니다.',
    savedOff: '통보를 껐습니다.',
    secretTitle: '서명 암호는 지금 한 번만 볼 수 있습니다',
    secretBody:
      '수신 서버에 이 암호를 등록하고 전송 번호와 시각을 포함한 서명을 확인하십시오. 아래 ‘수신 확인과 재전송 기준’에서 확인 방법을 볼 수 있습니다. 서버는 이 암호를 다시 보여 주지 않습니다.',
    secret: '서명 암호',
    changeNote:
      '같은 주소를 다시 저장해도 서명 암호가 바뀝니다. 수신 서버에도 새 암호를 적용하십시오. 대기 중이거나 전송에 실패한 운영 알림은 새 설정으로 보낼 수 있습니다.',
    retryNote:
      '같은 통보가 여러 번 도착할 수 있습니다. 수신 서버에서 서명을 확인한 뒤 프로젝트와 전송 번호가 같으면 한 번만 처리하십시오.',
    retryGuide: '수신 확인과 재전송 기준',
    signature:
      'X-Modu-Timestamp 값, 마침표(.), X-Modu-Delivery-Id 값, 마침표(.), JSON 원문 바이트를 이 순서로 이어 붙입니다. 두 머리글의 값은 ASCII로 읽습니다. 서명 암호로 HMAC-SHA256을 계산하고 16진 문자열을 X-Modu-Signature-V2와 대조하십시오.',
    duplicate:
      '시각이 허용 범위 안에 있는지 확인하고 프로젝트와 전송 번호(X-Modu-Delivery-Id)를 함께 기록하십시오. 결정·수정 통보에서는 판정 번호(decisionId)와 판정 이력도 확인합니다.',
    originalSignature:
      '기존 X-Modu-Signature는 서명 암호로 JSON 원문 바이트에만 HMAC-SHA256을 적용한 16진 문자열입니다. 전송 번호와 시각은 이 서명으로 확인할 수 없습니다.',
    decisionRetry:
      '2xx 응답을 받지 못하면 결정·수정 통보와 시험 통보는 2초부터 최대 1시간까지 간격을 늘려 다시 보냅니다.',
    alertRetry:
      '운영 알림은 한 차례에 최대 10회 시도합니다. 모두 실패하면 첫 실패부터 7일 동안 한 시간 간격으로 다시 시도합니다. 기한이 지나면 서버 관리자가 운영 현황에서 다시 전송을 요청할 수 있습니다.',
    statusTitle: '전송 상태',
    statusLoading: '전송 상태를 읽는 중입니다.',
    statusFailed: '전송 상태를 읽지 못했습니다.',
    stateLabel: '통보',
    stateOn: '켜짐',
    stateOff: '꺼짐',
    stateReentry: '수신 주소 재등록 필요',
    pending: '전송 대기',
    pendingCount: (n: number) => (n === 0 ? '없음' : `${n.toLocaleString('ko-KR')}건`),
    failures: (n: number) =>
      `운영 알림 전송 실패 ${num(n)}건입니다. 운영 현황에서 전송 번호와 마지막 실패 시각을 확인하십시오.`,
    held: (n: number) =>
      `운영 알림 ${num(n)}건의 전송을 보류했습니다. 수신 주소를 저장하면 보류한 알림을 이 주소로 전송합니다.`,
    pendingNote:
      '아직 전송하지 못한 통보가 있습니다. 최근 전송 시도에서 전송 번호와 실패 원인을 확인하십시오.',
    test: '시험 전송',
    testing: '보내는 중…',
    unsaved: '시험 전송을 하려면 변경한 수신 주소를 먼저 저장하거나 저장한 주소로 되돌리십시오.',
    undo: '저장한 주소로 되돌리기',
    testNote:
      '실제 판정과 구별되는 시험 본문(type: test)을 같은 서명으로 보냅니다. 결정 기록에는 남지 않습니다.',
    testQueued: '시험 전송을 접수했습니다. 수신 서버의 응답을 확인하고 있습니다.',
    testUnknown:
      '최근 20건에서 이 번호의 결과를 확인할 수 없습니다. 수신 서버의 기록을 대조하십시오.',
    testFailed: '시험 전송을 접수하지 못했습니다.',
    testNumber: (id: number) => `시험 전송 번호 ${id}`,
    testReceived: '시험 전송을 접수했습니다. 수신 서버가 통보를 받았습니다.',
    testRefused:
      '시험 전송을 접수했으나 수신 서버가 받지 못했습니다. 아래 전송 결과와 수신 주소를 확인하십시오.',
    attemptsTitle: '최근 전송 시도 (최대 20건)',
    noAttempts: '아직 전송을 시도한 기록이 없습니다.',
    attemptTime: (zone: string) => `시각 (${zone})`,
    attemptKind: '통보 종류',
    attemptName: (type?: string | null) => {
      if (type === 'test') return '시험 통보';
      if (type === 'decision') return '결정·수정';
      const names = overview.deliveryFailures.types;
      return type && Object.hasOwn(names, type) ? names[type as keyof typeof names] : '종류 미확인';
    },
    attemptNo: '전송',
    attemptResult: '결과',
    attemptLabel: (id: number, n: number) => `#${id} · ${n}번째 시도`,
    attemptText: (status: number | null, error: string | null) => {
      if (status !== null && status >= 200 && status < 300 && !error)
        return `성공 (HTTP ${status})`;
      // 보내지 않고 내린 통보다. 실패가 아니므로 다시 보낼 필요가 없다.
      if (error === 'superseded') return '보내지 않음: 같은 사진의 최신 판정 통보로 대신합니다';
      if (error === 'record_missing')
        return '보내지 않음: 판정 기록이 없어 합격으로 통보할 근거가 없습니다';
      if (error === 'notice_rewritten')
        return '보내지 않음: 저장된 통보를 읽을 수 없어 현재 판정을 새 통보로 보냅니다';
      if (error === 'notice_unreadable')
        return '보내지 않음: 저장된 통보를 읽을 수 없습니다. 운영 현황에서 확인하십시오';
      if (error === 'restored_pass_held')
        return '보내지 않음: 복원한 뒤 사람이 다시 판정하지 않은 사진입니다. 운영 현황에서 확인하십시오';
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
  /** notices: 라인 연동을 제공하지 않는 버전에서 같은 화면의 이름 */
  nav: { keys: '라인 연동', notices: '통보 설정', decisions: '결정 기록' },
  examples: {
    /** 사진 한 장의 판정을 확인하는 예시. 실제 장비에서는 전체 처리 시간에 별도의 기한을 둔다. */
    python: (server: string, project: string, model: string) =>
      [
        'import os',
        'import re',
        'import sys',
        'import time',
        'import requests',
        'from hashlib import sha256',
        '',
        server.startsWith('https://')
          ? `SERVER = ${JSON.stringify(server)}`
          : 'SERVER = os.environ.get("LINE_SERVER", "").rstrip("/")',
        `PROJECT = ${JSON.stringify(project)}`,
        `MODEL = ${JSON.stringify(model)}`,
        'TIMEOUT = 5  # 서버 추론 한도와 응답을 판정에 쓸 수 있는 기한(초)',
        '',
        'class SetupError(Exception):',
        '    pass',
        '',
        'verdict = "재검"',
        'started = time.monotonic()',
        'try:',
        '    if not SERVER.startswith("https://"):',
        '        raise SetupError("HTTPS 주소를 확인하십시오.")',
        '    if not os.environ.get("LINE_KEY", "").strip():',
        '        raise SetupError("이 프로젝트에서 발급한 라인 키를 LINE_KEY에 설정하십시오.")',
        '    request_id = os.environ.get("REQUEST_ID", "")',
        '    if not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", request_id):',
        '        raise SetupError("REQUEST_ID에 영문자, 숫자와 ._:- 기호로 1~128자를 입력하십시오.")',
        '    params = {"timeoutSeconds": TIMEOUT}',
        '    part = os.environ.get("PART_ID")',
        '    if part is not None:',
        '        if not part or len(part) > 128 or part.strip() != part or not part.isprintable():',
        '            raise SetupError("PART_ID에 앞뒤 공백 없이 1~128자를 입력하십시오.")',
        '        params["partId"] = part',
        '    with open("photo.jpg", "rb") as photo:',
        '        data = photo.read()',
        '    response = requests.post(',
        '        f"{SERVER}/api/v2/projects/{PROJECT}/models/{MODEL}/infer",',
        '        params=params,',
        '        files={"file": ("photo.jpg", data)},',
        '        headers={"Authorization": "Bearer " + os.environ["LINE_KEY"],',
        '                 "Idempotency-Key": request_id},',
        '        timeout=TIMEOUT, allow_redirects=False,',
        '    )',
        '    if response.status_code in (401, 403):',
        '        raise SetupError(f"판정 요청 실패 {response.status_code}. "',
        '                         "라인 키와 서버 주소·인증서를 확인하십시오. "',
        '                         "이 프로젝트의 키가 회수되지 않았는지 확인하십시오.")',
        '    d = response.json()',
        '    if response.status_code != 200:',
        '        print("판정 요청 실패", response.status_code, file=sys.stderr)',
        '        code = d.get("code") if isinstance(d, dict) else None',
        '        if response.status_code == 409 and code == "redesignation_confirmation_required":',
        '            print("운영 모델을 다시 지정했습니다. 새 요청 키로 사진을 제출하십시오.",',
        '                  file=sys.stderr)',
        '        elif response.status_code == 409 and code == "model_not_designated":',
        '            print("다시 보내기 전에 운영 모델과 결정 기록을 대조하십시오.", file=sys.stderr)',
        '        elif response.status_code == 409 and code == "idempotency_conflict":',
        '            print("이전 요청과 다릅니다. 요청 키와 검사 조건을 대조하십시오.", file=sys.stderr)',
        '        elif response.status_code == 503 and code == "decision_pending":',
        '            print("판정 대기 중입니다. 같은 요청 키와 사진으로 확인하십시오.", file=sys.stderr)',
        '        elif response.status_code == 429:',
        '            print("라인 키 하나당 분당 120회 제한과 연결 상태를 확인하십시오.", file=sys.stderr)',
        '    if response.status_code == 200 and part is not None:',
        '        if not isinstance(d, dict) or d.get("partId") != part:',
        '            print("응답에서 부품 번호를 대조할 수 없습니다. "',
        '                  "결정 기록에서 부품 번호와 사진 해시를 확인하십시오.", file=sys.stderr)',
        '        elif d.get("changedAfterFirstReply") is not None:',
        '            print("판정이 바뀌었습니다. 변경 이력에 요약된 최초 응답에서 부품 번호를 대조할 수 없습니다. "',
        '                  "결정 기록에서 부품 번호와 사진 해시를 확인하십시오.", file=sys.stderr)',
        '    if (response.status_code == 200 and isinstance(d, dict)',
        '            and d["project"] == PROJECT and d["source"] == "api"',
        '            and d["name"] == "photo.jpg" and data',
        '            and d["photoHash"] == sha256(data).hexdigest()',
        '            and isinstance(d["decisionId"], str) and d["decisionId"].strip()',
        '            and isinstance(d["modelId"], str) and d["modelId"].strip()',
        '            and (MODEL == "operating" or d["modelId"] == MODEL)',
        '            and d["verdict"] in ("합격", "불합격", "재검")',
        '            and time.monotonic() - started < TIMEOUT):',
        '        # 합격은 서버가 이 요청 키로 저장한 부품 번호(partId)가 보낸 번호와 같을 때만 씁니다.',
        '        # 불합격과 재검은 그대로 씁니다.',
        '        if d["verdict"] != "합격" or d.get("partId") == part:',
        '            verdict = d["verdict"]',
        '        else:',
        '            print("응답의 부품 번호가 보낸 번호와 달라 합격으로 처리하지 않습니다.", file=sys.stderr)',
        'except SetupError as error:',
        '    print(error, file=sys.stderr)',
        'except requests.RequestException:',
        '    print("서버의 응답을 확인할 수 없습니다. 라인 키와 서버 주소·인증서를 확인하십시오.",',
        '          "재전송 전에 결정 기록을 대조하십시오.", file=sys.stderr)',
        'except (OSError, KeyError, ValueError):',
        '    print("사진과 연결 설정, 요청 키, 부품 번호, 응답 형식을 확인하십시오.", file=sys.stderr)',
        'print(verdict)',
      ].join('\n'),
  },
};
