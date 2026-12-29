/**
 * 도우미의 공급자 선택과 사내 설치 모델(OpenAI 호환 주소) 문구. 어조와 용어는 messages.ts의 용어집을 따른다.
 *   사내 설치 모델 ← 온프레미스, 로컬 LLM, 자체 호스팅 모델 (공장 안 서버에서 도는 모델)
 *   외부 공급자    ← 클라우드, OpenAI (회사 API 키로 쓰는 인터넷 너머의 공급자)
 */
import { num } from './domain/num';
import { readableText } from './domain/readableText';
import { lengthWarning } from './messages.input';

export function assistantInputWarning(text: string) {
  const trimmed = text.trim();
  if ((trimmed && !readableText(trimmed)) || /[\p{Cc}\p{Cs}]/u.test(text.replace(/[\t\r\n]/gu, '')))
    return '요청과 답변에 읽을 수 있는 문자를 입력하십시오. 제어 문자는 지우십시오.';
  return lengthWarning(trimmed, 4000);
}

/** 직접 확인이 필요한 이름표와 영역은 사용자가 정한다. */
export const taskRequests = {
  kinds: [
    { text: '종류별 사진 수와 이름표 현황을 알려 주십시오.', photos: false },
    { text: '이 폴더에서 종류별로 사진을 가져와 주십시오.', photos: true },
  ],
  location: [
    { text: '박스를 확인할 사진이 몇 장인지 알려 주십시오.', photos: false },
    { text: '불량 위치를 표시할 사진을 가져와 주십시오.', photos: true },
  ],
  segmentation: [
    { text: '불량 영역을 확인할 사진 수를 알려 주십시오.', photos: false },
    { text: '이 폴더의 사진과 영역 표시를 가져와 주십시오.', photos: true },
  ],
  anomaly: [
    { text: '양품과 불량 사진이 각각 몇 장인지 알려 주십시오.', photos: false },
    { text: '이 폴더에서 양품과 불량 사진을 가져와 주십시오.', photos: true },
  ],
  reading: {
    data: [
      { text: '저장한 읽을 영역의 초안을 확인해 주십시오.', photos: false },
      { text: '문자를 읽을 참조 사진을 가져와 주십시오.', photos: true },
    ],
    train: [
      { text: '리더를 만들기 전에 확인할 항목을 알려 주십시오.', photos: false },
      { text: '추가 학습에 쓸 정답의 확인 상태를 알려 주십시오.', photos: false },
    ],
    result: [
      { text: '운영 리더의 정보를 알려 주십시오.', photos: false },
      { text: '이 사진 한 장에서 문자를 읽어 주십시오.', photos: true },
    ],
  },
  enhancement: {
    data: [
      { text: '사진 쌍을 준비하는 방법을 알려 주십시오.', photos: false },
      { text: '사진 쌍으로 쓸 두 폴더를 가져와 주십시오.', photos: true },
    ],
    train: [
      { text: '복원 학습 전에 사진 쌍을 확인해 주십시오.', photos: false },
      { text: '지금 복원 학습이 어디까지 진행됐는지 알려 주십시오.', photos: false },
    ],
    result: [
      { text: '사진 복원 전후의 평가 결과를 설명해 주십시오.', photos: false },
      { text: '이 사진 한 장을 복원해 주십시오.', photos: true },
    ],
  },
  operate: [
    { text: '운영 모델과 최근 검사 현황을 알려 주십시오.', photos: false },
    { text: '제가 확인할 재검 목록을 보여 주십시오.', photos: false },
  ],
  readiness: { text: '학습을 시작할 수 있는지 확인해 주십시오.', photos: false },
  example: (text: string) => `예: ${text}`,
} as const;

const regionEffect =
  '영역을 불량으로 확인하면 사진 전체에 대한 불량 의견으로 기록합니다. 합격한 사진은 재검으로 바뀌고 합격 사본이 있으면 회수합니다. 영역을 해제해도 합격으로 돌아가지 않습니다.';

