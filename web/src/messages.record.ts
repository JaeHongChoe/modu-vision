/**
 * 학습 자료 기록(모델마다 학습할 때 고정한 사진·이름표·분할), 현재 이름표로 다시 평가, 모델 비교의 상태,
 * 학습 접수 뒤 자료 준비, 원본 확인 실패, 기존 사진 원본 옮기기의 문구.
 * 어조와 용어는 messages.ts 머리의 용어집을 따른다. 한 상태는 한 문장으로 말한다.
 */

/** 다시 평가에서 뺀 사진의 이유 */
const EXCLUSION: Record<string, string> = {
  removed: '지움',
  replaced: '파일이 바뀜',
  unlabelled: '이름표 없음',
};

export const record = {
  /* 결과·모델 목록의 기록 한 줄 */
  frozen: '숫자는 학습할 때 고정한 사진과 이름표로 낸 값입니다.',
  legacy: '학습 자료 기록이 없는 이전 모델입니다. 숫자는 학습 당시 값이며 다시 평가할 수 없습니다.',
  legacyTag: '자료 기록 없음',
  legacyTagNote:
    '이 모델은 학습할 때의 사진·이름표 기록이 없어 비교하거나 다시 평가할 수 없습니다.',
  changed: (n: number) =>
    `그 뒤 사진 ${n.toLocaleString('ko-KR')}장의 이름표나 파일이 바뀌었습니다. 다음 학습부터 반영됩니다.`,
  unchanged: '그 뒤 바뀐 사진은 없습니다.',

  /* 현재 이름표로 다시 평가 */
  reevaluate: '현재 이름표로 다시 평가',
  reevaluateNote:
    '학습 당시 시험 사진 가운데 남아 있는 사진을 지금 이름표로 다시 채점합니다. 학습 당시 결과는 그대로 남습니다.',
  reevaluating: '다시 평가하는 중…',
  waiting: '서버의 평가 순서를 기다리는 중입니다.',
  evaluating: '시험 사진을 채점하는 중입니다. 이 화면을 떠나도 서버에서 계속합니다.',
  reevaluated: '다시 평가했습니다.',
  evaluationFailed: '평가하지 못했습니다.',
  noTestPhotos: '이 모델은 학습 때 나눠 둔 시험 사진이 없어 다시 평가할 수 없습니다.',
  history: (n: number) => `다시 평가한 기록 ${n}건`,
  historyLoading: '기록을 불러오는 중…',
  historyFailed: '다시 평가한 기록을 불러오지 못했습니다.',
  colWhen: '때',
  colWho: '평가한 사람',
  colPhotos: '쓴 시험 사진',
  colResult: '결과',
  photos: (used: number, total: number) =>
    `${used.toLocaleString('ko-KR')} / ${total.toLocaleString('ko-KR')}장`,
  excluded: (parts: string) => `뺀 사진: ${parts}`,
  exclusionCounts: (reasons: Record<string, string>) => {
    const counts = new Map<string, number>();
    for (const r of Object.values(reasons)) counts.set(r, (counts.get(r) ?? 0) + 1);
    return [...counts].map(([r, n]) => `${EXCLUSION[r] ?? r} ${n}`).join(' · ');
  },
  partial: '부분 평가',
  partialNote:
    '학습 당시 시험 사진의 90% 미만으로 평가했습니다. 다른 모델과 순위를 매기는 데 쓰지 마십시오.',
  noneLeft: '평가할 사진이 남지 않았습니다',
  resultCorrect: (correct: number, total: number) => `정답 ${correct} / ${total}`,
  resultInspection: (missed: number, rejects: number, review: number) =>
    `놓친 불량 ${missed} · 과검출 ${rejects} · 재검 ${review}`,

  /** 판정 기준을 학습 뒤에 바꿨을 때: 결과 표는 학습 때 기준, 새 판정·검사는 지금 기준 */
  thresholdFrozen: (training: string, current: string) =>
    `아래 표는 학습할 때의 기준 ${training}로 낸 값입니다. 지금 기준 ${current}는 새 판정과 검사에 씁니다.`,

  /* 모델 비교의 상태: 한 문장씩 */
  compare: {
    sameManifest: '같은 사진·이름표·설정으로 학습한 모델들입니다.',
    samePhotos: '같은 시험 사진을 각 모델이 학습할 때의 이름표로 채점했습니다.',
    differentLabels: (n: number) =>
      `같은 시험 사진이지만 ${n.toLocaleString('ko-KR')}장의 정답 이름표가 모델마다 달라 순위를 매기지 않습니다.`,
    notComparable:
      '시험 사진 구성이나 학습 자료 기록이 달라 비교할 수 없습니다. 같은 비교 묶음의 모델을 고르십시오.',
    legacy: '학습 자료 기록이 없는 이전 모델은 비교할 수 없습니다.',
    waiting: '비교 순서를 기다리는 중입니다.',
    evaluating: '모델마다 시험 사진을 채점하는 중입니다. 이 화면을 떠나도 서버에서 계속합니다.',
    noRank: '순위 없음',
  },

  /* 학습 중 편집 */
  duringTraining:
    '학습 중에도 사진과 이름표를 고칠 수 있습니다. 지금 고친 것은 다음 학습부터 반영됩니다.',
  duringTrainingCount: (n: number) =>
    `학습 중입니다. 학습을 시작한 뒤 고친 사진 ${n.toLocaleString('ko-KR')}장은 다음 학습부터 반영됩니다.`,
  duringTrainingNone: '학습 중입니다. 지금 고치는 사진과 이름표는 다음 학습부터 반영됩니다.',
  trainingOpen: '학습 진행 보기',

  /* 학습 접수 뒤 자료 준비 (작업 안의 진행) */
  prep: {
    transferring: (checked: string, total: string) =>
      `기존 사진 원본을 보관하는 중 · ${checked} / ${total}장`,
    verifying: (checked: string, total: string) =>
      `사진 원본을 확인하는 중 · ${checked} / ${total}장`,
    preparing: '학습 자료를 만드는 중',
    left: (text: string) => ` · ${text} 남음`,
    lead: '학습은 접수되었습니다. 서버가 학습 자료를 준비하는 동안에도 사진과 이름표를 고칠 수 있습니다.',
  },

  /* 원본 확인 실패 (photo_integrity) */
  integrity: {
    title: '사진 원본을 확인하지 못해 학습을 멈췄습니다',
    lead: (n: number) =>
      `서버에 보관한 원본이 없거나 내용이 달라진 사진 ${n.toLocaleString('ko-KR')}장이 있습니다. 사진 폴더의 파일이 프로그램 밖에서 바뀌었을 수 있습니다.`,
    photos: '확인하지 못한 사진',
    more: (n: number) => `외 ${n.toLocaleString('ko-KR')}장`,
    fixAdmin:
      '관리 › 저장 공간에서 이 프로젝트의 사진 폴더를 확인하고 재색인한 뒤 다시 학습하십시오.',
    fixMember: '관리자에게 이 프로젝트의 사진 폴더 확인과 재색인을 요청한 뒤 다시 학습하십시오.',
    open: '저장 공간 열기',
  },

  /* 관리 › 저장 공간: 기존 사진 원본 옮기기와 사진 폴더 확인 */
  originals: {
    title: '사진 원본',
    lead: '학습은 서버에 보관한 사진 원본을 씁니다. 사진 폴더를 프로그램 밖에서 바꿨다면 확인한 뒤 재색인하십시오.',
    running: (checked: string, total: string) =>
      `기존 사진 원본을 보관 저장소로 옮기는 중 · ${checked} / ${total}장`,
    left: (text: string) => ` · 약 ${text} 남음`,
    done: '모든 사진 원본을 보관했습니다.',
    queued: '사진 원본 보관을 준비하는 중입니다.',
    partial: (n: number) =>
      `사진 ${n.toLocaleString('ko-KR')}장의 원본을 옮기지 못했습니다. 사진 폴더를 확인하고 재색인하십시오.`,
    failedList: '옮기지 못한 사진',
    verify: '사진 폴더 확인',
    verifying: '확인하는 중…',
    verified: (n: number) => `사진 ${n.toLocaleString('ko-KR')}장이 색인과 같습니다.`,
    reindex: '재색인',
    reindexing: '재색인하는 중…',
    reindexed: (n: number) => `사진 ${n.toLocaleString('ko-KR')}장으로 색인을 다시 만들었습니다.`,
    reindexTitle: '사진 폴더로 색인을 다시 만드시겠습니까?',
    reindexBody:
      '그대로인 사진은 번호와 확인 기록을 유지합니다. 바뀌거나 새로 생긴 사진은 새 번호를 받고 박스를 다시 확인해야 합니다. 사라진 사진은 목록에서 빠집니다.',
    reindexConfirm: '재색인',
    keep: '취소',
  },
} as const;

