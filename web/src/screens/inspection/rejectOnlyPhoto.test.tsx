import type { ReactNode } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { describe, expect, it, vi } from 'vitest';
import {
  ApiProvider,
  type Api,
  type InspectionRow,
  type InspectionRun,
  type Project,
} from '../../api';
import { ToastProvider } from '../../components/Toast';
import { canDecide, canUndo } from '../../domain/inspection';
import { inspection as M } from '../../messages';
import { reviewFlow as RF } from '../../messages.review';
import { carryNotice } from '../../messages.inspect';
import { ReviewMode } from './ReviewMode';

// 브라우저 없이 그린다: 화면 밖의 값은 지금 값을 한 번 읽는다.
vi.mock('react', async (original) => ({
  ...(await original<object>()),
  useSyncExternalStore: (_: unknown, value: () => unknown) => value(),
}));

/** 서버가 아직 답하지 않은 화면 */
const api = new Proxy({} as Api, {
  get: (_, name) =>
    /Url$/.test(String(name))
      ? () => '/image'
      : name === 'then'
        ? undefined
        : () => new Promise(() => {}),
});

const photo = (over: Partial<InspectionRow>): InspectionRow =>
  ({
    id: 1,
    name: 'part.png',
    verdict: 'REVIEW',
    prediction: 'OK',
    confidence: 0.99,
    decision: null,
    decisionRevision: 1,
    reviewer: null,
    reviewedAt: null,
    regionDecisions: [
      { index: 0, decision: null, evidenceHash: 'a', inherited: false, x: 0, y: 0, w: 2, h: 3 },
    ],
    ...over,
  }) as unknown as InspectionRow;

function shown(row: InspectionRow, check?: ReactNode) {
  const html = renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <ApiProvider api={api}>
        <MemoryRouter>
          <ToastProvider>
            <ReviewMode
              project={
                {
                  id: 'p',
                  name: '검사',
                  task: 'detection',
                  normalLabel: 'OK',
                } as unknown as Project
              }
              run={
                {
                  id: 'r',
                  state: 'completed',
                  counts: {},
                  policyRevision: 'x',
                } as unknown as InspectionRun
              }
              rows={[row]}
              startId={1}
              check={check}
              onClose={() => {}}
            />
          </ToastProvider>
        </MemoryRouter>
      </ApiProvider>
    </QueryClientProvider>,
  );
  const buttons = [...html.matchAll(/<button[^>]*>(.*?)<\/button>/gs)].map((m) =>
    m[1]!.replace(/<[^>]+>/g, '').trim(),
  );
  return { text: html.replace(/<[^>]+>/g, ' '), buttons };
}

const REASON = carryNotice.recheckReason.record_unmatched;
const STATES: [string, Partial<InspectionRow>][] = [
  // 첫 대조 전: 확정이 남아 있고 재검으로 보인다
  ['before the first comparison', { decision: 'REVIEW', recordedVerdict: 'OK', reviewer: 'a' }],
  // 첫 대조 뒤: 확정이 없고 다시 확인을 기다린다
  ['after it', { needsReview: true, returnedFor: 'record_unmatched' }],
];

describe('해석할 수 없는 항목이 있는 사진', () => {
  for (const [name, state] of STATES)
    for (const check of [undefined, <p key="c">두 번째 사람의 칸</p>])
      it(`불합격만 두고 이유를 한 번 말한다: ${name}, ${check ? '두 번째 사람' : '첫 사람'}`, () => {
        const row = photo({ ...state, rejectOnly: true, undoRecords: null });
        const { text, buttons } = shown(row, check);
        expect(canDecide(row)).toBe(true);
        expect(canUndo(row)).toBe(false);
        expect(buttons.some((b) => b.includes(M.decideNg))).toBe(true);
        expect(buttons.filter((b) => b.startsWith(M.decideOk) || b.includes('되돌리기'))).toEqual(
          [],
        );
        expect(text.split(REASON)).toHaveLength(2);
        expect(text).toContain(RF.rejectOnly.before);
        expect(text).not.toContain('두 번째 사람의 칸');
        expect(text).not.toMatch(/되돌리십시오|되돌린 뒤|\bZ\b|P 합격/);
      });

  it('저장한 불합격은 되돌릴 수 없다고 말하고 되돌리기를 두지 않는다', () => {
    const row = photo({ decision: 'NG', reviewer: 'a', rejectOnly: true, undoRecords: null });
    const { text, buttons } = shown(row);
    expect(canDecide(row)).toBe(false);
    expect(text).toContain(RF.rejectOnly.after);
    expect(text).not.toContain(REASON);
    expect(buttons.filter((b) => b.includes('되돌리기'))).toEqual([]);
    expect(text).not.toMatch(/되돌리십시오|\bZ\b/);
  });

  it('그런 불합격의 두 번째 사람에게는 그 칸을 그대로 둔다', () => {
    const row = photo({ decision: 'NG', reviewer: 'a', rejectOnly: true, undoRecords: null });
    // 그 칸은 사진이 다 보인 뒤에 열리고, 그전에도 첫 확인의 단추와 문장을 대신 두지 않는다.
    const { text, buttons } = shown(row, <p>두 번째 사람의 칸</p>);
    expect(text).not.toContain(RF.rejectOnly.after);
    expect(buttons.filter((b) => b.includes(M.decideNg) || b.includes('되돌리기'))).toEqual([]);
  });

  it('목록이 재검으로 보이는 동안 머리글이 남은 재검이 없다고 말하지 않는다', () => {
    const heading = (row: InspectionRow) =>
      /(남은 재검|확정할 재검)[^<]*?(없음( · 재검 \d+장)?|\d+장)/.exec(shown(row).text)?.[0];
    for (const [, state] of STATES)
      expect(heading(photo({ ...state, rejectOnly: true, undoRecords: null }))).toBe(
        RF.remaining(1),
      );
    const said = { decision: 'REVIEW', recordedVerdict: 'OK', reviewer: 'a' } as const;
    // 기록을 대조할 수 없는 합격은 다시 판정해야 끝난다.
    expect(heading(photo({ ...said, settledPassAsks: true }))).toBe(RF.remaining(1));
    // 두 번째 확인만 남은 합격은 이 사람이 할 일이 아니지만 목록에는 재검이다.
    expect(heading(photo({ ...said, secondCheck: 'pending' }))).toBe('확정할 재검 없음 · 재검 1장');
    for (const decision of ['OK', 'NG'])
      expect(heading(photo({ decision, reviewer: 'a' }))).toBe('남은 재검 없음');
  });

  it('다른 사진에는 전과 같이 합격과 되돌리기를 둔다', () => {
    const waits = shown(photo({}));
    expect(waits.buttons.some((b) => b.startsWith(M.decideOk))).toBe(true);
    expect(waits.text).not.toContain(RF.rejectOnly.before);
    const decided = photo({ decision: 'OK', reviewer: 'a', undoRecords: 'undo' });
    expect(shown(decided).buttons.some((b) => b.includes(M.undo))).toBe(true);
    // 이전 서버는 되돌리기가 무엇을 남기는지 알려 주지 않는다.
    expect(
      shown({ ...decided, undoRecords: undefined }).buttons.some((b) => b.includes(M.undo)),
    ).toBe(true);
  });
});
