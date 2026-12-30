import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { expect, it } from 'vitest';
import type { InspectionRow, InspectionRun, ProjectSummary } from '../../api';
import type { QueueItem } from '../../api/projectAccess';
import { decisionStatus, opinionsDiffer, sameVerdict } from '../../domain/inspection';
import { inspection as M } from '../../messages';
import { secondCheck } from '../../messages.inspect';
import { detail, groupRows } from '../access/TodayQueue';
import { differs } from '../access/SecondInspectionCheck';
import { CheckRejects, CopyAway, disputes } from './ReviewNext';
import { shownClass } from './Definition';

const row = (over: Partial<InspectionRow>) =>
  ({ id: 9, name: 'two-09.png', verdict: 'REVIEW', decision: null, ...over }) as InspectionRow;
const run = (over: Partial<InspectionRun>) =>
  ({
    id: 'r1',
    mode: 'inspection',
    state: 'completed',
    total: 30,
    processed: 30,
    reviewCount: 0,
    counts: { NG: 30 },
    ...over,
  }) as InspectionRun;
const text = (node: React.ReactElement) =>
  renderToStaticMarkup(<MemoryRouter>{node}</MemoryRouter>).replace(/<[^>]+>/g, '');

it('두 번째 사람을 기다리는 합격은 첫 판정이라고 하고 확정이라고 하지 않는다 (S6)', () => {
  const waiting = row({ decision: 'REVIEW', recordedVerdict: 'OK', secondCheck: 'pending' });
  expect(decisionStatus(waiting, '이민수')).toBe('첫 판정: 합격 · 이민수 · 두 번째 확인 대기');
  expect(decisionStatus(waiting, null)).not.toContain('확정');
  // 불합격은 한 사람의 판정으로 확정된다
  expect(decisionStatus(row({ decision: 'NG', secondCheck: 'pending' }), null)).toBe(
    '불합격으로 확정 · 두 사람 확인 대기',
  );
});

it('두 사람이 확인한 합격은 동의한 사람을 아는 역할에게만 이름을 적는다 (S206)', () => {
  const agreed = row({ decision: 'OK', secondCheck: 'agreed' });
  expect(decisionStatus(agreed, '이민수', false, '박지영')).toBe(
    '합격으로 확정 · 이민수 · 두 사람 확인 동의 · 박지영',
  );
  expect(decisionStatus(agreed, '이민수')).toBe('합격으로 확정 · 이민수 · 두 사람 확인 동의');
});

it('의견이 갈린 사진은 누가 어디에서 기록했든 같은 사유로 읽는다 (S88)', () => {
  expect(opinionsDiffer(row({ returnedForDisagreement: true }))).toBe(true);
  expect(opinionsDiffer(row({ returnedFor: 'opinions_differ' }))).toBe(true);
  expect(opinionsDiffer(row({ returnedFor: 'region_defect' }))).toBe(false);
});

it('이견 정리는 효력이 있는 판정을 말하지 않고 두 의견을 말한다 (S63)', () => {
  expect(M.settle.both('합격', '불합격')).toBe(
    '먼저 기록한 의견은 합격, 다른 사람의 의견은 불합격입니다.',
  );
  expect(M.settle.both('합격', '불합격') + M.settle.one('합격')).not.toContain('효력');
});

it('오늘은 의견이 갈린 사진을 따로 한 줄로 두고 여는 사진을 말한다 (S87)', () => {
  const project = { id: 'p', name: '표면' } as ProjectSummary;
  const item = (id: string, over: Partial<QueueItem>): QueueItem => ({
    id,
    kind: 'blocked',
    claimedBy: null,
    ...over,
  });
  const rows = [
    item('inspection/r-2', { kind: 'inspection', photoId: '2' }),
    item('blocked/r-3', { photoId: '3', photoName: 'two-03.png' }),
    item('blocked/r-9', { photoId: '9', photoName: 'two-09.png', disputed: true }),
  ];
  const groups = groupRows(rows.map((i) => ({ project, item: i })));
  expect(groups.map((g) => [g.disputed, g.items.length])).toEqual([
    [true, 1],
    [false, 1],
    [false, 1],
  ]);
  expect(detail(groups[0]!, groups[0]!.items[0]!, String)).toBe('No. 9 · two-09.png');
  expect(disputes(rows)).toEqual({ first: rows[2], total: 1 });
});

it('두 사람 확인을 마치면 첫 판정과 다른 답을 장수로만 말한다 (S206)', () => {
  expect(secondCheck.done(19, 1)).toBe(
    '두 사람 확인을 모두 마쳤습니다. 이번에 19장을 확인했습니다. 첫 판정과 다른 답은 1장입니다.',
  );
  expect(secondCheck.done(3, 0)).toContain('모두 첫 판정과 같습니다.');
  expect(differs({ decision: 'NG' } as QueueItem, 'disagree')).toBe(true);
  expect(differs({ decision: 'NG' } as QueueItem, 'agree')).toBe(false);
});

it('판정이 모두 같은 검사는 그렇다고 하고, 확인하지 않은 불합격 사진을 연다 (S133)', () => {
  expect(sameVerdict(run({}))).toBe('NG');
  expect(sameVerdict(run({ counts: { OK: 30 } }))).toBe('OK');
  expect(sameVerdict(run({ counts: { OK: 1, NG: 29 } }))).toBeNull();
  expect(sameVerdict(run({ counts: { NG: 29, REVIEW: 1 }, reviewCount: 1 }))).toBeNull();
  expect(sameVerdict(run({ mode: 'sorting' }))).toBeNull();
  expect(
    text(<CheckRejects projectId="p" run={run({ uncheckedRejects: { count: 30, first: 1 } })} />),
  ).toBe('불합격 사진 확인');
  expect(text(<CheckRejects projectId="p" run={run({ uncheckedRejects: null })} />)).toBe('');
});

it('사본이 합격 폴더 밖에 있는 합격은 어디에 있고 이 사람이 무엇을 할지 말한다 (S375)', () => {
  const pass = { verdict: 'OK', copyFolder: '재검' } as const;
  expect(text(<CopyAway row={row({ verdict: 'OK' })} />)).toBe('');
  expect(text(<CopyAway row={row(pass)} />)).toContain('사본이 재검 폴더에 있습니다');
  expect(text(<CopyAway row={row(pass)} />)).toContain('합격이 맞으면 합격으로 확정하십시오');
  expect(text(<CopyAway row={row({ ...pass, decision: 'OK', undoRecords: 'undo' })} />)).toContain(
    '확정을 되돌린 뒤 다시 합격으로',
  );
  expect(
    text(<CopyAway row={row({ ...pass, decision: 'OK', undoRecords: 'disagreement' })} />),
  ).toContain('다른 의견으로 기록한 뒤 이견 정리');
});

it('불량 정의는 적은 것이 있는 종류를 펼친다: 모델이 고른 종류, 없으면 적은 첫 종류 (S195)', () => {
  expect(shownClass(row({ prediction: 'NG' }), ['dent', 'NG'])).toBe('NG');
  expect(shownClass(row({ prediction: 'OK' }), ['NG'])).toBe('NG');
  expect(shownClass(null, [])).toBeUndefined();
});
