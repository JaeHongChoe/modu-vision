import type { Explanation } from '../types';

/** 가짜 어댑터의 "모델이 본 곳" 주소. 끝이 -nomap인 사진은 지도가 없고 그 이유를 준다. */
export const fakeExplanationUrl = (key: string, target: string, map = true) =>
  `fake-explanation:${encodeURIComponent(target)}:${key}${map ? '' : '-nomap'}`;

function seedOf(key: string): number {
  let h = 2166136261;
  for (const c of key) h = Math.imul(h ^ c.charCodeAt(0), 16777619) >>> 0;
  return h;
}

/** 사진 비율에 맞춰 늘어나는 투명 그림: 한 곳을 진하게, 그 둘레를 옅게 칠한다 (서버의 투명 PNG처럼). */
export function fakeExplanation(url: string): Explanation {
  const [, target = '', key = ''] = url.split(':');
  if (key.endsWith('-nomap')) return { available: false, mapUrl: null, reasonCode: 'no_evidence' };
  const seed = seedOf(key);
  const cx = 20 + (seed % 60);
  const cy = 20 + ((seed >>> 8) % 60);
  const svg =
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" preserveAspectRatio="none">` +
    `<defs><radialGradient id="g"><stop offset="0" stop-color="#ff3c0c" stop-opacity=".85"/>` +
    `<stop offset="1" stop-color="#ff3c0c" stop-opacity="0"/></radialGradient></defs>` +
    `<ellipse cx="${cx}" cy="${cy}" rx="18" ry="18" fill="url(#g)"/></svg>`;
  return {
    available: true,
    mapUrl: `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`,
    method: 'class_activation',
    target: decodeURIComponent(target),
    reasonCode: null,
  };
}
