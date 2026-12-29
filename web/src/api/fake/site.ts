import type { SiteApi } from '../site';
import { createFakeExchange } from './exchange';
import { createFakeLifecycle } from './lifecycle';
import { createFakeLine } from './line';
import type { createFakeGpu } from './gpu';
import { createFakeSynthetic } from './synthetic';
import type { ReadingApi } from '../reading';
import type { EnhancementApi } from '../enhancement';
import { createFakeAlertMail } from './alertMail';
import type { SetupApi } from '../setup';
import type { RegionApi } from '../region';
import { createFakeFolders } from './folders';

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
  failedMail = false,
  setup: SetupApi,
  region: RegionApi,
  scene: ReadonlySet<string> = new Set(),
): SiteApi {
  return {
    ...createFakeExchange(speedUp, labelNames, scene),
    ...createFakeLifecycle(lifecycle),
    ...createFakeLine(line),
    ...reading,
    ...gpu,
    ...createFakeSynthetic(synthetic),
    ...enhancement,
    ...createFakeAlertMail(speedUp, failedMail),
    ...setup,
    ...region,
    ...createFakeFolders(speedUp),
  };
}
