import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { pages } from '../../messages.help';

const INDEX = readFileSync(
  resolve(import.meta.dirname, '../../../../docs/manual/README.md'),
  'utf8',
);

it('품질 안내의 이름표 길이와 중복·빈 기록 처리는 가져오기 화면의 기준을 따른다', () => {
  const guide = readFileSync(
    resolve(import.meta.dirname, '../../../../docs/manual/quality.md'),
    'utf8',
  )
    .split('### 기존 이름표 가져오기')[1]
    ?.split('\n#')[0];
  expect(guide).toContain('1~100자');
  expect(guide).toContain('기존 사진에 이름표만 추가');
  expect(guide).toContain('별도 확인란');
  expect(guide).toContain('중복 사진은 기본적으로 건너뜁니다.');
});

describe('설명서 첫 쪽', () => {
  it('목차의 쪽을 한 번씩, 화면의 목차와 같은 순서로 안내한다', () => {
    const linked = [...INDEX.matchAll(/^\d+\. \[[^\]]+\]\(([a-z-]+)\.md\)/gm)].map((m) => m[1]);
    expect(linked).toEqual(pages.map((p) => p.slug));
  });

  it('번호가 1부터 차례로 이어지고 같은 문단을 되풀이하지 않는다', () => {
    const numbers = [...INDEX.matchAll(/^(\d+)\. \[/gm)].map((m) => Number(m[1]));
    expect(numbers).toEqual(numbers.map((_, i) => i + 1));
    const paragraphs = INDEX.split(/\n{2,}/)
      .flatMap((block) => block.split('\n'))
      .filter((line) => line.trim());
    expect(new Set(paragraphs).size).toBe(paragraphs.length);
  });

  it('고객에게 개발용 낱말을 보이지 않는다', () => {
    expect(INDEX).not.toMatch(/가짜 어댑터/);
  });
});
