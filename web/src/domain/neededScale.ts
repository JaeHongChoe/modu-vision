/**
 * 가장 작은 불량을 보는 데 필요한 배율. 배율은 원본 픽셀 하나가 차지하는 브라우저 픽셀이다 (stageView.ts와 같은 뜻).
 *
 * 사람이 불량을 알아보려면 화면에서 12 브라우저 픽셀이 되어야 하고, 6보다 작으면 보이지 않는 것으로 친다.
 * 이 셈은 브라우저 배율이 100% 이상일 때 맞다. 화면 표시 배율을 올리고 브라우저 배율을 그만큼 내리면 장치 픽셀 비가
 * 같아 페이지가 둘을 가려낼 수 없다.
 */
export const RECOGNISED_PX = 12;
export const VISIBLE_PX = 6;
/** 나눗셈의 끝자리 때문에 딱 맞는 배율을 모자란 것으로 보지 않는다 */
const EPSILON = 1e-6;

/** 1픽셀보다 작은 이름표는 1픽셀로 센다: 원본에 그보다 작은 것은 없고, 필요한 배율이 끝없이 커지지 않는다. */
const counted = (pixels: number) => Math.max(1, pixels);

/**
 * 가장 작은 불량(원본 픽셀)이 12 브라우저 픽셀이 되는 배율. 크기를 모르면 null.
 * 1% 단위로 올린다: 11픽셀이면 1.0909가 아니라 1.10이다. 안내와 단추, 도구 막대, 본 비율을 세는 배율이 같은 수가 되고,
 * 도구 막대는 내려서 말하므로 109%에서 멈춘 사람이 모자라는 일도 없다.
 */
export const neededScale = (pixels: number | null): number | null =>
  pixels === null ? null : Math.ceil((RECOGNISED_PX / counted(pixels)) * 100 - EPSILON) / 100;

/**
 * 맞춤으로 연 사진에 대해 할 말. unseen: 가장 작은 불량이 보이지 않는다. hard: 알아보기 어렵다.
 * reduced: 가장 작은 불량의 크기를 모르고 사진이 줄어 보인다. null: 할 말이 없다.
 */
export type Sight = 'unseen' | 'hard' | 'reduced';

/** fitted: 맞춤 배율. 원본 크기를 모르면 null이고, 그때는 사진 보기가 원본을 보지 못했다고 말한다. */
export function sightAt(pixels: number | null, fitted: number | null): Sight | null {
  if (fitted === null) return null;
  if (pixels === null) return fitted < 1 - EPSILON ? 'reduced' : null;
  const shown = counted(pixels) * fitted;
  if (shown < VISIBLE_PX - EPSILON) return 'unseen';
  return shown < RECOGNISED_PX - EPSILON ? 'hard' : null;
}

const RANK: Record<Sight, number> = { reduced: 1, hard: 2, unseen: 3 };
/** 앞서 한 말보다 나쁜 말인가: 같은 검토에서는 더 나쁠 때만 다시 말한다 */
export const worse = (now: Sight | null, before: Sight | null) =>
  now !== null && (before === null || RANK[now] > RANK[before]);

/** 배율을 %로. 실제보다 크게 말하지 않게 내린다. 10% 아래는 소수 한 자리까지 말한다. */
export function percentText(scale: number): string {
  const percent = scale * 100 + EPSILON;
  return `${percent < 10 ? Math.floor(percent * 10) / 10 : Math.floor(percent)}%`;
}
