import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, it } from 'vitest';

it('샘플 평가 조건과 결과가 나쁠 때의 확인 순서를 설명한다', () => {
  const text = readFileSync(join(__dirname, '../../../../docs/manual/quick-start.md'), 'utf8');
  expect(text).toMatch(/승인된 사전 학습 파일을 사용해.*없는 설치 환경.*오분류 3 \/ 3장/);
  expect(text.split('### 결과가 나쁘면')[1]?.split('## 5.')[0]).toMatch(
    /승인된 사전 학습 파일.*꼼꼼하게.*사진을.*추가.*이름표를 고친/s,
  );
});
