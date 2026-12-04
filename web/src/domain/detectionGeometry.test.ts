import { expect, it } from 'vitest';
import { toPixels, toPercent, displayPoint } from './detectionGeometry';

it('maps a non-square original through scaled and resized displays', () => {
  const image = { width: 1200, height: 400 };
  const pixels = { x: 300, y: 40, w: 600, h: 200 };
  const percent = { x: 25, y: 10, w: 50, h: 50 };
  expect(toPercent(pixels, image)).toEqual(percent);
  expect(toPixels(percent, image)).toEqual(pixels);
  expect(displayPoint(160, 30, { left: 10, top: 10, width: 600, height: 200 })).toEqual({
    x: 25,
    y: 10,
  });
  expect(displayPoint(85, 20, { left: 10, top: 10, width: 300, height: 100 })).toEqual({
    x: 25,
    y: 10,
  });
});
