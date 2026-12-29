/**
 * 메일 통보와 사내 계정 로그인(OIDC)의 문구. 어조와 용어는 messages.ts의 용어집을 따른다.
 * 운영 알림의 이름은 messages.operation.ts의 deliveryFailures.types와 같게 쓴다.
 */
import type { MailAttempt } from './api/alertMail';
import { particle } from './domain/josa';
import { num } from './domain/num';

const count = (n: number) => `${n.toLocaleString('ko-KR')}건`;

export const deliveryHistory = {
  testStorage:
    '시험 요청 결과를 확인하지 못했습니다. 다시 보내기 전에 최근 전송 시도를 확인하십시오.',
  saveStorage: '주소 설정과 전송 대기를 다시 확인하십시오.',
  unknownTest: '같은 번호의 기록은 있지만 시험 전송인지 확인되지 않았습니다.',
  unknownRetry: '같은 번호의 새 기록은 있지만 이 운영 알림인지 확인되지 않았습니다.',
  nextRound:
    '운영 알림을 다시 접수하면 같은 전송 번호로 시도 횟수를 1부터 다시 셉니다. 가장 최근 결과가 위에 있습니다.',
  title: '마지막으로 읽은 전송 기록',
  draft:
    '입력한 주소는 마지막으로 읽은 값과 다릅니다. 상태를 다시 읽은 뒤 저장 여부를 확인하십시오.',
  note: '조회가 끊기기 전의 기록입니다. 현재 전송 상태는 다시 읽은 뒤 확인하십시오.',
};

export function coverageLines(value: MailAttempt['coverage']): string[] {
  if (!value) return [];
  const { total, acceptedEarlier, refused } = value;
  const current = total - acceptedEarlier;
  const lines: string[] = [];
  if (acceptedEarlier) lines.push(`이전 시도에서 수락한 주소 ${num(acceptedEarlier)}개`);
  if (current && refused !== null) {
    lines.push(
      refused > 0
        ? `이번에 보낸 주소 ${num(current)}개 중 ${num(refused)}개 거절 · ${num(current - refused)}개 수락`
        : `이번에 보낸 주소 ${num(current)}개 모두 수락`,
    );
  }

  return lines;
}

