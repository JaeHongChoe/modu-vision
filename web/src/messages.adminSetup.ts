/**
 * 관리자 설정 문구: 관리 요약, 사전 학습 파일(올리기·승인), 백업 기록, GPU 화면의 장치 안내.
 * 어조는 합니다체, 버튼·제목은 짧은 명사구. 용어는 messages.ts의 용어집을 따른다.
 */
import type { BackupOverview, PretrainedFile } from './api/generated';
import { num } from './domain/num';

type FileState = PretrainedFile['state'];
type Kind = 'manual' | 'scheduled' | 'upgrade';
const ko = (n: number) => n.toLocaleString('ko-KR');

export const summary = {
  group: '개요',
  nav: '요약',
  title: '관리 요약',
  lead: '사용자, 저장 공간, 백업, GPU, 알림과 사전 학습 파일의 지금 상태입니다. 확인이 필요한 항목이 먼저 보입니다. 30초마다 새로 읽습니다.',
  loading: '관리 요약을 읽는 중입니다.',
  failed: '관리 요약을 읽지 못했습니다. 각 관리 화면에서 상태를 확인하십시오.',
  open: '열기',
  tone: { ok: '정상', warn: '확인 필요', info: '참고' } as const,
  version: (v: string) => `실행 중인 버전 ${v}`,
  users: {
    title: '사용자',
    single: '로그인 없는 단일 사용자 설치입니다. 사용자 계정이 없습니다.',
    value: (active: number, admins: number) => `사용 중 ${ko(active)}명 · 관리자 ${ko(admins)}명`,
    disabled: (n: number) => `사용 중지 ${ko(n)}명`,
    approval: (count: number) => `사내 계정 승인 대기 ${ko(count)}명`,
    enabledApproval: (count: number) => `사용 허용 계정 중 사내 계정 승인 대기 ${ko(count)}명`,
    enabled: (enabled: number, admins: number) =>
      `사용 허용 ${ko(enabled)}명 · 관리자 ${ko(admins)}명`,
    withoutLogin: (count: number) =>
      `사용 허용 계정 중 로그인 방법 없음 ${ko(count)}명 · 임시 비밀번호가 필요합니다.`,
    pending: (n: number) => `임시 비밀번호 변경 대기 ${ko(n)}명`,
    proxyAddress:
      '역방향 프록시가 접속한 기기의 주소를 보내지 않습니다. 로그인 시도 한도를 모든 사용자가 함께 씁니다. 프록시 설정에 X-Forwarded-For 머리글을 추가하십시오.',
  },
  storage: {
    title: '저장 공간',
    restriction: {
      applied: '서비스 등록 시 쓰기 제한이 적용되었습니다.',
      unrestricted:
        '서비스 등록 시 쓰기 제한이 적용되지 않았습니다. 데이터 폴더 밖에도 쓸 수 있습니다.',
      disabled: '쓰기 제한을 켜면 서비스가 시작되지 않아 제한 없이 등록했습니다.',
      unknown: '서비스 등록 시 쓰기 제한이 적용되었는지 확인할 수 없습니다.',
    },
    /** 쓰기 제한을 확인하지 못했을 때 할 일. 설명서의 절 이름은 administrator.md와 같다. */
    remedy: {
      unknown:
        '관리자 안내의 ‘서비스 쓰기 제한’에 따라 서비스 등록(deploy/install-service)을 다시 실행하십시오.',
      server:
        '관리자 안내의 ‘서비스 쓰기 제한’에 따라 서버 설정을 확인하고 서비스 등록(deploy/install-service)을 다시 실행하십시오.',
    },
    remedyOpen: '쓰기 제한 안내',
    incomplete: '저장 공간을 확인할 수 없습니다. 저장 공간을 열어 다시 확인하십시오.',
    value: (free: string, total: string) => `여유 ${free} · 전체 ${total}`,
    low: (minimum: string) =>
      `여유 공간이 최소 ${minimum}보다 적어 가져오기·학습·검사를 받지 않습니다.`,
    ok: (minimum: string) => `최소 여유 ${minimum} 아래로 내려가면 새 작업을 받지 않습니다.`,
    question: (name: string, count: number, total: number) =>
      `출력 폴더 ‘${name}’의 사본 정리가 확인을 기다립니다. 지울 사본 ${ko(count)}장 · 폴더에 있는 사본 ${ko(total)}장. 저장 공간 화면의 검사 사본 정리에서 답하십시오.`,
    waiting: (name: string, cause: 'full' | 'unavailable', count: number) =>
      `출력 폴더 ‘${name}’에 검사 사본을 쓰지 못했습니다. ${
        cause === 'full'
          ? '출력 폴더가 있는 디스크의 여유 공간이 부족합니다.'
          : '출력 폴더를 열거나 쓸 수 없습니다. 폴더 경로와 공유 연결, 서비스 계정의 쓰기 권한을 확인하십시오.'
      } 기다리는 사본 ${ko(count)}장.`,
    answer: '사본 정리 확인',
  },
  backup: {
    title: '백업',
    single:
      '단일 사용자 설치에는 서버 백업 예약이 없습니다. 백업 방법은 관리자 안내를 확인하십시오.',
    last: (when: string | null) => (when ? `마지막 성공 ${when}` : '성공한 백업 기록 없음'),
    next: (when: string | null) => (when ? `다음 예약 ${when}` : '예약 켜짐 · 다음 시각 확인 불가'),
    lowSpace: '디스크 여유 공간이 부족해 다음 백업이 실패할 수 있습니다.',
    off: '예약 꺼짐. 시범 운영에는 예약 백업이 필요합니다.',
    unknown: '예약 상태를 확인할 수 없습니다.',
    missing: '설치된 백업 예약이 없습니다. 저장 공간에서 설치 명령을 확인하십시오.',
    other: '설치된 백업 예약이 다른 데이터 폴더를 백업합니다.',
    latestFailed: (when: string | null) =>
      when ? `최근 백업 실패 · 종료 ${when}` : '최근 백업 실패 · 종료 시각 확인 불가',
    unfinished: (when: string | null) =>
      when
        ? `최근 백업 실패 · 결과 없이 끝남 · 시작 ${when}`
        : '최근 백업 실패 · 결과 없이 끝남 · 시작 시각 확인 불가',
    damaged: '읽지 못한 백업 기록이 있습니다.',
    lastUnknown: '마지막 성공 시각 확인 불가',
    restoreDamaged: '복원 결과를 읽지 못했습니다.',
    legacy: '이전 형식의 백업을 복원했습니다. 수량과 해시를 별도로 확인하십시오.',
    restored: (when: string) => `마지막 복원 ${when}`,
    timeZone: (zone: string) => `브라우저 시간대 · ${zone}`,
    comparePhotos: '사진 해시 미확인. 검사 전에 사진을 원본과 대조하십시오.',
    resetCount: (n: number) => `복원 당시 제외된 항목 · ${ko(n)}종류 확인`,
  },
  gpu: {
    title: 'GPU',
    cpu: '학습 장치를 CPU로 지정해 실행 중입니다.',
    usable: (n: number, reported: number) =>
      reported > n
        ? `학습에 허용한 GPU ${ko(n)}장 · 서버 장비 ${ko(reported)}장`
        : `학습에 허용한 GPU ${ko(n)}장`,
    hidden: (reported: number) =>
      `서버 장비의 GPU ${ko(reported)}장이 이 서버 프로그램에 보이지 않습니다.`,
    none: '서버가 보고한 GPU가 없습니다.',
    unchecked: '설정된 GPU를 사용할 수 있는지 확인하지 못했습니다.',
    stopped: '허용한 장치가 없어 GPU 배정이 중지되었습니다.',
    resume: '관리자 설정에서 학습에 사용할 GPU를 선택하십시오.',
    limit: (n: number) => `설정상 동시 학습 상한 ${ko(n)}건`,
    problem: '설정된 GPU를 쓸 수 없어 학습을 시작할 수 없습니다.',
    paused: '현재 설정으로는 GPU 학습이 대기합니다.',
    checkSelection: '서버 설정과 학습에 사용할 GPU 선택을 확인하십시오.',
    failed: 'GPU 상태를 읽지 못했습니다.',
  },
  alerts: {
    title: '알림',
    openSettings: '통보 설정 열기',
    verifyDelivery: '복원 후 웹훅 수신 확인',
    restoreUnknown:
      '복원 기록에서 웹훅 설정의 제외 여부를 확인할 수 없습니다. 통보(웹훅)의 수신 주소와 서명 암호를 확인하고 ‘시험 전송’으로 수신 여부를 확인하십시오.',
    restored:
      '복원 당시 웹훅 설정이 제외되었습니다. 통보(웹훅)의 수신 주소와 서명 암호를 확인하고 ‘시험 전송’으로 수신 여부를 확인하십시오.',
    none: (projects: number) =>
      projects
        ? `확인한 프로젝트 ${ko(projects)}개에 조치할 알림이 없습니다.`
        : '알림 상태를 확인한 프로젝트가 없습니다.',
    failed: (n: number) => `전송하지 못한 운영 알림 ${ko(n)}건`,
    retrying: (n: number) => `재전송 대기 중인 운영 알림 ${ko(n)}건`,
    held: (n: number) => `웹훅 전송을 보류한 운영 알림 ${ko(n)}건`,
    heldNotices: (n: number) => `프로젝트 설정을 읽을 수 없어 보류한 합격 통보 ${ko(n)}건`,
    suspended: (n: number) => `운영 모델의 자동 불합격이 중지된 프로젝트 ${ko(n)}개`,
    blockedMail: (n: number) => `메일 중계 서버 설정 확인이 필요한 프로젝트 ${ko(n)}개`,
    stopped: (n: number) => `멈춘 검사 입력 ${ko(n)}곳`,
    copyFolders: (n: number) => `관리자의 확인을 기다리는 판정별 복사 폴더 ${ko(n)}개`,
    copyNotices: (n: number) => `확인이 필요한 합격 사본 ${ko(n)}건`,
    stoppedProjects: (n: number) =>
      `시작하지 못했거나 읽을 수 없는 검사가 있는 프로젝트 ${ko(n)}개`,
    projects: (n: number) => `확인이 필요한 프로젝트 ${ko(n)}개`,
    open: (name: string) => `${name} 운영 현황`,
    checkProjects: '프로젝트의 운영 상태를 확인하십시오.',
    incomplete: '일부 프로젝트를 확인하지 못했습니다. 한 번에 최대 200개까지 확인합니다.',
    checked: (count: number) => `확인한 프로젝트 ${ko(count)}개`,
    unavailable: (count: number) => `조회하지 못한 프로젝트 ${ko(count)}개`,
    next: '다음 프로젝트 확인',
    reading: '다음 프로젝트를 확인하는 중입니다.',
    more: '아직 확인하지 않은 프로젝트가 있습니다. 한 번에 최대 200개까지 확인합니다.',
    retry: '다음 프로젝트의 알림을 읽지 못했습니다.',
    changed: '프로젝트 목록이 바뀌었습니다.',
    noTotal: '프로젝트가 빠지거나 중복될 수 있어 합계를 표시하지 않습니다.',
    folders: (n: number) => `프로젝트 폴더 ${ko(n)}개의 정보를 읽지 못했습니다.`,
    checkFolder: '서버에서 프로젝트 파일과 폴더의 읽기 권한을 확인하십시오.',
    restart: '처음부터 다시 확인',
    missing: '운영 현황에서 상태를 확인하십시오.',
    storage: {
      backup_failed: '예약 백업 실패',
      backup_overdue: '예정된 시간 안에 백업이 끝나지 않음',
      low_disk_space: '데이터 디스크 여유 공간 부족',
      designation_removed: '운영 모델 지정 해제',
      model_files_changed: '운영 모델 파일 변경',
      copies_confirm: '검사 사본 정리가 관리자의 확인을 기다림',
      copies_not_written: '출력 폴더에 검사 사본을 쓰지 못함',
      backups_unreadable: '가장 최근 백업을 끝까지 읽을 수 없음',
    } as Record<string, string>,
  },
  pretrained: {
    title: '사전 학습 파일',
    value: (approved: number, total: number) => `승인 ${ko(approved)} / ${ko(total)}`,
    missing:
      '불량 위치 검출과 영역 분할 모델을 운영에 지정하려면 학습을 시작할 때 쓴 파일이 승인되어 있어야 합니다.',
    ready: '불량 위치 검출과 영역 분할에 쓸 파일이 모두 승인되었습니다.',
    disabled:
      '서버에서 사전 학습을 꺼 두어 불량 위치 검출과 영역 분할 학습에 승인된 파일을 쓰지 않습니다.',
  },
};

