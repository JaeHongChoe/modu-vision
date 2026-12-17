import { describe, expect, it } from 'vitest';
import { fileAtBytes, originalNames, pinPath, planUpload, selectedFolder } from './uploadPlan';

const file = (path: string, size = 10) => {
  const f = new File([new Uint8Array(size)], path.split('/').at(-1) ?? path);
  Object.defineProperty(f, 'webkitRelativePath', { value: path, configurable: true });
  return f;
};

it('모든 파일에 공통인 상위 폴더 이름만 출처로 안내한다', () => {
  expect(selectedFolder([file('작업/하나/a.jpg'), file('작업/둘/b.png')])).toBe('작업');
  expect(selectedFolder([file('작업/a.jpg'), file('작업2/b.png')])).toBeNull();
  expect(selectedFolder([file('이름.jpg')])).toBeNull();
  expect(selectedFolder([])).toBeNull();
});

describe('planUpload', () => {
  it('상위 폴더 하나 아래의 이름표 폴더는 서버와 같이 상위 폴더를 벗기고 `이름표/파일`로 보낸다', () => {
    const p = planUpload([
      file('세라믹/ok/a.jpg'),
      file('세라믹/ng/b.JPG'),
      file('세라믹/memo.txt'),
    ]);
    expect(p.batches.flat().map((f) => f.path)).toEqual(['ok/a.jpg', 'ng/b.JPG']);
    expect(p.skipped).toEqual([{ name: '세라믹/memo.txt', reason: 'not_image' }]);
  });

  it('묶음으로 나눠도 이름표가 바뀌지 않는다 (모든 묶음이 같은 판단을 쓴다)', () => {
    const files = [
      ...Array.from({ length: 30 }, (_, i) => file(`d/ok/${i}.png`)),
      file('d/x.png'), // 두 부분: 드롭 전체로는 상위 폴더를 벗기지 않는다
    ];
    const p = planUpload(files, { batchFiles: 10 });
    expect(p.batches).toHaveLength(4);
    // 드롭 전체 판단: 벗기지 않으므로 첫 폴더 'd'가 이름표, 더 깊은 경로는 파일명만 남는다
    expect(new Set(p.batches.flat().map((f) => f.path.split('/')[0]))).toEqual(new Set(['d']));
  });

  it('숨김 파일, 사진이 아닌 파일, 50 MiB 초과는 보내지 않고 이유를 남긴다', () => {
    const big = file('a/big.png');
    Object.defineProperty(big, 'size', { value: 51 * 1024 * 1024 });
    const p = planUpload([file('a/.DS_Store'), file('a/n.txt'), big, file('a/ok.webp')]);
    expect(p.skipped.map((s) => s.reason)).toEqual(['hidden', 'not_image', 'too_large']);
    expect(p.files).toBe(1);
  });

  it('큰 폴더는 경로와 전송 정보를 포함해 서버 한도에 맞도록 사진과 JSON 짝 사이에서 나눈다', () => {
    const files = Array.from({ length: 48 }, (_, i) => {
      const image = file(`원본/${i}.bmp`);
      Object.defineProperty(image, 'size', { value: 5880054 });
      return [image, file(`원본/${i}.json`)];
    }).flat();
    const plan = planUpload(files, { sidecars: true });
    expect(plan.photos).toBe(48);
    expect(plan.batches).toHaveLength(2);
    expect(plan.batches.flat().map((f) => f.file)).toEqual(files);
    for (const batch of plan.batches) {
      expect(batch.at(-1)?.sidecar).toBe(true);
      expect(batch.reduce((n, f) => n + f.size, 0)).toBeLessThanOrEqual(240 * 1024 ** 2);
    }
  });

  it('파일 수와 크기로 묶음을 나눈다', () => {
    const files = Array.from({ length: 7 }, (_, i) => file(`L/${i}.png`, 100));
    expect(planUpload(files, { batchFiles: 3 }).batches.map((b) => b.length)).toEqual([3, 3, 1]);
    expect(planUpload(files, { batchBytes: 250 }).batches.map((b) => b.length)).toEqual([
      2, 2, 2, 1,
    ]);
  });

  it('이름표를 정해 넣을 때(flat)는 파일명만 보낸다', () => {
    const p = planUpload([file('x/y/a.png')], { flat: true });
    expect(p.batches[0]?.[0]?.path).toBe('a.png');
  });

  it('서버가 거절하는 `:`는 바꾼다', () => {
    expect(planUpload([file('a:b/c:d.png')]).batches[0]?.[0]?.path).toBe('a_b/c_d.png');
  });

  it('실패한 파일을 다시 계획하면 처음과 같은 이름표가 나온다', () => {
    const first = planUpload([file('top/ng/a.png'), file('top/ok/b.png')]);
    const retry = planUpload([pinPath(first.batches[0]![0]!)]);
    expect(retry.batches[0]?.[0]?.path).toBe('ng/a.png');
  });
});

