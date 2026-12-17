import { describe, expect, it } from 'vitest';
import { headingIds, parseInline, parseMarkdown, plainText, slugify, type Block } from './markdown';

describe('설명서 마크다운 해석', () => {
  it('제목 앵커를 GitHub와 같게 만든다', () => {
    expect(slugify('5. 결정 기록과 웹훅')).toBe('5-결정-기록과-웹훅');
    expect(slugify('6. 백업·복구·업그레이드')).toBe('6-백업복구업그레이드');
    expect(slugify('4. 라인 API 키와 장비 연결')).toBe('4-라인-api-키와-장비-연결');
    expect(slugify('운영 · 현황')).toBe('운영--현황');
    const blocks = parseMarkdown('# 가\n\n## 같은 제목\n\n## 같은 제목\n');
    expect(headingIds(blocks)).toEqual(['가', '같은-제목', '같은-제목-1']);
  });

  it('줄 안의 코드·굵게·링크·그림·주소를 나누고 HTML을 글자로 둔다', () => {
    const nodes = parseInline(
      '`운영` → **굵게 [안](x.md#a)** <b>글자</b> ![그림](images/a.png) <https://example.invalid/p>',
    );
    expect(nodes.map((n) => n.kind)).toEqual([
      'code',
      'text',
      'strong',
      'text',
      'image',
      'text',
      'link',
    ]);
    expect(plainText(nodes)).toContain('<b>글자</b>');
    const strong = nodes[2] as Extract<(typeof nodes)[number], { kind: 'strong' }>;
    expect(strong.children[1]).toMatchObject({ kind: 'link', href: 'x.md#a' });
  });

  it('링크 글자 안의 대괄호와 코드 안의 괄호를 허용한다', () => {
    const [link] = parseInline('[`관리` [자세히]](administrator.md#5-결정-기록과-웹훅)');
    expect(link).toMatchObject({ kind: 'link', href: 'administrator.md#5-결정-기록과-웹훅' });
  });

  it('번호 목록 안의 들여쓴 목록과 코드 블록, 빈 줄로 나뉜 항목을 한 목록으로 읽는다', () => {
    const blocks = parseMarkdown(
      [
        '1. 첫째',
        '   - 안쪽 하나',
        '   - 안쪽 둘',
        '2. 둘째 문장이',
        '이어집니다.',
        '',
        '3. 셋째',
        '',
        '   ```bash',
        '   echo 1',
        '   ```',
        '',
        '문단',
      ].join('\n'),
    );
    expect(blocks.map((b) => b.kind)).toEqual(['list', 'paragraph']);
    const list = blocks[0] as Extract<Block, { kind: 'list' }>;
    expect(list.ordered).toBe(true);
    expect(list.items).toHaveLength(3);
    expect(list.items[0]?.map((b) => b.kind)).toEqual(['paragraph', 'list']);
    expect(plainText((list.items[1]?.[0] as Extract<Block, { kind: 'paragraph' }>).children)).toBe(
      '둘째 문장이 이어집니다.',
    );
    expect(list.items[2]?.[1]).toEqual({ kind: 'code', lang: 'bash', text: 'echo 1' });
  });

  it('표의 칸과 정렬, 코드 안의 세로줄을 지킨다', () => {
    const [table] = parseMarkdown('| 가 | 나 |\n| --- | :---: |\n| `a|b` | 2 |\n| 3 |\n');
    expect(table).toMatchObject({ kind: 'table', align: [null, 'center'] });
    const t = table as Extract<Block, { kind: 'table' }>;
    expect(t.rows).toHaveLength(2);
    expect(t.rows[0]?.[0]).toEqual([{ kind: 'code', text: 'a|b' }]);
    expect(t.rows[1]?.[1]).toEqual([]);
  });

  it('가로줄과 인용을 읽는다', () => {
    expect(parseMarkdown('가\n\n---\n\n> 인용\n').map((b) => b.kind)).toEqual([
      'paragraph',
      'rule',
      'quote',
    ]);
  });
});