export const pretrained = {
  nav: '사전 학습 파일',
  title: '사전 학습 파일',
  lead: '불량 위치 검출과 영역 분할은 승인된 사전 학습 파일에서 학습을 시작해야 운영 검사에 쓸 수 있습니다. 제품에는 이 파일이 들어 있지 않으며 서버가 자동으로 받지 않습니다. 사용 조건을 검토한 파일을 올리고 검토 내용을 기록하십시오.',
  disabled:
    '승인한 파일도 학습에 쓰지 않도록 설정되어 있습니다. 서버 실행 설정에서 사전 학습을 켠 뒤 승인된 파일로 다시 학습하십시오.',
  loading: '사전 학습 파일 상태를 읽는 중입니다.',
  failed: '사전 학습 파일 상태를 읽지 못했습니다.',
  uploadUnknown: '파일을 얼마나 받았는지 확인하지 못했습니다.',
  pausedBeforeStart: '전송을 멈췄습니다. 서버에 남은 부분이 없습니다.',
  discarding: '버리는 중…',
  discardUnknown: '받은 부분을 버렸는지 확인하지 못했습니다.',
  discardFailed:
    '받은 파일을 지우지 못했습니다. 설치 관리자에게 임시 폴더의 쓰기 권한과 저장 장치 상태 확인을 요청하십시오.',
  cleanupFailed:
    '받은 파일은 지웠지만 임시 폴더를 정리하지 못했습니다. 설치 관리자에게 임시 폴더 확인을 요청하십시오.',
  rejectedUpload:
    '해시 불일치로 승인할 수 없습니다. 받은 부분을 버린 뒤 원본 파일을 다시 올리십시오.',
  approvalChanged: '먼저 저장된 승인 기록이 있어 이번 요청을 반영하지 않았습니다.',
  approvalBusy: '같은 파일의 다른 승인 요청과 겹쳐 이번 요청을 반영하지 않았습니다.',
  reviewAgain: '처리가 끝난 뒤 파일 상태를 다시 읽고 기록을 대조하십시오.',
  approvalUnknown: '이번 요청의 승인 결과를 확인하지 못했습니다.',
  receiptChanged: '승인 응답과 현재 파일 상태가 다릅니다.',
  current: (state: string) => `현재 상태 · ${state}.`,
  compareReceipt: '승인 시각과 승인자, 근거를 대조하십시오.',
  reviewInstalled: '설치한 파일의 해시가 일치합니다. 검토한 근거를 대조한 뒤 승인하십시오.',
  reviewPending: '서버에 남은 파일의 이름과 받은 양을 확인하십시오.',
  noPending: '서버에 남은 전송이 없습니다.',
  reread: '파일 상태 다시 읽기',
  dismiss: '안내 닫기',
  purpose: (task: string) => (task === 'detection' ? '불량 위치 검출용' : '불량 영역 분할용'),
  state: {
    approved: '승인됨',
    unapproved: '승인 대기',
    invalid: '해시 불일치',
    missing: '설치되지 않음',
  } as Record<FileState, string>,
  stateNote: {
    approved:
      '사전 학습 파일의 해시와 승인 기록을 확인했습니다. 운영 검사 전에는 모델의 평가 결과와 지정 상태를 확인하십시오.',
    unapproved: '설치된 파일의 해시가 일치합니다. 사용 조건을 검토한 뒤 승인 근거를 기록하십시오.',
    invalid:
      '설치 폴더의 파일이 승인 대상 파일과 다릅니다. 게시자의 원본 파일을 올려 바꾸십시오. 이 상태에서는 처음부터 학습합니다.',
    missing: '파일이 없어 이 검사 유형은 처음부터 학습하며, 그 모델은 운영 검사에 쓸 수 없습니다.',
  } as Record<FileState, string>,
  fields: {
    file: '파일 이름',
    sha: '승인 대상 SHA-256',
    publisher: '게시자 표기',
    size: '설치된 파일 크기',
    approved: '승인',
    note: '승인 근거',
  },
  approvedLine: (when: string | null, who: string | null, via: string | null) =>
    [when ?? '시각 기록 없음', who ?? '승인자 기록 없음', via ?? '등록 방법 기록 없음'].join(' · '),
  via: {
    upload: '화면에서 올림',
    server_path: '서버 폴더의 파일 확인',
    command: '설치 명령으로 등록',
  } as Record<string, string>,
  uploadTitle: '파일 올리기',
  replaceTitle: '다른 파일로 바꾸기',
  uploadHint:
    '게시자에게서 받은 원본 파일을 고르십시오. 8 MiB씩 나누어 보내며, 멈추거나 연결이 끊기면 같은 파일을 다시 골라 받은 곳부터 이어 올립니다.',
  choose: '파일 선택',
  chooseAria: (purpose: string) => `${purpose} 사전 학습 파일 선택`,
  nameWarning: (expected: string) =>
    `고른 파일의 이름이 승인 대상 파일 이름(${expected})과 다릅니다. 올릴 수는 있지만, 내용이 승인 대상과 다르면 설치하지 않습니다.`,
  bytes: (value: number) => `${num(value)}바이트`,
  progress: (received: string, total: string, pct: number) =>
    `${num(received)} / ${total} 받음 (${pct}%)`,
  sending: '보내는 중',
  pause: '멈춤',
  resume: '이어 올리기',
  paused: '멈췄습니다. 받은 부분은 서버에 남아 있습니다.',
  pending: (name: string, received: string, total: string) =>
    `이전에 올리다 멈춘 파일이 있습니다: ${name} · ${num(received)} / ${total}. 같은 파일을 고르면 이어서 올립니다.`,
  selected: (file: string) => `고른 파일 · ${file}`,
  discard: '받은 부분 버리기',
  discardReceived: '받은 파일 버리기',
  notStarted: '전송을 시작하기 전에 멈췄습니다. 이어 올리기를 누르면 처음부터 보냅니다.',
  received: '파일을 모두 받았습니다. 승인 근거를 기록하면 서버가 전체 해시를 확인하고 설치합니다.',
  noteLabel: '라이선스와 승인 근거',
  noteHint:
    '모델 코드와 가중치, 학습 자료의 사용 조건을 각각 확인한 뒤 게시자 표기, 검토한 사람과 날짜, 허용된 사용 범위를 적으십시오. 앞뒤 공백을 뺀 1~1,000자가 승인 기록에 남습니다.',
  notePlaceholder: '모델 코드 … / 가중치 … / 학습 자료 … / 검토자와 검토일 … / 허용된 사용 범위 …',
  noteMissing: '라이선스와 승인 근거를 입력하십시오.',
  noteUnreadable: '승인 근거에 읽을 수 있는 문자를 입력하십시오.',
  approve: '해시 확인 후 승인',
  approving: '전체 해시를 확인하는 중…',
  done: (purpose: string, installed: boolean) =>
    (installed
      ? `${purpose} 파일의 전체 SHA-256이 일치해 설치하고 승인 기록을 남겼습니다.`
      : `서버에 복사한 ${purpose} 파일의 전체 SHA-256을 확인하고 승인 기록을 남겼습니다.`) +
    ' 이 파일 없이 처음부터 학습한 모델은 다시 학습해야 운영 검사에 쓸 수 있습니다.',
  serverTitle: '서버에 직접 복사한 파일 승인',
  serverBody: (dir: string, file: string) =>
    `파일이 매우 크거나 브라우저로 올리기 어려우면, 서버의 설치 폴더 ${dir}에 ${file} 이름으로 복사한 뒤 아래에서 승인하십시오. 서버가 전체 SHA-256을 계산해 확인합니다.`,
  serverApprove: '서버 파일 확인 후 승인',
  unapprovedTitle: '승인 기록',
  /** 승인을 마친 파일은 접어 둔다 */
  factsTitle: '파일 정보와 승인 기록',
};

