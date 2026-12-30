import { describe, expect, it } from 'vitest';
import type { StageValues } from './stageView';
import { passedWithoutEnlargement, seenRecord } from './seenRecord';

const view: StageValues = {
  fittedScaleBrowserPixels: 0.12,
  scaleBrowserPixels: 4,
  largestScaleBrowserPixels: 4.5,
  timesFitted: 33,
  enlarged: true,
  partNeverSeenAtThisScale: true,
  shareSeenAtThisScale: 0.02,
  shareSeenAtAskedScale: { scale: 4, share: 0.02 },
  adjusted: true,
  adjust: { brightness: 1.2, contrast: 1 },
  originalNotSeen: null,
  window: { width: 1366, height: 768 },
  devicePixelRatio: 1.25,
};
const base = { view, pixels: 3, overlay: true, pass: true, reasons: [], betweenPressesMs: null };

describe('확정과 함께 남기는 값', () => {
  it('누른 순간의 값과 안내를 그대로 옮긴다', () => {
    expect(seenRecord({ ...base, reasons: ['part', 'original'], betweenPressesMs: 900 })).toEqual({
      fittedScale: 0.12,
      scale: 4,
      largestScale: 4.5,
      neededScale: 4,
      shareSeenAtNeededScale: 0.02,
      shareSeenAtScale: 0.02,
      passWithoutEnlargement: false,
      originalNotSeen: null,
      overlayOn: true,
      adjusted: true,
      reasons: ['part', 'original'],
      betweenPressesMs: 900,
      windowWidth: 1366,
      windowHeight: 768,
      devicePixelRatio: 1.25,
    });
  });
  it('필요한 배율을 모르면 그 비율도 표시도 남기지 않는다', () => {
    const record = seenRecord({ ...base, pixels: null });
    expect(record.neededScale).toBeNull();
    expect(record.shareSeenAtNeededScale).toBeNull();
    expect(record.passWithoutEnlargement).toBeNull();
  });
  it('서버가 받는 범위 안의 값만 남긴다', () => {
    const record = seenRecord({ ...base, pixels: 0.0001, betweenPressesMs: 3 * 86_400_000 });
    expect(record.neededScale).toBe(12);
    expect(record.betweenPressesMs).toBe(86_400_000);
  });
  it('불합격에는 확대 없이 합격을 남기지 않는다', () => {
    expect(seenRecord({ ...base, pass: false }).passWithoutEnlargement).toBeNull();
  });
});

describe('확대 없이 합격', () => {
  const at = (fitted: number | null, share: number | null) => ({
    fittedScaleBrowserPixels: fitted,
    shareSeenAtAskedScale: share === null ? null : { scale: 4, share },
  });
  it('필요한 배율로 본 곳이 없으면 그렇다', () => {
    expect(passedWithoutEnlargement(at(0.12, 0), 3)).toBe(true);
    expect(passedWithoutEnlargement(at(null, null), 3)).toBe(true);
  });
  it('일부라도 그 배율로 보았거나 맞춤이 이미 그 배율이면 아니다', () => {
    expect(passedWithoutEnlargement(at(0.12, 0.01), 3)).toBe(false);
    expect(passedWithoutEnlargement(at(4, 0), 3)).toBe(false);
    // 1,000픽셀에 필요한 1.2%는 2%로 올려 말하지만, 1.5%로 맞춘 사진에는 화면이 아무 말도 하지 않는다
    expect(passedWithoutEnlargement(at(0.015, 0), 1000)).toBe(false);
    expect(passedWithoutEnlargement(at(1.09, 0), 11)).toBe(true);
  });
  it('필요한 배율을 모르면 말하지 않는다', () => {
    expect(passedWithoutEnlargement(at(0.12, 0), null)).toBeNull();
  });
});

it('필요한 원본을 받는 중에 확정한 기록을 구분한다', () => {
  const record = seenRecord({
    ...base,
    view: { ...view, originalNotSeen: 'loading' },
    reasons: ['original'],
  });
  expect(record.originalNotSeen).toBe('loading');
  expect(record.reasons).toEqual(['original']);
});

it('색을 끄고 합격한 시점의 표시와 그 전에 읽은 사유를 구분한다', () => {
  const record = seenRecord({ ...base, overlay: false, reasons: ['cover'], betweenPressesMs: 440 });
  expect(record).toMatchObject({ overlayOn: false, reasons: ['cover'], betweenPressesMs: 440 });
});
