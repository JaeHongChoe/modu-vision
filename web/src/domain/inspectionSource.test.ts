import { describe, expect, it } from 'vitest';
import { inspectionSource } from './inspectionSource';

const photo = (path: string, size = 5) =>
  ({
    webkitRelativePath: path.includes('/') ? path : '',
    name: path.split('/').at(-1),
    size,
  }) as File;

describe('폴더 검사 시작 전의 선택', () => {
  it('폴더와 개별 파일을 구별하고 지원하지 않는 파일도 센다', () => {
    const result = inspectionSource([
      photo('오전/기록.txt'),
      photo('오전/한 장.JPG'),
      photo('오전/가/둘.png'),
      photo('오후/한 장.tif'),
    ]);
    expect(result).toMatchObject({ source: '오전', directory: true, others: 1, skipped: 1 });
    expect(result.images).toHaveLength(3);
    expect(inspectionSource([photo('한 장.jpg')])).toMatchObject({
      source: '한 장.jpg',
      directory: false,
      others: 0,
      skipped: 0,
    });
    expect(inspectionSource([photo('파일.json')]).images).toEqual([]);
  });

  it('5,000장과 4 GiB를 포함하고, 하나라도 넘으면 전송 전에 알린다', () => {
    const files = Array.from({ length: 5000 }, (_, i) => photo(`사진-${i}.jpg`));
    expect(inspectionSource(files).tooMany).toBe(false);
    expect(inspectionSource([...files, photo('다음.bmp')]).tooMany).toBe(true);
    const large = Array.from({ length: 128 }, (_, i) => photo(`${i}.png`, 32 * 1024 ** 2));
    expect(inspectionSource(large).tooLarge).toBe(false);
    expect(inspectionSource([...large, photo('더.tiff', 1)]).tooLarge).toBe(true);
  });
});
