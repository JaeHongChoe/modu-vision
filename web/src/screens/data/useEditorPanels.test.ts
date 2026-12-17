import { describe, expect, it } from 'vitest';
import {
  PHOTO_SHARE,
  RAIL,
  autoPanels,
  nextChoice,
  panelWidths,
  readingWidths,
} from './useEditorPanels';

// 편집기 폭(.det)은 창 폭에서 본문 여백 48 px과(열려 있으면) 도우미 창 392 px을 뺀 값이다.
const det = (viewport: number, assistant: boolean) => viewport - 48 - (assistant ? 392 : 0);

describe('편집기 양옆 칸을 자동으로 접는 규칙', () => {
  it('1366×768에서 도우미 창을 열면 두 칸을 다 접어 사진 칸이 창 폭의 55% 이상이다', () => {
    const p = autoPanels(det(1366, true), 1366);
    expect(p).toEqual({ strip: 'closed', side: 'closed' });
    const photo = det(1366, true) - 2 * RAIL - 2 * 16;
    expect(photo / 1366).toBeGreaterThanOrEqual(PHOTO_SHARE);
  });

  it('도우미 창이 없으면 1366에서도 두 칸을 편다', () => {
    expect(autoPanels(det(1366, false), 1366)).toEqual({ strip: 'open', side: 'open' });
  });

  it('1600에서 도우미 창을 열면 편집 칸만 접는다', () => {
    expect(autoPanels(det(1600, true), 1600)).toEqual({ strip: 'open', side: 'closed' });
  });

  it('1920에서 도우미 창을 열면 편집 칸만 접고(펴면 사진이 창 폭의 49%), 2560에서는 다 편다', () => {
    expect(autoPanels(det(1920, true), 1920)).toEqual({ strip: 'open', side: 'closed' });
    expect(autoPanels(det(1920, false), 1920)).toEqual({ strip: 'open', side: 'open' });
    expect(autoPanels(det(2560, true), 2560)).toEqual({ strip: 'open', side: 'open' });
  });

  it('칸이 위아래로 쌓이는 좁은 창과 아직 재지 않은 폭에서는 접지 않는다', () => {
    expect(autoPanels(900, 1000)).toEqual({ strip: 'open', side: 'open' });
    expect(autoPanels(0, 1366)).toEqual({ strip: 'open', side: 'open' });
  });

  it('넓은 창은 칸도 넓다', () => {
    expect(panelWidths(1920).side).toBeGreaterThan(panelWidths(1366).side);
  });

  it('문자 읽기 편집기는 사진 띠 없이 오른쪽 칸만 접는다', () => {
    expect(autoPanels(det(1366, true), 1366, readingWidths)).toEqual({
      strip: 'open',
      side: 'closed',
    });
    expect(autoPanels(det(1366, false), 1366, readingWidths)).toEqual({
      strip: 'open',
      side: 'open',
    });
  });
});

describe('사람이 고른 접기·펴기', () => {
  it('자동과 같아지면 기억을 지운다', () => {
    expect(nextChoice('closed', 'open')).toBeNull();
    expect(nextChoice('open', 'closed')).toBeNull();
    expect(nextChoice('open', 'open')).toBe('closed');
    expect(nextChoice('closed', 'closed')).toBe('open');
  });
});
