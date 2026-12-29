import { describe, expect, it } from 'vitest';
import type { Box } from '../api/types';
import { restoreKept } from './boxKeep';
import {
  sameDrawing,
  followRename,
  goneKinds,
  likelyRename,
  renamedKinds,
  sameExceptRenames,
} from './boxKinds';
import { usualShape } from './boxShape';
import { brushSize, START_BRUSH } from '../screens/data/useMaskTools';

const box = (id: string, cls: string, more: Partial<Box> = {}): Box => ({
  id,
  cls,
  x: 1,
  y: 2,
  w: 3,
  h: 4,
  ...more,
});
const view = (classes: string[], photos: Record<string, Box[]>) => ({
  classes,
  annotations: Object.fromEntries(
    Object.entries(photos).map(([id, boxes]) => [id, { reviewed: true, boxes }]),
  ),
});

describe('다시 읽은 종류', () => {
  it('저장된 같은 박스가 새로 생긴 이름을 가지면 이름이 바뀐 것이다', () => {
    const before = view(['긁힘', '이물'], { a: [box('1', '긁힘')], b: [box('2', '이물')] });
    const after = view(['흠집', '이물'], { a: [box('1', '흠집')], b: [box('2', '이물')] });
    expect([...renamedKinds(before, after)]).toEqual([['긁힘', '흠집']]);
  });
  it('이미 있던 종류로 옮겼거나 박스마다 이름이 다르면 이름 변경으로 보지 않는다', () => {
    const before = view(['긁힘', '이물'], { a: [box('1', '긁힘'), box('2', '긁힘')] });
    expect(
      renamedKinds(before, view(['이물'], { a: [box('1', '이물'), box('2', '이물')] })).size,
    ).toBe(0);
    expect(
      renamedKinds(before, view(['가', '나', '이물'], { a: [box('1', '가'), box('2', '나')] }))
        .size,
    ).toBe(0);
  });
  it('저장된 박스가 없으면 목록에서 그 자리만 바뀌었을 때 짐작한다', () => {
    expect(likelyRename(['긁힘', '이물'], ['흠집', '이물'], '긁힘')).toBe('흠집');
    expect(likelyRename(['긁힘', '이물'], ['이물'], '긁힘')).toBeNull();
    expect(likelyRename(['긁힘', '이물'], ['흠집', '얼룩'], '긁힘')).toBeNull();
    expect(likelyRename(['긁힘', '이물'], ['이물', '긁힘'], '없음')).toBeNull();
  });
  it('여러 번 바뀐 이름을 끝까지 따라가고 되돌아오는 이름에서 멈춘다', () => {
    const renames = new Map([
      ['가', '나'],
      ['나', '다'],
    ]);
    expect(followRename(renames, '가')).toBe('다');
    expect(
      followRename(
        new Map([
          ['가', '나'],
          ['나', '가'],
        ]),
        '가',
      ),
    ).toBe('나');
  });
  it('이름만 바뀐 사진과 다른 사람이 고친 사진을 가른다', () => {
    const renames = new Map([['긁힘', '흠집']]);
    expect(sameExceptRenames([box('1', '긁힘')], [box('1', '흠집')], renames)).toBe(true);
    expect(sameExceptRenames([box('1', '긁힘')], [box('1', '흠집', { x: 9 })], renames)).toBe(
      false,
    );
    expect(sameExceptRenames([box('1', '긁힘')], [], renames)).toBe(false);
    expect(sameExceptRenames([box('1', '긁힘')], [box('1', '이물')], renames)).toBe(false);
  });
  it('목록에 없는 종류를 박스 수와 함께 센다', () => {
    expect(goneKinds([box('1', '긁힘'), box('2', '긁힘'), box('3', '이물')], ['이물'])).toEqual([
      { cls: '긁힘', count: 2 },
    ]);
  });
});

