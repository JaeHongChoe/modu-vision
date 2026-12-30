import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { RecordedVerdict } from './RecordedVerdict';

const held = { recordedVerdict: 'OK', handoutStop: { message: '검사 영역이 바뀌었습니다.' } };

describe('지금은 재검인 합격의 당시 판정', () => {
  it('당시 판정과 재검이 된 이유를 함께 적는다', () => {
    const html = renderToStaticMarkup(<RecordedVerdict row={held} />);
    expect(html).toContain('당시 판정: 합격');
    expect(html).toContain('검사 영역이 바뀌었습니다.');
  });
  it('이유를 이미 적은 자리에서는 당시 판정만 적는다', () => {
    const html = renderToStaticMarkup(
      <RecordedVerdict row={{ ...held, recordedVerdict: '합격' }} reason={false} />,
    );
    expect(html).toContain('당시 판정: 합격');
    expect(html).not.toContain('검사 영역');
  });
  it('당시 판정이 없으면 아무것도 표시하지 않는다', () => {
    expect(renderToStaticMarkup(<RecordedVerdict row={{ recordedVerdict: null }} />)).toBe('');
    expect(renderToStaticMarkup(<RecordedVerdict row={{}} />)).toBe('');
  });
});
