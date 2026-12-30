import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import type { InspectionRun } from './api';
import { keys } from './api/hooks';
import { InspectionPlace, useFolderChoice } from './screens/inspection/useFolderChoice';

const name = '검사 사본';
const place = { projectId: 'p1', runId: 'r1' };
const client = new QueryClient();
client.setQueryData(keys.inspection(place.projectId, place.runId), {
  id: place.runId,
  folder: name,
  ownOutput: name,
  ownOutputMark: 'original',
} as InspectionRun);

// The inspection answered while the original registration existed. The first
// folder list came back after another registration took over the same name.
function CopyChoice() {
  const { chosen, mark, missing } = useFolderChoice([name], true, { [name]: 'replacement' });
  return <>{[chosen, mark, missing].join('|')}</>;
}

it('복사 목록을 읽기 전에 같은 이름을 받은 다른 폴더는 선택하지 않습니다', () => {
  const choice = renderToStaticMarkup(
    <QueryClientProvider client={client}>
      <InspectionPlace.Provider value={place}>
        <CopyChoice />
      </InspectionPlace.Provider>
    </QueryClientProvider>,
  );
  client.clear();
  expect(choice).toBe('||' + name);
});