export const assistantLocal = {
  approvalStart: '승인 내용 처음 보기',
  approvalNext: '승인 내용 더 보기',
  evaluationTitle: { 평가: '저장된 평가 확인', 시험: '시험 결과 확인', 검증: '검증 결과 확인' },
  access: {
    lost: '접근 권한을 잃는 사용자',
    gained: '접근 권한을 얻는 사용자',
    affected: '기본 역할이 바뀌는 사용자',
    unchanged: '지금 적용되는 역할이 바뀌는 사용자는 없습니다.',
    assignedOnly: '지정한 사람만 접근할 때는 팀 전체 기본 역할이 적용되지 않습니다.',
    count: (label: string, n: number) => `${label} ${num(n)}명`,
    list: '전체 명단 보기',
    unassign: '개별 역할 지정을 해제합니다.',
    assign: (role: string) => `개별 역할 지정 · ${role}`,
    admin: '서버 관리자는 개별 역할을 지정해도 관리자 권한을 유지합니다.',
    owner: '프로젝트 소유자의 개별 역할을 해제하면 담당자 권한이 적용됩니다.',
    missing:
      '적용할 역할 또는 대상자를 확인할 수 없습니다. 거절한 뒤 프로젝트 설정에서 권한을 확인하십시오.',
  },
  project: {
    approve: '승인하면 프로젝트 설정 변경 작업을 실행합니다.',
    fields: {
      name: '프로젝트 이름',
      normalLabel: '양품 이름표',
      variant: '검사 구분',
      directionEnabled: '방향 표시',
      missRateTarget: '목표 미검률',
      targetReviewShare: '확인으로 보낼 양품 비율',
      reviewThreshold: '재검 기준값',
    },
    disabled: '사용 안 함',
    enabled: '사용',
    default: '기본값',
    clear: '지정 해제',
    empty: '지정하지 않음',
    reset: (base: string) => `기본값(${base})`,
    quote: (value: string) => `‘${value}’`,
    change: (name: string, before: string, after: string) => `${name} · ${before} → ${after}`,
    /** 양품 이름표를 정하거나 바꾸면 나머지 이름표의 뜻도 함께 바뀐다 */
    normalEffect:
      '이 이름표가 아닌 종류는 모두 불량으로 봅니다. 진행 중인 검사가 있으면 판정을 확인하십시오.',
    missEffect:
      '진행 중인 검사의 남은 사진에도 새 목표를 적용하며 담당자의 조기 허용을 해제합니다. 이미 내린 판정은 유지됩니다.',
    shareEffect: '확인으로 보낼 양품 비율은 다음 학습부터 적용됩니다.',
    /** 판정 기준이 바뀌면 화면의 저장과 같이 조기 허용이 끝난다 (invalidate_pass_exceptions) */
    releaseEffect: '담당자의 조기 허용을 해제합니다.',
    missing: '변경 전후의 설정을 확인할 수 없습니다. 거절한 뒤 프로젝트 설정을 확인하십시오.',
  },
  gpuScope: '설치 서버 전체',
  gpuStop: 'GPU 배정 중지',
  gpuCurrent: (value: string) => `현재 · ${value}`,
  gpuProposed: (value: string) => `변경 후 · ${value}`,
  importCount: (added: number, skipped: number) =>
    `가져온 사진 ${num(added)}장 · 가져오지 않은 파일 ${num(skipped)}개`,
  formatSkipped: (count: number, reason = '지원하지 않는 형식입니다') =>
    `제외한 파일 중 ${num(count)}개는 ${reason}.`,
  removal: {
    project: (name: string) => `프로젝트 ‘${name}’`,
    created: (stamp: string) => `프로젝트를 만든 시각 · ${stamp}`,
    noCreated: '프로젝트를 만든 시각이 기록되지 않았습니다.',
    missing: '삭제 범위를 확인할 수 없습니다. 거절한 뒤 프로젝트와 기록을 확인하십시오.',
    photos: (photos: number, excluded: number) =>
      `사진 ${num(photos)}장 · 제외한 사진 ${num(excluded)}장. 원본 파일과 이름표도 함께 삭제합니다.`,
    models: (models: number, snapshots: number) =>
      `모델 ${num(models)}개와 평가 결과 · 저장한 시점 ${num(snapshots)}개`,
    originals: (n: number) => `사진 목록에는 없지만 모델 학습 기록에 보관한 원본 ${num(n)}장`,
    records: (inspections: number, decisions: number) =>
      `검사 ${num(inspections)}건(시험·보관 포함) · 결정 기록 ${num(decisions)}건`,
    openWork: (secondChecks: number, undecided: number) =>
      `두 번째 확인 대기 ${num(secondChecks)}건 · 확정하지 않은 재검 ${num(undecided)}건`,
    alerts: (pending: number, failed: number) =>
      `통보·메일 전송 대기 ${num(pending)}건 · 실패 ${num(failed)}건`,
    effect:
      '검사 사진과 결과, 결정 기록, 전송 목록도 삭제합니다. 이미 보낸 알림과 프로젝트 밖의 사본은 남습니다.',
    backup: '필요한 자료는 먼저 백업하십시오.',
    done: '프로젝트를 삭제했습니다.',
    leftover:
      '프로젝트를 목록에서 제거했지만 서버에 파일이 남았습니다. 설치 관리자에게 남은 파일의 정리를 요청하십시오.',
    unknown:
      '삭제 결과를 확인하지 못했습니다. 다시 요청하기 전에 프로젝트 목록과 서버의 파일을 확인하십시오.',
    attention: '정리 확인',
    pending: '프로젝트 삭제 결과를 확인하고 있습니다.',
    checking: '삭제 결과 확인 중',
    stop: '도우미를 멈춰도 이미 시작한 삭제는 되돌릴 수 없습니다.',
    overview: '운영 현황 보기',
    projects: '프로젝트 목록 보기',
    endings: {
      removalExpired: {
        title: '프로젝트를 삭제하지 않았습니다',
        body: '요청을 시작한 기기의 로그인이 끝나 승인만 기록했습니다. 운영 현황에서 프로젝트가 남아 있는지 확인하십시오.',
      },
      removalChanged: {
        title: '프로젝트를 삭제하지 않았습니다',
        body: '카드를 만든 뒤 프로젝트가 바뀌었습니다. 삭제할 내용을 다시 확인하십시오. 검사·결정 기록은 운영 현황에서 볼 수 있습니다.',
      },
      removalUnavailable: {
        title: '삭제 범위를 확인할 수 없습니다',
        body: '프로젝트를 삭제하지 않았습니다. 운영 현황과 결정 기록을 확인하고 관리자에게 문의하십시오.',
      },
      removalUnknown: {
        title: '삭제 결과를 확인하지 못했습니다',
        body: '다시 요청하기 전에 프로젝트 목록과 서버의 파일을 확인하십시오.',
      },
    },
  },
  download: {
    ready: '준비됨',
    unverified: '파일 확인 불가',
    records: { name: '결정 기록', receive: (format: string) => `결정 기록 ${format} 내려받기` },
    model: { name: '모델 패키지', receive: () => '모델 패키지 ZIP 내려받기' },
    report: { name: '보고서', receive: (format: string) => `보고서 ${format} 내려받기` },
    inspection: { name: '검사 결과', receive: () => '검사 결과 CSV 내려받기' },
    labels: { name: '이름표', receive: () => '이름표 ZIP 내려받기' },
    labelMe: { name: '영역 표시 LabelMe', receive: () => '영역 표시 LabelMe JSON 내려받기' },
    snapshot: {
      name: '저장한 시점 사진 목록',
      receive: () => '저장한 시점 사진 목록 CSV 내려받기',
    },
    unavailable:
      '이 프로젝트에서 내려받을 파일을 확인하지 못했습니다. 대상을 확인하고 다시 요청하십시오.',
    prepare: '단추를 누르면 현재 권한으로 파일을 받습니다. 도우미는 내용을 보지 않습니다.',
    modelNote:
      '내려받을 때의 판정 기준을 사용합니다. 독립 실행 시 합격 후보는 재검으로 보냅니다. 사용하기 전에 패키지의 입력 규격과 이용 조건을 확인하십시오.',
    range: (limit: number) =>
      '한 쪽에 최대 ' + num(limit) + '건 · 누를 때마다 현재 기록을 읽습니다.',
    start: (value: string) => value + '부터 (포함)',
    end: (value: string) => value + '까지 (제외)',
    continuation: '이전 기록에 이어서 받습니다. 이 파일에 앞쪽 기록은 포함되지 않습니다.',
    next: (format: string) => `다음 쪽 ${format} 내려받기`,
    waiting: '파일을 받는 중입니다…',
    stop: '내려받기 취소',
    stopped: '내려받기를 취소했습니다.',
    sent: '브라우저에서 내려받기를 시작했습니다.',
    sentPage: (page: number) => '요청한 범위의 ' + num(page) + '쪽을 브라우저로 보냈습니다.',
    more: '다음 쪽에 기록이 더 있습니다.',
    last: '다음 쪽이 없습니다.',
    unknown: '다음 쪽이 있는지 확인할 수 없습니다. 결정 기록에서 범위를 대조하십시오.',
    page: (n: number) => num(n) + '쪽',
    repeat: (n: number) => `${num(n)}쪽 다시 받기`,
    retry: '다시 시도',
    badFile: '파일 형식이 일치하지 않습니다. 대상을 확인한 뒤 다시 시도하십시오.',
    denied: '내려받을 권한이 없습니다. 프로젝트 담당자에게 문의하십시오.',
    missing: '파일을 찾지 못했습니다. 프로젝트에서 대상과 권한을 다시 확인하십시오.',
    failed: '파일을 받지 못했습니다. 연결과 대상을 확인한 뒤 다시 시도하십시오.',
  },
  deletionMissing:
    '삭제할 사진과 수량을 확인할 수 없습니다. 거절한 뒤 사진과 이름표에서 대상을 확인하고 다시 요청하십시오.',
  inspectionStatus: {
    processed: '사진 처리 완료',
    empty: '처리한 사진이 없습니다. 검사 기록에서 검사 대상과 입력 상태를 확인하십시오.',
    multiple:
      '조회한 검사 중 확인이 필요한 검사가 있습니다. 검사별로 기록을 열어 최신 판정과 처리한 사진을 확인하십시오.',
    progress: '사진 처리 진행률',
    pending: '확인 대기',
    processingCheck: '처리 확인',
    reviewFirst: '사람이 판정을 확정하기 전에는 검사가 끝난 것으로 보지 않습니다.',
    again: (n: number) => '재검토 필요 ' + num(n) + '장',
    overlap: '재검토할 사진은 확인 대기에 포함됩니다.',
    /** 첫 사람의 판정은 두 번째 사람이 동의하기 전에는 확정한 판정이 아니다 */
    secondPending: (n: number) =>
      '두 사람 확인 대기 ' + num(n) + '장. 두 번째 사람이 동의하기 전에는 확정한 판정이 아닙니다.',
    secondAtCheck: (n: number) =>
      '조회할 때 두 사람 확인 대기 ' +
      num(n) +
      '장이 있었습니다. 검사 기록에서 최신 판정을 확인하십시오.',
    checkOverlap:
      '재검토할 사진이 확인 대기나 미처리 사진에 포함될 수 있습니다. 장수를 더하지 마십시오.',
    unknown:
      '검사 수량을 확인할 수 없습니다. 검사 기록에서 처리한 사진과 확인 대기를 확인하십시오.',
    check: '검사 기록에서 최신 판정과 확인할 사진을 대조하십시오.',
    unprocessed: (left: string, pending: number | null) =>
      '조회 당시 ' +
      left +
      (pending ? '과 확인 대기 ' + num(pending) + '장' : '') +
      '이 있었습니다. 검사 기록을 대조한 뒤 판정하지 않은 사진은 다시 검사하십시오.',
    noStatus: '상태 확인 필요',
    atCheck: '조회 당시',
    noneAtCheck: '조회 당시 재검으로 남은 사진이 없습니다.',
    checkCount: '입력한 사진과 검사 기록을 대조한 뒤 미처리 사진과 확인 대기를 확인하십시오.',
    checkInput: '검사 대상이 빠지지 않았는지 입력 폴더나 첨부 목록과 대조하십시오.',
    received: '조회됨',
    noReceipt:
      '접수한 검사를 확인할 수 없습니다. 다시 요청하기 전에 검사 목록에서 접수 여부를 확인하십시오.',
    watchUnchecked:
      '실시간 검사 상태를 아직 확인하지 않았습니다. ‘검사 보기’에서 입력 폴더와 감시 상태를 확인하십시오.',
    batchUnchecked:
      '검사 결과를 아직 확인하지 않았습니다. ‘검사 보기’에서 처리한 장수와 확인 대기를 확인하십시오.',
    unchecked:
      '시작을 요청한 검사 중 상태를 확인하지 않은 검사가 있습니다. 검사별로 기록을 열어 입력 상태와 처리한 장수를 확인하십시오.',
    watchChange: '실시간 검사 상태 변경',
    waitingInput: (name: string) => name + ' · 판정한 사진 0장',
    acceptedPhotos: (name: string, processed: number, total: number) =>
      `${name} · 접수한 사진 ${num(total)}장 중 ${num(processed)}장 처리`,
    unknownQueue: '대기 중인 파일 수를 확인할 수 없습니다. 검사 기록과 입력 폴더를 대조하십시오.',
    files: (n: number, stopped: boolean) =>
      (stopped ? '판정하지 않은 파일 ' : '대기 중인 파일 ') + num(n) + '개',
    inQueue: (n: number) =>
      '미처리 사진 ' + num(n) + '장도 이 파일 수에 포함됩니다. 따로 더하지 마십시오.',
    filesAtCheck: (files: string, pending: number | null, stopped: boolean) =>
      '조회 당시 ' +
      files +
      (pending ? '와 확인 대기 ' + num(pending) + '장이' : '가') +
      ' 있었습니다. ' +
      (stopped
        ? '검사 기록을 대조한 뒤 판정하지 않은 파일은 다시 검사하십시오.'
        : '검사 기록에서 최신 판정을 확인하십시오.'),
    closedAtCheck:
      '조회할 때는 확인 대기가 없었습니다. 판정은 바뀔 수 있으므로 검사 기록에서 최신 상태를 확인하십시오.',
    rawNotice: '모델 답변과 검사 기록이 다르면 검사 기록을 우선하십시오.',
    trial: '비운영 검사입니다. 결과는 자동 합격 근거가 되지 않습니다.',
    pendingAtCheck: (n: number) =>
      '조회할 때 확인 대기 ' + num(n) + '장이 있었습니다. 검사 기록에서 최신 판정을 확인하십시오.',
  },
  operation: {
    missing:
      '검사 대상과 작업 내용을 대조할 수 없습니다. 거절한 뒤 폴더와 검사 기록을 확인하십시오.',
    watchStarted:
      '실시간 검사 시작 요청을 접수했습니다. 검사 화면에서 폴더와 입력 상태를 확인하십시오.',
    resume: '실시간 검사를 다시 시작합니다. 대기 중인 사진과 새로 들어오는 사진을 판정합니다.',
    pause: '실시간 검사를 일시 정지합니다.',
    stop: '실시간 검사를 중지합니다. 같은 검사를 다시 시작할 수 없습니다.',
    settled:
      '사진이 다 저장되기 전에도 열릴 수 있습니다. 장비가 지원하면 ‘이름 바꾸기’ 또는 ‘완료 표시’를 요청하십시오. 정해진 횟수 안에 열리지 않는 사진은 재검으로 둡니다.',
    archive:
      '보관한 검사는 계속 볼 수 있습니다. 이 검사에서 사용한 모델은 다른 보호 조건이 없으면 정리 대상이 됩니다. 운영 모델은 계속 보호합니다.',
    delete:
      '보관한 검사의 사진과 사진별 검사 결과를 삭제합니다. 검사 요약과 변경 이력은 남습니다. 결정 기록과 판정별 사본도 남습니다.',
    beforeDelete:
      '삭제한 검사에서는 사진을 열거나 재검할 수 없습니다. 필요한 판정과 자료 백업을 먼저 마치십시오.',
    deleted: '보관한 검사를 삭제했습니다. 검사 목록에서 다른 검사를 확인할 수 있습니다.',
    checkCount: '수량 확인',
    copyWarning:
      '모든 사진을 복사했다고 확인할 수 없습니다. 처리한 사진 수와 판정별 폴더의 사본을 대조하십시오.',
    missingCount: '복사한 사진 수를 확인할 수 없습니다. 판정별 복사 폴더에서 사본을 확인하십시오.',
    partial: (n: number) =>
      '처리한 사진 중 ' + num(n) + '장의 사본이 없습니다. 원본과 복사 폴더를 확인하십시오.',
    copied: (processed: number, copied: number) =>
      '처리한 사진 ' + num(processed) + '장 중 ' + num(copied) + '장을 판정별 폴더로 복사했습니다.',
    empty: '처리한 사진이 없어 사본을 만들지 않았습니다.',
    restoredHeld: (n: number) =>
      '이 가운데 복원 뒤 사람이 다시 판정하지 않은 사진 ' +
      num(n) +
      '장은 합격이나 분류 결과 대신 재검 폴더에 넣었습니다.',
  },
  decision: {
    missing:
      '사진과 판정 내용을 대조할 수 없습니다. 거절한 뒤 검사 기록을 확인하고 다시 요청하십시오.',
    loading: '사진을 불러오는 중입니다.',
    unavailable: '사진을 불러오지 못했습니다. 사진을 확인하기 전에는 승인할 수 없습니다.',
    retry: '사진 다시 불러오기',
    preview: '판정할 사진',
    enlarge: '사진 크게 보기',
    full: '사진 전체 보기',
    zoom: '선택한 영역 확대',
    newTab: '사진만 새 탭에서 보기',
    original: '사진만 보기',
    mark: '영역 표시',
    close: '사진 닫기',
    noImage: '검사 사진이 보관되지 않았습니다. 현장에서 같은 부품과 원본을 대조하십시오.',
    failed: '처리하지 못한 사진입니다. 원본을 확인하십시오.',
    verify: '사진과 변경할 판정을 확인했습니다.',
    verifyInstruction: '사진과 변경 내용을 직접 확인한 뒤 확인란을 선택하십시오.',
    opinion: (verdict: string) => `${verdict} 의견을 기록합니다.`,
    outcome: (before: string, after: string) =>
      before === after
        ? `기록한 뒤에도 ${after} 상태입니다.`
        : `기록한 뒤 판정 · ${before} → ${after}`,
    undo: (before: string, after: string) => '사람의 판정 되돌리기 · ' + before + ' → ' + after,
    recorded: (verdict: string) => '지금 판정 · ' + verdict,
    secondCheck:
      '두 번째 확인은 검토 화면에서 사진을 직접 보고 하십시오. 도우미는 두 번째 확인 대상 사진의 판정을 기록하지 않습니다.',
    sameUndo: (verdict: string) =>
      '사람의 판정 되돌리기 · 최초 판정인 ' + verdict + ' 상태가 유지됩니다.',
    undoPass:
      '되돌리면 이 사진은 합격으로 돌아갑니다. 불량을 놓치지 않도록 원본을 먼저 확인하십시오.',
    /** 한 사람만 합격으로 판정해 두 번째 사람을 기다리는 사진의 상태 */
    waiting: '재검(두 사람 확인 대기)',
    undoWaits:
      '되돌리면 앞선 합격 판정이 두 사람 확인을 다시 기다립니다. 다른 사람이 동의할 때까지 이 사진은 재검입니다.',
    /** 두 사람 확인을 켠 동안 합격 카드에는 기록한 뒤의 판정 대신 이 문장이 나온다. 누가 먼저 확인했는지와 관계없이 맞는 말이다. */
    twoPeople: '두 사람이 합격으로 확인한 사진만 합격이 됩니다.',
    /** 앞선 의견을 볼 수 없는 사람의 불합격 카드에 언제나 나온다. 이 사진에 먼저 확인한 사람이 있다는 뜻이 아니다. */
    passMayWait: '다른 사람의 합격이 두 번째 확인을 기다리는 사진이면 불합격 대신 재검이 됩니다.',
    disagreementRecorded:
      '다른 사람의 판정이 합격에 반대하므로 그 판정에 대한 다른 의견으로 기록합니다.',
    disagreementPass:
      '합격으로 확정되지 않습니다. 다른 사람의 판정이 합격에 반대하므로 그 판정에 대한 다른 의견으로 기록합니다. 의견이 정리될 때까지 이 사진은 재검입니다.',
    undoneWaiting:
      '확정을 되돌렸습니다. 앞선 합격 판정이 두 사람 확인을 기다립니다. 다른 사람이 동의할 때까지 이 사진은 재검입니다.',
    savedWaiting: '합격 판정을 기록했습니다. 두 사람 확인이 끝날 때까지 이 사진은 재검입니다.',
    /** 다른 사람이 확정한 판정에 되돌리기를 요청한 경우: 되돌리지 않고 다른 의견으로 기록한다 */
    disagreement: (from: string, to: string) => '다른 의견으로 기록 · ' + from + ' → ' + to,
    disagreementNote:
      '되돌리기가 아닙니다. 다른 사람이 확정한 판정이므로 되돌리지 않고 그 판정에 대한 다른 의견으로 기록합니다. 그 판정과 다른 의견이 함께 남고 사람이 다시 판정해야 합니다.',
    /** 두 번째 사람이 본인의 답을 되돌리는 경우: 동의, 또는 의견이 갈린 사진에 남긴 본인의 의견 */
    ownUndo: {
      change: (what: 'agreement' | 'opinion', from: string, to: string) =>
        `${what === 'agreement' ? '본인의 동의 되돌리기' : '본인의 의견 되돌리기'} · ` +
        (from === to ? `${to} 상태가 유지됩니다.` : `${from} → ${to}`),
      agreement:
        '본인이 기록한 동의만 되돌립니다. 먼저 확정한 판정은 그대로 남고, 이 사진은 두 번째 확인을 다시 기다립니다.',
      opinion:
        '본인이 기록한 의견만 되돌립니다. 다른 사람의 판정은 그대로 남고, 되돌린 기록도 남습니다.',
      recheck:
        '되돌려도 합격으로 돌아가지 않고 재검으로 남습니다. 합격은 사진을 확인한 뒤 다시 확정해야 합니다.',
      agreementDone:
        '본인이 기록한 동의를 되돌렸습니다. 먼저 확정한 판정은 그대로 남아 있으며, 이 사진은 두 번째 확인을 다시 기다립니다.',
      opinionDone:
        '본인이 기록한 의견을 되돌렸습니다. 다른 사람의 판정은 그대로 남아 있으며, 되돌린 기록도 남았습니다.',
    },
    disagreed:
      '다른 의견으로 기록했습니다. 다른 사람이 확정한 판정은 되돌리지 않았으며 함께 기록에 남았습니다. 사람이 다시 판정해야 합니다.',
    verifyRegion: '사진과 표시된 영역, 변경 내용을 확인했습니다.',
    verifyOriginal: '현장에서 원본과 변경 내용을 확인했습니다.',
    regionOnly: regionEffect,
    /** 합격인 사진의 영역을 불량으로 확인하면 그 합격이 끝난다 (verdicts 규칙 13). 해제해도 돌아오지 않는다. */
    regionEndsPass:
      '영역을 불량으로 확인하면 사진 전체에 대한 불량 의견으로 기록합니다. 이 사진의 합격이 끝나 재검으로 바뀌고 합격 사본이 있으면 회수합니다. 영역을 해제해도 합격으로 돌아가지 않습니다.',
    regionPassEnded:
      '이 영역을 불량으로 기록했습니다. 사진의 합격이 끝나 재검으로 바뀌었습니다. 합격 사본이 있으면 회수합니다. 검사 화면에서 사진을 다시 확인하십시오.',
    regionSaved: `이 영역의 판정을 기록했습니다. ${regionEffect}`,
    pass: '불량을 놓치지 않도록 사진 전체를 확인한 뒤 합격으로 확정하십시오.',
    inherited: '이전 검사에서 이어받은 판정입니다.',
    trial: '비운영 검사입니다. 자동 합격 근거에는 쓰이지 않습니다.',
    undone: '확정을 되돌렸습니다. 검사 기록에서 현재 판정을 확인하십시오.',
    needsReview:
      '확정을 되돌렸습니다. 재검토가 필요합니다. 검사 화면에서 사진을 다시 확인하십시오.',
    automatic: (verdict: string) =>
      `확정을 되돌렸습니다. 자동 판정(${verdict})으로 돌아갔으며 되돌린 기록이 남았습니다. 본인이 먼저 확정한 판정은 다시 적용되지 않습니다. 다른 사람이 확정한 판정이 있었다면 그 판정이 적용됩니다.`,
    saved: '사진에 대한 의견을 기록했습니다.',
    lineSaved: '라인 검사 판정을 기록했습니다.',
    lineUndone: '라인 검사에서 사람이 확정한 판정을 되돌렸습니다.',
  },
  /** 도우미가 카드로 만들지 않고 사람이 직접 처리하는 일 (합격 확정, 운영 모델 지정 등). 본문은 서버가 대상의 이름과 함께 보낸다. */
  ownPage: {
    photo: '검토 화면에서 사진 열기',
    line: '라인 재검 화면에서 열기',
    settings: '프로젝트 설정 보기',
    photos: (n: number) => `사진과 이름표에서 사진 ${num(n)}장 선택`,
    open: '사진과 이름표에서 사진 열기',
    endings: {
      ownPage: {
        title: '화면에서 직접 처리하십시오',
        body: '도우미에서 하지 않는 작업입니다. 해당 화면에서 내용을 확인한 뒤 직접 처리하십시오.',
      },
      missedDefect: {
        title: '모델이 놓친 불량입니다',
        body: '도우미에서는 바꾸지 않습니다. 사진과 이름표 화면에서 사진을 크게 보고 사유를 적어 이름표 확인을 요청하십시오. 다른 사람이 확정해야 바뀝니다.',
      },
    },
  },
  /** 확인할 일의 항목을 맡거나 풀거나 넘겨받는 카드와 전문가에게 물은 질문을 끝내는 카드 */
  reviewItem: {
    missing:
      '어느 항목인지, 누가 맡았는지 확인할 수 없습니다. 거절한 뒤 ‘오늘’에서 항목을 확인하십시오.',
    photo: (name: string) => `사진 · ${name}`,
    noName: '이름을 확인할 수 없는 사진',
    list: (name: string) => `목록 · ${name}`,
    inspection: (name: string) => `검사 · ${name}`,
    noInspection: '이름을 확인할 수 없는 검사',
    part: (id: string) => `부품 · ${id}`,
    me: '본인',
    person: (name: string) => `${name}님`,
    holder: (who: string, at: string) => `지금 맡은 사람 · ${who} · ${at}부터`,
    nobody: '지금 맡은 사람 · 없음',
    unlisted: '지금은 확인할 일 목록에 없는 항목입니다. 맡기만 해제합니다.',
    claim:
      '승인하면 본인이 이 항목을 맡습니다. 다른 사람의 목록에서 빠지고, 30분이 지나면 자동으로 풀립니다.',
    already: '이미 본인이 맡은 항목입니다. 승인해도 맡은 때는 바뀌지 않습니다.',
    release: '승인하면 맡기를 해제합니다. 다른 사람이 이 항목을 맡을 수 있습니다.',
    releaseOther: (who: string) =>
      `승인하면 ${who}의 맡기를 해제합니다. 다른 사람이 이 항목을 맡을 수 있습니다. 해제한 기록은 접근 이력에 남습니다.`,
    takeover: (who: string) =>
      `승인하면 맡은 사람이 ${who}에서 본인으로 바뀝니다. 넘겨받은 기록은 접근 이력에 남습니다.`,
    /** 확인 완료: 도우미는 답을 대신 쓰지 않으므로 답이 없다는 사실을 함께 말한다. */
    resolve: [
      '승인하면 질문을 확인 완료로 끝내고 전문가 확인 목록에서 뺍니다. 사진의 이름표와 판정은 바뀌지 않습니다.',
      '답은 보내지 않습니다. 물은 사람에게는 ‘의견 없이 확인을 마쳤습니다.’라고 표시됩니다.',
      '답을 적으려면 거절한 뒤 ‘오늘’에서 직접 답하십시오.',
    ],
    preview: '질문을 받은 사진',
    verify: '사진과 질문을 확인했습니다.',
    ending: '확인할 일의 항목을 처리하지 않았습니다',
    endingBody: '확인할 일 목록에서 항목과 맡은 사람을 다시 확인하십시오.',
    today: '오늘 열기',
  },
  approvalTooEarly:
    '승인 요청이 화면에 나온 직후의 누름은 받지 않았습니다. 내용을 확인한 뒤 다시 누르십시오.',
  settingsChange: {
    missing: '변경 전후의 설정을 확인할 수 없습니다. 현재 설정에서 항목과 값을 확인하십시오.',
    same: '현재 설정과 같습니다.',
    actual: (before: number, after: number) =>
      `불합격 표본에는 두 비율 중 큰 값을 씁니다(${before}% → ${after}%).`,
    fieldRisk: '표본 확인 비율을 낮추면 사람이 확인하는 사진이 줄어들 수 있습니다.',
    deadline: '이미 뽑은 표본의 기한은 늘어나지 않습니다.',
    hold: '검증이 끝날 때까지는 합격 후보도 사람이 확인합니다.',
    /** 두 사람 확인은 꺼짐(0) 또는 켜짐(100)이다. 저장된 그 사이 값은 켜짐으로 읽는다 (review_claims.percent) */
    secondChange: (before: number, after: number) =>
      `${before ? '켜짐' : '꺼짐'} → ${after ? '켜짐' : '꺼짐'}. ${after === 0 ? '두 번째 확인을 중지합니다. 기다리던 합격도 한 사람의 판정으로 확정됩니다.' : '사람이 내린 합격은 모두 두 번째 확인을 기다립니다.'}`,
    waiting: (n: number) =>
      n === 0
        ? '지금 두 사람 확인을 기다리는 검사 판정은 없습니다.'
        : `이미 두 사람 확인을 기다리는 검사 판정 ${num(n)}건은 계속 기다립니다.`,
    waitingSettled: (n: number) =>
      n === 0
        ? '지금 두 사람 확인을 기다리는 검사 판정은 없습니다.'
        : `두 사람 확인을 기다리는 검사 판정 ${num(n)}건은 더 기다리지 않습니다. 두 번째 사람 없이 확정됩니다.`,
    waitingUnreadable: (n: number) =>
      `그중 원본이 없어 화면에서 확인할 수 없는 ${num(n)}건을 포함합니다.`,
    newlyChecked: (n: number) =>
      `이미 확정한 검사 판정 ${num(n)}건이 새로 두 사람 확인 대상이 됩니다. 그중 합격은 다른 사람이 동의할 때까지 재검이며, 합격 폴더에 있는 사본은 재검 폴더로 옮깁니다.`,
    waitingLines: (n: number) =>
      `다른 사람의 확인을 기다리는 라인 기록 ${num(n)}건은 따로 있으며 설정을 바꿔도 계속 기다립니다.`,
    waitingLabels: (n: number) =>
      `두 사람 확인을 기다리는 사진 이름표 ${num(n)}건은 새 설정에 따라 다시 정합니다.`,
    waitingMissing:
      '두 사람 확인을 기다리는 기존 판정의 건수를 확인할 수 없습니다. 거절한 뒤 다시 요청하십시오.',
    driftSaved: '저장한 허용 범위',
    readFresh: '열어 둔 입력란에는 이전 값이 남을 수 있습니다. 새 탭에서 허용 범위를 확인하십시오.',
    newTab: '새 탭',
    unchanged: '현재 값 유지',
    driftRisk:
      '허용 범위를 넓힌 항목에서는 이전에 경보가 나온 값도 범위 안으로 표시될 수 있습니다.',
    retention: '운영 모델 외에 남길 최근 모델',
    retainAll: '자동으로 지우지 않음',
    count: (n: number) => `${n.toLocaleString('ko-KR')}개`,
    removeAll: '다음 학습을 접수하면 보호 대상 외의 완료된 모델을 모두 지웁니다.',
    removeOlder: '다음 학습을 접수하면 정한 수를 넘은 오래된 모델을 지웁니다.',
    protected: '운영 모델과 학습에 쓰는 초기 가중치, 보관 전 검사에 쓰인 모델은 남깁니다.',
    stopCleanup: '다음 학습을 접수할 때 모델을 자동으로 지우지 않습니다.',
  },
  retentionLink: '모델 자동 정리 보기',
  lineKey: {
    name: (name: string) => `라인 키 이름 · ${name}`,
    number: (id: string) => `키 번호 · ${id}`,
    check: '장비에 기록한 키 번호와 대조하십시오.',
    missing:
      '회수할 키의 이름과 번호, 사진 도착 감시를 확인할 수 없습니다. 거절한 뒤 발급한 키를 확인하십시오.',
    revoked: (id: string) => `회수했습니다. 키 번호 · ${id}`,
    link: '발급한 키 확인',
    endings: {
      keyChanged: {
        title: '라인 키를 회수하지 않았습니다',
        body: '프로젝트나 키 설정, 회수 상태가 바뀌었습니다. 장비의 키 번호와 현재 설정을 확인한 뒤 다시 요청하십시오.',
      },
      keyUnavailable: {
        title: '회수할 수 있는 키를 찾지 못했습니다',
        body: '이 프로젝트에서 발급한 키의 전체 번호와 회수 상태를 확인하십시오. 키 원문은 입력하지 마십시오.',
      },
      keyUnknown: {
        title: '키 회수 결과를 확인하지 못했습니다',
        body: '다시 요청하기 전에 발급한 키에서 해당 번호의 회수 상태를 확인하십시오.',
      },
    },
  },
  webhook: {
    current: (url: string) => `현재 통보 주소 · ${url}`,
    next: (url: string) => `새 통보 주소 · ${url}`,
    disable: '결정 통보 중지',
    pending: (n: number, failed: number) =>
      `전송 대기 ${num(n)}건 · 운영 알림 전송 실패 ${num(failed)}건`,
    preserve: '기존 서명 암호를 유지합니다. 새 수신 서버에도 같은 암호가 필요합니다.',
    remove: '서명 암호를 삭제합니다.',
    discard: '대기 중인 결정과 시험 통보를 삭제하고 최근 전송 시도 기록을 지웁니다.',
    redirect: '보내지 못한 운영 알림은 새 주소로 전송될 수 있습니다.',
    hold: '보내지 못한 운영 알림은 남아 다음에 설정한 주소로 전송될 수 있습니다.',
    missing:
      '통보 주소나 전송 대기 수를 확인할 수 없습니다. 거절한 뒤 현재 통보 설정을 확인하십시오.',
  },
  classChange: {
    photos: (n: number) => `사진 ${num(n)}장의 분류를 바꿉니다.`,
    edit: (n: number) => `사진 ${num(n)}장의 정보를 바꿉니다.`,
    box: (n: number) => `사진 ${num(n)}장의 박스를 저장합니다.`,
    photoLine: (from: string, to: string, n: number) => `‘${from}’ → ‘${to}’ · 사진 ${num(n)}장`,
    boxLine: (from: string, to: string, n: number) => `‘${from}’ → ‘${to}’ · 박스 ${num(n)}개`,
    added: (to: string, n: number) => `새 박스 ‘${to}’ · ${num(n)}개`,
    removed: (from: string, n: number) => `지우는 박스 ‘${from}’ · ${num(n)}개`,
    none: '이름표 없음',
    unchangedPhotos: (n: number) => `이미 같은 이름표인 사진 ${num(n)}장은 그대로 둡니다.`,
    unchangedBoxes: (n: number) => `분류와 위치·크기가 그대로인 박스 ${num(n)}개`,
    movedCount: (n: number) => `위치·크기가 바뀌는 박스 ${num(n)}개`,
    movedLine: (cls: string, before: string, after: string) => `‘${cls}’ · ${before} → ${after}`,
    place: (x: number, y: number, w: number, h: number) =>
      `위치 (${num(x)}, ${num(y)}) 크기 ${num(w)}×${num(h)}`,
    angle: (value: number) => `각도 ${num(value)}°`,
    head: (value: boolean | null) =>
      value === null ? '머리 방향 모름' : value ? '머리 방향 정방향' : '머리 방향 역방향',
    rotated: (cx: number, cy: number, width: number, height: number) =>
      `회전 중심 (${num(cx)}, ${num(cy)}) 크기 ${num(width)}×${num(height)}`,
    extra: (text: string) => `그 밖 ${text}`,
    movedTraining: '바뀐 박스 위치와 크기는 다음 학습의 정답으로 쓰입니다.',
    noClassChange: '분류는 바뀌지 않습니다.',
    groupKey: (key: string) => `부품 키 · ${key || '없음'}`,
    reviewed: '저장하면서 확인 완료로 표시합니다.',
    reviewedEmpty: '남은 박스가 없어 불량 없음으로 확인합니다.',
    training: '바뀐 분류는 다음 학습의 정답으로 쓰입니다.',
    missing: '바꿀 사진과 분류를 확인할 수 없습니다. 거절한 뒤 사진 목록을 다시 읽고 요청하십시오.',
  },
  /** 이름이 없으면 번호를 대신 보이지 않고 없다고 말한다. 서버의 문구(card_names.unknown)와 같다. */
  unnamed: {
    model: '이름을 확인할 수 없는 모델',
    run: '이름을 확인할 수 없는 검사',
    photo: '이름을 확인할 수 없는 사진',
    snapshot: '이름을 확인할 수 없는 저장한 시점',
    project: '이름을 확인할 수 없는 프로젝트',
    thing: '이름을 확인할 수 없는 항목',
  },
  prelabelMissing:
    '사전 박스의 위치와 검수 내용을 확인할 수 없습니다. 거절한 뒤 최신 사진에서 다시 요청하십시오.',
  transcript: {
    missing:
      '확정할 전사를 모두 확인할 수 없습니다. 거절한 뒤 결과 확인에서 최신 전사를 확인하십시오.',
    title: '확정할 전사',
    region: (index: number) => `영역 ${num(index)}`,
    previous: '기존 전사',
    replaces: '승인하면 기존에 확정한 전사를 아래 내용으로 바꿉니다.',
    open: '원본 사진과 전사 확인',
  },
  writeChange: {
    otherWindow:
      '파일을 첨부한 창에서 승인하십시오. 이 창에서는 거절하거나 작업을 중지할 수 있습니다.',
    filesMissing: '첨부 파일을 모두 확인할 수 없습니다. 거절한 뒤 파일을 다시 선택하십시오.',
    files: (total: number) => `첨부 파일 ${num(total)}개`,
    file: (index: number) => `파일 ${num(index)}`,
    bundle: (value: string) => `묶음 번호 · ${value}`,
    missing: '무엇을 바꾸는지 확인할 수 없습니다. 거절한 뒤 대상을 다시 읽고 요청하십시오.',
    values: '실행할 값',
    changed: (before: string, after: string) => `${before} → ${after}`,
    fromDefault: (base: string, after: string) => `기본값 ${base} → ${after}`,
    same: '기본값',
    kept: '저장된 값과 같음',
    rest: '나머지 설정 보기',
    restNote: '기본값이나 저장된 값과 같은 설정, 위에 이미 표시한 내용입니다.',
    technical: '관리자용 기술 정보',
    range: (start: number, end: number, total: number) =>
      `전체 ${num(total)}개 중 ${num(start)}~${num(end)}`,
    previous: '이전 항목',
    next: '다음 항목',
  },
  approvalProjectMissing:
    '대상 프로젝트를 확인할 수 없습니다. 거절한 뒤 프로젝트를 확인하고 다시 요청하십시오.',
  checkStatus: '상태 확인 불가',
  readAgain: '작업 상태를 확인할 수 없어 다시 조회합니다.',
  providerChanged:
    '요청을 보낼 곳이나 파일명 전송 설정이 바뀌었습니다. 공급자 안내와 작성한 내용을 확인하십시오.',
  activeDestinationChanged:
    '이 요청을 시작할 때와 도우미 연결이 다릅니다. 도우미를 멈춘 뒤 처리한 단계를 확인하고 다시 요청하십시오.',
  confirmProvider: '새 연결을 확인했습니다',
  filenamesAllowed: '사진 파일명을 공급자에게 보낼 수 있습니다.',
  answerNotSent: '연결이 바뀌어 답변을 보내지 않았습니다.',
  notApproved: '연결이 바뀌어 승인하지 않았습니다.',
  filesNotSent: '연결이 바뀌어 이 요청에 파일을 첨부하지 않았습니다.',
  startUnavailable:
    '도우미가 요청을 접수했는지 확인할 수 없습니다. 지난 요청과 연결 상태를 확인하십시오.',
  checkProvider: '연결 상태 다시 확인',
  providerLoading: '요청을 보낼 곳을 확인하고 있습니다.',
  providerUnknown:
    '도우미의 연결 상태를 확인할 수 없습니다. 다시 시도한 뒤 요청을 보낼 곳을 확인하십시오.',
  stopUnknown:
    '멈춤 요청이 전달됐는지 확인할 수 없습니다. 작업 상태를 확인한 뒤 계속 실행 중이면 다시 멈추십시오.',
  statusUnknown: '마지막으로 읽은 내용입니다. 현재 상태를 확인할 수 없습니다.',
  labelsRejected: '사진 이름표를 변경하지 못했습니다',
  storageRejected: '저장 공간이 부족합니다',
  sendingRequest: (title: string) => title + ' 요청을 보내고 있습니다.',
  jobApproval: {
    ask: '이 작업을 중지하시겠습니까?',
    read: '작업 상태 다시 확인',
    busy: '작업 상태 조회 중…',
    latest: (status: string) => '최근 조회 · ' + status,
    readAt: (stamp: string) => '조회 시각 ' + stamp,
    verify: {
      changed: '중지 요청을 처리하지 않았습니다. 승인한 작업의 최신 상태를 확인하십시오.',
      unknown: '승인한 작업의 상태만 조회합니다. 중지 요청은 다시 보내지 않습니다.',
    },
    unverified:
      '승인한 작업을 찾을 수 없습니다. 관리자에게 프로젝트 이름과 아래 작업의 접수 시각을 알려 주십시오.',
    denied: '이 작업을 조회할 권한이 없습니다. 프로젝트 담당자에게 요청하십시오.',
    readFailed: '작업 상태를 읽지 못했습니다. 연결을 확인한 뒤 다시 조회하십시오.',
    kind: {
      training: '모델 학습',
      search: '후보 학습',
      import: '사진 가져오기',
      prelabel: '사전 박스 만들기',
    },
    created: (stamp: string) => '접수 시각 ' + stamp,
    effect: {
      train: '승인하면 중지를 요청합니다. ‘학습’에서 중지 전에 처리한 내용을 확인하십시오.',
      data: '승인하면 중지를 요청합니다. ‘사진과 이름표’에서 중지 전에 처리한 내용을 확인하십시오.',
    },
    missing: '중지할 작업과 상태를 확인할 수 없습니다. 거절한 뒤 작업 기록을 확인하십시오.',
    pending: '도우미만 멈추면 이 중지 요청은 승인되지 않습니다. 작업 화면에서 상태를 확인하십시오.',
    cancelled: '작업 중지 요청을 승인한 기록이 없습니다. 해당 화면에서 작업 상태를 확인하십시오.',
    endings: {
      jobUnavailable: {
        title: '중지할 작업을 확인할 수 없습니다',
        body: '현재 프로젝트의 ‘학습’ 또는 ‘사진과 이름표’에서 중지할 작업이 대기 중이거나 진행 중인지 확인하십시오.',
      },
      jobChanged: {
        title: '프로젝트나 작업 상태가 바뀌었습니다',
        body: '중지 요청을 처리하지 않았습니다. 최신 작업 기록을 확인하십시오.',
      },
      jobUnknown: {
        title: '첫 응답만으로는 중지 요청의 처리 결과를 확인할 수 없습니다',
        body: '다시 요청하기 전에 해당 화면에서 작업 상태를 확인하십시오.',
      },
    },
  },
  featureJob: {
    start:
      '특징 계산 요청을 접수했습니다. 완료 여부는 이 대화에서 도우미에게 다시 물어 확인하십시오.',
    cancel:
      '중지 요청을 접수했습니다. 종료 여부는 이 대화에서 도우미에게 다시 물어 확인하십시오.',
    running: '조회 시점에 계산 중이었습니다. 이 대화에서 도우미에게 다시 물어 확인하십시오.',
    failed:
      '특징 계산에 실패했습니다. 관리자에게 스마트 라벨 엔진 설치 상태와 원본 사진 확인을 요청하십시오.',
    stopped: '특징 계산을 중지했습니다. 이미 계산한 특징은 지우지 않습니다.',
    done: '모든 사진의 특징 계산을 마쳤습니다.',
    unknown:
      '특징 계산 상태를 확인할 수 없습니다. 같은 요청을 보내기 전에 도우미에게 최신 상태를 물어 확인하십시오.',
    progress: (completed: number, total: number) =>
      `확인 당시 사진 ${num(total)}장 중 ${num(completed)}장 처리`,
  },
  jobStatus: {
    startingSearch: '후보 학습 시작',
    startingPrelabel: '사전 박스 작업 시작',
    search: '후보 학습 상태',
    prelabel: '사전 박스 작업 상태',
    rounds: (n: number, total: number) => `마지막 진행 보고 ${num(n)}회차 · 최대 ${num(total)}회차`,
    first: (total: number) => `보고된 회차 없음 · 최대 ${num(total)}회차`,
    interrupted: '진행 중에 멈춘 회차는 학습 곡선에 남지 않을 수 있습니다.',
    short: '학습은 설정한 최대 회차에 이르기 전에 끝날 수 있습니다.',
    pending: '중지 요청을 접수했습니다. 아직 작업 종료를 확인하지 못했습니다.',
    check:
      '작업 상태를 확인할 수 없습니다. 다시 요청하기 전에 해당 화면에서 작업 기록을 확인하십시오.',
    atCheck:
      '마지막 조회 때 작업이 진행 중이거나 대기 중이었습니다. 해당 화면에서 현재 상태를 확인하십시오.',
    checkStop: '중지 요청을 접수했습니다. ‘중지됨’으로 바뀌었는지 확인하십시오.',
    stopped: '작업을 중지했습니다. 해당 화면에서 중지 전에 처리한 내용을 확인하십시오.',
    failed: '작업에 실패했습니다. 해당 화면에서 원인을 확인하십시오.',
    trainingStopped: '학습을 중지했습니다. ‘학습 진행 보기’에서 중지 기록을 확인하십시오.',
    trainingFailed: '학습에 실패했습니다. ‘학습 진행 보기’에서 원인을 확인하십시오.',
    trainingDone: '학습을 마쳤습니다. ‘결과 보기’에서 검증 결과를 확인하십시오.',
    rawNotice: '모델 답변과 작업 기록이 다르면 작업 기록을 우선하십시오.',
  },
  stopAdvice: {
    watch:
      '도우미를 멈춰도 진행 중인 실시간 검사는 중지되지 않습니다. 중지하려면 검사 화면에서 ‘감시 중지’를 누르십시오.',
    inspection:
      '도우미를 멈춰도 진행 중인 검사는 중지되지 않습니다. 검사 화면에서 상태를 확인하십시오.',
    training:
      '도우미를 멈춰도 학습은 중지되지 않습니다. 학습도 중지하려면 ‘학습 중지’를 누르십시오.',
    noApproval: '검사 중지 요청을 승인한 기록이 없습니다.',
  },
  checkBeforeRetry: '이미 접수된 작업이 있는지 작업 화면에서 확인하십시오.',
  /* ----- 설정: 공급자 고르기 ----- */
  lead: '도우미가 요청을 보낼 공급자와 실행 한도를 정합니다. 관리자만 바꿀 수 있습니다.',
  loading: '도우미 설정을 불러오는 중입니다.',
  testChanged: '연결 시험 중 설정이 바뀌었습니다. 새 설정을 확인한 뒤 다시 시험하십시오.',
  settingsChanged:
    '도우미 설정이 바뀌었습니다. 저장된 설정을 다시 읽고 공급자와 사진 파일명 전송 여부를 확인하십시오.',
  settingsUnconfirmed:
    '도우미 설정을 확인할 수 없습니다. 다시 시도하기 전에 저장된 설정을 확인하십시오.',
  settingsDiscard: '다시 읽으면 작성 중인 내용과 새로 입력한 키가 지워집니다.',
  settingsReload: '저장된 설정 다시 읽기',
  roleSummary:
    '이 프로젝트에서 허용된 작업만 요청할 수 있습니다. 검사 현황이나 절차를 질문하십시오.',
  attachDenied: '이 작업에 필요한 첨부 권한이 없습니다. 첨부를 지운 뒤 요청하십시오.',
  adminRequired:
    '서버 관리자만 실행할 수 있는 작업입니다. 프로젝트 역할을 바꿔도 실행할 수 없습니다. 서버 관리자에게 요청하십시오.',
  cannotCreate:
    '이 계정으로는 새 검사를 만들 수 없습니다. 기존 프로젝트에서 맡은 작업을 요청하거나 담당자에게 새 프로젝트를 요청하십시오.',
  requestFiles: {
    labelsHeading: '사진과 이름표 파일이 필요합니다',
    unknownHeading: '첨부 요청을 확인할 수 없습니다',
    unverified: '첨부한 파일의 용도를 확인할 수 없습니다.',
    photoAttached: '사진을 첨부했습니다.',
    invalid:
      '파일의 용도를 확인하지 못해 파일을 보낼 수 없습니다. ‘도우미 멈추기’를 누르고 다시 요청하십시오.',
    crop: '도우미가 축 정렬에 사용할 사진 한 장을 요청했습니다.',
    batch:
      '도우미가 묶음 검사를 할 사진을 요청했습니다. 사진 수와 파일 목록을 확인하십시오. 검사 시작은 따로 승인합니다.',
    labels:
      '도우미가 이름표를 미리 볼 사진과 파일을 요청했습니다. 폴더 구조가 필요하면 폴더를 선택하십시오. 가져오기는 따로 승인합니다.',
    formats:
      '사진과 JSON, TXT, XML, data.yaml 또는 data.yml을 함께 보낼 수 있습니다. 업무와 무관한 자료가 없는지 확인하십시오.',
    confirm: '사진과 이름표 파일 목록을 확인했습니다.',
    pick: '파일 선택',
    labelsAttached: '사진과 이름표 자료를 첨부했습니다. 도우미가 작업을 이어 갑니다.',
    labelsHistory: '사진과 이름표 첨부 기록',
    labelsCount: (n: number) =>
      `사진과 이름표 자료 ${n.toLocaleString('ko-KR')}묶음을 첨부했습니다.`,
    batchHistory: '묶음 검사 사진 첨부 기록',
    cropHistory: '축 정렬 사진 첨부 기록',
    predictHistory: '판정 사진 첨부 기록',
    cropOne: '축 정렬용 사진을 한 장만 선택하십시오.',
    batchOnly: '빠진 사진이 없도록 제외한 파일을 확인하고 검사할 사진만 다시 선택하십시오.',
    noPhotos: '이름표와 짝이 되는 사진을 함께 선택하십시오.',
    singleBatch:
      '한 번에 파일 500개, 200 MiB까지 보낼 수 있습니다. 짝이 되는 자료를 같은 묶음으로 나누어 요청하십시오.',
    invalidPath:
      '파일 이름이나 폴더 이름이 너무 길거나 허용되지 않는 문자가 있습니다. 이름을 확인하고 다시 선택하십시오.',
    repeated: '상대 경로가 같은 파일이 있습니다. 중복된 파일을 확인하고 다시 선택하십시오.',
    large:
      '50 MiB를 넘는 파일이 있습니다. 사진과 이름표가 빠지지 않도록 크기를 확인하고 다시 선택하십시오.',
  },
  waitingDenied:
    '이 작업에 필요한 첨부 권한이 없습니다. ‘도우미 멈추기’를 누른 뒤 프로젝트 담당자에게 권한을 요청하십시오.',
  checkingAccess: '첨부 권한을 확인하고 있습니다.',
  accessError: '첨부 권한을 확인하지 못했습니다.',
  checkAccess: '첨부 권한 다시 확인',
  importOnly: '프로젝트에 넣을 사진만 첨부할 수 있습니다.',
  projectChanged: '첨부할 때와 다른 프로젝트입니다. 원래 프로젝트로 돌아가거나 첨부를 지우십시오.',
  privacyTitle: '공급자에게 보내는 정보',
  providerTitle: '공급자',
  providerLead:
    '도우미가 요청을 보낼 곳을 고릅니다. 사진 파일은 어느 공급자에게도 보내지 않습니다. 선택한 공급자의 입력만 저장합니다.',
  providerExternal: '외부 공급자 (회사 API 키)',
  providerExternalHelp:
    '인터넷을 통해 외부 공급자에게 요청 내용과 작업 결과의 요약을 보냅니다. 회사 API 키가 필요합니다.',
  providerLocal: '사내 설치 모델 (OpenAI 호환 주소)',
  providerLocalHelp:
    '사내망에 설치한 모델 서버(vLLM, Ollama, llama.cpp 서버 등)에만 요청을 보냅니다. 인터넷 연결이 없어도 쓸 수 있습니다.',

  /* ----- 설정: 사내 설치 모델 ----- */
  localTitle: '사내 설치 모델',
  urlLabel: '주소',
  urlHelp: (networks: string[]) =>
    networks.length > 0
      ? `모델 서버의 OpenAI 호환 API 주소입니다. 보통 /v1로 끝납니다. 허용된 사내 네트워크(${networks.join(', ')}) 안의 주소만 저장하고 연결합니다.`
      : '설치 환경의 허용 네트워크 설정이 올바르지 않아 어떤 주소에도 연결하지 않습니다. 설치 관리자에게 확인을 요청하십시오.',
  urlPlaceholder: 'http://모델 서버:8000/v1',
  urlInvalid:
    '주소는 http:// 또는 https://로 시작해야 합니다. 공백, 사용자 정보, 물음표와 #은 넣을 수 없습니다.',
  urlTooLong: '모델 서버 주소는 300자까지 입력할 수 있습니다.',
  urlHidden: '주소에 보이지 않는 문자가 있습니다. 주소를 다시 입력하십시오.',
  urlPort: '주소의 포트 번호는 1~65,535입니다. 숫자만 입력하십시오.',
  urlPath: '주소의 경로에서 . 또는 ..로만 된 부분을 지우십시오.',
  plainHttp:
    '암호화하지 않은 연결입니다. 요청 내용과 키가 사내망에서 그대로 전달됩니다. 가능하면 https 주소를 쓰십시오.',
  modelLabel: '모델 이름',
  modelHelp:
    '모델 서버에 등록된 이름을 그대로 입력합니다. 연결 시험에서 서버가 제공하는 이름을 확인할 수 있습니다.',
  modelInvalid:
    '모델 이름은 200자까지 입력할 수 있습니다. 첫 글자는 영문 또는 숫자여야 합니다. 그 뒤에는 영문, 숫자와 . _ : / @ + - 만 쓸 수 있습니다.',
  keyLabel: '키 (선택)',
  keyFormat:
    '키에는 영문, 숫자, 일반 기호와 글자 사이의 공백만 쓸 수 있습니다. 앞뒤 공백이나 보이지 않는 문자를 지우고 다시 입력하십시오.',
  keyTooLong: '사내 모델 키는 4,096자까지 입력할 수 있습니다.',
  keyHelp:
    '모델 서버가 키를 요구할 때만 입력합니다. 저장하면 서버에만 보관되고 다시 표시되지 않습니다. 같은 주소에서 비워 두면 기존 키를 씁니다.',
  changedAddress: '사내 모델 주소 변경',
  previousAddress: '기존 주소',
  noPreviousAddress: '저장된 주소 없음',
  newAddress: '새 주소',
  invalidPreviousAddress: '저장된 주소 형식 오류',
  keyMoveNoPrevious:
    '기존 주소를 대조할 수 없습니다. 저장된 키를 써도 되는 서버인지 확인하십시오. 확실하지 않으면 새 키를 입력하거나 저장된 키를 지우십시오.',
  keyMoveHelp:
    '두 주소를 확인하십시오. 새 서버에 기존 키를 보내지 않으려면 새 키를 입력하거나 저장된 키를 지우십시오.',
  keyMoveConfirm: '저장된 키를 새 주소로 보내도 됩니다.',
  keyMoveRequired: '키 입력란에서 새 주소에 보낼 키를 확인하십시오.',
  keySet: '저장된 키가 있습니다.',
  keyUnknown: '키의 저장 여부를 확인하려면 저장된 설정을 다시 읽으십시오.',
  keyNotSet: '저장된 키가 없습니다.',
  keyRemove: '저장된 키 지우기',
  keyRemoveTitle: '저장된 사내 모델 키를 지우시겠습니까?',
  keyRemoveEffect:
    '지운 키는 복구할 수 없습니다. 사내 모델 서버에 키가 필요하면 새 키를 저장할 때까지 모든 사용자가 이 모델로 도우미를 사용할 수 없습니다.',
  keyKeep: '키 유지',
  keyRemoveConfirm: '사내 모델 키 지우기',
  keyRemoved: '저장된 키를 지웠습니다.',
  keyRemoveFailed: '키를 지우지 못했습니다.',
  caLabel: '사내 인증 기관 인증서 (선택, https)',
  caHelp:
    '모델 서버의 인증서를 사내 인증 기관이 발급했다면 그 인증서(PEM)만 붙여 넣습니다. 개인 키는 넣지 마십시오. 인증서 검증은 끌 수 없습니다.',
  caPlaceholder: '-----BEGIN CERTIFICATE-----',
  caPrivateKey: '개인 키를 지우고 인증서만 붙여 넣으십시오.',
  caTooLong: '인증서는 65,536자까지 입력할 수 있습니다.',
  caInvalid: 'PEM 형식의 인증서를 시작 줄부터 끝 줄까지 다시 붙여 넣으십시오.',
  caHttp: '인증서는 https 주소에서만 씁니다.',
  required: '주소와 모델 이름을 모두 입력하십시오.',

  /* ----- 설정: 상태와 연결 시험 ----- */
  statusLocal: (model: string) => `사내 설치 모델에 연결하도록 설정되어 있습니다. 모델: ${model}`,
  statusLocalMissing: '사내 설치 모델을 쓰려면 주소와 모델 이름을 입력하십시오.',
  statusLocalInvalid:
    '저장된 설정으로 사내 설치 모델을 쓸 수 없습니다. 아래에서 주소와 키를 확인하십시오.',
  toolsUnknown: '도구 호출 지원 여부를 아직 확인하지 않았습니다. 연결 시험을 하십시오.',
  toolsYes: '도구 호출을 지원합니다. 도우미가 승인을 받아 제품 작업을 할 수 있습니다.',
  toolsNo:
    '이 연결에서는 도구 호출을 확인하지 못했습니다. 도우미는 설명만 합니다. 작업을 맡기려면 모델 서버의 도구 호출 설정을 확인한 뒤 다시 시험하십시오.',
  testDuration: '최대 30초',
  testLeadLocal:
    '저장된 주소와 모델로 짧은 요청 두 번(일반 응답, 도구 호출)을 보내고 서버가 제공하는 모델 목록을 읽습니다.',
  testOk: (model: string, answer: string) => `연결되었습니다. 모델(${model})의 응답: "${answer}"`,
  testTokens: (n: number | null, estimated: boolean) =>
    n === null ? '시험 토큰 수 미확인' : `시험 토큰 수 ${num(n)}개${estimated ? ' (추정)' : ''}`,
  usageNote: (missing = 0, estimated = 0, legacy = 0) =>
    [
      missing > 0 && `미확인 ${num(missing)}회`,
      estimated > 0 && `추정 ${num(estimated)}회`,
      legacy > 0 && `이전 기록 ${num(legacy)}회`,
    ]
      .filter(Boolean)
      .join(' · '),
  testModels: (models: string[]) => `서버가 제공하는 모델: ${models.join(', ')}`,
  modelNames: '서버의 모델 목록',
  modelsUnavailable:
    '모델 목록을 확인하지 못했습니다. 모델 서버에서 목록 조회를 허용하는지 확인하십시오.',
  modelsEmpty: '서버의 모델 목록이 비어 있습니다. 모델 서버에서 등록 상태를 확인하십시오.',
  modelSummary: (count: number, total: number | null, found: boolean) =>
    `모델 목록 · ${total === null ? '' : num(total) + '개 중 '}${num(count)}개${found ? ' · 지정한 모델 포함' : ''}`,
  testModelMissing: (model: string) =>
    `서버 목록에서 지정한 모델 ‘${model}’을 찾지 못했습니다. 모델 이름을 확인하십시오.`,
  saveFailed: '설정을 저장하지 못했습니다.',

  /* ----- 서버의 실패 코드 ----- */
  errors: {
    assistant_local_address:
      '허용된 사내 네트워크 밖의 주소입니다. 사내망 안의 모델 서버 주소를 입력하거나, 설치 관리자에게 허용 네트워크 설정을 요청하십시오.',
    assistant_local_url:
      '주소 형식을 확인하십시오. http 또는 https 주소만 쓸 수 있습니다. 포트 번호와 경로를 확인하고 사용자 정보, 물음표, #과 보이지 않는 문자를 지우십시오.',
    assistant_local_unresolved:
      '주소의 이름을 찾지 못했습니다. 서버 이름이나 IP 주소를 확인하십시오.',
    assistant_local_networks:
      '설치 환경의 허용 네트워크 설정이 올바르지 않습니다. 설치 관리자에게 확인을 요청하십시오.',
    assistant_local_ca:
      '인증서를 읽지 못했습니다. PEM 형식(-----BEGIN CERTIFICATE-----)인지 확인하십시오.',
    assistant_local_unreachable:
      '사내 모델 서버에 연결하지 못했습니다. 모델 서버가 켜져 있는지, 주소·포트와 방화벽을 확인하십시오.',
    assistant_local_tls:
      '모델 서버의 인증서를 확인하지 못했습니다. 사내 인증 기관 인증서를 넣거나 인증서의 서버 이름을 확인하십시오.',
    assistant_local_probe_timeout:
      '사내 모델 서버가 30초 안에 응답하지 않았습니다. 서버 부하를 확인한 뒤 다시 시험하십시오.',
    assistant_local_timeout:
      '사내 모델 서버가 제한 시간 안에 응답하지 않았습니다. 서버 부하를 확인하십시오.',
    assistant_local_key_confirm: '저장된 키를 새 주소에서도 사용할지 확인하십시오.',
    assistant_key_format:
      '키의 형식이 올바르지 않습니다. 새 키를 입력하거나 서버 환경 변수의 키를 확인하십시오.',
    assistant_local_auth: '모델 서버가 키를 거부했습니다. 키를 확인하십시오.',
    assistant_local_not_found:
      '주소에서 OpenAI 호환 API를 찾지 못했습니다. 주소가 /v1로 끝나는지 확인하십시오.',
    assistant_local_model: '모델 서버에 지정한 모델이 없습니다. 모델 이름을 확인하십시오.',
    assistant_local_redirect:
      '모델 서버가 다른 주소로 안내해 따르지 않았습니다. 최종 주소를 직접 입력하십시오.',
    assistant_local_status:
      '모델 서버가 요청을 처리하지 못했습니다. 모델 서버의 기록을 확인하십시오.',
    assistant_local_format:
      '모델 서버의 응답을 읽지 못했습니다. 모델이 답변을 보내는지, 주소와 응답 형식이 올바른지 확인하십시오.',
    assistant_local_tool_format:
      '모델이 도구 호출을 올바른 형식으로 돌려주지 않았습니다. 모델 서버의 도구 호출 설정(예: vLLM의 도구 호출 해석기)을 확인하십시오.',
  } as Record<string, string>,
  errorMember: '관리자에게 도우미 설정의 연결 시험 결과를 확인하도록 요청하십시오.',

  /* ----- 도우미 패널 ----- */
  panelLocal: (model: string) => `사내 설치 모델 · ${model}`,
  panelLocalNote: '요청과 작업 결과는 사내 모델 서버로만 전달되며 사내망 밖으로 나가지 않습니다.',
  panelExternal: (model: string) => `외부 공급자 · ${model}`,
  panelExternalNote:
    '요청과 작업 결과의 요약이 외부 공급자에게 전달됩니다. 사진 파일은 보내지 않습니다.',
  panelSubscription: '개인 구독 연결',
  panelSubscriptionNote: '요청과 작업 결과의 요약이 연결한 개인 구독의 공급자에게 전달됩니다.',
  panelToolless: '도구 호출을 확인하지 못해 설명만 합니다. 제품 작업은 화면에서 직접 하십시오.',
  explainPlaceholder: '예: 재검과 확인 대기의 차이를 설명해 주십시오.',
  readPlaceholder: '예: 이 프로젝트의 검사 현황을 알려 주십시오.',
  removeAttachment: '설명만 할 수 있는 모델입니다. 첨부한 사진을 제거한 뒤 질문을 보내십시오.',
  providerLabel: '도우미 공급자',
  finalToolless: '이 연결은 설명만 제공합니다. 자료를 변경하거나 작업을 시작하지 않았습니다.',
  readOnly: '이번 요청으로 자료를 변경하거나 작업을 시작하지 않았습니다.',
  dispatched: '작업의 접수 여부와 처리 상태는 각 단계와 해당 화면에서 확인하십시오.',
  fallbackAfterAction:
    '마지막 응답은 설명만 제공합니다. 앞서 요청한 작업은 각 단계와 해당 화면에서 확인하십시오.',
  modelAnswer: '모델 응답이 한국어 안내 형식에 맞지 않습니다. 원문과 작업 기록을 대조하십시오.',
  modelQuestion: '모델의 질문을 확인한 뒤 답변하십시오. 뜻이 분명하지 않으면 도우미를 멈추십시오.',
  modelQuestionHistory: '모델의 질문은 원문에서 확인하십시오.',
  rawAnswer: '모델 응답 원문',
  rawQuestion: '모델 질문 원문',
  unreadableRecord:
    '이전 기록에서 이 문장을 읽을 수 없습니다. 해당 작업의 화면에서 처리 상태를 확인하십시오.',
  invalidQuestion: '질문을 읽을 수 없습니다. 도우미를 멈추고 작업 기록을 확인하십시오.',
  unconfiguredLocalAdmin:
    '사내 설치 모델의 주소와 모델 이름을 저장해야 도우미를 쓸 수 있습니다. 설정 화면에서 저장하십시오.',
} as const;
