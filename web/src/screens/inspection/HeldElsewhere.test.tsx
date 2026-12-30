import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import type { InspectionRow } from '../../api';
import { inspection } from '../../messages';
import { lineReview } from '../../messages.review';
import { LeftOutNote } from '../access/TodayQueue';
import { actsHere, RejectElsewhere } from './HeldElsewhere';

const row = (fields: object) =>
  ({ decision: null, recordedVerdict: 'OK', ...fields }) as InspectionRow;
const html = (fields: object) =>
  renderToStaticMarkup(
    <MemoryRouter>
      <RejectElsewhere projectId="p" row={row(fields)} />
    </MemoryRouter>,
  );

describe('다른 검사의 불합격 때문에 재검인 사진', () => {
  it('그 불합격의 검사와 사진을 말하고 그 사진으로 보낸다', () => {
    const there = { run: 'r2', runDisplayName: '오후 2차', photoId: 41, photoName: 'part-41.png' };
    const said = html({ rejectElsewhere: there });
    expect(said).toContain('불합격으로 판정된 같은 사진');
    expect(said).toContain('검사 오후 2차 · part-41.png');
    expect(said).toContain('href="/p/p/operate/inspect/r2"');
    expect(html({ rejectElsewhere: { ...there, disputed: true } })).toContain(
      '서로 다른 같은 사진',
    );
  });
  it('라인 기록이면 그 기록으로 보낸다', () => {
    const said = html({ rejectElsewhere: { lineDecisionId: 'd1', photoName: 'a.png' } });
    expect(said).toContain('라인 검사 · a.png');
    expect(said).toContain('href="/p/p/operate/inspect/line/d1"');
  });
  it('서버가 알려 주지 않으면 아무것도 표시하지 않는다', () => {
    expect(html({})).toBe('');
    expect(html({ rejectElsewhere: null })).toBe('');
  });
  it('목록에 없는 보류만 이 화면에서 판정하라고 말한다', () => {
    const stop = (code: string) => ({ handoutStop: { code, message: '' } });
    expect(actsHere(row(stop('inspection_region_changed')))).toBe(true);
    for (const code of ['drift_hold', 'conflicting_decisions', 'unlinked_reject'])
      expect(actsHere(row(stop(code)))).toBe(false);
    expect(actsHere(row({}))).toBe(false);
  });
});

describe('이견의 안내', () => {
  it('정리만으로 대기가 끝난다고 하지 않고, 어디에서나 두 문장 안에 같은 말을 한다', () => {
    const end =
      '담당자가 양품으로 정리해도 불합격을 낸 사람이 판정을 거두거나 한 사람이 더 양품으로 확인해야 합격이 됩니다.';
    for (const text of [
      inspection.decidedAsDisagreement,
      inspection.rejectedAsDisagreement,
      lineReview.savedDisagreed,
    ]) {
      expect(text).toContain(end);
      expect(text.match(/다\./g)).toHaveLength(2);
    }
  });
});

it('목록에서 뺀 검사와 사진의 수를 한 줄로 말하고 운영 현황의 안내로 보낸다', () => {
  const project = { id: 'p', name: '브래킷' } as never;
  const said = renderToStaticMarkup(
    <MemoryRouter>
      <LeftOutNote leftOut={[{ project, inspections: 2, photos: 1284 }]} />
    </MemoryRouter>,
  );
  expect(said).toContain('브래킷: 읽을 수 없는 검사 2건의 사진 1,284장은 이 목록에 없습니다.');
  expect(said).toContain('href="/p/p/operate#op-notices"');
});