/** 새 검사·결과 화면에서 사전 학습 파일이 없을 때의 안내와 관리 화면으로 가는 길 */
export const pretrainedPath = {
  title: (state: Exclude<FileState, 'approved'>) => '사전 학습 파일 · ' + pretrained.state[state],
  action: {
    invalid: [
      '게시자의 원본 파일을 올려 바꾸십시오.',
      '서버 관리자에게 원본 파일로 교체를 요청하십시오.',
    ],
    unapproved: [
      '사용 조건을 검토하고 승인 근거를 기록한 뒤 승인하십시오.',
      '서버 관리자에게 사용 조건 검토와 승인을 요청하십시오.',
    ],
    missing: [
      '관리 → 사전 학습 파일에서 원본 파일을 등록하십시오.',
      '서버 관리자에게 사전 학습 파일 등록을 요청하십시오.',
    ],
  },
  ready: '사진 정리와 라벨링은 지금 시작할 수 있습니다.',
  disabledTitle: '이 서버는 사전 학습 파일을 쓰지 않도록 설정되어 있습니다',
  disabled: '승인한 파일이 있어도 이 설정으로 학습한 모델은 운영 검사에 쓸 수 없습니다.',
  disabledAction:
    '설치 관리자에게 서버 실행 설정에서 사전 학습을 켜도록 요청하십시오. 사진 정리와 라벨링은 지금 시작할 수 있습니다.',
  disabledActionAdmin:
    '학습 전에 서버 실행 설정에서 사전 학습을 켜십시오. 사진 정리와 라벨링은 지금 시작할 수 있습니다.',
  create: (task: 'detection' | 'segmentation') =>
    `${task === 'detection' ? '불량 위치 검출' : '불량 영역 분할'}에 필요한 파일 없이 학습한 모델은 운영 검사에 쓸 수 없습니다.`,
  adminAfter: '관리 → 사전 학습 파일에서 승인한 파일을 등록한 뒤 다시 학습하십시오.',
  /** messages.weak의 inspectionNeedsPretrained를 관리자에게 보일 때: 요청할 사람이 아니라 갈 곳을 말한다 */
  needsAdmin:
    '승인된 사전 학습 파일 없이 학습한 모델은 운영 검사에 사용할 수 없습니다. 관리 → 사전 학습 파일에서 승인한 파일을 등록한 뒤 다시 학습하십시오.',
  link: '사전 학습 파일 등록',
  /** 서버 실행 설정이 사전 학습을 끈 경우: 파일 등록으로는 풀리지 않는다 */
  serverAfter:
    '승인된 사전 학습 파일 없이 학습한 모델은 운영 검사에 사용할 수 없습니다. 설치 관리자에게 서버 실행 설정에서 사전 학습을 켜도록 요청한 뒤 다시 학습하십시오.',
  serverAdmin:
    '승인된 사전 학습 파일 없이 학습한 모델은 운영 검사에 사용할 수 없습니다. 서버 실행 설정에서 사전 학습을 켠 뒤 승인된 파일로 다시 학습하십시오.',
};

