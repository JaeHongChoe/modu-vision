import { describe, expect, it } from 'vitest';
import { region } from '../messages.region';
import {
  bodyOf,
  codeAt,
  draftOf,
  emptyDraft,
  maskedCount,
  moveShape,
  moveVertex,
  outsidePath,
  problems,
  rectFromDrag,
  sameDraft,
  vertices,
  type RegionDraft,
} from './region';

it('종류 분류로 바꿔도 이전 영역 평가의 놓친 불량을 남기고 미측정을 0장으로 바꾸지 않는다', () => {
  const record = { evaluated: 44, originalTotal: 44, missed: 1, falseRejects: 0, review: 22 };
  expect(region.status.sortingAssessment(record)).toContain(
    '이전 양품·불량 평가에서 놓친 불량 1장',
  );
  expect(region.status.sortingAssessment({ ...record, missed: null })).not.toContain(
    '놓친 불량 0장',
  );
  expect(region.status.sortingAssessment({ ...record, missed: null })).not.toContain('과검출');
  expect(region.status.originalScope({ regionHold: 'inspection_region_normal_changed' })).toBe(
    '학습 당시 이름표',
  );
  expect(region.status.hold.inspection_region_missed).toContain(
    '놓친 사진의 이름표와 검사 영역을 확인하십시오.',
  );
});

const box = rectFromDrag([0.1, 0.1], [0.6, 0.6])!;

describe('검사 영역 계산', () => {
  it('끈 두 점은 순서와 관계없이 같은 사각형이 되고, 너무 작으면 버린다', () => {
    expect(rectFromDrag([0.6, 0.6], [0.1, 0.1])).toEqual(box);
    expect(rectFromDrag([0.1, 0.1], [0.102, 0.5])).toBeNull();
    expect(rectFromDrag([-0.2, 0.5], [1.4, 0.9])?.points).toEqual([
      [0, 0.5],
      [1, 0.9],
    ]);
  });

  it('사각형의 꼭짓점을 옮기면 마주 보는 모서리는 그대로다', () => {
    expect(vertices(box)).toHaveLength(4);
    const moved = moveVertex(box, 2, [0.8, 0.7]);
    expect(moved.points).toEqual([
      [0.1, 0.1],
      [0.8, 0.7],
    ]);
    // 마주 보는 모서리를 넘어 끌어도 사각형이다
    expect(moveVertex(box, 0, [0.9, 0.9]).points).toEqual([
      [0.6, 0.6],
      [0.9, 0.9],
    ]);
  });

  it('도형을 옮겨도 사진 밖으로 나가지 않는다', () => {
    expect(moveShape(box, 0.7, -0.5).points).toEqual([
      [0.5, 0],
      [1, 0.5],
    ]);
  });

  it('검사 영역 밖 경로는 사진 전체에서 검사 영역을 뺀다', () => {
    expect(outsidePath([box])).toBe('M0 0H1V1H0ZM0.1 0.1L0.6 0.1L0.6 0.6L0.1 0.6Z');
  });

  it('점마다 서버 raster와 같은 우선순위로 검사·재검·가림을 정한다', () => {
    const d: RegionDraft = {
      include: [box],
      outside: 'mask',
      outsideReason: '지그',
      exclude: [
        { ...rectFromDrag([0.2, 0.2], [0.4, 0.4])!, handling: 'mask', name: '', reason: '인쇄' },
        { ...rectFromDrag([0.3, 0.3], [0.35, 0.35])!, handling: 'review', name: '', reason: '' },
      ],
    };
    expect(codeAt(d, [0.5, 0.5])).toBe(0);
    expect(codeAt(d, [0.9, 0.9])).toBe(2);
    expect(codeAt(d, [0.25, 0.25])).toBe(2);
    expect(codeAt(d, [0.32, 0.32])).toBe(1);
    expect(codeAt({ ...d, outside: 'review' }, [0.9, 0.9])).toBe(1);
    expect(codeAt(emptyDraft(), [0.9, 0.9])).toBe(0);
    expect(maskedCount(d)).toBe(2);
  });

  it('가리는 곳에는 사유가 있어야 저장할 수 있다', () => {
    const d: RegionDraft = {
      include: [box],
      outside: 'mask',
      outsideReason: ' ',
      exclude: [{ ...box, handling: 'mask', name: '', reason: '' }],
    };
    expect(problems(d)).toEqual(['outsideReason', 'reason:0']);
    // 검사 영역이 없으면 밖 처리는 쓰지 않는다
    expect(problems({ ...d, include: [], exclude: [] })).toEqual([]);
  });

  it('저장 본문은 쓰지 않는 사유를 비우고, 서버 영역에서 같은 초안을 만든다', () => {
    const d: RegionDraft = {
      include: [box],
      outside: 'review',
      outsideReason: '남은 글',
      exclude: [{ ...box, handling: 'review', name: ' 인쇄 ', reason: '쓰지 않음' }],
    };
    const body = bodyOf(d, 3, ' 메모 ');
    expect(body).toMatchObject({
      expectedRevision: 3,
      outside: 'review',
      outsideReason: null,
      note: '메모',
    });
    expect(body.exclude[0]).toMatchObject({ name: '인쇄', reason: null, handling: 'review' });
    const back = draftOf(body);
    expect(sameDraft(back, d)).toBe(true);
    expect(sameDraft(back, { ...d, include: [] })).toBe(false);
  });
});

it('읽을 수 없는 평가와 시험 사진이 없는 모델을 구분합니다', () => {
  expect(region.status.incompleteTitle).toContain('자동 합격 보류');
  expect(region.status.incomplete(true)).toContain('다시 평가');
  const allGood = { originalTotal: 10, evaluated: 10, missed: null, falseRejects: 3 };
  expect(region.status.checkDefects(allGood)).toBe(true);
  expect(region.status.incomplete(true, allGood)).toContain('불량 사진을 포함해 다시 학습');
  expect(region.status.checkDefects({ ...allGood, evaluated: 9 })).toBe(false);
  expect(region.status.incomplete(true, { ...allGood, falseRejects: null })).toContain('원본 사진');
  expect(region.status.incomplete(false)).toContain('복구');
  expect(region.status.incomplete(false)).not.toContain('시험 사진이 없어');
  expect(
    region.status.evaluation({ originalTotal: 10, evaluated: 10, missed: null }),
  ).not.toContain('놓친 불량 0장');
});

it('영역을 정하기 전의 안쪽 번호 0은 문장에 적지 않는다', () => {
  const { evaluated, reevaluated } = region.status;
  for (const say of [(r: number) => evaluated('모델', r), reevaluated]) {
    expect(say(0)).not.toMatch(/판 ?0|0/);
    expect(say(2)).toContain('판 2');
  }
});
