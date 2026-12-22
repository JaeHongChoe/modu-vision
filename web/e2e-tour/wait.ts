import { expect, type Page } from '@playwright/test';
import { send } from './tour';

/** 마지막 학습이 끝날 때까지(완료·실패·중지) 기다리고 그 상태를 돌려준다. */
export async function settled(page: Page, project: string, minutes = 60) {
  let last: { state?: string; modelId?: string | null } | null = null;
  await expect
    .poll(
      async () => {
        last = (await send(page, `/projects/${project}`)).value?.lastTraining ?? null;
        return /^(done|failed|stopped)$/.test(last?.state ?? '') ? 'over' : 'busy';
      },
      { timeout: minutes * 60_000, intervals: [3_000] },
    )
    .toBe('over');
  return last as unknown as { state: string; modelId?: string | null };
}

/** 마지막 학습이 끝날 때까지 기다리고 새 모델의 번호를 돌려준다. 모델이 없으면 이유와 함께 실패한다. */
export async function trained(page: Page, project: string, minutes = 60) {
  const last = await settled(page, project, minutes);
  if (last.state !== 'done')
    throw new Error('학습이 모델을 만들지 못했습니다: ' + JSON.stringify(last));
  return last.modelId ?? ((await send(page, `/projects/${project}`)).value.latestModelId as string);
}
