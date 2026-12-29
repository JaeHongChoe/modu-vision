import { describe, expect, it, vi } from 'vitest';
import { Http } from './http/client';
import { photoToCheck } from './photoAsk';

const answer = (code: string) =>
  vi.fn(
    async () =>
      new Response(JSON.stringify({ code, message: '사진을 열어 확인하십시오.' }), {
        status: 422,
        headers: { 'Content-Type': 'application/json' },
      }),
  );

describe('확인할 사진의 주소', () => {
  it('미리 받는 사진과 화면의 사진은 같은 주소를 쓰고 화면이 만든 그림은 바꾸지 않는다', () => {
    const first = photoToCheck('/photos/3/view/base.jpg');
    expect(first).toMatch(/^\/photos\/3\/view\/base\.jpg\?ask=\w+$/);
    expect(photoToCheck('/photos/3/view/base.jpg')).toBe(first);
    expect(photoToCheck('/photos/3/image?size=2048', 'a1')).toBe(
      '/photos/3/image?size=2048&ask=a1',
    );
    for (const url of ['', 'data:image/png;base64,AA', 'blob:x'])
      expect(photoToCheck(url)).toBe(url);
  });

  it('사진을 보낸 기록이 없다는 거절 뒤에는 새 주소로 다시 받고 다른 거절은 주소를 바꾸지 않는다', async () => {
    const before = photoToCheck('/p');
    const other = new Http({ fetch: answer('revision_conflict') } as never);
    await expect(other.get('/x')).rejects.toMatchObject({ code: 'revision_conflict' });
    expect(photoToCheck('/p')).toBe(before);
    const refused = new Http({ fetch: answer('photo_not_shown') } as never);
    await expect(refused.get('/x')).rejects.toMatchObject({ code: 'photo_not_shown' });
    expect(photoToCheck('/p')).not.toBe(before);
  });
});
