import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { ApiProvider, type Project } from '../../api';
import { createFakeApi } from '../../api/fake';
import type { InspectionRegionState } from '../../api/region';
import { regionKey } from '../../api/regionHooks';
import { contractOf } from '../../domain/zip';
import { copyResult } from '../../messages.inspect';
import { region as M, regionHold, regionReasons } from '../../messages.region';
import { StartingRegion } from '../inspection/InspectionRegionNotice';
import { Ready } from '../result/PackageScreen';
import { RegionCard } from './RegionCard';
import { HandlingChoice } from './RegionSetup';

const api = createFakeApi();

function state(handling: 'mask' | 'review', evaluated = true): InspectionRegionState {
  const hidden = handling === 'mask';
  return {
    supported: true,
    canEdit: true,
    history: [],
    labelConflicts: [],
    labelConflictCount: 0,
    activeModel: {
      modelId: 'm1',
      modelDisplayName: '모델',
      evaluated,
      evaluatedRevisions: evaluated ? [1] : [0],
      canReevaluate: true,
      passesHeld: !evaluated,
      approvalBlockedBy: hidden ? 'inspection_region_hidden' : null,
    },
    region: {
      revision: 1,
      digest: 'd',
      include: [],
      outside: 'review',
      exclude: [
        {
          kind: 'rect',
          points: [
            [0.7, 0.1],
            [0.9, 0.9],
          ],
          handling,
          reason: '지그',
        },
      ],
      masked: hidden,
      whole: false,
    },
  };
}

function html(node: ReactNode, region?: InspectionRegionState) {
  const client = new QueryClient();
  if (region) client.setQueryData(regionKey('p'), region);
  return renderToStaticMarkup(
    <MemoryRouter>
      <QueryClientProvider client={client}>
        <ApiProvider api={api}>{node}</ApiProvider>
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

describe('가린 곳이 있으면 자동 합격이 없다', () => {
  it('가림을 고르는 순간 말하고, 재검과 종류 분류에서는 말하지 않는다', () => {
    const choice = (value: 'mask' | 'review', sorting = false) =>
      html(
        <HandlingChoice
          value={value}
          sorting={sorting}
          classification={false}
          onChange={() => undefined}
        />,
      );
    expect(choice('mask')).toContain(M.hiddenNoPassTitle);
    expect(choice('mask')).toContain(M.hiddenNoPass);
    expect(choice('review')).not.toContain(M.hiddenNoPassTitle);
    expect(choice('mask', true)).not.toContain(M.hiddenNoPassTitle);
  });

  it.each([true, false])(
    '설정 카드는 다시 평가했는지와 관계없이 같은 말을 한다 (%s)',
    (evaluated) => {
      const card = html(<RegionCard projectId="p" />, state('mask', evaluated));
      expect(card).toContain(M.status.hiddenTitle);
      expect(card).not.toContain(M.status.heldTitle);
      expect(html(<RegionCard projectId="p" />, state('review', evaluated))).not.toContain(
        M.status.hiddenTitle,
      );
    },
  );

  it('운영 모델이 없어도 설정 카드에 나온다', () => {
    const card = html(<RegionCard projectId="p" />, { ...state('mask'), activeModel: null });
    expect(card).toContain(M.status.hiddenTitle);
  });

  it('새 검사를 시작하는 곳에서 말한다', () => {
    const project = { id: 'p', task: 'location' } as Project;
    expect(html(<StartingRegion project={project} />, state('mask'))).toContain(
      M.inspection.noPass,
    );
    expect(html(<StartingRegion project={project} />, state('review'))).not.toContain(
      M.inspection.noPass,
    );
  });

  it.each([true, false])(
    '모델 패키지는 평가 여부와 관계없이 자동 합격이 없음을 말한다 (%s)',
    (evaluated) => {
      const ready = (blocked: string | null) =>
        html(
          <Ready
            project={{ id: 'p', task: 'location' } as Project}
            pkg={{
              modelId: 'm1',
              filename: 'model.zip',
              size: 1,
              files: [],
              licence: '',
              blob: new Blob(),
              contract: contractOf({
                classes: ['불량'],
                policy: { suspendOK: true, threshold: 0.5, normal: [] },
                inspectionRegion: {
                  revision: 1,
                  include: [],
                  exclude: [{ kind: 'rect', points: [], handling: blocked ? 'mask' : 'review' }],
                  outside: 'review',
                  evaluated,
                  approvalBlockedBy: blocked,
                },
              }),
            }}
            onRebuild={() => {}}
            rebuilding={false}
            support={false}
          />,
        );
      const hidden = ready('inspection_region_hidden');
      expect(hidden).toContain(regionHold.inspection_region_hidden);
      expect(hidden).toContain('가린 곳의 불량은 검사하지 않습니다.');
      expect(ready(null)).not.toContain(regionHold.inspection_region_hidden);
    },
  );

  it('저장 확인 창은 가린 곳의 불량이 합격될 수 있다고 말하지 않는다', () => {
    expect(M.confirmMaskBody(2)).toContain('모두 재검');
    expect(M.confirmMaskBody(2)).not.toContain('합격으로 판정될 수 있습니다');
    expect(M.confirmMaskSorting(1)).not.toContain('합격');
  });

  it('보류 이유와 재검 이유가 있고, 복사 결과는 옮긴 수를 말한다', () => {
    expect(regionHold.inspection_region_hidden).toContain('자동 합격이 없습니다');
    expect(regionReasons.inspection_region_hidden).toContain('재검');
    expect(copyResult.regionHeld(3)).toContain('3장');
    expect(copyResult.restoredHeld(1234)).toContain('1,234장은 사람이 다시 판정할 때까지');
  });
});
