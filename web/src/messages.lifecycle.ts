import type { RejectHolds, RemovalSummary } from './api/generated';
import { formatGiB } from './domain/format';
import { num as count } from './domain/num';

type Err = string | ((server: string, details?: Record<string, unknown>) => string);

export const knownSize = (n: unknown): n is number =>
  typeof n === 'number' && Number.isSafeInteger(n) && n >= 0;

export const exactSize = (bytes: number) =>
  knownSize(bytes) ? `${count(bytes)}바이트` : lifecycle.disk.missing;

export function diskSize(bytes: number) {
  if (!knownSize(bytes)) return lifecycle.disk.missing;
  return bytes > 0 && bytes < 1024 ** 2 ? lifecycle.disk.small : formatGiB(bytes);
}

// 반올림한 두 값이 같아도 한 바이트 차이로 새 작업이 거절될 수 있습니다.
function reservedSpace(freeBytes: number, minimumFreeBytes: number) {
  const free = diskSize(freeBytes);
  const minimum = diskSize(minimumFreeBytes);
  if (free === minimum && freeBytes !== minimumFreeBytes)
    return { free: exactSize(freeBytes), minimum: exactSize(minimumFreeBytes) };
  return { free, minimum };
}

export function diskCapacity({
  totalBytes,
  freeBytes,
  minimumFreeBytes,
}: {
  totalBytes: number;
  freeBytes: number;
  minimumFreeBytes: number;
}) {
  const volume =
    knownSize(totalBytes) && totalBytes > 0 && knownSize(freeBytes) && totalBytes >= freeBytes;
  const threshold = knownSize(minimumFreeBytes) && knownSize(freeBytes);
  const ratio = volume ? (totalBytes - freeBytes) / totalBytes : null;
  return {
    ...reservedSpace(freeBytes, minimumFreeBytes),
    total: diskSize(totalBytes),
    ratio,
    lowSpace: threshold ? freeBytes < minimumFreeBytes : null,
  };
}

export function diskRate(ratio: number | null) {
  if (ratio === null) return lifecycle.disk.missing;
  const rate = (ratio * 100).toFixed(1);
  if (ratio > 0 && rate === '0.0') return '0.1% 미만';
  if (ratio < 1 && rate === '100.0') return '99.9% 초과';
  return rate + '%';
}

const requestSpace = '서버 관리자에게 공간 확보를 요청하십시오.';
const fullDisk = '서버의 저장 공간이 부족해 새 작업을 받을 수 없습니다. ' + requestSpace;

/** 507로 확인된 안내에서 용량과 거절 사유는 그대로 두고 요청할 대상만 구별한다. */
export function storageText(admin: boolean, detail?: string) {
  const advice = admin
    ? '직접 정리할 수 없으면 설치 관리자에게 공간 확보를 요청하십시오.'
    : requestSpace;
  if (!detail || detail === fullDisk) return '서버의 저장 공간이 부족합니다. ' + advice;
  return detail.endsWith(requestSpace) ? detail.slice(0, -requestSpace.length) + advice : detail;
}

