import { describe, expect, it } from 'vitest';
import { approvalPreview } from './approvalPreview';
import type { ApprovalItem } from './timeline';

const P = 'a1b2c3d4';
const card = (tool: string, target: Record<string, unknown>): ApprovalItem => ({
  kind: 'approval',
  id: 'e1',
  requestId: 'r1',
  text: '승인하시겠습니까?',
  tool,
  target: { project_id: P, ...target } as ApprovalItem['target'],
  photoCount: 10,
  modelCount: 0,
  recoverable: null,
  decision: null,
});

describe('분류 변경 승인 카드', () => {
  it('사진 수와 기존 분류 → 새 분류를 보인다', () => {
    const item = card('bulk_move', {
      label: '양품',
      destinationNormal: true,
      ids: ['p_1', 'p_2', 'p_3'],
      photoNames: { p_1: 'a.png', p_2: 'b.png', p_3: 'c.png' },
      classChange: {
        task: 'classification',
        unit: 'photo',
        photoCount: 3,
        changes: [
          { from: null, to: '양품', count: 1 },
          { from: '불량', to: '양품', count: 1 },
        ],
        unchanged: 1,
      },
    });
    expect(approvalPreview(item, P).photos).toEqual([
      { id: 'p_1', name: 'a.png' },
      { id: 'p_2', name: 'b.png' },
      { id: 'p_3', name: 'c.png' },
    ]);
    expect(approvalPreview(item, P).lines).toEqual([
      '사진 3장의 분류를 바꿉니다.',
      '‘이름표 없음’ → ‘양품’ · 사진 1장',
      '‘불량’ → ‘양품’ · 사진 1장',
      '대상 이름표는 양품으로 지정되어 있습니다.',
      '이미 같은 이름표인 사진 1장은 그대로 둡니다.',
      '바뀐 분류는 다음 학습의 정답으로 쓰입니다.',
    ]);
  });

  it('양품·불량 검사는 역할 이름으로, 박스는 박스 수로 보인다', () => {
    const anomaly = card('patch_photo', {
      photo_id: 'p_1',
      classChange: {
        task: 'anomaly',
        unit: 'photo',
        photoCount: 1,
        changes: [{ from: 'defect', to: 'good', count: 1 }],
        unchanged: 0,
      },
    });
    expect(approvalPreview(anomaly, P).lines?.[1]).toBe('‘불량’ → ‘양품’ · 사진 1장');
    const boxes = card('put_annotation', {
      photo_id: 'p_1',
      reviewed: true,
      classChange: {
        task: 'detection',
        unit: 'box',
        photoCount: 1,
        boxCount: 2,
        changes: [
          { from: null, to: '찍힘', count: 1 },
          { from: '긁힘', to: '찍힘', count: 1 },
          { from: '오염', to: null, count: 1 },
        ],
        unchanged: 1,
        moved: [],
      },
    });
    expect(approvalPreview(boxes, P).lines).toEqual([
      '사진 1장의 박스를 저장합니다.',
      '새 박스 ‘찍힘’ · 1개',
      '‘긁힘’ → ‘찍힘’ · 박스 1개',
      '지우는 박스 ‘오염’ · 1개',
      '분류와 위치·크기가 그대로인 박스 1개',
      '저장하면서 확인 완료로 표시합니다.',
      '바뀐 분류는 다음 학습의 정답으로 쓰입니다.',
    ]);
  });

  it('분류는 그대로이고 위치·크기만 바뀐 박스를 전후와 함께 보인다 (보안 검토 RV-9)', () => {
    const moved = card('put_annotation', {
      photo_id: 'p_1',
      reviewed: false,
      classChange: {
        task: 'detection',
        unit: 'box',
        photoCount: 1,
        boxCount: 1,
        changes: [],
        unchanged: 0,
        moved: [
          { cls: '긁힘', before: { x: 1, y: 1, w: 4, h: 4 }, after: { x: 0, y: 0, w: 1, h: 1 } },
        ],
      },
    });
    expect(approvalPreview(moved, P).lines).toEqual([
      '사진 1장의 박스를 저장합니다.',
      '분류는 바뀌지 않습니다.',
      '위치·크기가 바뀌는 박스 1개',
      '‘긁힘’ · 위치 (1, 1) 크기 4×4 → 위치 (0, 0) 크기 1×1',
      '바뀐 박스 위치와 크기는 다음 학습의 정답으로 쓰입니다.',
    ]);
    // 아무것도 바꾸지 않는 저장의 카드와 다르다.
    const same = card('put_annotation', {
      photo_id: 'p_1',
      classChange: {
        task: 'detection',
        unit: 'box',
        photoCount: 1,
        boxCount: 1,
        changes: [],
        unchanged: 1,
        moved: [],
      },
    });
    expect(approvalPreview(same, P).lines).toEqual([
      '사진 1장의 박스를 저장합니다.',
      '분류는 바뀌지 않습니다.',
      '분류와 위치·크기가 그대로인 박스 1개',
    ]);
    const turned = card('put_annotation', {
      photo_id: 'p_1',
      classChange: {
        task: 'detection',
        unit: 'box',
        photoCount: 1,
        boxCount: 1,
        changes: [],
        unchanged: 0,
        moved: [
          {
            cls: '긁힘',
            before: {
              x: 6,
              y: 7,
              w: 8,
              h: 2,
              rotated: { cx: 10, cy: 8, width: 8, height: 2, angle: 0, direction: true },
            },
            after: {
              x: 6,
              y: 7,
              w: 8,
              h: 2,
              rotated: { cx: 10, cy: 8, width: 8, height: 2, angle: 0, direction: false },
            },
          },
        ],
      },
    });
    const lines = approvalPreview(turned, P).lines ?? [];
    expect(
      lines.some((line) => line.includes('머리 방향 정방향') && line.includes('머리 방향 역방향')),
    ).toBe(true);
    expect(lines.some((line) => line.includes('각도 0°') && line.includes('회전 중심'))).toBe(true);
    // 서버가 위치·크기 비교를 보내지 않으면 카드를 만들지 않는다.
    const withoutMoved = { ...(same.target.classChange as Record<string, unknown>) };
    delete withoutMoved.moved;
    expect(
      approvalPreview({ ...same, target: { ...same.target, classChange: withoutMoved } }, P),
    ).toHaveProperty('warning');
  });

  it('분류가 그대로인 부품 키 변경은 그렇다고 말한다', () => {
    const item = card('patch_photo', {
      photo_id: 'p_1',
      groupKey: '묶음',
      classChange: {
        task: 'classification',
        unit: 'photo',
        photoCount: 1,
        changes: [],
        unchanged: 0,
      },
    });
    expect(approvalPreview(item, P).lines).toEqual([
      '사진 1장의 정보를 바꿉니다.',
      '분류는 바뀌지 않습니다.',
      '부품 키 · 묶음',
    ]);
  });

  it('서버가 확인한 요약이 없거나 맞지 않으면 승인하지 말라고 안내한다', () => {
    const missing =
      '바꿀 사진과 분류를 확인할 수 없습니다. 거절한 뒤 사진 목록을 다시 읽고 요청하십시오.';
    expect(approvalPreview(card('bulk_move', { label: '양품' }), P)).toEqual({ warning: missing });
    const wrong = card('bulk_move', {
      ids: ['p_1'],
      photoNames: { p_1: 'a.png' },
      classChange: {
        task: 'classification',
        unit: 'photo',
        photoCount: 5,
        changes: [{ from: '불량', to: '양품', count: 1 }],
        unchanged: 0,
      },
    });
    expect(approvalPreview(wrong, P)).toEqual({ warning: missing });
  });

  it('한꺼번에 바꿀 사진의 이름이 하나라도 없으면 승인하지 못한다', () => {
    const missing =
      '바꿀 사진과 분류를 확인할 수 없습니다. 거절한 뒤 사진 목록을 다시 읽고 요청하십시오.';
    const change = (target: Record<string, unknown>, decision: ApprovalItem['decision'] = null) =>
      approvalPreview(
        {
          ...card('bulk_move', {
            label: '양품',
            classChange: {
              task: 'classification',
              unit: 'photo',
              photoCount: 2,
              changes: [{ from: '불량', to: '양품', count: 2 }],
              unchanged: 0,
            },
            ...target,
          }),
          decision,
        },
        P,
      );
    const ids = ['p_1', 'p_2'];
    expect(change({ ids, photoNames: { p_1: 'a.png', p_2: 'b.png' } }).warning).toBeUndefined();
    for (const target of [
      {},
      { ids },
      { ids, photoNames: { p_1: 'a.png' } },
      { ids, photoNames: { p_1: 'a.png', p_2: ' ' } },
      { ids: ['p_1'], photoNames: { p_1: 'a.png' } },
    ])
      expect(change(target)).toEqual({ warning: missing });
    // 사진 이름을 보내기 전에 결정한 기록은 장수로 보인다.
    expect(change({}, 'approved').lines).toContain('사진 2장의 분류를 바꿉니다.');
  });
});
