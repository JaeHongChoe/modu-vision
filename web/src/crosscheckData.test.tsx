import { expect, test } from 'vitest';
import { toApiError } from './api/http/client';
import { parseAngle, setBoxAngle, toRotatedBox } from './domain/boxEdit';
import { envelope, setAngle, serverEnvelope } from './domain/rotated';
import { rowsFromPreview } from './domain/exchange';

const size = { width: 20_000, height: 1_000 };

test('C1 반올림한 회전 각도도 서버 범위 안에 있다', () => {
  const base = toRotatedBox({ id: 'a', cls: '7', x: 49, y: 40, w: 2, h: 5 }, size);
  const input = parseAngle('89.9999');
  if (input === null) return;
  const angle = setBoxAngle(base, input, size).rotated!.angle;
  expect(angle).toBeLessThan(90);
});

test('C1 윗변에 맞춘 긴 회전 박스가 반올림 뒤에도 사진 안에 있다', () => {
  const base = toRotatedBox({ id: 'b', cls: '7', x: 5, y: 0, w: 90, h: 5 }, size);
  const input = parseAngle('0.00051');
  if (input === null) return;
  const rotated = setBoxAngle(base, input, size).rotated!;
  expect(envelope(rotated).y).toBeGreaterThanOrEqual(0);
});

test('C2 충돌이 없는 새 이름 constructor도 새 종류와 기존 종류 중에서 고른다', () => {
  const rows = rowsFromPreview({
    labelsPerClass: { constructor: 1 },
    sourceLabelsPerClass: { constructor: 1 },
    classCollisions: {},
    newLabels: ['constructor'],
  });
  expect(rows['constructor']).toEqual({ skip: false, target: '', unknown: true });
});

test('C4 CSV 요청이 거절되면 빈 문장도 화면에 보일 오류로 바꾼다', async () => {
  const empty = [];
  for (const status of [401, 403, 404, 409, 422, 429, 500, 503]) {
    for (const body of [
      null,
      '{"message":"잠시 후 다시 시도하십시오."}',
      '{"message":""}',
      '{"message":"  "}',
      '{"code":"constructor","detail":" "}',
    ]) {
      const error = await toApiError(new Response(body, { status }));
      if (!error.message.trim()) empty.push([status, body]);
    }
  }
  expect(empty).toEqual([]);
});

test('C1 고정 난수로 만든 가로·세로 긴 사진의 경계와 방향', () => {
  let seed = 237;
  const random = () => (seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 2 ** 32;
  for (const [width, height] of [
    [100000, 100],
    [100, 100000],
    [1024, 768],
  ] as const) {
    for (let i = 0; i < 500; i++) {
      const r = setAngle(
        {
          cx: i % 2 ? 0 : width,
          cy: i % 3 ? height : 0,
          width: 2 + width * random(),
          height: 2 + height * random(),
          angle: 0,
          direction: true,
        },
        random() * 720 - 360,
        { width, height },
      );
      const box = serverEnvelope(r, { width, height });
      expect(r.angle >= -90 && r.angle < 90).toBe(true);
      expect(r.width >= r.height && (r.direction == null || r.width > r.height * 1.05)).toBe(true);
      expect(box.x >= 0 && box.y >= 0 && box.x + box.w <= width && box.y + box.h <= height).toBe(
        true,
      );
      const raw = envelope(r);
      for (const key of ['x', 'y', 'w', 'h'] as const)
        expect(Math.abs(box[key] - raw[key])).toBeLessThan(1e-3);
    }
  }
});
