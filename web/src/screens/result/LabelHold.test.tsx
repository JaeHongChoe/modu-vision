import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { expect, it } from 'vitest';
import { ApiProvider, type Api, type Project } from '../../api';
import { routingForecastKey } from '../../api/routingForecast';
import { ApplyBar } from './ApplyBar';
import { DecisionStrip } from './DecisionStrip';
import { ThresholdPreviewCard } from './ThresholdPreview';

function result(reason: string, label?: string) {
  const project = {
    id: 'p',
    task: 'goodbad',
    classificationMode: 'inspection',
    normalLabel: label,
    latestModelId: 'm',
  } as Project;
  const client = new QueryClient();
  client.setQueryData(['project', 'p'], project);
  client.setQueryData(['models', 'p'], { items: [], activeModelId: null });
  client.setQueryData(['evaluationCharts', 'p', 'm'], { previewUnavailable: reason });
  client.setQueryData(routingForecastKey('p', 'm'), { held: true, holdReason: reason });
  return renderToStaticMarkup(
    <MemoryRouter>
      <ApiProvider api={{ capabilities: {}, site: {} } as unknown as Api}>
        <QueryClientProvider client={client}>
          <DecisionStrip
            project={project}
            verdict="held"
            missed={null}
            actions={<ApplyBar projectId="p" missed={0} />}
          />
          <ThresholdPreviewCard project={project} decided={{}} />
        </QueryClientProvider>
      </ApiProvider>
    </MemoryRouter>,
  );
}

it('양품 이름표가 없는 프로젝트에는 지정할 곳을 알린다', () => {
  expect(result('no_normal_label')).toContain('사진과 이름표에서 양품 이름표를 먼저 지정하십시오');
});

it('모델에 현재 양품 이름표가 없으면 첫 카드와 점수 분포 모두 다시 학습하도록 안내한다', () => {
  const html = result('normal_label_changed', '새 양품');
  expect(html.split('판정 기준과 점수 분포')[0]).toContain('다시 학습하십시오');
  expect(html.split('판정 기준과 점수 분포')[1]).toContain('다시 학습하십시오');
  expect(html).not.toContain('근거가 아직 모자랍니다');
});

it('첫 카드에서 지정할 수 있어도 모든 사진을 사람이 확인하는 까닭을 알린다', () => {
  const readiness = result('normal_label_changed', '새 양품').split(
    'id="operating-preparation"',
  )[1];
  expect(readiness).toContain('운영 모델로 지정…');
  expect(readiness).toContain('현재 양품 이름표가 없어 모든 사진을 사람이 확인합니다');
});

it('재검량을 예측할 수 없는 프로젝트에는 양품 이름표 지정을 안내한다', () => {
  const html = result('normal_label_required');
  expect(html.split('판정 기준과 점수 분포')[0]).toContain(
    '사진과 이름표에서 양품 이름표를 먼저 지정하십시오',
  );
  expect(html).not.toContain('양품 이름표가 바뀌어');
  expect(html).not.toContain('다시 학습하십시오');
});
