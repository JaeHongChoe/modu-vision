import { describe, expect, it } from 'vitest';
import { FOOTBAR_RESERVE, fitHeight } from './useFitHeight';

const base = { reserve: FOOTBAR_RESERVE, min: 320, floorRatio: 0.62, header: 65 };

describe('작업 화면 사진 칸 높이', () => {
  it('1920×1080: 칸 위치 아래의 남은 높이를 모두 쓴다', () => {
    expect(fitHeight({ ...base, viewport: 1080, top: 230 })).toBe(1080 - 230 - FOOTBAR_RESERVE);
  });

  it('1366×768: 남은 높이에 맞춰 한 화면에 들어온다 (아래 막대 자리를 남긴다)', () => {
    const h = fitHeight({ ...base, viewport: 768, top: 230 });
    expect(h).toBe(768 - 230 - FOOTBAR_RESERVE);
    expect(230 + h + FOOTBAR_RESERVE).toBeLessThanOrEqual(768);
  });

  it('위 내용이 길어도 머리글 아래 높이의 일정 비율보다 작아지지 않는다', () => {
    expect(fitHeight({ ...base, viewport: 768, top: 600 })).toBe(Math.floor((768 - 65) * 0.62));
  });

  it('아주 낮은 창에서도 최소 높이를 지킨다', () => {
    expect(fitHeight({ ...base, viewport: 400, top: 300 })).toBe(320);
  });
});
