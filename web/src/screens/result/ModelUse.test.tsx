import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { expect, it } from 'vitest';
import type { RoutingForecast } from '../../api/generated';
import { LaterMisses } from './ModelUse';

it('운영 검사에서 확인한 불량 부품 수는 평가 사진 수와 분리하고 근거로 연결한다', () => {
  function link(confirmed: number, missed: number, deletedReview = false) {
    const forecast = { field: { confirmed, missed, deletedReview } } as RoutingForecast;
    return renderToStaticMarkup(
      <MemoryRouter>
        <LaterMisses projectId="p" forecast={forecast} />
      </MemoryRouter>,
    );
  }
  expect(link(40, 4)).toContain('이후 검사에서 놓쳤을 불량 4개 / 사람이 확정한 불량 부품 40개');
  expect(link(40, 4)).toContain('/p/p/result#pass-evidence');
  expect(link(0, 0)).toBe('');
  expect(link(1, 2)).toBe('');
  expect(link(10, 0, true)).toBe('');
});
