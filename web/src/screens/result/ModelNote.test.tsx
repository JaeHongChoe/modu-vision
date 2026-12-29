import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { ApiProvider, type Api, type ModelListItem, type Project } from '../../api';
import { ToastProvider } from '../../components/Toast';
import { ModelNote } from './ModelNote';

const model = (id: string, createdAt: string) =>
  ({ id, displayName: id, model: 'fast', createdAt, metrics: {} }) as unknown as ModelListItem;

/** 접힘 밖과 안의 단추 글자를 순서대로 돌려준다 */
function buttons(
  change: Partial<Project>,
  {
    action = '폴더 검사 시작',
    forbidden = false,
    caution = true,
    items = [model('first', '2026-12-22T00:00:00Z')],
  } = {},
) {
  const project = {
    id: 'p',
    name: '첫날',
    status: 'trained',
    task: 'goodbad',
    normalLabel: '양품',
    latestModelId: items[0]!.id,
    activeModelId: null,
    reached: ['start', 'data', 'train', 'result'],
    access: { role: 'manager', actions: ['read', 'operate'], canDesignate: true },
    ...change,
  } as unknown as Project;
  const client = new QueryClient();
  client.setQueryData(['models', 'p'], { items, activeModelId: project.activeModelId });
  const html = renderToStaticMarkup(
    <MemoryRouter>
      <ApiProvider api={{ capabilities: {}, site: {} } as unknown as Api}>
        <QueryClientProvider client={client}>
          <ToastProvider>
            <ModelNote
              project={project}
              part="actions"
              readiness={{
                lead: '안내',
                caution,
                forbidden,
                action: <button>{action}</button>,
                secondary: null,
              }}
            />
            <ModelNote project={project} part="records" />
          </ToastProvider>
        </QueryClientProvider>
      </ApiProvider>
    </MemoryRouter>,
  );
  const [outside, inside] = html.split('운영 모델과 평가 기록 보기');
  const names = (part: string) =>
    [...part.matchAll(/<button[^>]*>([^<]*)</g)]
      .map((m) => m[1]!)
      .filter((name) => /검사|학습|운영 모델로 지정/.test(name));
  return {
    outside: names(outside!),
    inside: names(inside!),
    ...(!caution
      ? {
          primary: /<button[^>]*class="[^"]*primary[^"]*"[^>]*>운영 모델로 지정/.test(outside!),
        }
      : {}),
  };
}

describe('결과 화면의 운영 준비 단추', () => {
  it('운영 모델이 없으면 첫 검사가 접힘 밖에서 지정보다 먼저 나온다', () => {
    expect(buttons({})).toEqual({
      outside: ['폴더 검사 시작', '운영 모델로 지정…'],
      inside: [],
    });
  });
  it('놓친 불량이 있으면 모델 개선이 지정보다 먼저 나온다', () => {
    expect(buttons({}, { action: '사진 추가 후 다시 학습' }).outside).toEqual([
      '사진 추가 후 다시 학습',
      '운영 모델로 지정…',
    ]);
  });
  it.each(['location', 'segmentation'] as const)(
    '검사를 막은 %s 모델은 지정도 할 수 없다',
    (task) => {
      expect(buttons({ task }, { action: '다시 학습', forbidden: true })).toEqual({
        outside: ['다시 학습'],
        inside: [],
      });
    },
  );
  it('분류 모델의 검사 금지이면 개선만 보인다. 지정은 운영의 모델 목록에서 한다', () => {
    expect(buttons({}, { action: '다시 학습', forbidden: true })).toEqual({
      outside: ['다시 학습'],
      inside: [],
    });
  });
  it('지정 권한이 없거나 이미 지정했으면 지정 단추가 없다', () => {
    const access = { role: 'member', actions: ['read', 'operate'], canDesignate: false };
    for (const change of [{ access }, { activeModelId: 'first' }] as unknown as Partial<Project>[])
      expect(buttons(change)).toEqual({ outside: ['폴더 검사 시작'], inside: [] });
  });
  it('운영 모델이 있고 새 모델을 권할 때는 운영 모델로 도는 폴더 검사를 지정 옆에 두지 않는다', () => {
    const items = [model('new', '2026-12-22T00:00:00Z'), model('old', '2026-12-01T00:00:00Z')];
    expect(buttons({ activeModelId: 'old' }, { items })).toEqual({
      outside: ['운영 모델로 지정…'],
      inside: [],
    });
  });
});

it('새 모델의 놓친 수를 모를 때 지정을 주 단추로 두지 않는다', () => {
  const latest = model('new', '2026-12-22T00:00:00Z');
  const items = [latest, model('old', '2026-12-01T00:00:00Z')];
  const primary = () => buttons({ activeModelId: 'old' }, { items, caution: false }).primary;
  expect(primary()).toBe(false);
  latest.metrics.test = { total: 10, missed: 0 };
  expect(primary()).toBe(true);
  latest.metrics.val = { total: 6, missed: null };
  expect(primary()).toBe(false);
});