/** 저장 공간: 출력 폴더의 검사 사본 정리 결과. 서버가 기록한 사본만 자동으로 지운다. */
export const copyReports = {
  title: '검사 사본 정리',
  lowSpace: (count: number) =>
    `지울 사본 ${ko(count)}장이 관리자의 확인을 기다리고 있습니다. 확인하면 공간이 늘어납니다.`,
  lowSpaceLink: '검사 사본 정리에서 확인',
  lead: '서버가 출력 폴더에 직접 기록한 사본만 보관 기한이 지나면 지웁니다. 기록이 없는 사본은 자동으로 지우지 않으므로 필요 없으면 서버에서 직접 지우십시오.',
  loading: '검사 사본 정리 결과를 읽는 중입니다.',
  failed: '검사 사본 정리 결과를 읽지 못했습니다.',
  empty: '등록한 출력 폴더가 없습니다.',
  serverFolders: '관리 → 서버 폴더',
  unchecked: '확인하지 못함',
  days: '보관 기한',
  daysValue: (days: number) => (days ? `${ko(days)}일` : '자동으로 지우지 않음'),
  checked: '마지막 점검',
  notChecked: '아직 점검하지 않음',
  removed: '지운 사본',
  removedValue: (last: number, total: number, when: string | null) =>
    total
      ? `마지막 점검 ${ko(last)}장 · 누적 ${ko(total)}장${when ? ` · 최근 삭제 ${when}` : ''}`
      : '없음',
  left: '남긴 사본',
  leftNone: '없음',
  reasons: {
    not_expired: '보관 기한 전',
    before_period: '보관 기한을 정하기 전에 저장됨(자동으로 지우지 않음)',
    changed: '저장한 뒤 바뀌었거나 다른 파일로 교체됨',
    owner: '서비스 계정의 파일이 아님',
    input: '입력 폴더 안에 있음',
    folder_changed: '출력 폴더가 다른 폴더로 바뀜',
    unavailable: '읽거나 지울 수 없음',
    unconfirmed: '관리자의 확인을 기다림',
  } as Record<string, string>,
  leftValue: (reason: string, count: number) => `${reason} ${ko(count)}장`,
  unrecorded: '기록이 없는 사본',
  unrecordedValue: (count: number | null, when: string | null) =>
    count === null ? '아직 세지 않음' : `${ko(count)}장${when ? ` · ${when} 확인` : ''}`,
  unrecordedNote:
    '이전 버전이 만들었거나, 사람이 옮겼거나, 서버가 저장하거나 옮기는 도중에 멈춰 기록하지 못한 사본입니다. 자동으로 지우지 않습니다. 필요 없는 사본은 아래 위치에서 확인한 뒤 직접 지우십시오.',
  question: {
    title: '한 번에 지울 사본 확인',
    lead: (count: number, total: number) =>
      `이번 점검이 이 출력 폴더의 사본 ${ko(total)}장 중 ${ko(count)}장을 한 번에 지우게 되어 지우지 않고 기다립니다. 서버 날짜가 잘못되면 기한이 지나지 않은 사본도 지워집니다. 서버 날짜가 맞는지 먼저 확인하십시오.`,
    count: '지울 사본',
    countValue: (count: number) => `${ko(count)}장`,
    serverTime: '서버 날짜',
    newest: '가장 최근 사본의 날짜',
    confirm: (count: number) =>
      `서버 날짜를 확인했습니다. 사본 ${ko(count)}장을 지우며 되돌릴 수 없습니다.`,
    submit: '사본 지우기',
    keep: '지우지 않으려면 확인하지 말고 서버 날짜를 바로잡거나 보관 기한을 늘리십시오.',
    done: (when: string | null) =>
      `관리자가 확인했습니다${when ? ` · ${when}` : ''}. 사본을 지우는 중입니다.`,
    waits:
      '확인하면 다음 점검이 이 사본을 지웁니다. 확인하지 않으면 사본은 그대로 남고, 기한이 지난 사본이 없어질 때까지 계속 묻습니다.',
  },
  waitingNote:
    '점검이 도중에 끊겨 임시 이름으로 남은 파일입니다. 원래 폴더가 돌아오면 다음 점검에서 원래 이름으로 되돌리거나 기한이 지난 사본을 지웁니다. 폴더를 되돌릴 수 없으면 파일을 확인한 뒤 직접 옮기십시오.',
  waitingPath: (path: string) => (path ? `원래 위치 ${path}` : '원래 위치 기록 없음'),
  folders: (names: string[], more: boolean) => `위치: ${names.join(', ')}${more ? ' 등' : ''}`,
};

