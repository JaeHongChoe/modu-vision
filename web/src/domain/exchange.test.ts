import { expect, it } from 'vitest';
import {
  chooseKind,
  folderOptions,
  invalidTarget,
  kindChoice,
  labelFormatHint,
  labelUploadLimits,
  mappingOf,
  mergedGroups,
  reservedMaskName,
  rowsFromPreview,
  sameOptions,
  shortLabel,
  visibleSpelling,
} from './exchange';

it('같게 보이는 철자는 빈 칸에서 시작하고, 정한 이름은 그대로여도 보낸다', () => {
  const rows = rowsFromPreview({
    labelsPerClass: {},
    sourceLabelsPerClass: { 긁힘: 1, '긁힘 ': 1, Scratch: 1, 찍힘: 2 },
    classCollisions: { 긁힘: '긁힘 ', '긁힘 ': '긁힘', Scratch: 'Scratch' },
  });
  expect(rows['긁힘']).toEqual({ skip: false, target: '', lookalike: true });
  expect(rows['긁힘 ']).toEqual({ skip: false, target: '', lookalike: true });
  expect(rows['Scratch']).toEqual({ skip: false, target: 'Scratch' });
  // 정하기 전에는 보내지 않고, 오류로도 보지 않는다 (가져오기 단추만 막힌다)
  expect(mappingOf(rows)).toEqual({});
  expect(invalidTarget(rows['긁힘']!)).toBe(false);
  rows['긁힘'] = { ...rows['긁힘']!, target: '긁힘' };
  rows['긁힘 '] = { ...rows['긁힘 ']!, target: '긁힘' };
  expect({ ...mappingOf(rows) }).toEqual({ 긁힘: '긁힘', '긁힘 ': '긁힘' });
  // 앞뒤 공백만 다른 기본값은 매핑으로 보내지 않는다 (서버가 같은 이름으로 정리한다)
  expect({ ...mappingOf({ '흠 ': { skip: false, target: '흠 ' } }) }).toEqual({});
  expect({ ...mappingOf({ '흠 ': { skip: false, target: '얼룩' } }) }).toEqual({ '흠 ': '얼룩' });
});

it('프로젝트에 없는 이름은 사람이 정하기 전에는 보내지 않고, 새 종류로 정하면 같은 이름이어도 보낸다', () => {
  const rows = rowsFromPreview({
    labelsPerClass: {},
    sourceLabelsPerClass: { 긁힘: 1, scratch: 2, '이물 검정': 3 },
    newLabels: ['scratch', '이물 검정'],
  });
  const kinds = ['긁힘', '찍힘'];
  expect(rows['긁힘']).toEqual({ skip: false, target: '긁힘' });
  expect(Object.values(rows).map((row) => kindChoice(row, kinds))).toEqual(['same:긁힘', '', '']);
  expect(mappingOf(rows)).toEqual({});
  expect(mergedGroups(rows)).toEqual({});
  expect(Object.values(rows).some(invalidTarget)).toBe(false);
  rows['scratch'] = chooseKind(rows['scratch']!, 'scratch', 'same:긁힘');
  rows['이물 검정'] = chooseKind(rows['이물 검정']!, '이물 검정', 'new');
  expect({ ...mappingOf(rows) }).toEqual({ scratch: '긁힘', '이물 검정': '이물 검정' });
  expect(kindChoice(rows['이물 검정']!, kinds)).toBe('new');
  // 새 종류의 이름은 비워 둘 수 없고, 선택을 되돌리면 다시 정하지 않은 상태다
  expect(invalidTarget({ ...rows['이물 검정']!, target: ' ' })).toBe(true);
  rows['scratch'] = chooseKind(rows['scratch']!, 'scratch', '');
  expect({ ...mappingOf(rows) }).toEqual({ '이물 검정': '이물 검정' });
});