describe('하위 폴더 없는 폴더 하나', () => {
  const lone = [file('사진/a.jpg'), file('사진/b.png'), file('사진/memo.txt')];

  it('판단을 주지 않으면 예전처럼 폴더 이름이 이름표다', () => {
    const p = planUpload(lone);
    expect(p.batches.flat().map((f) => f.path)).toEqual(['사진/a.jpg', '사진/b.png']);
    expect(p.loneFolder).toBeUndefined();
  });

  it('이름표와 이름이 다르면 이름표 없이 보내고 그렇다고 알린다', () => {
    const p = planUpload(lone, { loneFolder: (name) => ['OK', 'NG'].includes(name) });
    expect(p.batches.flat().map((f) => f.path)).toEqual(['a.jpg', 'b.png']);
    expect(p.loneFolder).toEqual({ name: '사진', asLabel: false });
    // 건너뛴 파일은 여전히 넣은 상대경로로 보인다
    expect(p.skipped).toEqual([{ name: '사진/memo.txt', reason: 'not_image' }]);
  });

  it('이름표와 이름이 같으면 그 이름표로 보낸다', () => {
    const p = planUpload([file('NG/a.jpg')], { loneFolder: (name) => name === 'NG' });
    expect(p.batches.flat().map((f) => f.path)).toEqual(['NG/a.jpg']);
    expect(p.loneFolder).toEqual({ name: 'NG', asLabel: true });
  });

  it('하위 폴더가 있는 폴더는 판단하지 않는다', () => {
    const p = planUpload([file('d/OK/a.jpg'), file('d/NG/b.jpg')], { loneFolder: () => false });
    expect(p.batches.flat().map((f) => f.path)).toEqual(['OK/a.jpg', 'NG/b.jpg']);
    expect(p.loneFolder).toBeUndefined();
  });

  it('폴더 없이 고른 사진은 판단하지 않는다', () => {
    const p = planUpload([file('a.jpg')], { loneFolder: () => false });
    expect(p.loneFolder).toBeUndefined();
  });
});

describe('originalNames', () => {
  it('같은 이름 중 뒤쪽 파일만 빠지면 보낸 순서로 처음 경로를 찾는다', () => {
    for (const flat of [false, true]) {
      const p = planUpload([file('d/OK/x.jpg'), file('d/NG/x.jpg')], { flat });
      const batch = p.batches[0]!;
      expect(
        originalNames(batch, [{ name: 'x.jpg', reason: 'unreadable', sourceIndex: 1 }])[0]?.name,
      ).toBe('d/NG/x.jpg');
      // 이전 서버 응답만으로 어느 쪽인지 알 수 없으면 폴더를 추측하지 않는다.
      expect(originalNames(batch, [{ name: 'x.jpg', reason: 'unreadable' }])[0]?.name).toBe(
        'x.jpg',
      );
    }
  });

  it('서버가 건너뛴 파일 이름을 넣은 상대경로로 바꾼다 (같은 이름은 순서대로)', () => {
    const p = planUpload([file('d/OK/x.jpg'), file('d/NG/x.jpg'), file('d/NG/y.jpg')]);
    const batch = p.batches[0] ?? [];
    expect(
      originalNames(batch, [
        { name: 'x.jpg', reason: 'unreadable' },
        { name: 'x.jpg', reason: 'unreadable' },
        { name: 'z.jpg', reason: 'unreadable' },
      ]).map((s) => s.name),
    ).toEqual(['d/OK/x.jpg', 'd/NG/x.jpg', 'z.jpg']);
  });
});

describe('fileAtBytes', () => {
  it('보낸 바이트로 지금 올라가는 파일을 찾는다', () => {
    const b = planUpload([file('a.png', 100), file('b.png', 100), file('c.png', 100)]).batches[0]!;
    expect(fileAtBytes(b, 0)).toBe(0);
    expect(fileAtBytes(b, 150)).toBe(1);
    expect(fileAtBytes(b, 999)).toBe(2);
  });

  describe('LabelMe JSON 짝', () => {
    it('사진과 같은 폴더·같은 이름의 JSON만 함께 보내고, 짝이 없는 JSON은 건너뛴다', () => {
      const p = planUpload(
        [
          file('d/a.png'),
          file('d/a.json'),
          file('d/b.png'),
          file('d/lonely.json'),
          file('d/b.txt'),
        ],
        { flat: true, sidecars: true },
      );
      expect(p.batches.flat().map((f) => f.path)).toEqual(['a.png', 'a.json', 'b.png']);
      expect(p.photos).toBe(2);
      expect(p.files).toBe(3);
      expect(p.skipped.map((s) => s.reason).sort()).toEqual(['not_image', 'unpaired_json']);
    });

    it('묶음은 사진과 JSON 사이에서 나누지 않는다', () => {
      const files = Array.from({ length: 5 }, (_, i) => [
        file(`d/${i}.png`),
        file(`d/${i}.json`),
      ]).flat();
      const p = planUpload(files, { flat: true, sidecars: true, batchFiles: 3 });
      for (const batch of p.batches) {
        const stems = batch.map((f) => f.path.replace(/\.\w+$/, ''));
        for (const stem of new Set(stems)) expect(stems.filter((s) => s === stem)).toHaveLength(2);
      }
      expect(p.batches.flat()).toHaveLength(10);
    });

    it('옵션이 없으면 JSON은 사진이 아닌 파일로 건너뛴다', () => {
      const p = planUpload([file('d/a.png'), file('d/a.json')], { flat: true });
      expect(p.batches.flat().map((f) => f.path)).toEqual(['a.png']);
      expect(p.skipped).toEqual([{ name: 'd/a.json', reason: 'not_image' }]);
    });
  });
});