/** 보관·삭제·디스크·보고서의 서버 거절 이유. 어조는 합니다체. */
export const lifecycleErrors: Record<string, Err> = {
  disk_nearly_full: (_server, details) => {
    const freeBytes = details?.freeBytes;
    const minimumFreeBytes = details?.minimumFreeBytes;
    if (!knownSize(freeBytes) || !knownSize(minimumFreeBytes)) return fullDisk;
    const { free, minimum } = reservedSpace(freeBytes, minimumFreeBytes);
    // 파일을 저장한 뒤 남을 용량을 검사하는 요청도 있습니다.
    if (freeBytes >= minimumFreeBytes)
      return `작업 후 최소 여유 공간이 ${minimum} 이상이어야 합니다. 현재 여유 공간은 ${free}입니다. 이 작업을 처리할 수 없습니다. ${requestSpace}`;
    return `여유 공간은 ${free}입니다. 최소 ${minimum}보다 적습니다. 지금은 학습·검사·가져오기를 시작할 수 없습니다. ${requestSpace}`;
  },
  model_active:
    '운영 모델은 삭제할 수 없습니다. 운영 → 모델에서 다른 모델을 운영 모델로 지정한 뒤 삭제하십시오.',
  model_job_active:
    '이 프로젝트에서 학습이나 검사 같은 작업이 진행 중입니다. 작업이 끝난 뒤 모델을 삭제하십시오.',
  model_inspection_reference:
    '이 모델로 한 검사가 아직 보관되지 않았습니다. 검사 기록을 확인하고 해당 검사를 모두 보관한 뒤 모델을 삭제하십시오.',
  model_deleted:
    '삭제한 모델이므로 판정과 패키지를 만들 수 없습니다. 저장해 둔 결과 요약만 볼 수 있습니다.',
  inspection_active: '진행 중인 검사입니다. 검사를 중지하거나 끝난 뒤 다시 시도하십시오.',
  inspection_evidence_pending:
    '현장 근거에 필요한 확인이 남아 있어 검사를 삭제하지 않았습니다. 이 검사의 재검을 마치십시오. 두 사람 확인 대상은 다른 사람이 운영 현황에서 확인해야 합니다.',
  inspection_not_archived: '보관하지 않은 검사는 삭제할 수 없습니다. 먼저 보관하십시오.',
  artifact_integrity:
    '저장 폴더를 확인할 수 없어 삭제하지 않았습니다. 관리자에게 서버의 저장 폴더 확인을 요청하십시오.',
  deletion_changed: '삭제 기록이 달라졌습니다. 새로 고침 후 다시 확인하십시오.',
  artifact_cleanup_pending:
    '저장 파일 삭제를 마치지 못했습니다. 삭제 기록은 남았으므로 같은 삭제를 다시 시도하십시오.',
  report_busy: '다른 보고서를 만드는 중입니다. 끝난 뒤 다시 시도하십시오.',
  report_not_ready: '보고서가 아직 만들어지지 않았습니다.',
  report_unavailable: '보고서 작업을 시작하지 못했습니다. 잠시 뒤 다시 시도하십시오.',
  forbidden: '관리자만 할 수 있는 작업입니다.',
};

