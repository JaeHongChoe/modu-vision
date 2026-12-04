import { formatGiB, formatShortId } from './domain/format';

type Err = string | ((server: string, details?: Record<string, unknown>) => string);

const num = (v: unknown): number | null => (typeof v === 'number' ? v : null);

/** 보관·삭제·디스크·보고서의 서버 거절 이유. 어조는 합니다체. */
export const lifecycleErrors: Record<string, Err> = {
  disk_nearly_full: (_server, details) => {
    const free = num(details?.freeBytes);
    const minimum = num(details?.minimumFreeBytes);
    return free !== null && minimum !== null
      ? `서버 저장 공간의 여유가 ${formatGiB(free)}로, 새 작업을 받는 데 필요한 최소 ${formatGiB(minimum)}보다 적습니다. 지금은 학습·검사·가져오기를 시작할 수 없습니다. 관리자에게 공간 확보를 요청하십시오.`
      : '서버의 저장 공간이 부족해 새 작업을 받을 수 없습니다. 관리자에게 공간 확보를 요청하십시오.';
  },
  model_active:
    '사용 중인 모델은 삭제할 수 없습니다. 학습 단계의 모델 목록에서 다른 모델을 사용하도록 바꾼 뒤 삭제하십시오.',
  model_job_active:
    '이 프로젝트에서 학습이나 검사 같은 작업이 진행 중입니다. 작업이 끝난 뒤 모델을 삭제하십시오.',
  model_inspection_reference: (_server, details) => {
    const ids = Array.isArray(details?.inspectionIds) ? (details?.inspectionIds as string[]) : [];
    return `이 모델로 한 검사가 아직 보관되지 않았습니다${ids.length ? ` (검사 ${ids.map(formatShortId).join(', ')})` : ''}. 해당 검사를 먼저 보관한 뒤 모델을 삭제하십시오.`;
  },
  model_deleted:
    '삭제한 모델이므로 판정과 패키지를 만들 수 없습니다. 저장해 둔 결과 요약만 볼 수 있습니다.',
  inspection_active: '진행 중인 검사입니다. 검사를 중지하거나 끝난 뒤 다시 시도하십시오.',
  inspection_not_archived: '보관하지 않은 검사는 삭제할 수 없습니다. 먼저 보관하십시오.',
  artifact_integrity:
    '저장 폴더를 확인할 수 없어 삭제하지 않았습니다. 관리자에게 서버의 저장 폴더 확인을 요청하십시오.',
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
    `${name}의 가중치와 패키지 파일을 서버에서 지웁니다. 저장한 결과 요약은 남지만 이 모델로 새 사진을 판정하거나 패키지를 만들 수 없고 되돌릴 수 없습니다.`,
  deleteModelKeep: '삭제하지 않음',
  deleteModelConfirm: '삭제',
  deleteModelInUse:
    '이 모델은 지금 사용 중입니다. 다른 모델을 사용하도록 바꾸기 전에는 삭제할 수 없습니다.',
  deleteModelDone: '모델을 삭제했습니다.',
  deleteRefusedTitle: '삭제할 수 없습니다',
  adminOnly: '관리자만 삭제할 수 있습니다.',

  // 검사 보관·삭제
  archiveHeading: '검사 보관',
  archiveLead:
    '보관한 검사는 계속 볼 수 있습니다. 보관한 뒤에야 삭제할 수 있고, 이 검사를 쓴 모델도 삭제할 수 있게 됩니다.',
  archive: '보관',
  archived: (at: string) => `${at}에 보관했습니다.`,
  archiveDone: '검사를 보관했습니다.',
  archiveActive: '진행 중인 검사는 보관할 수 없습니다.',
  deleteRun: '검사 삭제',
  deleteRunTitle: '검사를 삭제하시겠습니까?',
  deleteRunBody: '검사 사진 파일과 판정 기록을 서버에서 지웁니다. 되돌릴 수 없습니다.',
  deleteRunConfirm: '삭제',
  deleteRunKeep: '삭제하지 않음',
  deleted: (at: string) => `${at}에 삭제했습니다. 판정 기록은 남지 않습니다.`,
  deleteRunNeedsArchive: '삭제하려면 먼저 보관하십시오.',

  // 디스크
  disk: {
    title: '저장 공간',
    lead: '서버 저장 볼륨의 사용량입니다. 파일 바이트 기준이며 같은 파일은 한 번만 셉니다.',
    server: '서버 전체',
    project: '이 프로젝트',
    photos: '사진',
    models: '모델',
    runs: '검사',
    caches: '캐시',
    total: '전체 용량',
    free: '여유 공간',
    minimum: '최소 여유',
    sum: '합계',
    nearlyFull: (free: string, minimum: string) =>
      `여유 공간 ${free}가 최소 ${minimum}보다 적어 서버가 새 학습·검사·가져오기를 받지 않습니다. 오래된 모델과 검사를 보관·삭제하거나 서버 관리자에게 공간 확보를 요청하십시오.`,
    healthy: (free: string, minimum: string) =>
      `여유 공간 ${free}. 최소 ${minimum} 아래로 내려가면 서버가 새 작업을 받지 않습니다.`,
    loading: '저장 공간을 읽는 중입니다.',
    failed: '저장 공간을 읽지 못했습니다.',
    projectPick: '프로젝트',
    noProjects: '프로젝트가 없습니다.',
  },
  retention: {
    title: '모델 자동 정리',
    lead: '정하면 다음 학습을 접수할 때 사용 중인 모델과 최근 N개만 남기고 오래된 모델을 지웁니다. 지금 학습의 초기 가중치와 보관하지 않은 검사가 쓴 모델은 남깁니다.',
    off: '자동으로 지우지 않음',
    on: '최근 모델만 남김',
    count: '남길 모델 수',
    save: '저장',
    saved: '저장했습니다.',
    invalid: '1 이상의 정수를 입력하십시오.',
    offNote: '지금은 자동으로 지우지 않습니다.',
    onNote: (n: number) => `다음 학습부터 사용 중인 모델과 최근 ${n}개를 남깁니다.`,
  },

  // 보고서
  report: {
    button: '보고서 만들기',
    model: '모델 결과 보고서',
    inspection: '현장 검사 보고서',
    creating:
      '보고서를 만드는 중입니다. 사진이 많은 검사는 몇 분 걸릴 수 있습니다. 이 화면을 떠나도 서버에서 계속 만듭니다.',
    ready: '보고서를 만들었습니다.',
    html: 'HTML로 내려받기',
    xlsx: 'XLSX로 내려받기',
    htmlNote: '한국어 인쇄용 문서이며 가능한 놓친 불량 사진의 섬네일을 담습니다.',
    xlsxNote: '같은 표를 스프레드시트로 제공합니다.',
    failed: '보고서를 만들지 못했습니다.',
    interrupted: '서버가 다시 시작되어 보고서 작업이 중단되었습니다. 다시 만드십시오.',
    again: '다시 만들기',
    downloaded: (name: string) => `${name}을(를) 내려받았습니다.`,
    modelScope:
      '모델 보고서는 시험 사진과 모델 선택에도 쓴 검증 사진을 구분하고, 판정 기준은 만든 시점의 값을 씁니다.',
    inspectionScope:
      '현장 보고서는 검사를 접수할 때 저장한 기준과 사진별 자동·현재 판정, 변경 이력을 담습니다.',
  },
};
