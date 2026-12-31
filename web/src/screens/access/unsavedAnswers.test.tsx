import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { QueueItem } from '../../api/projectAccess';
import { readError } from '../../messages.sfRun';
import { UnsavedAnswers } from '../inspection/UnsavedNotice';
import { dropUnsaved, keepUnsaved } from './unsavedAnswers';

const account = vi.hoisted(() => ({ username: 'minsu' }));
vi.mock('../TeamSession', () => ({ useAccount: () => account }));

const item = { id: 'second/inspection/r-7', kind: 'second' } as QueueItem;
const place = (photo: number, who = 'minsu') => ({ who, projectId: 'p', run: 'r', photo });
const shown = () =>
  renderToStaticMarkup(
    <MemoryRouter>
      <UnsavedAnswers projects={[{ id: 'p', name: '브래킷' }]} />
    </MemoryRouter>,
  ).replaceAll('\u00a0', ' ');

afterEach(() => {
  account.username = 'minsu';
  for (const photo of [7, 8]) for (const who of ['minsu', 'other']) dropUnsaved(place(photo, who));
});

describe('두 사람 확인에서 저장하지 못한 답', () => {
  it('저장될 때까지 오늘 화면이 그 사진의 이름을 말한다', () => {
    expect(shown()).not.toContain('No. 7');
    keepUnsaved({ ...place(7), item, closed: false });
    keepUnsaved({ ...place(7), item, closed: true });
    keepUnsaved({ ...place(8), item, closed: false });
    expect(shown()).toContain('브래킷 No. 7, 브래킷 No. 8');
    dropUnsaved(place(7));
    expect(shown()).not.toContain('No. 7');
    expect(shown()).toContain('브래킷 No. 8');
  });
  it('사진을 연 뒤에 저장하지 못한 답은 그대로 남는다', () => {
    const opened = performance.now() - 1;
    keepUnsaved({ ...place(7), item, closed: false });
    dropUnsaved(place(7), opened);
    expect(shown()).toContain('No. 7');
  });
  it('답을 잃은 사진은 저장되지 않았다고 하지 않고 따로 세며, 나중 답이 거절되어도 모르는 채로 남는다', () => {
    keepUnsaved({ ...place(7), item, closed: false, unknown: true });
    keepUnsaved({ ...place(7), item, closed: false });
    expect(shown()).toContain(readError.unknown(1, '브래킷 No. 7'));
    expect(shown()).not.toContain('저장되지 않은');
    keepUnsaved({ ...place(8), item, closed: false });
    expect(shown()).toContain(readError.unknown(1, '브래킷 No. 7'));
    expect(shown()).toContain(readError.unsaved(1, '브래킷 No. 8'));
  });
  it('다른 계정에는 보이지 않는다', () => {
    keepUnsaved({ ...place(7), item, closed: false });
    account.username = 'other';
    expect(shown()).not.toContain('No. 7');
  });
});
