import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { HandoutStop } from './HandoutStop';

describe('지금 합격으로 내보내지 않는 이유', () => {
  it('서버가 보낸 이유를 제목과 함께 표시한다', () => {
    const html = renderToStaticMarkup(
      <HandoutStop stop={{ message: '검사 영역이 바뀌었습니다.' }} />,
    );
    expect(html).toContain('지금은 합격으로 내보내지 않습니다.');
    expect(html).toContain('검사 영역이 바뀌었습니다.');
  });
  it('막힘이 없으면 아무것도 표시하지 않는다', () => {
    expect(renderToStaticMarkup(<HandoutStop stop={null} />)).toBe('');
    expect(renderToStaticMarkup(<HandoutStop />)).toBe('');
  });
});
