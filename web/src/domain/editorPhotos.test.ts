import { expect, it } from 'vitest';
import { detectionStripLabel, firstEditorPhoto, nextEditorPhoto } from './editorPhotos';

it('중복 사진은 확인 상태와 박스 수를 함께 읽는다', () => {
  const copy = { file: 'part-2.png', duplicateOf: 'first' };
  expect(detectionStripLabel(copy, true, 3)).toBe('part-2.png, 박스 3개, 확인됨, 중복 의심');
  expect(detectionStripLabel(copy, false, 2)).toBe('part-2.png, 박스 2개, 확인 전, 중복 의심');
});

const photos = [
  { id: 'depth', inputIssue: 'unsupported_depth' },
  { id: 'ordinary' },
  { id: 'pages', inputIssue: 'multiple_frames' },
  { id: 'checked' },
  { id: 'last' },
  { id: 'other', inputIssue: 'multiple_frames' },
] as const;
const reviewed = (id: string) => id === 'checked';

it('박스와 마스크의 첫 사진과 저장 직후 자동 이동은 형식 오류를 건너뛴다', () => {
  expect(firstEditorPhoto(photos, reviewed)).toBe('ordinary');
  expect(firstEditorPhoto(photos, () => true)).toBe('ordinary');
  expect(nextEditorPhoto(photos, 1)).toBe('checked');
  expect(nextEditorPhoto(photos, 1, reviewed)).toBe('last');
  expect(nextEditorPhoto(photos, 4)).toBeUndefined();
  expect(nextEditorPhoto([...photos].reverse(), 1, reviewed)).toBe('ordinary');
});

it('편집할 수 있는 사진이 없으면 첫 오류와 조치 방법을 볼 수 있다', () => {
  expect(firstEditorPhoto([photos[0], photos[2]], reviewed)).toBe('depth');
  expect(firstEditorPhoto([], reviewed)).toBeUndefined();
  expect(nextEditorPhoto([photos[0], photos[2]], 0, reviewed)).toBeUndefined();
});
