/**
 * 확정과 같은 기록에 남기는, 누른 순간 화면에 있던 것 (서버 계약: backend/api/v2/seen_values.py).
 * 어느 값도 판정이나 안내를 바꾸지 않는다. 재지 못한 값은 null이다.
 */
import type { PassReason } from './passReasons';
import type { StageValues } from './stageView';

export interface SeenRecord {
  /** 맞춤 배율 (원본 픽셀 하나의 브라우저 픽셀) */
  fittedScale: number | null;
  scale: number | null;
  largestScale: number | null;
  /** 가장 작은 불량이 12 브라우저 픽셀이 되는 배율. 크기를 모르면 null */
  neededScale: number | null;
  /** 필요한 배율 이상으로 본 부분의 비율. 필요한 배율을 모르면 null */
  shareSeenAtNeededScale: number | null;
  shareSeenAtScale: number;
  /** 확대 없이 합격. 필요한 배율을 모르거나 합격이 아니면 null */
  passWithoutEnlargement: boolean | null;
  originalNotSeen: StageValues['originalNotSeen'];
  /** 박스·영역 또는 모델이 본 곳이 사진 위에 있었다 */
  overlayOn: boolean;
  adjusted: boolean;
  /** 두 번째 누름 앞의 안내가 말한 사유와, 두 누름 사이의 시간 */
  reasons: PassReason[];
  betweenPressesMs: number | null;
  windowWidth: number;
  windowHeight: number;
  devicePixelRatio: number;
}

/**
 * 라인 확인의 저장 요청이 이 기록을 받는가. 서버의 line_inference.py가 아직 받지 않으며, 모르는 항목이 있는 요청은
 * 거절될 수 있으므로 받기 전에는 보내지 않는다.
 */
export const LINE_ROUTE_TAKES_SEEN: boolean = false;

/** 배율은 필요한 배율로 가서도 끝자리가 다를 수 있다 (사진 보기도 1.1% 안쪽의 차이는 같은 배율로 센다) */
const SAME_SCALE = 1.01;

/**
 * 필요한 배율에 미치지 못한 합격인가. 맞춤이 이미 그 배율이면 아니다. 아니면 그 배율 이상으로 본 곳이 한 곳도 없을 때다.
 */
export function passedWithoutEnlargement(
  view: Pick<StageValues, 'fittedScaleBrowserPixels' | 'shareSeenAtAskedScale'>,
  needed: number | null,
): boolean | null {
  if (needed === null) return null;
  const { fittedScaleBrowserPixels: fitted, shareSeenAtAskedScale: seen } = view;
  if (fitted !== null && fitted * SAME_SCALE >= needed) return false;
  return !(seen && seen.share > 0);
}

/** view는 needed로 물은 values()의 값이다. */
export function seenRecord(input: {
  view: StageValues;
  needed: number | null;
  overlay: boolean;
  pass: boolean;
  reasons: readonly PassReason[];
  betweenPressesMs: number | null;
}): SeenRecord {
  const { view, needed } = input;
  return {
    fittedScale: view.fittedScaleBrowserPixels,
    scale: view.scaleBrowserPixels,
    largestScale: view.largestScaleBrowserPixels,
    neededScale: needed,
    shareSeenAtNeededScale: needed === null ? null : (view.shareSeenAtAskedScale?.share ?? null),
    shareSeenAtScale: view.shareSeenAtThisScale,
    passWithoutEnlargement: input.pass ? passedWithoutEnlargement(view, needed) : null,
    originalNotSeen: view.originalNotSeen,
    overlayOn: input.overlay,
    adjusted: view.adjusted,
    reasons: [...input.reasons],
    betweenPressesMs: input.betweenPressesMs,
    windowWidth: Math.round(view.window.width),
    windowHeight: Math.round(view.window.height),
    devicePixelRatio: view.devicePixelRatio,
  };
}
