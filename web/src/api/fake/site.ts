import type { SiteApi } from '../site';
import { createFakeExchange } from './exchange';
import { createFakeLifecycle } from './lifecycle';
import { createFakeLine } from './line';
import type { createFakeGpu } from './gpu';
import { createFakeSynthetic } from './synthetic';
import type { ReadingApi } from '../reading';
import type { EnhancementApi } from '../enhancement';

type LifecycleDeps = Parameters<typeof createFakeLifecycle>[0];
type LineDeps = Parameters<typeof createFakeLine>[0];

/** 가짜 어댑터의 사이트 기능 모음. 부분마다 한 가지씩 더한다. */
export function createFakeSite(
  speedUp: number,
  reading: ReadingApi,
  labelNames: (projectId: string) => string[],
  lifecycle: LifecycleDeps,
  line: LineDeps,
  gpu: ReturnType<typeof createFakeGpu>,
  synthetic: Parameters<typeof createFakeSynthetic>[0],
  enhancement: EnhancementApi,
): SiteApi {
  return {
    ...createFakeExchange(speedUp, labelNames),
    ...createFakeLifecycle(lifecycle),
    ...createFakeLine(line),
    ...reading,
    ...gpu,
    ...createFakeSynthetic(synthetic),
    ...enhancement,
  };
}
