import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import {
  ApiProvider,
  type Api,
  type InspectionRow,
  type InspectionRun,
  type Project,
} from '../../api';
import type { Decision } from '../../api/line';
import { HeatmapControls } from '../../components/HeatmapOverlay';
import { ToastProvider } from '../../components/Toast';
import { inspection as M } from '../../messages';
import { reviewFlow as RF } from '../../messages.review';
import { line } from '../../messages.line';
import { verdictChanges } from '../admin/DecisionsPanel';
import { CarryPanel } from './CarryPanel';
import { ReviewMode } from './ReviewMode';
import { answerCounts, nextRun } from './ReviewNext';

// 브라우저 없이 그린다: 화면 밖의 값은 지금 값을 한 번 읽는다.
vi.mock('react', async (original) => ({
  ...(await original<object>()),
  useSyncExternalStore: (_: unknown, value: () => unknown) => value(),
}));

/** 화면을 걸어 본 기록(2026-12-29)의 '한 장씩 확인'. 서버가 아직 답하지 않은 팀 서버의 화면이다. */
const api = new Proxy({} as Api, {
  get: (_, name) =>
    name === 'capabilities'
      ? { teamSettings: true }
      : name === 'projectAccess'
        ? { act: () => {}, checkSettings: () => new Promise(() => {}) }
        : /Url$/.test(String(name))
          ? () => '/image'
          : name === 'then'
            ? undefined
            : () => new Promise(() => {}),
});
const html = (node: React.ReactElement, client = new QueryClient()) =>
  renderToStaticMarkup(
    <QueryClientProvider client={client}>
      <ApiProvider api={api}>
        <MemoryRouter>
          <ToastProvider>{node}</ToastProvider>
        </MemoryRouter>
      </ApiProvider>
    </QueryClientProvider>,
  );
