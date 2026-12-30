import { describe, expect, it } from 'vitest';
import { photoRenditions } from './photoRenditions';

const root = '/api/v2/projects/p1/photos/ph_9';

describe('사진 뷰어의 바탕과 원본 해상도 주소', () => {
  it('큰 검출 사진은 2048 px 바탕을 먼저 받고 확대하면 full.jpg를 받습니다', () => {
    const r = photoRenditions({
      id: 'ph_9',
      file: 'a.jpg',
      url: `${root}/thumbnail`,
      original: { url: `${root}/original`, width: 5472, height: 3648 },
    });
    expect(r).toEqual({
      base: `${root}/preview?size=2048&colour=444`,
      baseLongSide: 2048,
      detail: `${root}/full.jpg`,
    });
  });

  it('저장된 평가의 확대 화면도 같은 기록에서만 받는다', () => {
    const recorded = '/api/v2/projects/p1/models/m1/evidence/photos/ph_9';
    const photo = {
      id: 'ph_9',
      file: 'part.png',
      url: recorded + '/thumbnail',
      preview: recorded + '/preview',
    };
    expect(photoRenditions(photo)).toEqual({ base: photo.preview });
    expect(
      photoRenditions({ ...photo, original: { width: 4096, height: 4096, url: photo.preview } }),
    ).toEqual({ base: photo.preview });
    expect(
      photoRenditions({
        ...photo,
        original: { width: 4096, height: 4096, url: recorded + '/original' },
      }),
    ).toEqual({ base: photo.preview, baseLongSide: 2048, detail: recorded + '/original' });
  });

  it('바탕보다 작은 사진은 원본 하나만 씁니다', () => {
    const r = photoRenditions({
      id: 'ph_9',
      file: 'a.jpg',
      url: `${root}/thumbnail`,
      original: { url: `${root}/original`, width: 1600, height: 1200 },
    });
    expect(r).toEqual({ base: `${root}/original` });
  });

  it('원본 크기를 모르는 분류 사진은 크게 보기 주소를 바탕으로, full.jpg를 원본으로 씁니다', () => {
    expect(
      photoRenditions({
        id: 'ph_9',
        file: 'a.jpg',
        url: `${root}/thumbnail`,
        preview: `${root}/thumbnail?size=1024`,
      }),
    ).toEqual({
      base: `${root}/thumbnail?size=1024`,
      baseLongSide: 1024,
      detail: `${root}/full.jpg`,
    });
    expect(
      photoRenditions({
        id: 'ph_9',
        file: 'a.jpg',
        url: `${root}/thumbnail`,
        preview: `${root}/preview`,
      }).baseLongSide,
    ).toBe(2048);
  });

  it('서버 주소가 아니면(가짜 자료) 가진 주소를 그대로 씁니다', () => {
    expect(
      photoRenditions({
        id: 'x',
        file: 'x.jpg',
        url: 'data:image/svg+xml,a',
        original: { url: 'data:image/svg+xml,b', width: 10, height: 10 },
      }),
    ).toEqual({ base: 'data:image/svg+xml,b' });
  });
});