describe('남긴 박스', () => {
  const kept = {
    boxes: [box('1', '이물'), box('3', '이물'), box('2', '긁힘')],
    reviewed: true,
    revision: 3,
    stored: [box('1', '이물'), box('3', '이물')],
  };
  it('사진이 그대로면 남긴 그대로 놓는다', () => {
    const now = { boxes: [box('1', '이물', { x: 8 }), box('3', '이물')], revision: 3 };
    expect(restoreKept(kept, { ...now, reviewed: true })).toEqual({
      boxes: kept.boxes,
      reviewed: true,
      added: true,
      lost: false,
    });
    expect(restoreKept(kept, { ...now, reviewed: false }).reviewed).toBe(false);
  });
  it('사진이 바뀌었으면 저장하지 못한 박스만 더하고 다시 확인받는다: 그 사이 지운 박스는 돌아오지 않는다', () => {
    const server = [box('1', '이물', { x: 8 }), box('9', '이물')];
    expect(restoreKept(kept, { boxes: server, reviewed: true, revision: 4 })).toEqual({
      boxes: [...server, box('2', '긁힘')],
      reviewed: false,
      added: true,
      lost: false,
    });
  });
  it('저장된 박스를 고치거나 지운 것이 서버의 박스에 없으면 잃은 것이다', () => {
    const stored = [box('1', '이물'), box('3', '이물')];
    const after = (mine: Box[], now: Box[]) => {
      const { added, lost } = restoreKept(
        { boxes: mine, reviewed: true, revision: 3, stored },
        { boxes: now, reviewed: true, revision: 4 },
      );
      return { added, lost };
    };
    const [one, three] = stored as [Box, Box];
    const moved = box('1', '이물', { x: 8 });
    // 종류를 바꿨고 다른 사람은 다른 박스를 지웠다.
    expect(after([box('1', '긁힘'), three], [one])).toEqual({ added: false, lost: true });
    // 지운 박스가 서버에 남아 있다. 새 박스는 더한다.
    expect(after([one, box('2', '긁힘')], [moved, three])).toEqual({ added: true, lost: true });
    // 둘이 같은 것을 했거나 사람은 고치지 않았다.
    expect(after([moved, three], [moved])).toEqual({ added: false, lost: false });
    expect(after([one], [one])).toEqual({ added: false, lost: false });
  });
});

it('새 박스는 확인한 박스의 절반이 넘게 회전 박스일 때만 회전 박스로 시작한다', () => {
  const turned = { rotated: { cx: 1, cy: 1, width: 2, height: 1, angle: 0 } };
  const of = (axis: number, rotated: number, reviewed = true) => ({
    a: {
      reviewed,
      boxes: [
        ...Array.from({ length: axis }, (_, i) => box(`a${i}`, '긁힘')),
        ...Array.from({ length: rotated }, (_, i) => box(`r${i}`, '긁힘', turned)),
      ],
    },
  });
  expect(usualShape({})).toBe('axis');
  expect(usualShape(of(3, 1))).toBe('axis');
  expect(usualShape(of(2, 2))).toBe('axis');
  expect(usualShape(of(1, 2))).toBe('rotated');
  expect(usualShape(of(0, 5, false))).toBe('axis');
});

it('브러시는 작은 불량에 맞는 크기로 시작하고 마지막으로 쓴 크기를 사진 안에서 지킨다', () => {
  expect(START_BRUSH).toBe(8);
  expect(brushSize(null, { width: 2448, height: 1080 })).toBe(8);
  expect(brushSize(null, { width: 5472, height: 3648 })).toBe(8);
  expect(brushSize(null, { width: 240, height: 160 })).toBe(4);
  expect(brushSize(30, { width: 1920, height: 1080 })).toBe(30);
  expect(brushSize(300, { width: 240, height: 160 })).toBe(60);
});

it('저장한 박스는 좌표 환산 오차, 순서, 식별자와 확인된 이름 변경만 무시한다', () => {
  const a = box('1', '흠');
  const b = box('2', '점');
  const sent = { reviewed: false, boxes: [a, b] };
  const saved = { reviewed: false, boxes: [b, { ...a, id: 'other', x: 1 + 1e-12 }] };
  expect(sameDrawing(sent, saved, { width: 173, height: 87 })).toBe(true);
  expect(sameDrawing(sent, { ...saved, reviewed: true })).toBe(false);
  expect(sameDrawing(sent, { ...saved, boxes: [b, b] })).toBe(false);
  saved.boxes[1]!.cls = '자국';
  expect(sameDrawing(sent, saved)).toBe(false);
  expect(sameDrawing(sent, saved, undefined, new Map([['흠', '자국']]))).toBe(true);
});
it('같은 외접 박스에서도 각도와 방향을 확인한다', () => {
  const rotated = { cx: 10, cy: 10, width: 10, height: 5, angle: 30, direction: false };
  const draw = (angle: number, direction = false) => ({
    reviewed: true,
    boxes: [box('box', '점', { rotated: { ...rotated, angle, direction } })],
  });
  expect(sameDrawing(draw(30), draw(30))).toBe(true);
  expect(sameDrawing(draw(30), draw(-30))).toBe(false);
  expect(sameDrawing(draw(30), draw(30, true))).toBe(false);
});
