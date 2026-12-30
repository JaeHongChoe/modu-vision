import { num } from './domain/num';

/** 라인 사진 원본 보관. 어조는 합니다체, 상태 → 이유 → 다음 조치의 순서로 쓴다. */
export const lineOriginals = {
  diskRow: '라인 사진',

  title: '라인 사진 보관',
  lead: '라인에서 받은 사진을 받은 그대로 보관합니다. 재검과 불합격 사진은 다시 확인하고 재학습에 쓰기 위해, 합격 사진은 이미 내보낸 부품을 되짚어 보기 위해 보관합니다.',
  reviewTitle: '재검·불합격 사진',
  passTitle: '합격 사진',
  passNote: '공간이 부족하면 합격 사진부터 삭제합니다. 합격 사진은 백업에 넣지 않습니다.',
  passOff: '합격 사진을 보관하지 않도록 설정했습니다.',
  passLeft: (used: string, photos: number) =>
    `이미 보관한 합격 사진 ${num(photos)}장(${used})이 아직 남아 있습니다.`,
  passLeftSoon: '다음 정리(1시간마다)에서 삭제합니다.',
  passLeftHeld: '판정 기록을 읽을 수 있을 때까지 삭제하지 않습니다.',
  undecided: '확정하지 않은 채 삭제하는 사진',
  undecidedNone: (days: number) => `앞으로 ${num(days)}일 안에 보관 기간이 끝나는 사진이 없습니다.`,
  undecidedSoon: (days: number, rejected: number, unscored: number) =>
    `앞으로 ${num(days)}일 안에 보관 기간이 끝납니다: 자동 불합격 ${num(rejected)}장, 점수 없는 재검 ${num(unscored)}장. 필요한 사진은 그 전에 결정 기록에서 확인하십시오.`,
  undecidedRemoved: (kind: 'rejected' | 'unscored', cause: 'expired' | 'space', n: number) =>
    `최근 30일 동안 ${kind === 'rejected' ? '자동 불합격' : '점수 없는 재검'} ${num(n)}장을 ${cause === 'expired' ? '보관 기간이 지나' : '공간을 확보하려고'} 삭제했습니다.`,
  missing: '찾을 수 없는 사진',
  missingCount: (n: number) =>
    `${num(n)}장 · 보관한 기록은 있으나 파일이 없습니다. 디스크와 복원 기록을 확인하십시오.`,
  check: '마지막 정리',
  checkNever: '아직 정리하지 않았습니다.',
  checkDone: (when: string) => `${when} · 판정 기록과 대조했습니다.`,
  ledgerUnread: {
    title: '판정 기록을 읽지 못해 라인 사진을 정리하지 않았습니다',
    body: (when: string) =>
      `${when}에 확인했습니다. 기간이 지난 사진도 삭제하지 않고 남깁니다. 서버의 로그에서 판정 기록 저장소의 상태를 확인하십시오.`,
  },
  cleanupOff: {
    title: (project: string) => `프로젝트 '${project}'의 라인 사진 정리를 멈췄습니다`,
    body: (when: string, message: string) => `${when}에 확인했습니다. ${message}`,
  },
  held: (n: number) =>
    `사진 ${num(n)}장은 판정 기록에서 해당 결정을 찾지 못했거나 기록의 사진과 달라, 보관 기간이 지나도 삭제하지 않습니다. 서버 관리자에게 확인을 요청하십시오.`,
  unknown: (n: number, size: string) =>
    `어느 판정의 사진인지 알 수 없는 파일 ${num(n)}개(${size})가 있습니다. 두 보관 기간 중 긴 기간까지 남긴 뒤 삭제합니다.`,
  total: '두 종류의 합계',
  loading: '라인 사진 보관 현황을 읽는 중입니다.',
  failed: '라인 사진 보관 현황을 읽지 못했습니다.',
  used: '보관량',
  usage: (used: string, photos: number) => `${used} · ${num(photos)}장`,
  usageOf: (used: string, limit: string) => `${used} / 한도 ${limit}`,
  waiting: '사람을 기다리는 사진',
  waitingCount: (photos: number, size: string) => `${num(photos)}장 · ${size}`,
  notMeasured: '미확인',
  oldest: '가장 오래된 사진',
  none: '없음',
  recent: '최근 24시간',
  recentNone: '보관 대상 사진이 없습니다.',
  recentAll: (wanted: number) => `보관 대상 ${num(wanted)}장을 모두 보관했습니다.`,
  recentMissed: (missed: number, wanted: number) =>
    `보관 대상 ${num(wanted)}장 중 ${num(missed)}장을 보관하지 못했습니다.`,
  recentRemoved: (n: number) =>
    `공간을 확보하려고 보관 기간이 남은 사진 ${num(n)}장을 먼저 삭제했습니다.`,
  reason: (message: string, n: number) => `${message} (${num(n)}장)`,
  estimate: (days: number) =>
    days < 1
      ? '하루 안에 한도에 도달합니다.'
      : `지금 속도로 약 ${num(days)}일 후에 한도에 도달합니다.`,
  levels: {
    near: {
      title: '라인 사진 보관 한도에 가깝습니다',
      body: '한도에 도달하면 합격 사진, 사람이 확정한 사진의 순서로 오래된 것부터 삭제합니다. 더 오래 보관하려면 한도를 늘리십시오.',
    },
    filling: {
      title: '사람을 기다리는 라인 사진이 보관 한도의 대부분을 차지합니다',
      body: '기다리는 사진은 삭제하지 않습니다. 한도에 도달하면 새 라인 사진을 보관하지 못합니다. 라인 재검을 확정하거나 서버 관리자에게 한도 조정을 요청하십시오.',
    },
    full: {
      title: '라인 사진 보관 한도에 도달해 새 사진을 보관하지 못합니다',
      body: '라인 판정은 계속합니다. 새 재검은 사진 없이 남으므로 부품을 직접 확인해야 합니다. 라인 재검을 확정하거나 서버 관리자에게 한도 조정을 요청하십시오.',
    },
    disk_low: {
      title: '서버의 디스크 여유 공간이 부족해 새 라인 사진을 보관하지 못할 수 있습니다',
      body: '라인 판정은 계속합니다. 새 재검은 사진 없이 남을 수 있습니다. 서버 관리자에게 공간 확보를 요청하십시오.',
    },
  },
  storageLink: '저장 공간에서 확인',

  days: '재검·불합격 보관 기간 (일)',
  limit: '전체 보관 한도 (GiB)',
  limitDefault: '전체 한도를 비워 두면 200 GiB와 서버 디스크의 1/20 중 작은 값을 적용합니다.',
  passes: '합격 사진도 보관',
  passDays: '합격 보관 기간 (일)',
  passLimit: '합격 사진 한도 (GiB)',
  passDefault: '합격 사진 한도를 비워 두면 전체 한도의 3/4까지 씁니다.',
  rule: '보관 기간이 지난 사진은 1시간마다 정리할 때 삭제합니다. 사람을 기다리는 사진은 기간이 지나도 남깁니다.',
  invalidDays: '보관 기간은 1~3,650일의 정수로 입력하십시오.',
  invalidLimit: '보관 한도는 1~100,000 GiB의 정수로 입력하거나 비워 두십시오.',
  shorter:
    '기간이나 한도를 줄이거나 합격 사진 보관을 끄면 해당 사진을 다음 정리(1시간마다)에서 삭제합니다. 삭제한 사진은 되돌릴 수 없습니다.',
  confirmTitle: '라인 사진 보관을 줄이시겠습니까?',
  confirm: '줄여서 저장',
  keep: '취소',
  save: '보관 설정 저장',
  saving: '저장하는 중입니다.',
  saved: '저장했습니다.',
  edited: '저장하지 않은 변경이 있습니다.',
  stale:
    '다른 곳에서 라인 사진 보관 설정을 바꿨습니다. 저장된 설정을 불러오면 입력한 값이 바뀝니다.',
  reload: '저장된 설정 불러오기',

  photo: {
    title: '라인 사진',
    alt: (name: string) => `${name} 라인 사진`,
    loading: '사진 보관 여부를 확인하는 중입니다.',
    failed: '사진 보관 여부를 확인하지 못했습니다.',
    imageFailed:
      '보관한 사진을 표시하지 못했습니다. 파일이 손상되었거나 검사 당시의 사진과 다릅니다.',
    open: '새 탭에서 크게 보기',
    none: '볼 수 있는 원본이 없습니다.',
  },

  review: '원본 보관',

  send: {
    source: '사진 출처',
    inspection: '폴더·실시간 검사',
    line: '라인',
    lineNone:
      '사람이 합격 또는 불합격으로 확정한 라인 사진이 없습니다. 재검 화면에서 먼저 판정하십시오.',
    number: (id: string) => `결정 번호 ${id}`,
    noOriginal: '원본 없음',
    notForEvaluation: '평가 사진 불가',
    unavailable: (reason: string) => `이 사진은 보낼 수 없습니다. ${reason}`,
    records: '결정 기록 보기',
  },
} as const;

export function lineLimitBody(level: keyof typeof lineOriginals.levels, days?: number | null) {
  const { body } = lineOriginals.levels[level];
  return (level === 'near' || level === 'filling') && days != null
    ? `${lineOriginals.estimate(days)} ${body}`
    : body;
}