export const lifecycle = {
  // 모델 삭제
  deleteModel: '모델 삭제',
  deleteModelTitle: '모델을 삭제하시겠습니까?',
  deleteModelBody: (name: string) =>
    `${name}의 가중치와 패키지 파일, 한 장 판정 사진 등 모델 전용 캐시를 서버에서 지웁니다. 저장한 결과 요약은 남지만 이 모델로 새 사진을 판정하거나 패키지를 만들 수 없고 되돌릴 수 없습니다.`,
  deleteModelKeep: '삭제하지 않음',
  deleteModelConfirm: '삭제',
  deleteModelInUse:
    '이 모델은 지금 사용 중입니다. 다른 모델을 사용하도록 바꾸기 전에는 삭제할 수 없습니다.',
  deleteModelDone: '모델을 삭제했습니다.',
  modelPending: (id: string, at: string) => `모델 ${id} · ${at}에 삭제 · 파일 정리 필요`,
  modelPendingHelp:
    '서버에 모델 파일이 남아 있거나 정리 여부를 확인할 수 없습니다. 서버의 모델 폴더와 캐시 폴더 권한을 확인한 뒤 다시 시도하십시오.',
  modelRetryFailed: '파일 정리를 마치지 못했습니다. 서버 관리자에게 폴더 권한 확인을 요청하십시오.',
  retryModel: '남은 모델 파일 삭제',
  retryModelLabel: (id: string) => `남은 모델 파일 삭제 · 모델 번호 ${id}`,
  retryModelTitle: '남은 모델 파일을 삭제하시겠습니까?',
  retryModelBody: (id: string, at: string) =>
    `${at}에 삭제한 모델 ${id}의 남은 파일과 전용 캐시만 지웁니다. 저장한 결과 요약은 남습니다. 되돌릴 수 없습니다.`,
  retryModelDone: '남은 모델 파일을 삭제했습니다.',

  deleteRefusedTitle: '삭제할 수 없습니다',
  openInspection: (id: string) => `검사 ${id} 열기`,
  moreInspections: (left: number) => `검사 더 보기 · 남은 검사 ${count(left)}건`,
  adminOnly: '관리자만 삭제할 수 있습니다.',

  // 검사 보관·삭제
  archiveHeading: '검사 보관',
  archiveLead: '보관한 검사도 계속 볼 수 있습니다. 모델이나 검사를 삭제하려면 먼저 보관하십시오.',
  archiveTitle: '검사를 보관하시겠습니까?',
  archiveBody: (waiting: number) =>
    `검사 목록의 ‘보관함’으로 옮깁니다. 사진과 판정은 그대로 남고 계속 볼 수 있습니다. 보관을 되돌리는 기능은 없습니다.${waiting ? ` 확인 대기 ${count(waiting)}장이 남아 있습니다. 현장 근거에 필요한 재검만 보관 후에도 대기 목록에 남습니다.` : ''}`,
  archiveKeep: '보관하지 않음',
  archiveFailed: '검사 보관 상태를 불러오지 못했습니다.',
  archivePermission: '검사 보관과 삭제는 프로젝트 담당자나 서버 관리자가 할 수 있습니다.',
  archive: '보관',
  archived: (at: string) => `${at}에 보관했습니다.`,
  archiveDone: '검사를 보관했습니다.',
  archiveActive: '진행 중인 검사는 보관할 수 없습니다.',
  pendingChecks: '운영 현황에서 남은 확인 보기',
  deleteRun: '검사 삭제',
  deleteRunTitle: '검사를 삭제하시겠습니까?',
  /** 서버가 삭제를 막는 것은 현장 근거로 정한 사진뿐이다. 나머지 재검은 남아 있어도 삭제된다 */
  deleteRunBody:
    '이 검사에 저장한 사진과 판정 파일을 삭제하면 되돌릴 수 없습니다. 결정 기록과 이미 만든 보고서, 별도로 복사한 사진은 남습니다. 현장 근거로 정한 사진의 확인이 남아 있을 때만 서버가 삭제하지 않습니다.',
  deleteRunConfirm: '삭제',
  deleteRunKeep: '삭제하지 않음',
  deleted: (at: string) => `${at}에 삭제했습니다. 검사 사진을 열거나 판정을 바꿀 수 없습니다.`,
  deletedTitle: '삭제한 검사입니다',
  deletedLog: '운영의 결정 기록과 이미 만든 보고서, 별도로 복사한 사진은 남습니다.',
  pending: '검사 파일을 모두 지우지 못했습니다.',
  cleanupDone: '검사 파일을 모두 삭제했습니다.',
  pendingRole: '프로젝트 담당자나 서버 관리자에게 파일 정리를 요청하십시오.',
  pendingAction: '파일 정리',
  retryCleanup: '남은 검사 파일 삭제',
  retryTitle: '남은 검사 파일을 삭제하시겠습니까?',
  retryBody: '삭제 기록은 그대로 두고 이 검사에 남은 파일만 지웁니다. 되돌릴 수 없습니다.',
  retryFailed:
    '파일 정리를 마치지 못했습니다. 서버 관리자에게 검사 폴더의 권한 확인을 요청하십시오.',
  archiveError: '검사 보관 상태를 변경하지 못했습니다.',
  deleteRunNeedsArchive: '삭제하려면 먼저 보관하십시오.',

  // 디스크
  disk: {
    title: '저장 공간',
    parts: '저장 공간의 구분',
    capacityPart: '용량과 보관',
    backupPart: '백업',
    backupLabel: '백업',
    backup: (finished: string | null, schedule: 'active' | 'inactive' | 'unknown') =>
      `${finished ? `마지막 완료 ${finished}` : '기록 없음'} · ${
        {
          active: '예약 켜짐',
          inactive: '예약 꺼짐',
          unknown: '예약 상태 확인 불가',
        }[schedule]
      }`,
    volume: (pct: string) => `저장 볼륨 사용률 ${pct}`,
    volumeUnknown: '저장 볼륨의 사용률을 확인할 수 없습니다. 서버의 디스크 상태를 확인하십시오.',
    allProjects: '전체 프로젝트와 공용 캐시',
    selectedProject: '선택한 프로젝트 사용량',
    projectVolume: '이 프로젝트가 있는 저장 볼륨',
    server: '서버 전체',
    project: '이 프로젝트',
    photos: '사진',
    models: '모델',
    runs: '검사',
    caches: '캐시',
    total: '전체 용량',
    free: '여유 공간',
    minimum: '최소 여유',
    sum: '파일 합계',
    subtotal: '확인한 파일 합계',
    unavailableProjects: (n: number) =>
      `프로젝트 ${count(n)}개의 정보를 읽지 못해 파일 집계에서 제외했습니다. 해당 프로젝트의 폴더와 읽기 권한을 확인하십시오.`,
    calculation: '용량 계산 기준',
    units:
      '1 KiB는 1,024바이트, 1 MiB는 1,024 KiB(1,048,576바이트), 1 GiB는 1,024 MiB입니다. 파일 합계는 각 항목을 반올림하기 전에 더한 값입니다.',
    usage: '저장 장치 사용률은 전체 용량에서 여유 공간을 뺀 뒤 전체 용량으로 나눈 값입니다.',
    missing: '미확인',
    small: '1 MiB 미만',
    incomplete: '일부 저장 공간 정보를 읽지 못했습니다. 확인하지 못한 값은 합산하지 않았습니다.',
    projectsFailed: '프로젝트 목록을 읽지 못했습니다.',
    projectsLoading: '프로젝트 목록을 읽는 중입니다.',
    targetLoading: '프로젝트 이름을 확인하는 중입니다.',
    targetFailed: '선택한 프로젝트의 이름을 확인하지 못했습니다.',
    notFound: '이 주소의 프로젝트를 찾을 수 없습니다. 프로젝트 목록을 다시 확인하십시오.',
    select: '프로젝트 선택',
    nearlyFull: (free: string, minimum: string) =>
      `여유 공간은 ${free}입니다. 최소 ${minimum}보다 적어 서버가 새 학습·검사·가져오기를 받지 않습니다. 필요한 자료를 백업한 뒤 사용하지 않는 파일을 정리하거나 설치 관리자에게 공간 확보를 요청하십시오.`,
    healthy: '최소 여유보다 공간이 적으면 서버가 새 학습·검사·가져오기를 받지 않습니다.',
    loading: '저장 공간을 읽는 중입니다.',
    failed: '저장 공간을 읽지 못했습니다.',
    /** 여러 조회가 함께 실패했을 때 구역마다 적는 한 줄 */
    serverFailed: '서버 전체의 사용량을 읽지 못했습니다.',
    projectFailed: '이 프로젝트의 사용량을 읽지 못했습니다.',
    projectPick: '프로젝트',
    noProjects: '프로젝트가 없습니다. 오늘 화면의 새 검사에서 프로젝트를 먼저 만드십시오.',
  },
  retention: {
    title: '모델 자동 정리',
    lead: '자동 정리를 켜면 다음 학습을 접수할 때 오래된 모델을 지웁니다. 운영 모델과 지정한 수만큼의 최근 모델, 학습에 쓰는 초기 가중치, 보관 전 검사에서 사용한 모델은 남깁니다.',
    failed: '모델 자동 정리 설정과 사진 원본 보관 현황을 읽지 못했습니다.',
    loading: '모델 자동 정리 설정을 읽는 중입니다.',
    stale:
      '다른 곳에서 모델 자동 정리 설정을 바꿨습니다. 저장된 설정을 불러오면 입력한 값이 바뀝니다.',
    reload: '저장된 설정 불러오기',
    edited: '저장하지 않은 변경이 있습니다.',
    saving: '저장하는 중입니다.',
    tooMany: '1,000 이하의 정수를 입력하십시오.',
    off: '자동으로 지우지 않음',
    on: '최근 모델만 남김',
    count: '남길 모델 수',
    save: '저장',
    saved: '저장했습니다.',
    zero: '현재 설정은 최근 모델 0개입니다. 다음 학습을 접수하면 보호 대상 외의 모델을 모두 지웁니다. 남기려면 1~1,000개를 입력하거나 ‘자동으로 지우지 않음’을 선택한 뒤 저장하십시오.',
    invalid: '1 이상의 정수를 입력하십시오.',
    offNote: '지금은 자동으로 지우지 않습니다.',
    onNote: (n: number) => `다음 학습부터 운영 모델과 최근 ${count(n)}개를 남깁니다.`,
  },

  // 보고서
  report: {
    button: '보고서 만들기',
    close: '닫기',
    model: '모델 결과 보고서',
    inspection: '현장 검사 보고서',
    trial: '비운영 검사 보고서 · 현장 판정 아님',
    evaluation: '품목 평가표 보고서',
    evaluationScope:
      '저장한 평가표의 수치와 사진별 구분을 그대로 담습니다. 뒤에 바뀐 판정은 반영하지 않습니다.',
    evaluationXlsx: 'XLSX에는 평가한 사진의 전체 목록이 들어 있습니다.',
    trialScope:
      '시험에 사용한 기준과 사진별 결과, 변경 이력을 담습니다. 출하 근거로 사용하지 마십시오.',
    creating:
      '보고서를 만드는 중입니다. 사진이 많은 검사는 몇 분 걸릴 수 있습니다. 이 화면을 떠나도 서버에서 계속 만듭니다.',
    ready: '보고서를 만들었습니다.',
    requestedAt: (time: string) => `보고서 요청 시각 ${time}`,
    issuedAt: (time: string) =>
      `발행 당시의 기록 · 발행 시각 ${time}. 그 뒤에 바뀐 판정은 ‘다시 만들기’로 만든 보고서에 적용합니다.`,
    number: (number: string) => `문서 번호 ${number}`,
    changedModel:
      '보고서를 요청한 뒤 운영 모델이나 판정 근거가 바뀌었습니다. 현재 상태로 인쇄하거나 내려받으려면 ‘다시 만들기’를 누르십시오.',
    changedRun:
      '보고서를 요청한 뒤 검사 기록이 바뀌었습니다. 현재 판정으로 인쇄하거나 내려받으려면 ‘다시 만들기’를 누르십시오.',
    previous: '변경 전 보고서 보기',
    html: 'HTML로 내려받기',
    csv: '불량 사진 집계 CSV 내려받기',
    summaryCsv: '모델 평가 집계 CSV 내려받기',
    summaryScope: '모델에 저장된 평가 수치를 제공합니다.',
    xlsx: 'XLSX로 내려받기',
    sortingModelScope:
      '저장된 평가 사진에 보고서를 만들 때의 재검 기준을 적용합니다. 실제 검사에서 재검할 장수는 달라질 수 있습니다.',
    sortingScope:
      '검사 당시의 분류 기준과 사진별 분류 결과, 변경 이력을 담습니다. 종류별 장수는 정확도를 뜻하지 않습니다.',
    xlsxNote: '같은 표를 스프레드시트로 제공합니다.',
    failed: '보고서를 만들지 못했습니다.',
    interrupted: '서버가 다시 시작되어 보고서 작업이 중단되었습니다. 다시 만드십시오.',
    again: '다시 만들기',
    downloaded: (name: string) => `${name} 파일 내려받기를 시작했습니다.`,
    modelScope:
      '모델 보고서는 시험 사진과 모델 선택에도 쓴 검증 사진을 구분하고, 판정 기준은 만든 시점의 값을 씁니다.',
    inspectionScope:
      '현장 보고서에서 각 사진을 접수할 때 적용한 기준과 자동 판정, 현재 판정 및 변경 이력을 확인할 수 있습니다. 실시간 검사 중 기준이 바뀌면 구간별로 기록합니다.',
  },
};

