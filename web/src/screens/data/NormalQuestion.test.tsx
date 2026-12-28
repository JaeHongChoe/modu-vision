import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { board as M } from '../../messages';
import { NormalQuestion } from './NormalQuestion';

const ask = (names: Record<string, number>, error?: string) =>
  renderToStaticMarkup(
    <NormalQuestion
      labels={Object.entries(names).map(([name, count]) => ({
        id: `l:${name}`,
        name,
        photoIds: [],
        count,
      }))}
      disabled={false}
      error={error}
      onAnswer={() => undefined}
    />,
  );

describe('양품 이름표 질문', () => {
  it('양품처럼 보이는 이름은 제안만 하고, 이름표마다 사진 수를 보인다', () => {
    const html = ask({ 불량: 7, 양품: 12 });
    expect(html).not.toContain('종류만 분류');
    expect(html).toContain('이름으로 보아 ‘양품’을 제안합니다.');
    expect(html).toMatch(/<button[^>]*class="btn primary"[^>]*>양품 · 12장<\/button>/);
    expect(html).toMatch(/<button[^>]*class="btn"[^>]*>불량 · 7장<\/button>/);
  });
  it('알아볼 이름이 없거나 둘 이상이면 제안하지 않는다', () => {
    const cases: Record<string, number>[] = [
      { 원형: 5, 긁힘: 5 },
      { 양품: 5, OK: 5, 긁힘: 5 },
    ];
    for (const names of cases) {
      const html = ask(names);
      expect(html).not.toContain('제안합니다');
      expect(html).not.toContain('primary');
    }
  });
  it('이름표가 많으면 제안한 이름을 골라 두고 단추로 확인받는다', () => {
    const html = ask({ a: 1, b: 2, c: 3, d: 4, 정상: 5 });
    expect(html).toMatch(/<option value="정상" selected="">정상 · 5장<\/option>/);
    expect(html).toContain('양품으로 지정');
  });
  it('저장하지 못한 답은 이유와 함께 다시 묻는다', () => {
    const html = ask({ 원형: 5, 긁힘: 5 }, M.normalAskChanged);
    expect(html).toMatch(/<span role="alert">그사이 이름표나 설정이 바뀌어 저장하지 않았습니다\./);
    // 단추 묶음의 이름은 이유가 아니라 질문으로 시작한다
    expect(html).toContain('<span id="normal-question"><b>어느 이름표가 양품입니까?');
  });
});
