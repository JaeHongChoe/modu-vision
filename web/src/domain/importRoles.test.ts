import { describe, expect, it } from 'vitest';
import { anomalyFolderRoles, classificationFolderReview, labelFolderReview } from './importRoles';
import { pinPath, planUpload } from './uploadPlan';

const file = (path: string) => {
  const f = new File(['x'], path.split('/').pop()!);
  Object.defineProperty(f, 'webkitRelativePath', { value: path });
  return f;
};

describe('일반 분류에서 여러 단계의 폴더 가져오기', () => {
  it('이름표가 다른 하위 사진만 비워 두며 일부 사진을 다시 보내도 유지한다', () => {
    const conflict = '양품/불량/b.png'.normalize('NFD');
    const files = ['양품/a.png', conflict, '양품/촬영/c.png', '양품/NG/안내.txt'].map(file);
    const review = classificationFolderReview(files, [], null);
    expect(review).toEqual({ photos: 3, conflicts: [conflict] });
    const { batches } = planUpload(files, {
      unlabeledPaths: new Set(review!.conflicts),
      batchFiles: 1,
    });
    expect(batches.flat().map((p) => p.path)).toEqual(['양품/a.png', 'b.png', '양품/c.png']);
    const pinned = pinPath(batches[1]![0]!);
    expect(files[1]!.webkitRelativePath).toBe(conflict);
    expect(pinned.size).toBe(files[1]!.size);
    expect(pinned.lastModified).toBe(files[1]!.lastModified);
    const retry = planUpload([pinned]);
    expect(retry.batches[0]![0]!.path).toBe('b.png');
  });
  it('같은 이름표·단순 촬영 폴더와 서로 다른 기존 이름표·정상 기준을 구분한다', () => {
    expect(
      classificationFolderReview(['입고/OK/a.png', '입고/NG/b.png'].map(file), [], null),
    ).toBeNull();
    const conflict = '입고/원형/각형/사진.png';
    expect(classificationFolderReview([file(conflict)], ['원형', '각형'], null)?.conflicts).toEqual(
      [conflict],
    );
    for (const path of ['입고/통과/NG/b.png', '입고/정상/결함/b.png', '입고/정상/Fail/b.png']) {
      expect(classificationFolderReview([file(path)], ['통과'], '통과')?.conflicts).toEqual([path]);
      expect(classificationFolderReview([file(path)], [], null)?.conflicts).toEqual([path]);
    }
  });
});

describe('분류에서 한 이름표로 폴더 추가', () => {
  const check = (...paths: string[]) =>
    labelFolderReview(paths.map(file), '양품', ['양품', '불량'], '양품');
  it('같은 이름표 하나만 있으면 다시 확인하지 않는다', () => {
    expect(check('양품/a.png', '불량/안내.txt')).toBeNull();
    expect(check('a.png')).toBeNull();
    expect(check('촬영/a.png')?.photos).toBe(1);
  });
  it('이미 있는 이름표별로 정확히 나눌 때만 나누기를 제안한다', () => {
    expect(check('촬영/양품/a.png', '촬영/불량/b.png', '촬영/불량/c.png')).toEqual({
      target: '양품',
      photos: 3,
      conflicts: ['촬영/불량/b.png', '촬영/불량/c.png'],
      split: [
        ['양품', 1],
        ['불량', 2],
      ],
    });
    expect(check('촬영/양품/a.png', '촬영/불량/b.png', '촬영/미분류/c.png')?.split).toBeNull();
    expect(check('양품/불량/a.png')).toMatchObject({ conflicts: ['양품/불량/a.png'], split: null });
    expect(check('촬영/ng/a.png')).toMatchObject({ conflicts: ['촬영/ng/a.png'], split: null });
    const beforeNormal = '촬영/NG /a.png';
    expect(labelFolderReview([file(beforeNormal)], '양품', ['양품'], null)?.conflicts).toEqual([
      beforeNormal,
    ]);
  });
  it('종류 분류의 사용자 이름과 대소문자, 한글 표기를 대조한다', () => {
    const path = '모음/RiNG/a.tiff';
    expect(labelFolderReview([file(path)], '판', ['판', 'ring'], null)?.conflicts).toEqual([path]);
    expect(labelFolderReview([file('판/a.jpg'.normalize('NFD'))], '판', ['판'], null)).toBeNull();
  });
});

describe('이상 영역 가져오기에서 폴더가 정하는 양품·불량', () => {
  it('한 최상위 폴더 아래의 good·defect(대소문자 무시)를 서버와 같이 나눈다', () => {
    const files = [
      'candle/good/a.png',
      'candle/Good/b.png',
      'candle/defect/c.jpg',
      'candle/readme.txt',
    ];
    expect(anomalyFolderRoles(files.map(file))).toEqual({ good: 2, defect: 1, other: 0 });
  });
  it('OK·NG도 양품·불량이고, 그 밖의 폴더와 폴더 밖 사진은 이름표 없이 들어온다', () => {
    const files = ['OK/a.png', 'NG/b.png', '미분류/c.png', 'd.png'];
    expect(anomalyFolderRoles(files.map(file))).toEqual({ good: 1, defect: 1, other: 2 });
  });
  it('한글 양품·불량 폴더는 자모가 분리된 이름이어도 같고 다른 이름은 그대로 둔다', () => {
    const files = [
      '양품/c.png',
      '불량/d.png',
      '양품/a.png'.normalize('NFD'),
      '불량/b.png'.normalize('NFD'),
      'constructor/x.png',
      '불량의심/y.png',
    ];
    expect(anomalyFolderRoles(files.map(file))).toEqual({ good: 2, defect: 2, other: 2 });
  });
  it('보낼 수 없는 큰 사진을 먼저 빼고 실제 전송 경로대로 알아본다', () => {
    const large = file('사진/큰파일.png');
    Object.defineProperty(large, 'size', { value: 60 * 1024 * 1024 });
    expect(anomalyFolderRoles([large, file('사진/불량/작은파일.png')])).toEqual({
      good: 0,
      defect: 1,
      other: 0,
    });
  });
  it('폴더 없이 고른 사진은 모두 이름표 없이 들어온다', () => {
    expect(anomalyFolderRoles([file('a.png'), file('b.png')])).toEqual({
      good: 0,
      defect: 0,
      other: 2,
    });
  });
});

it('상위 폴더의 사진 때문에 하위 폴더의 불량 표시가 사라지지 않는다', () => {
  const paths = [
    '입력/a.jpg',
    '입력/양품/b.jpg',
    '입력/공정/Ng/c.jpg',
    '입력/good/불량/d.jpg'.normalize('NFD'),
    '입력/NG/OK/e.png',
  ];
  expect(anomalyFolderRoles(paths.map(file))).toEqual({
    good: 1,
    defect: 1,
    other: 3,
    conflicts: paths.slice(3),
  });
});