export const backups = {
  skipped: (count: number) =>
    `제품이 만든 자료가 아닌 파일 ${ko(count)}개 제외. 이름은 백업을 실행한 서버의 출력에 있습니다.`,
  title: '백업',
  single:
    '로그인 없는 단일 사용자 설치에는 서버 백업 예약과 기록이 없습니다. 서버를 중지한 뒤 프로젝트 폴더와 별도로 보관한 원본 사진을 함께 백업하십시오. 자세한 방법은 관리자 안내를 확인하십시오.',
  timeZone: (zone: string) => `표시 시각은 브라우저 시간대(${zone})를 따릅니다.`,
  archive: '백업 파일 이름',
  loading: '백업 기록을 읽는 중입니다.',
  failed: '백업 기록을 읽지 못했습니다.',
  lastSuccess: '마지막 성공',
  schedule: '예약',
  scheduleState: (state: BackupOverview['schedule'], next: string | null) =>
    state === 'active'
      ? next
        ? `켜짐 · 다음 ${next}`
        : '켜짐 · 다음 시각 확인 불가'
      : state === 'inactive'
        ? '꺼짐'
        : state === 'missing'
          ? '설치되지 않음'
          : state === 'other'
            ? '다른 데이터 폴더의 예약'
            : '상태 확인 불가',
  scheduledFailure: '예약 실패',
  files: '백업 파일 전체 크기',
  filesTotal: (count: number, size: string) => (count ? `${ko(count)}개 · ${size}` : '없음'),
  filesKept: (count: number, size: string) =>
    `이 중 직접 만든 백업 ${ko(count)}개 · ${size}는 자동으로 지우지 않습니다. 필요한 백업을 다른 디스크에 옮겨 확인한 뒤 서버에서 정리하십시오.`,
  upgradesToRemove: (names: string[]) =>
    `다음 예약 백업이 성공하면 업그레이드 전 백업 ${ko(names.length)}개를 지웁니다. 필요하면 그 전에 다른 위치로 복사하십시오. ${names.join(', ')}`,
  withoutRecord: (count: number) =>
    `성공한 기록이 없는 백업 파일이 ${ko(count)}개 있습니다. 보관 개수에 넣지 않고 자동으로 지우지도 않습니다. 필요 없는 파일은 서버에서 직접 지우십시오.`,
  damagedFiles: (count: number) =>
    `끝까지 읽을 수 없는 백업 파일이 ${ko(count)}개 있습니다. 보관 개수에 넣지 않습니다. 이 파일로는 복원할 수 없으므로 새 백업을 실행하십시오.`,
  filesScope: '서버의 기본 백업 폴더만 셉니다. 다른 위치에 만든 백업은 따로 확인하십시오.',
  firstSize:
    '아직 백업이 없어 필요한 공간을 미리 알 수 없습니다. 첫 백업을 시작할 때 데이터 크기와 여유 공간을 비교합니다.',
  place: '백업 위치',
  placeState: (same: boolean | null | undefined) =>
    same == null ? '확인 불가' : same ? '데이터와 같은 파일 시스템' : '데이터와 다른 파일 시스템',
  sameDisk:
    '데이터와 같은 디스크에 둔 백업은 그 디스크가 고장 나면 데이터와 함께 사라지므로 다른 디스크나 서버에도 사본을 보관하십시오. 파일 시스템이 달라도 같은 디스크일 수 있습니다.',
  lastDigest: '마지막 백업의 SHA-256',
  lastDigestHint:
    '이 값을 백업 파일과 다른 곳에 적어 두십시오. 복원할 때 deploy/restore의 두 번째 값으로 지정하면 바뀐 파일을 복원하지 않습니다.',
  filesUnknown: '백업 폴더를 읽지 못해 크기를 확인할 수 없습니다. 서버에서 확인하십시오.',
  lowSpace:
    '디스크 여유 공간이 부족해 다음 백업이 실패할 수 있습니다. 오래된 백업을 다른 디스크로 옮겨 공간을 확보하십시오.',
  none: '기록 없음',
  unknownTime: '확인 불가',
  issue: {
    backup_failed: '마지막 예약 백업이 실패했습니다. 실패 사유를 확인하십시오.',
    backup_overdue: '예정된 시간 안에 백업이 끝나지 않았습니다. 예약과 서버 상태를 확인하십시오.',
    backups_unreadable:
      '가장 최근 백업을 끝까지 읽을 수 없습니다. 읽을 수 있는 백업을 확인할 때까지 이전 백업을 지우지 않습니다.',
  } as Record<string, string>,
  empty: '아직 백업 기록이 없습니다. 첫 백업 후 이곳에서 성공 시각과 사진·판정 수를 확인하십시오.',
  historyTitle: '최근 백업',
  originals: '사진 원본 확인',
  historyIncomplete:
    '백업 기록 일부를 읽지 못했습니다. 서버에서 백업 로그와 완료한 파일을 확인하십시오.',
  started: '시작',
  interrupted:
    '‘결과 없이 끝남’은 시작 기록만 있고 성공도 실패도 기록하지 못한 백업입니다. 전원이 꺼졌거나 강제로 종료되었을 수 있습니다. 서버의 백업 로그를 확인하고 새 파일 이름으로 다시 백업하십시오.',
  nextStep: '서버에서 실패 사유를 해결하고 새 파일 이름으로 다시 백업하십시오.',
  restoreTitle: '마지막 복원',
  archiveDigest: '복원에 사용한 파일의 SHA-256',
  checkDigest:
    '서버에 보관한 백업 파일의 SHA-256을 아래 값과 대조하십시오. 파일 이름과 경로는 복원 기록에 남기지 않습니다.',
  unknownDigest: '백업 파일 해시 미확인',
  snapshot: (when: string | null) => `백업 기준 시각 ${when ?? '확인 불가'}`,
  latestDecision: (when: string) => `마지막 판정 시각 ${when}`,
  decisionScope: '판정 번호별 첫 판정 기준 · 비운영 검사 포함 · 판정 수정 시각 제외',
  decisionsVerified: '결정 기록 파일 해시 일치',
  decisionsUnknown: '결정 기록 파일 해시 미확인',
  storesVerified: '검사 기록과 감사 기록 저장소 해시 일치',
  storesUnknown: '검사 기록과 감사 기록 저장소 해시 미확인',
  versionUnknown:
    '백업을 만든 제품과 복원한 제품의 버전 순서 미확인. 이 서버의 제품이 백업을 만든 서버보다 이전 버전이 아닌지 확인하십시오.',
  noDecisions: '복원한 판정 없음',
  undated: (n: number | null | undefined) =>
    n == null ? '판정 시각 미확인' : `판정 시각 미확인 ${ko(n)}건`,
  clockMismatch:
    '판정·백업·복원 시각의 순서가 맞지 않습니다. 백업과 복원에 사용한 서버의 시계를 확인하십시오.',
  comparePeriod:
    '백업 기준 시각부터 복원 완료까지 접수한 사진과 판정 변경이 빠졌을 수 있습니다. 프로젝트별로 현장 기록과 대조하십시오.',
  compareAll:
    '백업에 포함된 기간을 확정할 수 없습니다. 프로젝트별로 현장 기록 전체와 대조하십시오.',
  compareRecords: '프로젝트별 결정 기록 보기',
  shipmentHold: '확인을 마칠 때까지 해당 부품의 출하를 보류하십시오.',
  verified: '모델 수량과 해시 일치',
  noModels: '복원할 모델 파일 없음',
  photosVerified: '사진 목록과 파일 해시 일치',
  photosUnknown:
    '이 복원 기록으로는 사진 목록과 파일 해시가 일치하는지 확인할 수 없습니다. 검사 전에 사진을 원본과 대조하십시오.',
  modelFiles: (n: number) => `모델 파일 ${ko(n)}개 (경로 변경 전, 설정 파일 포함)`,
  legacy: '비교 기준이 없는 이전 형식의 백업입니다. 복원한 수량과 모델을 원본과 대조하십시오.',
  restoreFailed: '복원 결과를 읽지 못했습니다. 서버의 복원 로그를 확인하고 원본과 대조하십시오.',
  restoreCounts: (projects: number, photos: number, models: number, decisions: number) =>
    `복원 당시 프로젝트 ${ko(projects)}개 · 사진 ${ko(photos)}장 · 모델 ${ko(models)}개 · 판정 ${ko(decisions)}건`,
  linePhotosMissing: (project: string, n: number | null, decisions: readonly string[]) =>
    n === null
      ? `프로젝트 ${project} · 라인 사진의 보관 기록을 읽지 못해 빠진 사진이 있는지 확인하지 못했습니다. 서버의 로그를 확인하십시오.`
      : `프로젝트 ${project} · 재검·불합격이거나 사람이 판정한 라인 기록 ${ko(n)}건의 보관한 사진이 없거나 검사 당시와 다릅니다. 부품을 직접 확인하십시오. 결정 번호 ${decisions.slice(0, 5).join(', ')}${n > 5 ? ` 외 ${ko(n - Math.min(5, decisions.length))}건` : ''}`,
  accessTitle: '백업할 때로 되돌아온 접근 권한',
  accessLead: (when: string | null, line: boolean) =>
    `${when ? `백업 시각 ${when}` : '백업 시각(확인 불가)'} 뒤에 회수한 라인 키, 사용 중지한 계정, 변경한 비밀번호와 회수한 역할은 모두 백업할 때의 상태로 되돌아왔습니다. ${
      line
        ? '회수했던 라인 키로 다시 판정을 요청할 수 있고, 사용 중지했던 계정과 이전 비밀번호로 다시 로그인할 수 있습니다. 목록을'
        : `회수했던 라인 키도 회수하기 전으로 되돌아왔습니다. 이번 버전은 라인에 판정을 보내지 않지만 키는 남아 있으므로, 회수했던 키를 아래 '회수하지 않은 라인 키'에서 찾아 다시 회수하십시오. 사용 중지했던 계정과 이전 비밀번호로는 다시 로그인할 수 있습니다. 아래 목록을`
    } 확인하고 라인 키 회수, 계정 사용 중지, 비밀번호와 역할 변경을 다시 하십시오.`,
  accessMissing: (line: boolean) =>
    `이 복원 기록에는 되돌아온 라인 키와 계정의 목록이 없습니다. ${line ? '라인 연동' : '통보 설정'}과 사용자 화면에서 직접 확인하십시오.`,
  accessScope: '아래는 복원 당시의 목록입니다. 그 뒤에 바꾼 내용은 반영하지 않습니다.',
  accessKeys: (n: number | null, line: boolean) => {
    const listed = line ? '사용할 수 있는 라인 키' : '회수하지 않은 라인 키';
    return n == null ? `${listed} · 확인 불가` : `${listed} ${n ? `${ko(n)}개` : '없음'}`;
  },
  accessAccounts: (n: number | null) =>
    n == null ? '계정과 역할 · 확인 불가' : `계정과 역할 ${n ? `${ko(n)}개` : '없음'}`,
  accessOpen: (n: number | null) =>
    n == null
      ? '팀 전체에 열린 프로젝트 · 확인 불가'
      : `팀 전체에 열린 프로젝트 ${n ? `${ko(n)}개` : '없음'}`,
  accessTooLong: '목록이 길어 여기에 표시하지 않습니다. 서버의 복원 출력에서 확인하십시오.',
  accessKey: (project: string, issued: string | null) =>
    `프로젝트 ${project} · 발급 ${issued ?? '시각 확인 불가'}`,
  accessUnnamed: (id: string) => `이름 없음 (키 번호 ${id})`,
  accessState: (disabled: boolean) => (disabled ? '사용 중지' : '사용 중'),
  accessNoRole: '개별 역할 없음',
  accessRoleUnknown: '역할 확인 불가',
  accessDefault: (role: string) => `기본 역할 ${role}`,
  accessKeysLink: '라인 키 확인',
  accessUsersLink: '계정 확인',
  resetTitle: '복원 당시 제외된 항목',
  resetUnknown:
    '이 복원 기록에서는 제외 항목을 확인할 수 없습니다. 서버의 복원 출력과 연결 설정을 대조하십시오.',
  resetLead: '아래는 복원 시점의 기록입니다. 운영 전에 각 연결을 확인하십시오.',
  resetItems: {
    assistant: '도우미 설정에서 도우미 키를 다시 저장하고 연결을 시험하십시오.',
    service: '서비스 설정에서 메일과 사내 계정 로그인 등에 쓰는 비밀 파일과 폴더를 확인하십시오.',
    subscription:
      '개인 도우미 구독 연결은 백업하지 않았습니다. 개인 구독을 쓰던 구성원에게 도우미 설정에서 각자 다시 연결하도록 알리십시오.',
    tls: 'TLS 개인 키 등 제외된 개인 키를 서비스 설정에 맞게 준비하십시오.',
    webhook:
      '판정 통보 주소를 다시 저장하고 새 서명 암호를 수신 시스템에 등록한 뒤 ‘시험 전송’을 눌러 시험 통보가 수신 서버에 도착했는지 확인하십시오.',
  },
  afterRestore: '대조를 마친 뒤 외부 폴더와 운영 모델을 확인하고 실시간 검사를 다시 시작하십시오.',
  restoredEmpty: '이 설치에서 복원 후 실행한 백업 기록이 없습니다. 새 백업을 만드십시오.',
  noDetails: '최근 백업의 상세 기록이 없습니다.',
  cols: ['기록 시각', '종류', '결과', '크기', '프로젝트', '사진', '모델', '판정', '소요 시간'],
  kind: { manual: '수동', scheduled: '예약', upgrade: '업그레이드 전' } as Record<Kind, string>,
  result: { succeeded: '성공', failed: '실패', unconfirmed: '실패 · 결과 없이 끝남' },
  count: (n: number | null | undefined, unit: string) => (n == null ? '—' : `${ko(n)}${unit}`),
  seconds: (s: number | null | undefined) => {
    if (s == null) return '—';
    if (s < 1) return '1초 미만';
    const t = Math.round(s);
    return t >= 60 ? `${Math.floor(t / 60)}분 ${t % 60}초` : `${t}초`;
  },
};