/**
 * 업그레이드 확인: 서버를 올린 뒤 이전 검사 기록을 다시 읽어 판정을 대조하는 동안의 머리글 안내.
 * 끝날 때까지 그 프로젝트의 검사와 판정은 응답하지 않는다.
 */
export const upgradeCheck = {
  starting:
    '서버를 시작하면서 이 프로젝트의 판정 기록을 확인하고 있습니다. 확인이 끝날 때까지 검사와 판정은 응답하지 않습니다. 잠시 뒤 다시 시도하십시오.',
  title: '업그레이드 확인을 진행하는 중입니다.',
  body: '이전 검사 기록을 다시 읽어 판정을 대조하고 있습니다. 확인이 끝날 때까지 이 프로젝트의 검사와 판정은 응답하지 않으며, 끝나면 화면을 자동으로 다시 읽습니다.',
  progress: (done: number, total: number, recount?: string) =>
    recount ?? `검사 기록 ${count(total)}건 가운데 ${count(done)}건을 확인했습니다.`,
  finishing: '검사 기록을 모두 읽었습니다. 이어받은 판정을 대조하는 중입니다.',
  counting: '확인할 검사 기록을 세는 중입니다.',
  bar: '업그레이드 확인 진행',
} as const;

export const readingHolds = '보류 확인 중…';