it('기존 이름표를 바꾸는 선택과 읽을 수 없는 파일을 빼는 선택을 바꾸면 다시 미리보기를 한다', () => {
  const before = { format: 'yolo' as const, reviewed: true, mapping: {} };
  for (const key of ['replaceExisting', 'replaceConfirmed', 'leaveOutFaulty']) {
    expect(sameOptions(before, { ...before, [key]: false })).toBe(true);
    expect(sameOptions(before, { ...before, [key]: true })).toBe(false);
  }
});

it('분류의 등록 폴더는 하위 폴더가 있는 폴더가 먼저 오고, 없는 폴더는 표시해 뒤에 둔다', () => {
  const names = ['가 사진만', '나 종류별', '다 못 읽음', '라 새 폴더'];
  const known = [
    { name: '가 사진만', subfolders: 0, photos: true },
    { name: '나 종류별', subfolders: 3 },
    { name: '다 못 읽음', subfolders: null },
  ];
  expect(folderOptions(names, known)).toEqual([
    { name: '나 종류별', text: '나 종류별 (하위 폴더 3개)' },
    { name: '라 새 폴더', text: '라 새 폴더' },
    { name: '가 사진만', text: '가 사진만 (하위 폴더 없음)' },
    { name: '다 못 읽음', text: '다 못 읽음 (지금 읽을 수 없음)' },
  ]);
  // 분류가 아니거나 서버가 알려 주지 않으면 이름과 차례를 그대로 둔다
  expect(folderOptions(names, undefined).map((f) => f.text)).toEqual(names);
});

it('이름표의 빈칸은 가운데점으로 보인다', () => {
  expect(visibleSpelling('긁힘 ')).toBe('긁힘·');
  expect(visibleSpelling('\u3000긁힘')).toBe('·긁힘');
  expect(visibleSpelling('긁힘')).toBe('긁힘');
});

it('영역 분할에서 엔진의 배경 이름만 비워 둔다', () => {
  expect(reservedMaskName('segmentation', ' background ')).toBe(true);
  for (const name of ['배경', 'Background', 'background/점']) {
    expect(reservedMaskName('segmentation', name)).toBe(false);
  }
  expect(reservedMaskName('goodbad', 'background')).toBe(false);
  expect(reservedMaskName('kinds', 'background')).toBe(false);
  expect(reservedMaskName('location', 'background')).toBe(false);
});

it('이름표를 보내기 전 파일별·전체 크기와 개수의 한계를 구별한다', () => {
  const file = (size: number) =>
    Object.defineProperty(new File([], '상자.json'), 'size', { value: size });
  const hidden = Object.defineProperty(file(1024 ** 3), 'webkitRelativePath', {
    value: '자료/.저장/상자.json',
  });
  const image = new File(['a'], '사진.bmp');
  expect(labelUploadLimits([hidden, image])).toMatchObject({
    bytes: 1,
    hidden: 1,
    hasPhoto: true,
    blocked: false,
  });
  expect(labelUploadLimits([hidden])).toMatchObject({ hidden: 1, hasPhoto: false, blocked: true });
  const mib = 1024 ** 2;
  const files = Array.from({ length: 5 }, () => file(50 * mib));
  expect(labelUploadLimits(files)).toMatchObject({ bytes: 250 * mib, blocked: false });
  expect(labelUploadLimits([...files, file(6 * mib)])).toMatchObject({
    tooLarge: true,
    blocked: true,
    oversized: [],
  });
  expect(labelUploadLimits([file(50 * mib + 1)])).toMatchObject({
    oversized: ['상자.json'],
    tooLarge: false,
    blocked: true,
  });
  expect(labelUploadLimits(Array(5000).fill(file(1))).blocked).toBe(false);
  expect(labelUploadLimits(Array(5001).fill(file(1)))).toMatchObject({
    tooMany: true,
    blocked: true,
  });
});