/** 저장 공간 화면: 업그레이드 전후에 같은 사진의 판정을 대조한 결과, 기준 자료, 막힌 전환의 승인. */
export const upgradeComparison = {
  title: '업그레이드 전후 판정 대조',
  lead: '서버를 업그레이드할 때 같은 사진을 이전 버전과 새 버전으로 판정해 대조합니다. 불합격이나 재검이던 사진이 합격으로 바뀌거나 대조하지 못하면 전환을 막고 이전 버전으로 되돌립니다.',
  treatment:
    '모델의 답만 대조합니다. 자동 합격 보류와 사람의 판정은 넣지 않으므로 두 번째 사람의 확인을 기다리는 합격도 합격의 근거로 쓰지 않습니다. 사진 수에 적은 당시 판정은 기록할 때의 판정이며, 지금의 판정 보류나 두 번째 확인을 기다리는지는 반영하지 않습니다.',
  loading: '업그레이드 대조 기록을 읽는 중입니다.',
  failed: '업그레이드 대조 기록을 읽지 못했습니다.',
  unreadable: (n: number) =>
    `읽지 못한 대조 보고서가 ${ko(n)}건 있습니다. 서버의 backups/upgrades 폴더를 확인하십시오.`,
  unreadableProjects: (folders: string[]) =>
    `설정이나 기준 자료의 기록을 읽지 못한 프로젝트가 ${ko(folders.length)}개 있습니다(${folders.join(', ')}). 서버의 projects 폴더에서 해당 프로젝트를 확인하십시오. 설정을 읽지 못하면 다음 업그레이드는 판정을 대조하지 못해 멈춥니다. 멈춘 결과를 승인하면 어느 프로젝트도 대조하지 않고 전환합니다.`,
  empty: '아직 업그레이드 전후를 대조한 기록이 없습니다.',
  latest: '마지막 대조',
  earlier: '이전 대조',
  earlierCount: (n: number) => `이전 대조 ${ko(n)}건`,
  release: (sha: string) => `새 버전 ${sha.slice(0, 12)}`,
  result: {
    passed: '새로 합격한 사진 없음',
    blocked: '전환 차단',
    overridden: '관리자 승인 후 계속',
  },
  outcome: {
    stopped: '전환하지 않았습니다.',
    opened: '새 버전으로 전환했습니다.',
    returned: '이전 버전의 코드와 데이터로 자동으로 되돌렸습니다.',
    kept: '새 버전이 이미 기록을 남겼거나 이전 데이터를 읽을 수 없어 자동으로 되돌리지 않았습니다. 되돌릴지 담당자가 정해야 합니다.',
    return_failed:
      '자동으로 되돌리지 못했습니다. 서버에서 업그레이드 출력과 서비스 상태를 확인하십시오.',
    returned_by_person: '담당자가 이전 버전으로 되돌렸습니다.',
  },
  notSwitched: '전환하지 않았습니다.',
  finding: {
    new_pass: '불합격이나 재검이던 사진이 합격으로 바뀜',
    pass_unknown: '자동 합격을 허용하는지 확인하지 못했습니다.',
    pass_released: '자동 합격 보류가 풀림',
    not_compared: '새 버전이 모델 판정을 내지 못한 사진',
    too_few: '모델 판정을 대조한 사진이 부족함',
    no_photos: '대조할 사진이 없는 운영 모델',
    reference_missing: '고정한 기준 자료를 읽을 수 없음',
    model_changed: '운영 모델이 바뀜',
    capture_failed: '이전 버전의 답을 기록하지 못함',
    comparison_failed: '새 버전에서 대조를 마치지 못함',
  },
  /** 보고서의 notices: 대조 결과와 관계없이 이 버전이 바꾸는 것. 문장은 서버가 쓴 그대로 보인다. */
  noticesTitle: '업그레이드 뒤 달라지는 점',
  findingsTitle: '전환을 막은 항목',
  photosTitle: '판정이 바뀐 사진',
  change: {
    new_pass: '새로 합격',
    not_compared: '대조하지 못함',
    both_none: '두 버전 모두 판정 없음',
    lost_pass: '합격에서 재검·불합격',
    changed: '그 밖의 변화',
  },
  shown: (shown: number, total: number) =>
    `${ko(total)}건 가운데 ${ko(shown)}건을 표시합니다. 전체 목록은 서버의 보고서에 있습니다.`,
  modelCols: [
    '프로젝트',
    '대조한 사진',
    '새로 합격',
    '합격에서 재검·불합격',
    '그 밖의 변화',
    '대조하지 못함',
    '점수 이동',
  ],
  photoCols: ['프로젝트', '사진', '이전 버전', '새 버전', '변화'],
  photos: (judged: number, photos: number) => `${ko(judged)} / ${ko(photos)}장`,
  notPassed: (n: number) =>
    n ? `당시 판정이 불합격·재검 ${ko(n)}장` : '당시 판정이 불합격·재검인 사진 없음',
  /** held: 두 버전 모두 합격 후보여서 사람이 확인하는 사진. 이 수를 세기 전의 보고서는 모른다(null). */
  unchanged: (n: number, held: number | null) =>
    `판정이 같은 사진 ${ko(n)}장 · 그중 합격 후보 ${held === null ? '기록 없음' : `${ko(held)}장`}`,
  count: (n: number) => `${ko(n)}장`,
  score: (n: number, most: number) => (n ? `${ko(n)}장 · 최대 ${most.toFixed(4)}` : '없음'),
  basis: {
    pinned: '고정한 기준 자료',
    recent: '최근 판정한 사진',
    other_model: '다른 모델로 최근 판정한 사진',
    registered: '프로젝트에 등록한 사진',
  },
  approvedBy: (by: string, when: string) => `승인 ${by} · ${when}`,
  approve: '이 결과를 승인하고 전환 허용…',
  newerReport: '더 최근에 작성된 보고서가 있으므로 승인할 때 최신 보고서도 확인하십시오.',
  approveTitle: '막힌 전환 승인',
  approveBody:
    '표시된 항목만 승인합니다. 승인한 뒤 서버에서 같은 버전으로 업그레이드를 다시 실행하십시오. 승인하지 않은 변화나 새로 읽지 못한 기록이 있으면 전환을 다시 막습니다. 같은 프로젝트와 모델에서 대조한 사진이 줄거나 대조하지 못한 사진이 늘어도 전환을 막습니다. 승인한 사람과 사유는 기록에 남습니다.',
  withoutComparison:
    '이 결과를 승인하면 대조 없이 전환합니다. 다시 실행할 때도 대조하지 못하면 어느 프로젝트에서 사진이 합격으로 바뀌어도 알리거나 막지 않습니다. 먼저 원인을 해결하고 업그레이드를 다시 실행하십시오.',
  withoutBody:
    '대조하지 않고 전환하기로 정했으면 승인한 뒤 서버에서 같은 버전으로 업그레이드를 다시 실행하십시오. 승인한 사람과 사유는 기록에 남습니다.',
  withoutReasonHint: '대조 없이 전환하는 이유를 10자 이상 적으십시오.',
  cause: (text: string) => `원인: ${text}`,
  unread: (n: number) => `읽을 수 없어 제외한 기록 ${ko(n)}건`,
  unreadNames: (names: string[], total: number) =>
    names.join(', ') + (total > names.length ? ` 외 ${ko(total - names.length)}건` : ''),
  unreadApproval:
    '다음 기록은 읽을 수 없어 판정이 바뀌었는지 알 수 없습니다. 승인해도 확인한 것이 아닙니다.',
  reason: '승인 사유',
  reasonHint: '확인한 사진과 판단 근거를 10자 이상 적으십시오.',
  password: '본인 비밀번호',
  submit: '승인',
  submitting: '승인하는 중',
  cancel: '취소',
  /** 화면의 보고서를 다시 읽는 동안에는 승인을 보내지 않는다. */
  rereading: '대조 보고서를 다시 읽고 있습니다. 다 읽은 뒤에 승인할 수 있습니다.',
  notReread: '대조 보고서를 다시 읽지 못했습니다. 다시 읽은 뒤에 승인할 수 있습니다.',
  otherSending: '다른 보고서의 승인을 보내고 있습니다.',
  reportChanged: '대조 보고서가 바뀌었습니다.',
  /** 적던 승인 칸의 보고서가 목록에서 없어졌다 */
  reportGone: (older: boolean) =>
    `승인 사유를 적던 ${older ? '이전 ' : ''}보고서를 더 이상 읽을 수 없습니다. 적은 승인 사유는 지웠습니다.`,
  /** 마지막으로 보낸 승인이 어떻게 되었는지 */
  sentApproval: {
    recorded: '방금 보낸 승인을 기록했습니다.',
    notRecorded: '방금 보낸 승인은 기록되지 않았습니다.',
    unknown: '방금 보낸 승인이 기록되었는지 확인할 수 없습니다.',
  },
  readChanged:
    '새 보고서의 내용을 처음부터 확인하십시오. 앞의 보고서에 적은 승인 사유는 지웠습니다.',
  approveFailed: '승인하지 못했습니다. 잠시 뒤 다시 시도하십시오.',
  approved: '승인된 보고서입니다. 서버에서 같은 버전으로 업그레이드를 다시 실행하십시오.',
  referenceTitle: '대조할 기준 자료',
  referenceLead: (recent: number, notPassed: number) =>
    `고정하지 않으면 운영 모델마다 최근 판정한 사진 ${ko(recent)}장과, 그 밖의 불합격·재검 사진을 최근 순으로 ${ko(notPassed)}장까지 대조합니다. 불량 사진이 들어 있는 검사를 고정하면 업그레이드마다 같은 사진으로 대조합니다.`,
  noModels: '운영 모델을 지정한 프로젝트가 없습니다.',
  defaultSet: '최근 판정한 사진',
  pinnedSet: (photos: number, when: string | null, by: string | null) =>
    `고정한 검사 · 사진 ${ko(photos)}장${when ? ` · ${when}` : ''}${by ? ` · ${by}` : ''}`,
  referenceUnreadable:
    '고정한 검사의 사진을 모두 읽을 수 없습니다. 이대로 업그레이드하면 전환이 막힙니다. 다른 검사를 고정하십시오.',
  referenceCols: ['프로젝트', '기준 자료', '작업'],
  choose: '검사 선택…',
  chooseAria: (name: string) => `${name} 기준 자료로 쓸 검사 선택`,
  chooseLabel: '기준 자료로 쓸 검사',
  chooseLoading: '검사 목록을 읽는 중입니다.',
  chooseFailed: '검사 목록을 읽지 못했습니다.',
  chooseEmpty: '끝난 검사가 없습니다.',
  run: (when: string | null, total: number, notPassed: number) =>
    `${when ?? '시각 미확인'} · 사진 ${ko(total)}장 · 불합격·재검 ${ko(notPassed)}장`,
  pin: '기준 자료로 고정',
  unpin: '고정 해제',
  unpinAria: (name: string) => `${name} 기준 자료 고정 해제`,
  referenceFailed: '기준 자료를 바꾸지 못했습니다. 잠시 뒤 다시 시도하십시오.',
  keptTitle: '되돌리기용 사본',
  kept: (previous: string, when: string | null) =>
    `이전 버전 ${previous.slice(0, 12)}의 코드와 데이터를 ${when ?? '확인하지 못한 시각'}까지 보관합니다.`,
  keptOpen:
    '서비스를 다시 연 뒤에는 자동으로 되돌리지 않습니다. 서버에서 아래 명령을 실행하면 먼저 사라질 판정, 놓침, 보류와 취소될 권한·설정 변경의 목록을 표시하고, 그 목록을 확인한 사람이 다시 실행해야 되돌립니다.',
  keptUnfinished:
    '끝나지 않은 업그레이드의 사본입니다. 서버에서 아래 명령으로 이전 버전으로 되돌린 뒤 다시 업그레이드하십시오.',
};

