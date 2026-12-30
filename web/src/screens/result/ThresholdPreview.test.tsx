import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { expect, it } from 'vitest';
import { ApiProvider, keys, type Api, type Project } from '../../api';
import type { ThresholdPreview } from '../../api/generated';
import { modelCounts, outcomeCells } from '../../domain/thresholdPreview';
import { evalCharts } from '../../messages.evalcharts';
import { ThresholdPreviewCard } from './ThresholdPreview';

const project = {
  id: 'p',
  task: 'goodbad',
  activeModelId: 'm',
  normalLabel: 'good',
  classificationMode: 'inspection',
  access: { role: 'inspector', actions: ['read', 'inspect', 'review', 'export'] },
} as unknown as Project;

// 합격 기준이 없는 모델. 양품으로 본 불량을 서버는 모든 기준값에서 놓친 불량으로 센다.
const held = {
  total: 1,
  good: 0,
  defects: 1,
  missed: 0,
  rejected: 0,
  review: 1,
  reviewGood: 0,
  reviewDefect: 1,
};
const at = (threshold: number) => ({
  threshold,
  opened: null,
  test: null,
  passCandidateDefects: 1,
  held,
});
const noLine = {
  task: 'classification',
  split: 'val',
  stricter: 'higher',
  currentThreshold: 0.6,
  selectedThreshold: 1,
  currentDefectThreshold: 0.6,
  defectThreshold: 0.6,
  adjustable: false,
  fixedReason: 'training_cutoff',
  source: 'training',
  normalLabels: ['good'],
  automaticPassHeld: true,
  zeroMissThreshold: null,
  photos: [{ photoId: null, truth: 'bad', defective: true, predicted: 'good', score: 0.55 }],
  sweep: [at(0.6), at(0.9)],
} as unknown as ThresholdPreview;

function card(preview: ThresholdPreview) {
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
  client.setQueryData(keys.project('p'), project);
  client.setQueryData(keys.models('p'), { activeModelId: 'm', items: [] });
  client.setQueryData(['evaluationCharts', 'p', 'm'], { modelId: 'm', preview });
  return renderToStaticMarkup(
    <MemoryRouter>
      <ApiProvider api={{ capabilities: {}, site: {} } as unknown as Api}>
        <QueryClientProvider client={client}>
          <ThresholdPreviewCard project={project} decided={{ missed: 1 }} />
        </QueryClientProvider>
      </ApiProvider>
    </MemoryRouter>,
  );
}

it('합격 기준이 없는 모델은 다른 기준값에서도 서버가 센 놓친 불량을 그대로 보인다', () => {
  expect(modelCounts(noLine, 0.9)).toMatchObject({ defects: 1, missed: 1, review: 0 });
  expect(outcomeCells(noLine, 0.9, false).defect.pass).toEqual(noLine.photos);
});

it('놓침이 없는 기준값을 서버가 주지 않으면 그리로 가는 단추를 내지 않는다', () => {
  const none = card(noLine);
  expect(none).not.toContain(evalCharts.control.jumpZero);
  expect(none).toContain(evalCharts.control.zeroNone);
  // 서버가 기준값을 주면 단추가 있다: 위의 없음이 화면이 안 그려진 탓이 아니다
  expect(card({ ...noLine, zeroMissThreshold: 0.9 })).toContain(evalCharts.control.jumpZero);
});