export function removalStatement(value: unknown, phase: 'lost' | 'preview' | 'result' = 'result') {
  const row = (value ?? {}) as Record<string, unknown>;
  const amount = (label: string, n: unknown) =>
    knownSize(n) ? `${label} ${count(n)}장입니다.` : `${label} 건수는 확인하지 못했습니다.`;
  const correction =
    typeof row.correctionMessage === 'string' && row.correctionMessage
      ? row.correctionMessage
      : row.undeliveredCorrections === 0
        ? '미전송 정정 통보 0건입니다.'
        : correctionWarning(
            knownSize(row.undeliveredCorrections) ? row.undeliveredCorrections : null,
            phase === 'result',
          );
  return (
    (phase === 'lost' ? '승인 전에 확인한 내용입니다. ' : '') +
    `${amount('두 번째 확인 대기', row.secondChecks)} ${amount('판정하지 않은 재검', row.undecided)} ${correction}`
  );
}

export function correctionWarning(n: number | null | undefined, deleted: boolean) {
  if (n === 0) return '';
  if (!knownSize(n))
    return '전송하지 못한 판정 정정 통보가 몇 건인지 확인할 수 없습니다. 정정할 판정이 있으면 수신처에 직접 알려 주십시오.';
  const message = deleted
    ? `판정 정정 통보 ${count(n)}건을 보내지 못했습니다.`
    : `삭제하면 판정 정정 통보 ${count(n)}건을 보낼 수 없습니다.`;
  return message + ' 변경된 판정을 수신처에 직접 알려 주십시오.';
}