/** GPU 화면: 학습 장치가 GPU가 아닐 때 한 번만 말하고, 쓸 수 없는 설정은 감춘다. */
export const gpuSetup = {
  cpuMode:
    '이 서버는 학습 장치를 CPU로 지정해 실행 중입니다. 아래 GPU는 서버 장비의 현황이며 학습에 쓰지 않습니다.',
  noUsable: 'GPU 선택과 동시 학습 수 설정은 적용되지 않습니다.',
  pinned: (n: number) =>
    `서버에서 CUDA 번호 ${n}을 지정했습니다. 이 번호로 지정한 학습은 해당 장치를 허용해야 시작할 수 있습니다.`,
  heldNone: '없음',
  trainingBlocked:
    '설정을 저장해도 학습 환경에서 장치를 확인할 때까지 GPU 학습을 시작할 수 없습니다.',
  maxFromUsable: (n: number) => `정하지 않으면 학습에 쓸 수 있는 GPU 수(${n})가 기본값입니다.`,
  maxCapped: (n: number) => `설정상 동시 학습 상한 ${num(n)}건`,
  selectedLimit: (count: number, max: number) =>
    `현재 선택으로 학습에 쓸 수 있는 GPU는 ${num(count)}장입니다. 동시에 최대 ${num(Math.min(count, max))}건까지 학습합니다.`,
  pretrainedLine: (approved: number, total: number) =>
    `검출·분할 사전 학습 파일: 승인 ${num(approved)} / ${total}`,
  pretrainedOpen: '사전 학습 파일 관리',
};
