import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it, vi } from 'vitest';
import { ApiProvider } from '../../api/context';
import type { Api, Decision } from '../../api';
import { RecordedPhoto } from './DecisionsPanel';

it('같은 파일 이름이라도 결정 번호가 가리키는 검사 사진을 엽니다', () => {
  const inspectionImageUrl = vi.fn(() => '/photo?size=2560');
  const show = (source: string) =>
    renderToStaticMarkup(
      <ApiProvider api={{ inspectionImageUrl } as unknown as Api}>
        <RecordedPhoto d={{ source, project: 'p', decisionId: 'a345-29' } as Decision} />
      </ApiProvider>,
    );
  expect(show('run')).toContain('검사 사진 보기');
  expect(inspectionImageUrl).toHaveBeenCalledWith('p', 'a345', 29, false, 2560);
  expect(show('api')).toBe('');
});
