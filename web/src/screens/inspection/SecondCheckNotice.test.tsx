import { renderToStaticMarkup } from 'react-dom/server';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { expect, it } from 'vitest';
import { ApiProvider, type Api, type InspectionRow, type InspectionRun } from '../../api';
import { reviewFlow } from '../../messages.review';
import { CurrentSecondCheck, SecondCheckState, whileRead } from './SecondCheckNotice';

const line = (outcome: InspectionRow['secondCheck'], own: boolean) =>
  renderToStaticMarkup(
    <SecondCheckState outcome={outcome} basis={undefined} own={own} me="이민수 (minsu)" />,
  ).replace(/<[^>]+>/g, '');

it('동의한 본인에게는 본인의 이름으로, 첫 사람과 다른 사람에게는 이름 없이 말한다', () => {
  expect(line('agreed', true)).toBe('두 사람 확인 동의 · 이 판정에 동의했습니다 · 이민수 (minsu).');
  expect(reviewFlow.agreedOwn('')).toBe('이 판정에 동의했습니다.');
  expect(line('agreed', false)).toBe('두 사람 확인 동의 · 다른 사람이 이 판정에 동의했습니다.');
});

it('두 사람 확인을 쓰지 않으면 저장한 사실만 말한다', () => {
  expect(line(null, false)).not.toMatch(/두 사람|다른 사람|동의/);
  expect(line(undefined, false)).toBe(line(null, false));
});

it('판정한 줄은 사람이 한 일과 지금 상태를 차례로 말하고, 재검을 확정한 판정이라고 하지 않는다', () => {
  const said = (waits: Parameters<typeof reviewFlow.decidedLine>[3]) =>
    reviewFlow.decidedLine(waits ? '재검' : '합격', '이민수', '14:05', waits);
  expect(said('pending')).toBe('합격 의견을 냈습니다 · 두 번째 확인을 기다립니다 · 이민수 · 14:05');
  expect(said('disagreed')).toBe('합격 의견을 냈습니다 · 의견이 갈려 재검입니다 · 이민수 · 14:05');
  expect(said('unmatched')).toMatch(/^합격 의견을 냈습니다 · .*재검입니다 · 이민수 · 14:05$/);
  // 두 사람 확인이 아닌 사유는 서버가 준 것을 말하고, 없으면 기록에 없다고 한다 (returnedPass.test.ts).
  for (const waits of ['agreed', 'other'] as const)
    expect(said(waits)).toBe(
      '합격 의견을 냈습니다 · 재검이 된 사유가 기록에 없습니다 · 이민수 · 14:05',
    );
  // 두 사람 확인을 쓰지 않거나 확인이 끝난 확정은 전과 같다.
  expect(said(null)).toBe('확정함: 합격 · 이민수 · 14:05');
});

it('서버가 다시 답하기 전에도 확정의 답에 실려 온 상태를 보이고, 불러온다고 하지 않는다', () => {
  const first = (row: Partial<InspectionRow>) =>
    renderToStaticMarkup(
      <QueryClientProvider client={new QueryClient()}>
        <ApiProvider api={{ listInspectionRows: () => new Promise(() => {}) } as unknown as Api}>
          <CurrentSecondCheck
            projectId="p"
            run={{ id: 'r' } as InspectionRun}
            row={{ id: 1, decision: 'OK', decisionRevision: 1, ...row } as InspectionRow}
          />
        </ApiProvider>
      </QueryClientProvider>,
    ).replace(/<[^>]+>/g, '');
  expect(first({ secondCheck: 'pending' })).toBe(`두 사람 확인 대기 · ${reviewFlow.savedTeam}`);
  expect(first({ secondCheck: 'agreed', secondOpinionOwn: true })).toContain(
    '이 판정에 동의했습니다',
  );
  // 두 사람 확인을 쓰지 않는 검사는 처음부터 그 말을 꺼내지 않는다.
  expect(first({ secondCheck: null })).toBe(reviewFlow.savedNote);
});

it('동의하거나 동의를 되돌려 판정이 바뀌면 앞의 답을 두지 않고 행의 상태를 보인다', () => {
  const at = (row: Partial<InspectionRow>) =>
    ({ id: 1, decisionRevision: 1, ...row }) as InspectionRow;
  const waits = at({ decision: 'REVIEW', secondCheck: 'pending' });
  const agreed = at({ decision: 'OK', secondCheck: 'agreed' });
  const key = (row: InspectionRow) => [
    'inspectionOpinion',
    'p',
    'r',
    row.id,
    row.decisionRevision,
    row.decision,
  ];
  const said = (row: InspectionRow) => ({
    outcome: row.secondCheck,
    basis: undefined,
    own: false,
  });
  expect(whileRead(said(waits), key(waits), 'r', agreed)).toEqual(said(agreed));
  expect(whileRead(said(agreed), key(agreed), 'r', waits)).toEqual(said(waits));
  // 같은 판정을 다시 읽는 동안에는 마지막 답을 그대로 둔다. 다른 검사의 답은 두지 않는다.
  const last = said(waits);
  expect(whileRead(last, key(waits), 'r', waits)).toBe(last);
  expect(whileRead(last, key(waits), 'other', agreed)).toEqual(said(agreed));
});