const text = (markup: string) =>
  markup
    .replace(/<[^>]+>/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
const photo = (over: Partial<InspectionRow> = {}) =>
  ({
    id: 1,
    name: 'part-01.png',
    verdict: 'REVIEW',
    prediction: 'OK',
    confidence: 0.7,
    reason: 'low_confidence',
    decision: null,
    decisionRevision: 0,
    reviewer: null,
    reviewedAt: null,
    ...over,
  }) as unknown as InspectionRow;
const run = (over: Partial<InspectionRun> = {}) =>
  ({ id: 'r', state: 'completed', counts: {}, policyRevision: 'x', ...over }) as InspectionRun;
const project = { id: 'p', name: '검사', task: 'goodbad', normalLabel: 'OK' } as unknown as Project;
const review = (row: InspectionRow, r = run()) =>
  html(<ReviewMode project={project} run={r} rows={[row]} startId={1} onClose={() => {}} />);

describe('한 장씩 확인의 화면', () => {
  it('재검으로 온 이유는 파일 이름 바로 아래에 한 번만 있고 스크롤하는 칸에 들지 않는다', () => {
    const markup = review(photo());
    const top = markup.slice(markup.indexOf('review-top'), markup.indexOf('review-info'));
    expect(text(top)).toMatch(/part-01\.png 재검으로 온 이유 \S/);
    expect(markup.split(RF.reasonTitle)).toHaveLength(2);
    expect(markup).not.toContain(RF.firstReasonTitle);
  });
  it('돌아온 사진은 지금의 이유가 위에, 처음의 이유가 아래에 있다', () => {
    const markup = review(photo({ returnedForDisagreement: true, needsReview: true }));
    const top = markup.slice(markup.indexOf('review-top'), markup.indexOf('review-info'));
    expect(text(top)).toContain(RF.returned);
    expect(markup.slice(markup.indexOf('review-info'))).toContain(RF.firstReasonTitle);
  });
  it('키 안내의 접기와 두 번째 누름의 옛 풀이말이 없다', () => {
    const markup = review(photo());
    expect(markup).not.toContain('확인 단축키 보기');
    expect(markup).not.toContain('한 번 더 누르면 합격으로 확정');
  });
  it('내가 맡은 사진은 처음 연 사진이 아니어도 맡기 해제를 둔다', () => {
    const held = text(review(photo(), run({ reviewClaims: { 1: 'mine' } })));
    expect(held).toContain('내가 맡은 확인 맡기 해제');
    expect(text(review(photo()))).not.toContain('맡기 해제');
  });
});

it('마침 안내는 누른 판정대로 센다', () => {
  const given = [...Array(17).fill('OK'), 'NG', 'NG', 'NG'];
  expect(RF.done(20, answerCounts(given))).toBe('20장 확인을 마쳤습니다(합격 17 · 불합격 3)');
  expect(RF.done(3, answerCounts(['OK', 'handled', 'NG']))).toBe(
    '3장 확인을 마쳤습니다(합격 1 · 불합격 1 · 처리 완료 1)',
  );
  expect(RF.done(4, null)).toBe('4장 확인을 마쳤습니다');
});

it('다음 검사는 첫 판정을 기다리는 가장 오래된 검사다', () => {
  const runs = [
    run({ id: 'late', reviewCount: 2, createdAt: '2026-12-29T09:00:00Z' }),
    run({ id: 'early', reviewCount: 1, createdAt: '2026-12-28T09:00:00Z' }),
    run({ id: 'waits', reviewCount: 3, unconfirmedPassCount: 3, createdAt: '2026-12-01' }),
    run({ id: 'trial', reviewCount: 3, trial: true, createdAt: '2026-12-01' }),
    run({ id: 'none', reviewCount: 0, createdAt: '2026-12-01' }),
  ];
  expect(nextRun(runs, run())?.id).toBe('early');
  expect(nextRun(runs, run({ id: 'early' }))?.id).toBe('late');
  expect(nextRun([runs[2]!, runs[3]!, runs[4]!], run())).toBeUndefined();
});

it('진하기 막대는 지도를 켠 동안에만 있다', () => {
  const controls = (overlay: boolean) =>
    html(
      <HeatmapControls overlay={overlay} opacity={100} onOverlay={() => {}} onOpacity={() => {}} />,
    );
  expect(controls(false)).not.toContain('type="range"');
  expect(controls(true)).toContain('type="range"');
});

it('찾은 영역의 줄은 불량의 종류를 적고, 자리와 짝지을 수 없으면 번호만 적는다 (S290)', () => {
  const region = (index: number) => ({ index, decision: null, evidenceHash: String(index) });
  const row = photo({
    boxes: [
      { cls: '긁힘', x: 0, y: 0, w: 5, h: 5 },
      { cls: '찍힘', x: 9, y: 9, w: 5, h: 5 },
    ],
    regionDecisions: [region(0), region(1)] as unknown as InspectionRow['regionDecisions'],
  });
  const panel = (r: InspectionRow) =>
    text(
      html(
        <CarryPanel
          projectId="p"
          runId="r"
          row={r}
          sorting={false}
          regionMode="visible"
          locked={false}
          highlighted={null}
          onCompare={() => {}}
          onHighlight={() => {}}
          takes={() => true}
        />,
      ),
    );
  expect(panel(row)).toContain('영역 1 · 긁힘');
  expect(panel(row)).toContain('영역 2 · 찍힘');
  expect(panel({ ...row, boxes: row.boxes!.slice(1) })).not.toContain('찍힘');
});

it('두 사람 확인은 서버가 사진에 실어 보낸 상태로 말하고, 팀 서버라는 것만으로 말하지 않는다 (S218)', () => {
  // 설정은 답하지 않는다: 검사자에게는 서버가 거절한다.
  const said = (over: Partial<InspectionRow>, r = run()) =>
    text(
      review(
        photo({
          decision: 'NG',
          decisionRevision: 1,
          reviewer: '다른 사람',
          undoRecords: 'disagreement',
          ...over,
        }),
        r,
      ),
    );
  expect(said({ secondCheck: 'pending' })).toContain(M.secondCheckPending);
  expect(said({ secondCheck: 'pending' })).not.toContain(RF.savedNote);
  expect(said({})).toContain(RF.savedNote);
  expect(said({})).not.toContain('두 사람 확인');
});

it('첫 확정은 확인이고, 수정은 판정을 바꿨을 때만 센다 (S61)', () => {
  type History = Decision['overrideHistory'];
  const history = (...events: (string | null | 'disagreement')[]) =>
    events.map((decision) =>
      decision === 'disagreement' ? { event: 'disagreement', decision: 'NG' } : { decision },
    ) as unknown as History;
  expect(verdictChanges(history('OK'))).toBe(0);
  expect(verdictChanges(history('OK', 'OK'))).toBe(0);
  expect(verdictChanges(history('OK', 'disagreement'))).toBe(0);
  expect(verdictChanges(history('OK', 'NG'))).toBe(1);
  expect(verdictChanges(history('OK', null, 'NG'))).toBe(1);
  expect(line.decisions.confirmedBy('이민수')).toBe('확인 · 이민수');
  expect(line.decisions.changedTimes(1)).toBe('수정 1회');
});