/** 프로젝트 삭제 확인: 남은 일과 운영 모델. 서버가 세지 못한 수는 세지 못했다고 말한다 */
export function projectRemovalWork(seen?: Partial<RemovalSummary>) {
  const { undecided, secondChecks, operating, undeliveredCorrections } = seen ?? {};
  const active = operating ? '이 프로젝트에는 지금 운영 중인 모델이 있습니다. ' : '';
  if (secondChecks !== undefined || undecided !== undefined)
    return active + removalStatement(seen, 'preview') + ' ';
  const warning = seen?.correctionMessage || correctionWarning(undeliveredCorrections, false);
  return active + (warning ? warning + ' ' : '');
}

export function removalWarning(holds?: RejectHolds | RemovalSummary['holds']) {
  if (!holds || holds.pictures === null)
    return ' 불합격 기록에 따른 합격 보류 건수를 확인할 수 없습니다. 삭제하면 보류가 풀릴 수 있으므로 해당 부품을 따로 보관하십시오.';
  const { unidentified, fileNames, pictures } = holds;
  const reasons = [
    unidentified && `사진을 알 수 없어 프로젝트 전체의 합격을 보류한 기록 ${count(unidentified)}건`,
    fileNames && `같은 파일 이름의 합격을 보류한 기록 ${count(fileNames)}건`,
    pictures && `같은 사진의 합격을 보류한 기록 ${count(pictures)}건`,
  ].filter(Boolean);
  return reasons.length
    ? ` 삭제하면 불합격 기록에 따른 합격 보류가 풀립니다(${reasons.join(', ')}). 해당 부품은 따로 보관하십시오.`
    : '';
}
