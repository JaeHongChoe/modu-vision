import type { MouseEvent, ReactElement } from 'react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { PhotoWindowLink } from './PhotoWindowLink';

const HREF = 'http://localhost/api/v2/projects/p1/inspections/r1/rows/3/image?size=2560';

/** 연 창 흉내: 사진을 다 받으면 브라우저가 load를 부른다. */
const opened = () => {
  const loaded: (() => void)[] = [];
  return {
    document: { title: 'image (1404×1070)' },
    addEventListener: (_type: string, done: () => void) => loaded.push(done),
    finish: () => loaded.forEach((done) => done()),
  };
};
const open = vi.fn();
beforeEach(() => vi.stubGlobal('window', { open }));
afterEach(() => {
  open.mockReset();
  vi.unstubAllGlobals();
});

function click(changes: Partial<MouseEvent<HTMLAnchorElement>> = {}) {
  const link = PhotoWindowLink({
    href: HREF,
    name: '부품 3.png',
    children: '보기',
  }) as ReactElement<{
    onClick: (event: MouseEvent<HTMLAnchorElement>) => void;
  }>;
  const preventDefault = vi.fn();
  link.props.onClick({
    button: 0,
    currentTarget: { href: HREF },
    preventDefault,
    ...changes,
  } as unknown as MouseEvent<HTMLAnchorElement>);
  return preventDefault;
}

it('사진을 받은 창의 제목을 파일 이름으로 바꾼다', () => {
  const photo = opened();
  open.mockReturnValue(photo);
  expect(click()).toHaveBeenCalledOnce();
  expect(open).toHaveBeenCalledWith(HREF, '_blank');
  photo.finish();
  expect(photo.document.title).toBe('부품 3.png');
});

it('창이 막혔거나 새 탭 단축키로 누르면 브라우저가 링크를 그대로 연다', () => {
  open.mockReturnValue(null);
  expect(click()).not.toHaveBeenCalled();
  open.mockReset();
  expect(click({ ctrlKey: true })).not.toHaveBeenCalled();
  expect(open).not.toHaveBeenCalled();
});
