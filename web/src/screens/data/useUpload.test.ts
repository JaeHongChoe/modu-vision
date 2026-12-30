import { planUpload } from '../../domain/uploadPlan';
import { changeOfDrop, sameTarget } from './uploadTarget';
import { expect, it } from 'vitest';
import { sameDrop } from './useUpload';

it('다시 놓은 사진은 순서와 무관하게 이름과 크기, 수정 시각과 개수가 모두 같아야 한다', () => {
  const file = (name: string, size = 1, lastModified = 2) => ({ name, size, lastModified }) as File;
  const first = [file('가'), file('나'), file('가')];
  expect(sameDrop(first, [file('나'), file('가'), file('가')])).toBe(true);
  expect(sameDrop(first, [file('나'), file('가'), file('나')])).toBe(false);
  expect(sameDrop(first, [file('나'), file('가'), file('가', 2)])).toBe(false);
  expect(sameDrop(first, [file('나'), file('가'), file('가', 1, 3)])).toBe(false);
});

it('이름과 크기, 수정 시각이 같아도 양품 폴더와 불량 폴더의 사진은 다른 전송이다', () => {
  const drop = (folder: string) => {
    const file = new File(['photo'], 'a.png', { lastModified: 1 });
    Object.defineProperty(file, 'webkitRelativePath', { value: folder + '/a.png' });
    return [file];
  };
  const first = drop('양품');
  const next = drop('불량');
  expect(planUpload(first).batches.flat()[0]?.path).toBe('양품/a.png');
  expect(planUpload(next).batches.flat()[0]?.path).toBe('불량/a.png');
  expect(sameDrop(first, next)).toBe(false);
});

it('이름표를 비울 경로의 순서는 무관하지만 경로나 양품 기준, 사진만 가져오기가 달라지면 다시 묻는다', () => {
  const first = { unlabeledPaths: new Set(['a', 'b']), expectedNormalLabel: '양품' };
  expect(sameTarget(first, { ...first, unlabeledPaths: new Set(['b', 'a']) })).toBe(true);
  expect(sameTarget(first, { ...first, unlabeledPaths: new Set(['a', 'c']) })).toBe(false);
  expect(sameTarget(first, { ...first, photosOnly: true })).toBe(false);
  expect(sameTarget(first, { ...first, expectedNormalLabel: '합격' })).toBe(false);
});

it('일부를 이미 받았어도 새 드롭의 상위 폴더를 임의로 벗기지 않는다', () => {
  const files = ['양품/가/a.png', '불량/나/b.png'].map((path) => {
    const file = new File(['photo'], path.split('/').at(-1)!, { lastModified: 1 });
    Object.defineProperty(file, 'webkitRelativePath', { value: path });
    return file;
  });
  const next = changeOfDrop(
    { files, labelId: 'a', labelName: '양품' },
    { files, folderMode: 'labels' },
    ['a.png'],
    1,
  );
  expect(next.photos).toBe(1);
  expect(next.destination).toBe('‘불량’으로');
  expect(next.next.files?.[0]?.webkitRelativePath).toBe('불량/b.png');
});