it('기본 객체 속성과 같은 이름도 미리보기, 합치기, 건너뛰기와 전송에서 원래 이름표로 취급한다', () => {
  const names = ['constructor', 'toString', '__proto__', '코팅/흠집'];
  const rows = rowsFromPreview({
    labelsPerClass: Object.fromEntries(names.map((name) => [name, 1])),
  });
  expect(Object.values(rows).map((r) => r.target)).toEqual(names);
  expect(mappingOf(rows)).toEqual({});
  expect(mergedGroups(rows)).toEqual({});
  rows['__proto__'] = { skip: true, target: '' };
  rows['코팅/흠집'] = { skip: false, target: 'constructor' };
  expect(mergedGroups(rows)).toEqual({ constructor: ['constructor', '코팅/흠집'] });
  const mapping = JSON.parse(JSON.stringify(mappingOf(rows)));
  expect(Object.entries(mapping)).toEqual([
    ['__proto__', null],
    ['코팅/흠집', 'constructor'],
  ]);
});

it('불량 없음 확인을 바꾸면 이전 미리보기를 적용하지 않는다', () => {
  const before = { format: 'coco' as const, reviewed: true, mapping: {} };
  expect(sameOptions(before, { ...before, reviewEmpty: false })).toBe(true);
  expect(sameOptions(before, { ...before, reviewEmpty: true })).toBe(false);
});

it('중복을 제외해도 원래 이름을 정리할 수 있고 처리 방식을 바꾸면 다시 확인한다', () => {
  const rows = rowsFromPreview({ labelsPerClass: {}, sourceLabelsPerClass: { 흠집: 2 } });
  expect(rows['흠집']?.target).toBe('흠집');
  const options = {
    format: 'coco' as const,
    reviewed: false,
    mapping: {},
    duplicatePolicy: 'skip' as const,
  };
  expect(sameOptions(options, { ...options, expectedNormalLabel: '양품' })).toBe(false);
  expect(sameOptions(options, { ...options, duplicatePolicy: 'add' })).toBe(false);
  expect(sameOptions(options, { ...options, duplicatePolicy: 'attach' })).toBe(false);
});

it('새 이름은 빈 칸이나 제어 문자를 허용하지 않고 앞뒤 공백을 뺀 문자 수로 길이를 검사한다', () => {
  const invalid = (target: string) => invalidTarget({ target, skip: false });
  expect(invalid('  ')).toBe(true);
  expect(invalid('금속\u0000외관')).toBe(true);
  expect(invalid(' 흠집 / 표면 + # ')).toBe(false);
  expect(invalid('   ' + '𠮷'.repeat(100) + '  ')).toBe(false);
  expect(invalid('𠮷'.repeat(101))).toBe(true);
  expect(invalidTarget({ target: '', skip: true })).toBe(false);
});

it('검출·분할 폴더에 이름표가 있으면 형식을 제안하고 일반 사진·메모·숨김 파일은 그대로 둔다', () => {
  const files = (...names: string[]) => names.map((name) => new File([''], name));
  const paired = files('a.JPG', 'a.JsOn');
  expect(labelFormatHint('location', paired)).toBe('labelme');
  expect(labelFormatHint('segmentation', paired)).toBe('labelme');
  expect(labelFormatHint('segmentation', files('a.png', 'annotations.json'))).toBe('coco');
  expect(labelFormatHint('location', files('a.tif', 'a.xml'))).toBe('voc');
  expect(labelFormatHint('location', files('a.jpg', 'a.txt', 'data.yaml'))).toBe('yolo');
  expect(labelFormatHint('segmentation', files('a.tiff', '안내.txt', '.hidden.json'))).toBeNull();
  expect(labelFormatHint('goodbad', paired)).toBeNull();
  expect(labelFormatHint('anomaly', paired)).toBeNull();
});

it('열일곱 글자까지는 이름을 다 보이고, 더 긴 이름은 뒤쪽도 남긴다', () => {
  expect(shortLabel('보호판 표면에 남은 푸른 얼룩', [])).toBe('보호판 표면에 남은 푸른 얼룩');
  expect(shortLabel('가'.repeat(17), [])).toBe('가'.repeat(17));
  expect(shortLabel('보호판 왼쪽 표면에 남은 푸른 얼룩', [])).toBe('보호판 왼쪽 표…푸른 얼룩');
});
