import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { ApiProvider, type Project } from '../../api';
import { createFakeApi } from '../../api/fake';
import type { OverviewPassCriterion as PassCriterion } from '../../api/generated';
import { CriterionEditor } from './CriterionEditor';

const api = createFakeApi();
const project: Project = {
  id: 'sample',
  name: '시험',
  status: 'trained',
  task: 'goodbad',
  normalLabel: '양품',
  reached: ['start', 'data', 'train'],
  access: { role: 'manager', actions: ['read', 'operate'] },
};

function editor(criterion: Partial<PassCriterion>, stopped = false) {
  return renderToStaticMarkup(
    <MemoryRouter>
      <QueryClientProvider client={new QueryClient()}>
        <ApiProvider api={api}>
          <CriterionEditor
            project={project}
            modelId="one"
            criterion={{ minimumDefects: 30, rule: 'held', ...criterion }}
            revision="r1"
            stale={false}
            conflict={false}
            modelPending={false}
            stopped={stopped}
            onCheck={async () => undefined}
            change={async () => ({}) as never}
          >
            {null}
          </CriterionEditor>
        </ApiProvider>
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

describe('자동 합격 예외', () => {
  it('어떤 유형에서도 선택란을 두지 않고 허용하지 않는다는 안내만 말한다', () => {
    const html = editor({});
    expect(html).toContain('자동 합격 예외는 허용하지 않습니다');
    expect(html).not.toContain('type="checkbox"');
  });
  it('서버가 이 유형의 이유를 주면 그 이유를 말한다', () => {
    const html = editor({
      exceptionAvailable: false,
      exceptionNotice: '이 유형에서는 허용하지 않는 서버 안내입니다.',
    });
    expect(html).toContain('허용하지 않는 서버 안내입니다.');
    expect(html).not.toContain('type="checkbox"');
  });
  it('서버가 허용 상태를 보내도 허용하는 선택란을 만들지 않는다', () => {
    const html = editor({ rule: 'manager_exception', exceptionEnabled: true, reason: '시험' });
    expect(html).not.toContain('type="checkbox"');
  });
});

it('사진 수를 높이기 전에 낮출 수 없는 조건을 표시한다', () => {
  expect(editor({}, true)).toContain('다시 낮출 수 없습니다');
  expect(editor({})).not.toContain('다시 낮출 수 없습니다');
});
