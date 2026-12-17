import { describe, expect, it } from 'vitest';
import { isSheetKey, sheetSections } from './ShortcutSheet';
import { shortcuts as M } from '../messages.workscreen';
import { keys as K } from '../messages.editor';
import { assist as A } from '../messages.assist';

describe('단축키 목록', () => {
  it('이 화면, 사진 보기, 공통 순서로 묶는다 (편집기는 스페이스+끌기 이동)', () => {
    const s = sheetSections({ screen: 'boxEditor', rows: [K.photos, K.undo], viewer: 'editor' });
    expect(s.map((x) => x.title)).toEqual(['이 화면 · 박스 편집기', '사진 보기', '모든 작업 화면']);
    expect(s[1]!.rows).toContain(M.viewerPanEditor);
    expect(s[1]!.rows).not.toContain(M.viewerPanView);
  });

  it('사진 보기를 쓰지 않는 화면(사진 판)은 사진 보기 묶음이 없다', () => {
    const s = sheetSections({ screen: 'board', rows: M.board, viewer: null });
    expect(s.map((x) => x.title)).toEqual(['이 화면 · 사진 화면', '모든 작업 화면']);
  });

  it('모든 작업 화면에서 같은 키가 같은 뜻이다: 이전·다음은 [ ], 확대·맞춤은 + − 0', () => {
    const all = [
      ...M.common,
      ...M.viewer,
      ...M.lightbox,
      ...M.reviewBinary(true),
      ...M.reviewSorting('1–9', true),
      K.photos,
    ];
    for (const [key] of all.filter(([, action]) => action.startsWith('이전·다음')))
      expect(key).toContain('[  ]');
    expect(M.viewer.find(([k]) => k === '0')?.[1]).toBe('화면에 맞춤');
  });

  it('크게 보기에서 한 장이면 넘기기를 안내하지 않고 여러 장이면 한 번만 안내한다', () => {
    const actions = (rows: typeof M.lightbox) =>
      sheetSections({ screen: 'lightbox', rows, viewer: 'view' }).flatMap((s) =>
        s.rows.map((row) => row[1]),
      );
    expect(actions([])).not.toContain('이전·다음 사진');
    expect(actions([])).toContain('화면에 맞춤');
    expect(actions(M.lightbox).filter((a) => a === '이전·다음 사진')).toHaveLength(1);
    expect(actions(M.lightbox)).toContain('처음·마지막 사진');
  });

  it('한 장씩 확인과 두 사람 확인에서 표시할 영역이 있는 사진에만 O를 안내한다', () => {
    for (const rows of [M.reviewBinary, M.reviewSecond]) {
      expect(rows(false).map(([k]) => k)).not.toContain('O');
      expect(rows(true).map(([k]) => k)).toContain('O');
    }
  });

  it('종류 분류에서는 남은 종류 단추와 표시할 영역에 맞춰 키를 안내한다', () => {
    expect(M.reviewSorting('1–2', false).map(([k]) => k)).toContain('1–2');
    expect(M.reviewSorting(null, false).map(([k]) => k)).not.toContain('O');
    expect(M.reviewSorting(null, true).map(([k]) => k)).toContain('O');
    expect(M.reviewSorting(null, true).some(([, label]) => label === '종류로 확정')).toBe(false);
  });

  it('한 키는 한 번만 적는다: 사진 보기와 공통 묶음에 있는 키는 화면 묶음에서 뺀다', () => {
    const s = sheetSections({
      screen: 'maskEditor',
      rows: [K.photos, K.undo, K.escape, K.maskTools],
      viewer: 'editor',
    });
    expect(s[0]!.rows).toEqual([K.undo, K.maskTools]);
    const keys = s.flatMap((x) => x.rows.map(([key]) => key.replace(/\s+/g, '')));
    expect(new Set(keys).size).toBe(keys.length);
    // 화면 묶음에 남는 키가 없으면 그 묶음은 없다
    const none = sheetSections({ screen: 'region', rows: [K.escape], viewer: null });
    expect(none.map((x) => x.title)).toEqual(['모든 작업 화면']);
  });

  it('보조 도구의 키도 공통 키(Esc)를 다시 적지 않는다', () => {
    const rows = Object.values(A.keys).map((row) => [...row] as [string, string]);
    const s = sheetSections({ screen: 'assistEditor', rows, viewer: 'editor' });
    const keys = s.flatMap((x) => x.rows.flatMap(([key]) => key.split(' / ')));
    expect(keys.filter((key) => key.trim() === 'Esc')).toHaveLength(1);
    expect(s[0]!.rows).toHaveLength(rows.length);
  });

  it('? 키만 목록을 연다 (조합키는 브라우저에 맡긴다)', () => {
    const k = (key: string, mod = false) => ({ key, ctrlKey: mod, metaKey: false, altKey: false });
    expect(isSheetKey(k('?'))).toBe(true);
    expect(isSheetKey(k('/'))).toBe(false);
    expect(isSheetKey(k('?', true))).toBe(false);
  });
});