export const mail = {
  title: '통보(메일)',
  lead: '자동 불합격 중지, 검사 입력 중지, 카메라 멈춤 의심, 예약 백업 실패·기한 초과, 저장 공간 부족, 운영 모델 지정 해제, 현장 판정 변화 감지를 메일로 보냅니다. 판정 결과는 메일로 보내지 않습니다.',
  serverTitle: '메일 중계 서버',
  serverNote: '메일 중계 서버는 설치 관리자가 서비스 환경에서 정합니다.',
  serverMissing:
    '메일 중계 서버가 설정되지 않았습니다. 설치 관리자에게 서비스 환경 설정을 요청하십시오.',
  serverProblem: '서비스 환경의 메일 설정을 확인해야 합니다.',
  host: '서버',
  security: '연결 보호',
  securityText: {
    starttls: 'STARTTLS (인증서 확인)',
    tls: 'TLS (인증서 확인)',
    none: '암호화 없음',
  },
  insecure:
    '이 중계 서버와의 연결은 암호화되지 않습니다. 공장 내부망의 전용 중계 서버에서만 쓰십시오.',
  sender: '보내는 주소',
  authentication: '중계 서버 인증',
  authenticated: '사용',
  anonymous: '사용하지 않음',
  recipients: '받을 주소',
  recipientsHint:
    '한 줄에 하나씩 최대 20개를 입력하십시오. 담당자 개인 주소보다 교대조가 함께 보는 공용 주소를 권장합니다.',
  recipientsPlaceholder: '예: 품질팀 공용 주소',
  save: '받을 주소 저장',
  saving: '저장하는 중…',
  off: '메일 통보 끄기',
  confirmOff: '메일 통보를 끄시겠습니까?',
  confirmChange: '보내지 못한 알림을 새 주소로 보내시겠습니까?',
  confirmRecipients: (name: string, n: number, failed: number, recipients: string[]) =>
    `프로젝트 ‘${name}’의 전송 대기 ${count(n)}, 운영 알림 전송 실패 ${count(failed)}입니다. 대기 중이거나 전에 실패한 운영 알림은 새 주소로 전송될 수 있습니다. 같은 전송 번호로 이미 수락한 주소는 제외합니다. 이전 주소로 보낸 시험 메일은 다시 보내지 않습니다. 받을 주소 · ${recipients.join(', ')}`,
  confirmNote: (name: string, n: number, failed: number) =>
    `프로젝트 ‘${name}’의 전송 대기 ${count(n)}, 운영 알림 전송 실패 ${count(failed)}입니다. 받을 주소를 지우고 전송 대기열을 비웁니다. 전송 실패 목록은 남습니다. 이미 중계 서버로 보낸 메일은 취소할 수 없습니다.`,
  keep: '유지',
  stale: '받을 주소가 바뀌었습니다. 현재 주소를 불러와 확인하십시오. 입력 중인 내용은 사라집니다.',
  reload: '현재 주소 불러오기',
  saved: (n: number) => `받을 주소 ${num(n)}개를 저장했습니다.`,
  savedOff: '메일 통보를 껐습니다.',
  invalid: (value: string) => `메일 주소 형식이 아닙니다: ${value}`,
  tooMany: '받을 주소는 20개까지 입력할 수 있습니다.',
  failed: '저장하지 못했습니다.',
  statusTitle: '메일 전송 상태',
  statusLoading: '메일 전송 상태를 읽는 중입니다.',
  statusFailed: '메일 전송 상태를 읽지 못했습니다.',
  stateLabel: '메일 통보 설정',
  stateOn: '켜짐',
  stateOff: '꺼짐',
  unavailable: '켜짐 · 전송 불가',
  relayRequired: '중계 서버 설정을 복구한 뒤 받을 주소를 확인하고 시험 메일을 보내십시오.',
  retained:
    '저장된 받을 주소는 그대로입니다. 메일 통보를 끄면 저장된 주소와 전송 대기열을 지웁니다.',
  addressDraft: '입력한 주소는 아직 저장되지 않았습니다.',
  savedAddresses: (n: number) => `저장된 받을 주소 ${num(n)}개 보기`,
  changedBy: (who: string, when: string) => `${who} · ${when}`,
  changedLabel: '마지막 변경',
  pending: '전송 대기',
  pendingCount: (n: number) => (n === 0 ? '없음' : count(n)),
  pendingNote:
    '아직 보내지 못한 알림이 있습니다. 중계 서버가 받지 않으면 2초부터 최대 1시간까지 간격을 늘려 다시 보냅니다.',
  rules:
    '같은 상태가 이어지면 알림을 한 번만 만듭니다. 운영 알림은 중계 서버가 아직 수락하지 않은 주소로만 다시 보냅니다. 한 차례에 최대 10회 시도합니다. 계속 실패하면 운영 현황에 표시하고 첫 실패 후 7일 동안 한 시간 간격으로 다시 시도합니다.',
  test: '시험 메일 보내기',
  unsaved: '시험 메일을 보내려면 변경한 받을 주소를 먼저 저장하십시오.',
  testing: '보내는 중…',
  testNote: '받을 주소 모두에게 시험 메일 한 통을 보냅니다. 시험 메일은 다시 보내지 않습니다.',
  testQueued: '시험 메일을 접수했습니다. 중계 서버의 응답을 확인하고 있습니다.',
  testUnknown:
    '최근 20건에서 이 번호의 결과를 확인할 수 없습니다. 중계 서버의 기록을 대조하십시오.',
  testFailed: '시험 메일을 접수하지 못했습니다.',
  testSent: '중계 서버가 모든 주소로 보낼 시험 메일을 받았습니다.',
  testPartial: '일부 주소로만 보냈습니다. 중계 서버에서 거절한 주소를 확인한 뒤 다시 시험하십시오.',
  testNumber: (id: number) => `시험 메일 전송 번호 ${id}`,
  attemptsTitle: '최근 메일 전송 시도 (최대 20건)',
  noAttempts: '아직 메일을 보낸 기록이 없습니다.',
  attemptTime: (zone: string) => `시각 (${zone})`,
  attemptKind: '알림',
  attemptNo: '전송',
  attemptResult: '결과',
  attemptLabel: (id: number, n: number) => `#${id} · ${n}번째 시도`,
  types: {
    input_stopped: '검사 입력 중지',
    frozen_camera: '카메라 멈춤 의심',
    backup_failed: '예약 백업 실패',
    backup_overdue: '백업 기한 초과',
    low_disk_space: '저장 공간 부족',
    daily_rejections: '오늘 검사 불합격 비율 높음',
    inspection_on_cpu: '검사 판정 장치 변경',
    certificate_ending: '서버 인증서 만료',
    designation_removed: '운영 모델 지정 해제',
    model_files_changed: '운영 모델 파일 변경',
    drift_alert: '현장 판정 변화 감지',
    drift_watch: '사진 변화 감지',
    reject_suspended: '자동 불합격 중지',
    pass_copy_missing: '거둔 합격의 사본 없음',
    line_pass_withdrawn: '라인 합격의 근거 판정 변경',
    passes_changed: '여러 기록의 합격 변경',
    copies_confirm: '검사 사본 정리 확인 필요',
    copies_not_written: '검사 사본 저장 대기',
    backups_unreadable: '최근 백업을 읽을 수 없음',
    test: '시험 메일',
  } as Record<string, string>,
  coverage: (value: MailAttempt['coverage']) => coverageLines(value).join(' · '),
  reviewRefused: (n: number) => `거절한 주소 ${num(n)}개 보기`,
  routeChanged: '주소 설정이 바뀌었습니다.',
  receiptLookup:
    '주소 설정이 바뀐 경우에는 전송 번호와 시각을 중계 서버 기록과 대조해 거절한 주소를 확인하십시오.',
  storedAddresses: '전송 당시 저장된 주소입니다.',
  result: (result: MailAttempt['result'], error?: string | null, reply?: number | null) => {
    if (result === 'already_accepted')
      return '중계 서버가 현재 주소를 모두 수락한 기록이 있어 다시 보내지 않았습니다.';
    if (result === 'sent') return '전송함';
    if (result === 'partial') return '일부 주소만 전송함 (중계 서버가 거절한 주소가 있습니다)';
    const code = reply ? ` (응답 ${reply})` : '';
    const reason: Record<string, string> = {
      connect_failed: '중계 서버에 연결하지 못했습니다',
      timeout: '중계 서버의 응답 시간이 지났습니다',
      tls_failed: '암호화 연결 또는 인증서 확인에 실패했습니다',
      tls_unavailable: '중계 서버가 STARTTLS를 지원하지 않습니다',
      auth_failed: '중계 서버 인증에 실패했습니다',
      auth_unavailable: '중계 서버가 인증을 지원하지 않습니다',
      credentials_unavailable: '중계 서버 암호 파일을 읽지 못했습니다',
      sender_refused: '중계 서버가 보내는 주소를 거절했습니다',
      recipients_refused: '중계 서버가 이번에 보낸 주소를 모두 거절했습니다',
      rejected: '중계 서버가 메일을 거절했습니다',
      not_configured: '메일 중계 서버가 설정되지 않았습니다',
      recipients_unreadable:
        '저장된 받을 주소를 읽을 수 없습니다. 통보(메일)에서 주소를 다시 저장하십시오',
      notice_unreadable:
        '저장된 메일을 읽을 수 없어 대기열에서 뺐습니다. 운영 현황에서 확인하십시오',
      route_changed: '받을 주소가 바뀌어 시험 메일을 보내지 않았습니다. 현재 주소를 확인하십시오',
    };
    return `실패: ${reason[error ?? ''] ?? '보내지 못했습니다'}${code}`;
  },
  failures: {
    loading: '메일 통보 전송 실패 여부를 확인하는 중입니다.',
    unavailable: '메일 통보 전송 실패 여부를 확인하지 못했습니다.',
    title: '메일 통보 전송 실패',
    retried: '메일 통보 전송 실패 후 재전송',
    retrying: '메일 통보 재전송 대기',
    blocked: '메일 통보 전송 불가',
    relay:
      '메일 중계 서버 설정을 확인할 수 없어 전송할 수 없습니다. 설치 관리자에게 설정 복구를 요청하십시오.',
    recipients: '메일 통보가 꺼져 있습니다. 전송하려면 먼저 받을 주소를 저장하십시오.',
    disabled: '메일 통보가 꺼져 있습니다. 서버 관리자에게 받을 주소 등록을 요청하십시오.',
    partial:
      '중계 서버가 일부 주소만 수락했습니다. 이미 수락한 주소에는 같은 전송 번호로 다시 보내지 않습니다.',
    lead: '메일 중계 서버와 받을 주소를 확인한 뒤 다시 보내십시오.',
    request: '관리자에게 전송 번호를 알려 메일을 다시 보내도록 요청하십시오.',
    settings: '메일 설정 확인',
    unknown: '메일 통보',
    delivery: (id: number) => `메일 전송 번호 ${id}`,
    detail: (at: string, attempts: number, zone: string) =>
      `마지막 실패 (${zone}) ${at} · ${num(attempts)}회 시도`,
    retry: '메일 다시 보내기',
    queued: '메일을 다시 보내도록 접수했습니다.',
    retryFailed: '메일을 다시 보내도록 접수하지 못했습니다.',
  },
} as const;

