import { describe, expect, it } from 'vitest';
import { noticeSpot, type NoticeBox } from './Toast';

/** 글자 수만큼 한 줄이 길고, 너비가 모자라면 줄을 바꾸는 알림 */
const text = (length: number) => (width: number) => {
  const inner = Math.min(length, width - 32);
  return { width: inner + 32, height: Math.ceil(length / inner) * 22 + 24 };
};
const boxOf = (
  win: { width: number; height: number },
  spot: { left: number; right: number; bottom: number },
  measure: (width: number) => { width: number; height: number },
): NoticeBox => {
  const size = measure(win.width - spot.left - spot.right);
  const right = win.width - spot.right;
  const bottom = win.height - spot.bottom;
  return { left: right - size.width, right, top: bottom - size.height, bottom };
};
const overlaps = (a: NoticeBox, b: NoticeBox) =>
  a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;

const base = () => 24;

describe('알림의 자리', () => {
  it('사진이 없는 화면에서는 늘 쓰던 오른쪽 아래입니다', () => {
    expect(noticeSpot({ width: 1366, height: 768 }, text(300), [], [], () => 88)).toEqual({
      left: 24,
      right: 24,
      bottom: 88,
    });
  });

  for (const [win, photo, buttons] of [
    [
      { width: 1366, height: 768 },
      { left: 24, top: 286, right: 976, bottom: 752 },
      { left: 1017, top: 430, right: 1325, bottom: 492 },
    ],
    [
      { width: 1920, height: 1080 },
      { left: 24, top: 286, right: 1530, bottom: 1064 },
      { left: 1571, top: 430, right: 1879, bottom: 492 },
    ],
  ] as const)
    for (const length of [180, 880])
      it(`${win.width}×${win.height}: 너비 ${length}의 알림이 사진과 확정 단추를 덮지 않습니다`, () => {
        const measure = text(length);
        const box = boxOf(win, noticeSpot(win, measure, [photo], [buttons], base), measure);
        expect(overlaps(box, photo)).toBe(false);
        expect(overlaps(box, buttons)).toBe(false);
        expect(box.left).toBeGreaterThanOrEqual(0);
        expect(box.top).toBeGreaterThanOrEqual(8);
      });

  it('옆 칸의 아래쪽이 확정 단추이면 그 위에, 옆 칸이 없으면 사진 위쪽에 놓습니다', () => {
    const win = { width: 1366, height: 768 };
    const photo = { left: 24, top: 286, right: 976, bottom: 752 };
    const low = { left: 1017, top: 660, right: 1325, bottom: 740 };
    const above = boxOf(win, noticeSpot(win, text(180), [photo], [low], base), text(180));
    expect(above.bottom).toBe(652);
    expect(above.left).toBeGreaterThan(photo.right);
    const narrow = { width: 700, height: 768 };
    const wide = { left: 8, top: 286, right: 692, bottom: 752 };
    const top = boxOf(narrow, noticeSpot(narrow, text(180), [wide], [], base), text(180));
    expect(top.bottom).toBe(278);
  });

  it('단추와 모델 판단 사이에 자리가 있으면 그 위의 판정 표시까지 올라가지 않습니다', () => {
    const win = { width: 1280, height: 720 };
    const photo = { left: 25, top: 272, right: 891, bottom: 703 };
    const opinion = { left: 933, top: 358, right: 1239, bottom: 440 };
    const placed = (top: number) => {
      const clear = [opinion, { left: 933, top, right: 1239, bottom: 687 }];
      return boxOf(win, noticeSpot(win, text(500), [photo], clear, base), text(500));
    };
    expect(placed(625).bottom).toBe(617);
    expect(placed(625).top).toBeGreaterThan(opinion.bottom);
    // 사이가 좁으면 둘 다 비켜 그 위에 놓는다
    expect(placed(480).bottom).toBe(350);
  });

  it('피할 곳이 없으면 사진을 가장 적게 가립니다', () => {
    const win = { width: 400, height: 300 };
    const photo = { left: 0, top: 20, right: 400, bottom: 300 };
    const box = boxOf(win, noticeSpot(win, text(180), [photo], [], base), text(180));
    expect(box.top).toBeGreaterThanOrEqual(0);
    expect(box.bottom).toBeLessThanOrEqual(300);
  });
});