/** 초 → "3분", "1시간 20분" (남은 시간·허용량이 풀리는 때) */
export function durationText(seconds: number): string {
  const s = Math.max(1, Math.round(seconds));
  if (s < 60) return `${s}초`;
  const minutes = Math.round(s / 60);
  if (minutes < 60) return `${minutes}분`;
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return m ? `${h}시간 ${m}분` : `${h}시간`;
}

/** 지금부터 seconds 뒤의 시각: 오늘이면 "14:32", 아니면 "12월 4일 14:32" */
export function clockAfter(seconds: number, now = new Date()): string {
  const at = new Date(now.getTime() + seconds * 1000);
  const hm = `${String(at.getHours()).padStart(2, '0')}:${String(at.getMinutes()).padStart(2, '0')}`;
  return at.toDateString() === now.toDateString()
    ? hm
    : `${at.getMonth() + 1}월 ${at.getDate()}일 ${hm}`;
}

/** 계정 허용량 거절 (서버 code upload_quota · job_quota) */
export const allowance = {
  /** 남은 양 (조회 시점의 값. 동시에 올리는 요청이 있으면 실제 접수는 응답을 따른다) */
  uploadsLeft: (files: number, bytes: string, window: string) =>
    `이 계정이 ${window} 동안 더 올릴 수 있는 사진: ${files.toLocaleString('ko-KR')}장 · ${bytes}`,
  uploadsOut: (window: string) =>
    `이 계정의 ${window} 사진 올리기 허용량을 다 썼습니다. 시간이 지나 허용량이 돌아오면 다시 올릴 수 있으며, 급하면 관리자에게 허용량을 늘려 달라고 요청하십시오.`,
  jobsLeft: (left: number, limit: number) =>
    `이 계정이 동시에 맡길 수 있는 학습·검사 작업: ${limit.toLocaleString('ko-KR')}건 중 ${left.toLocaleString('ko-KR')}건 남음`,
  jobsOut: (limit: number) =>
    `이 계정은 학습·검사 작업을 동시에 ${limit.toLocaleString('ko-KR')}건까지 맡길 수 있으며 지금 모두 쓰고 있습니다. 진행 중인 작업이 하나 끝나면 시작할 수 있습니다.`,
  window: (seconds: number) =>
    seconds === 86400
      ? '24시간'
      : seconds % 3600 === 0
        ? `${seconds / 3600}시간`
        : durationText(seconds),
  upload: (seconds: number | null) =>
    seconds === null
      ? '한 번에 보낼 수 있는 파일 수나 용량을 넘었습니다. 폴더를 나눠 올리십시오.'
      : `이 계정이 하루에 올릴 수 있는 사진 허용량을 다 썼습니다. 약 ${durationText(seconds)} 뒤(${clockAfter(seconds)})부터 다시 올릴 수 있습니다.`,
  jobs: '이 계정이 동시에 맡길 수 있는 학습·검사 작업 수에 닿았습니다. 진행 중인 작업이 하나 끝나면 바로 다시 시작할 수 있습니다.',
} as const;