export const sso = {
  signIn: (name: string) => `${name}${particle(name, '으로/로')} 로그인`,
  or: '또는',
  loginLead: (name: string) =>
    `${name}${particle(name, '으로/로')} 로그인하거나, 관리자가 만든 아이디와 비밀번호로 로그인하십시오.`,
  localTitle: '아이디와 비밀번호',
  redirecting: '이동하는 중…',
  errors: {
    disk_nearly_full:
      '서버 저장 공간이 부족해 사내 계정 로그인을 완료하지 못했습니다. 서버 관리자에게 공간 확보를 요청한 뒤 다시 시도하십시오.',
    sso_not_linked:
      '이 사내 계정은 모두비전 계정에 연결되어 있지 않습니다. 비밀번호로 로그인한 뒤 계정 메뉴에서 사내 계정을 연결하거나 관리자에게 문의하십시오.',
    sso_pending_approval:
      '계정 사용 신청을 받았습니다. 관리자가 사용자 관리에서 승인하면 사내 계정으로 로그인할 수 있습니다.',
    sso_disabled: '사용 중지된 계정입니다. 관리자에게 문의하십시오.',
    sso_username_taken:
      '같은 로그인 아이디의 계정이 이미 있습니다. 그 계정에 비밀번호로 로그인한 뒤 계정 메뉴에서 사내 계정을 연결하십시오.',
    sso_linked_elsewhere: '이 사내 계정은 이미 다른 모두비전 계정에 연결되어 있습니다.',
    sso_already_linked:
      '이 계정에는 이미 다른 사내 계정이 연결되어 있습니다. 먼저 연결을 해제하십시오.',
    sso_cancelled: '사내 계정 로그인을 취소했습니다.',
    sso_expired: '로그인 요청이 만료되었습니다. 다시 시도하십시오.',
    sso_unavailable:
      '사내 계정 서버에 연결하지 못했습니다. 잠시 뒤 다시 시도하거나 비밀번호로 로그인하십시오.',
    sso_busy: '로그인 요청이 많습니다. 잠시 뒤 다시 시도하십시오.',
    sso_unconfigured: '사내 계정 로그인이 설정되지 않았습니다.',
    sso_failed: '사내 계정의 신원을 확인하지 못했습니다. 다시 시도하거나 관리자에게 문의하십시오.',
  } as Record<string, string>,
  linkElsewhere: (address: string) =>
    `이 주소에서는 사내 계정을 연결할 수 없습니다. ${address} 주소로 로그인한 뒤 연결하십시오.`,
  checkResult: '사내 계정 로그인 또는 연결 결과를 확인하지 못했습니다.',
  linked: '사내 계정을 연결했습니다. 다음부터 사내 계정으로 로그인할 수 있습니다.',
  dismiss: '닫기',
  menuLink: (name: string) => `${name} 연결`,
  menuLinked: (name: string) => `${name} 연결됨`,
  menuUnlink: '연결 해제',
  unlinkNoPassword:
    '비밀번호가 없는 계정은 연결을 해제할 수 없습니다. 서버 관리자에게 임시 비밀번호를 요청하십시오.',
  alreadyUnlinked:
    '사내 계정 연결이 이미 해제되었거나 연결된 계정이 없습니다. 화면을 새로 고쳐 연결 상태를 확인하십시오.',
  unlinkUnknown:
    '사내 계정 연결 해제 결과를 확인하지 못했습니다. 화면을 새로 고쳐 연결 상태를 확인하십시오.',
  unlinked: '사내 계정 연결을 해제했습니다.',
  linkFailed: '사내 계정 연결을 시작하지 못했습니다.',
  linkPassword: '현재 비밀번호',
  linkPasswordNote: (name: string) =>
    `본인 확인을 위해 비밀번호를 다시 입력하십시오. 이어서 ${name} 로그인 화면으로 이동합니다.`,
  renew: (name: string) => `${name}${particle(name, '으로/로')} 다시 로그인`,
  renewNote: '다시 로그인한 뒤 같은 화면으로 돌아옵니다. 저장하지 않은 입력은 사라집니다.',
  colSignIn: '로그인 방식',
  signInPassword: '비밀번호',
  signInSso: (name: string) => name,
  signInBoth: (name: string) => `비밀번호, ${name}`,
  statePending: '승인 대기 (사내 계정 신청)',
  approve: '승인',
  unlink: (name: string) => `${name} 연결 해제`,
  unlinkDone: '사내 계정 연결을 해제했습니다.',
  pendingNote:
    '승인 대기 계정은 사내 계정으로 처음 로그인한 사람입니다. 승인하면 다른 구성원 계정과 같이 각 프로젝트의 기본 권한을 받으며, 서버 관리자가 되지 않습니다. 개별 권한은 프로젝트 설정에서 바꿉니다.',
} as const;
