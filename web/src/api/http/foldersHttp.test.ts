import { expect, it } from 'vitest';
import { Http } from './client';
import { createHttpFolders } from './foldersHttp';

it('고른 폴더 하나의 사진 수를, 이름의 공백과 한글과 기호를 그대로 지켜 묻는다', async () => {
  const calls: string[] = [];
  const answer = {
    photos: null,
    photosMore: true,
    tooMany: false,
    countedAt: '2026-12-24T00:00:00Z',
  };
  const fetch = async (url: string | URL | Request) => {
    calls.push(String(url));
    return new Response(JSON.stringify(answer), {
      headers: { 'Content-Type': 'application/json' },
    });
  };
  const folders = createHttpFolders(new Http({ fetch }));
  expect(await folders.countFolderPhotos('p1', '1라인 & 2라인 입고 #3')).toEqual(answer);
  expect(calls).toHaveLength(1);
  await folders.countFolderPhotos('p1', '7', 'chosen');
  expect(calls[1]).toContain('?folder=7&folderMark=chosen');
  const asked = new URL(calls[0] as string, 'http://localhost');
  expect(asked.pathname).toMatch(/\/projects\/p1\/inspection-folders\/photos$/);
  expect([...asked.searchParams]).toEqual([['folder', '1라인 & 2라인 입고 #3']]);
});
