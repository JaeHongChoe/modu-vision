import type { QueueItem } from '../api/projectAccess';

/** 홈은 프로젝트별, 검사 목록은 검사별로 합친 수를 준다. 미집계 프로젝트는 이 목록에 넣지 않는다. */
type Summary = {
  total: number;
  trialCount?: number;
  waiting?: number;
  others?: number;
  runId?: string;
  runCount?: number | null;
};

/**
 * 화면에서 한 줄로 묶은 범위만 센다. 확인 요약의 각 대표 사진은 서로 다른 묶음이다.
 * 상세 목록의 사진은 한 장씩 세고, 대표 사진을 묶음 수에 다시 더하지 않는다.
 */
export function countWaiting(items: readonly (QueueItem | Summary)[], opening?: string) {
  let total = 0,
    mine = 0,
    rejected = 0,
    trialCount = 0,
    waiting = 0,
    others = 0;
  let runCount: number | null = opening ? 0 : null;
  for (const item of items) {
    const row = 'kind' in item;
    const count = row ? (item.group?.total ?? 1) : item.total;
    total += count;
    if (row) {
      mine += item.group?.mine ?? Number(!!item.claimedBy);
      rejected += item.group?.rejected ?? Number(!!item.rejection);
      if (item.trial) trialCount += count;
    } else {
      trialCount += item.trialCount ?? 0;
      waiting += item.waiting ?? 0;
      others += item.others ?? 0;
    }
    if (runCount === null) continue;
    const run = row ? item.run : item.runId;
    const part = row ? (item.group ? item.group.runCount : 1) : item.runCount;
    // 다른 검사가 대표인 묶음이 여러 검사에 걸치면 여는 검사의 몫은 알 수 없다.
    if (!run || part == null || (run !== opening && part !== count)) runCount = null;
    else if (run === opening) runCount += part;
  }
  return { total, mine, rejected, trialCount, waiting, others, runCount };
}
