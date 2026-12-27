import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import type { InspectionFolders } from '../../api';
import type { InspectionInputPhotos } from '../../api/folders';
import {
  InputFolderAnswer,
  InputFolderPath,
  inputOptions,
  refusal,
  type InputFolder,
} from './InputFolder';

const input = (name: string, training: boolean | null) => ({
  name,
  training,
  path: null,
  unreadable: false,
  output: false,
});

describe('입력 폴더의 목록', () => {
  it('학습 사진을 가져온 폴더는 표시하고 맨 뒤에 두며, 모르는 폴더에는 표시하지 않는다', () => {
    const folders: InspectionFolders = {
      input: ['1라인 학습', '2라인 입고', '3라인 입고'],
      inputs: [input('1라인 학습', true), input('2라인 입고', null), input('3라인 입고', false)],
      output: [],
    };
    expect(inputOptions(folders)).toEqual([
      { name: '2라인 입고', label: '2라인 입고' },
      { name: '3라인 입고', label: '3라인 입고' },
      { name: '1라인 학습', label: '1라인 학습 (학습 사진을 가져온 폴더)' },
    ]);
  });

  it('이전 서버의 목록은 이름만 그대로 보인다', () => {
    expect(inputOptions({ input: ['2라인', '1라인'], output: [] }).map((f) => f.label)).toEqual([
      '2라인',
      '1라인',
    ]);
    expect(inputOptions(undefined)).toEqual([]);
  });
});

describe('고른 폴더의 사진 수', () => {
  const shown = (
    answer: Partial<InspectionInputPhotos> | undefined,
    { counting = false, live = false, marker = false, path = null as string | null } = {},
  ) => {
    const facts = {
      photos: null,
      photosMore: false,
      tooMany: false,
      unreadable: false,
      countedAt: '',
    };
    const said = answer && { ...facts, ...answer };
    const folder: InputFolder = {
      chosen: true,
      path,
      counting,
      answer: said,
      refused: refusal(said, live),
      live,
      hold: false,
      recheck: () => undefined,
    };
    return renderToStaticMarkup(
      <>
        <InputFolderPath folder={folder} />
        <InputFolderAnswer folder={folder} marker={marker} />
      </>,
    )
      .replace(/<(?!\/?span)[^>]+>/g, ' ')
      .replace(/<[^>]+>/g, '');
  };

  it('경로와 수를 말하고, 한도에서 멈춘 수는 이상이라고 한다', () => {
    const text = shown({ photos: 12 }, { path: '/data/1라인 입고' });
    expect(text).toContain('/data/1라인 입고');
    expect(text).toContain('이 폴더에 사진 12장이 있습니다.');
    expect(shown({ photos: 12 })).not.toContain('서버 경로');
    expect(shown({ photos: 5000, photosMore: true })).toContain('사진 5,000장 이상이 있습니다.');
  });

  it('세지 못한 수를 0장이라고 하지 않고, 다시 확인할 수 있다', () => {
    for (const live of [false, true])
      for (const answer of [undefined, { photosMore: true }, { unreadable: true }]) {
        const text = shown(answer, { live });
        expect(text).not.toMatch(/\d+장|사진이 없습니다/);
        expect(text).toContain('폴더 다시 확인');
      }
    expect(shown({ unreadable: true })).toContain('열 수 없어');
    expect(shown(undefined, { counting: true })).not.toMatch(/\d+장|다시 확인/);
    expect(shown({ photos: 0 })).toContain('검사할 사진이 없습니다');
  });

  it('한 번에 검사할 수 없는 것을 센 폴더만 막고, 다 세지 못한 수로는 막지 않는다', () => {
    const over = { photos: 5000, photosMore: true, tooMany: true };
    const text = shown(over);
    expect(text).toContain('사진이 5,000장보다 많아 한 번에 검사할 수 없습니다.');
    expect(text).toContain('폴더 다시 확인');
    expect(text).not.toContain('5,000장 이상이 있습니다');
    // 시간 안에 센 것이 마침 5,000장이다. 이전 서버의 답에는 tooMany가 없다
    for (const answer of [{ photos: 5000, photosMore: true }, { photosMore: true }, undefined])
      expect(shown(answer)).not.toContain('검사할 수 없습니다');
    // 실시간 검사는 장수를 제한하지 않는다
    expect(shown(over, { live: true })).toContain(
      '이미 사진 5,000장 이상이 있습니다. 시작하면 이 사진들도 검사합니다.',
    );
    expect(shown({ unreadable: true }, { live: true })).toContain('열 수 없어');
    // 응답하지 않는 폴더는 권한이 없는 폴더와 다르다
    for (const live of [false, true])
      expect(shown({ unreadable: true, photosMore: true }, { live })).toContain(
        '이 폴더가 응답하지 않아 검사를 시작할 수 없습니다.',
      );
  });

  it('긴 경로를 나누어도 글자가 빠지지 않고, 전체 경로를 제목으로 둔다', () => {
    const decomposed = '/data/1라인/' + '입고 사진 '.repeat(8).normalize('NFD');
    for (const path of ['/a', '/data/공유/' + '긴 이름 '.repeat(30) + '끝', decomposed]) {
      expect(shown({ photos: 1 }, { path })).toContain(path);
      const html = renderToStaticMarkup(
        <InputFolderPath
          folder={{
            chosen: true,
            path,
            counting: true,
            answer: undefined,
            refused: null,
            live: false,
            hold: true,
            recheck: () => undefined,
          }}
        />,
      );
      expect(html).toContain(`title="${path}"`);
      expect(html).not.toMatch(/<\/span>[\u1160-\u11ff]/);
    }
  });

  it('실시간 검사는 이미 있는 사진도 검사한다고 시작 전에 말한다', () => {
    expect(shown({ photos: 12 }, { live: true })).toContain(
      '이 폴더에 이미 사진 12장이 있습니다. 시작하면 이 사진들도 검사합니다.',
    );
    expect(shown({ photos: 5000, photosMore: true }, { live: true })).toContain(
      '이미 사진 5,000장 이상이 있습니다.',
    );
    expect(shown({ photos: 12 }, { live: true, marker: true })).toContain(
      '이 가운데 완료 표시가 있는 사진도 검사합니다.',
    );
    expect(shown({ photos: 0 }, { live: true })).toContain('아직 사진이 없습니다');
  });
});
