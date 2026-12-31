import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import type { InspectionRun } from '../../api';
import { keys } from '../../api/hooks';
import { folderChoice, InspectionPlace, useFolderChoice } from './useFolderChoice';

const LINES = ['1라인 입고', '2라인 입고', '3라인 입고'];

describe('폴더 고르기', () => {
  it('폴더가 여럿이어도 하나뿐이어도 이름으로 고르지 않는다', () => {
    expect(folderChoice(LINES, undefined, undefined)).toEqual({ chosen: '', missing: '' });
    expect(folderChoice(['1라인 입고'], undefined, undefined)).toEqual({ chosen: '', missing: '' });
    expect(folderChoice([], undefined, null)).toEqual({ chosen: '', missing: '' });
  });

  it('검사의 입력 폴더에 딸린 복사 폴더만 미리 고르고, 없으면 다른 라인을 고르지 않는다', () => {
    expect(folderChoice(LINES, undefined, '3라인 입고').chosen).toBe('3라인 입고');
    expect(folderChoice(['1라인 입고'], undefined, '3라인 입고')).toEqual({
      chosen: '',
      missing: '3라인 입고',
    });
    // 비슷한 이름은 같은 폴더가 아니다
    expect(folderChoice(['3라인 입고 2차'], undefined, '3라인 입고').chosen).toBe('');
  });

  it('사람이 고른 폴더를 따르고, 등록이 해제되면 검사의 폴더로도 바꾸지 않는다', () => {
    expect(folderChoice(LINES, '1라인 입고', '3라인 입고').chosen).toBe('1라인 입고');
    expect(folderChoice(['3라인 입고'], '1라인 입고', '3라인 입고')).toEqual({
      chosen: '',
      missing: '1라인 입고',
    });
    expect(folderChoice(LINES, '', '3라인 입고')).toEqual({ chosen: '', missing: '' });
  });
});

describe('화면에서 처음 고른 폴더', () => {
  function Probe({ options, offerOwn }: { options: string[]; offerOwn?: boolean }) {
    const marks = Object.fromEntries(options.map((name) => [name, 'registered']));
    const { chosen, missing } = useFolderChoice(options, offerOwn, marks);
    return <>{`[${chosen}|${missing}]`}</>;
  }
  const first = (
    runId: string | undefined,
    folder: string | null,
    options = LINES,
    offerOwn?: boolean,
    ownOutput: string | null | undefined = folder,
  ) => {
    const client = new QueryClient();
    client.setQueryData(keys.inspection('p1', 'r1'), {
      id: 'r1',
      folder,
      ownOutput,
      ownOutputMark: 'registered',
    } as InspectionRun);
    return renderToStaticMarkup(
      <QueryClientProvider client={client}>
        <InspectionPlace.Provider value={{ projectId: 'p1', ...(runId ? { runId } : {}) }}>
          <Probe options={options} {...(offerOwn === undefined ? {} : { offerOwn })} />
        </InspectionPlace.Provider>
      </QueryClientProvider>,
    );
  };

  it('검사 시작과 실시간 검사의 시작 화면에서는 비어 있다', () => {
    expect(first(undefined, '2라인 입고')).toBe('[|]');
    expect(first('watch', '2라인 입고')).toBe('[|]');
    expect(first(undefined, null, ['2라인 입고'])).toBe('[|]');
  });

  it('검사 화면에서는 그 검사의 입력 폴더에 등록한 복사 폴더이거나 비어 있다', () => {
    expect(first('r1', '3라인 입고')).toBe('[3라인 입고|]');
    expect(first('r1', '3라인 입고', ['1라인 입고', '2라인 입고'])).toBe('[|3라인 입고]');
    expect(first('r1', '3라인 입고', LINES, false)).toBe('[|]');
    // 올린 사진의 검사에는 입력 폴더가 없다
    expect(first('r1', null)).toBe('[|]');
    // 읽지 않은 다른 검사
    expect(first('r2', '3라인 입고')).toBe('[|]');
  });

  it('이름이 아니라 서버가 폴더를 대조한 답을 따르고, 답이 없으면 고르지 않는다', () => {
    // 등록 이름이 바뀌었다
    expect(first('r1', '3라인 입고', LINES, true, '2라인 입고')).toBe('[2라인 입고|]');
    // 이름은 같지만 다른 폴더에 다시 쓰였거나, 폴더를 대조할 기록이 없다
    expect(first('r1', '3라인 입고', LINES, true, null)).toBe('[|]');
  });
});
