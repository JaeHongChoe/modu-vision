import { describe, expect, it } from 'vitest';
import { approvalPreview } from './approvalPreview';
import type { ApprovalItem } from './timeline';

// 도우미의 승인 카드가 같은 일을 하는 화면만큼 말하는지 (docs/rebuild/assistant-approval-door-2026-12-24.md).
// `it.fails`는 지금 남아 있는 차이다. 고친 사람이 그 표시를 지운다. 준비가 맞는지는 바로 앞의 시험이 따로 확인한다.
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
const lines = (item: ApprovalItem) => approvalPreview(item, P).lines ?? [];

describe('AD-3 박스 없는 사진의 확인', () => {
  const item = card('put_annotation', {
    photo_id: 'p_1',
    reviewed: true,
    classChange: {
      task: 'detection',
      unit: 'box',
      photoCount: 1,
      boxCount: 0,
      changes: [],
      unchanged: 0,
      moved: [],
    },
  });
  it('카드는 확인 완료로 표시한다고 말한다', () => {
    expect(lines(item)).toContain('저장하면서 확인 완료로 표시합니다.');
  });
  it('AD-3: 불량 없음으로 확인한다는 것을 말한다', () => {
    expect(lines(item).join(' ')).toContain('불량 없음');
  });
});

describe('AD-9 표시가 없는 사진까지 확인 완료로 가져오기', () => {
  const item = card('import_staged_labels', {
    format: 'labelme',
    applying: true,
    reviewed: true,
    reviewEmpty: true,
    labelPreview: {
      photos: 7,
      matchedPhotos: 7,
      emptyPhotos: 2,
      duplicatePhotos: 0,
      unmatchedFiles: 0,
      mergedClasses: 0,
      clipped: 0,
      dropped: 0,
    },
  });
  it('카드는 이름표가 없는 사진의 수를 말한다', () => {
    expect(lines(item)).toContain('이름표가 없는 사진 2장');
  });
  it.fails('AD-9: 그 사진을 불량 없음으로 확인한다는 것을 말한다', () => {
    expect(lines(item).join(' ')).toContain('불량 없음');
  });
});

// AD-7(합격이 쉬워지는 값)의 카드는 없다. 서버가 거절하거나 결과 화면에서 사람이 바꾼다 (R148).
describe('AD-10 판정 규칙을 바꾸는 카드', () => {
  const edit = (previous: Record<string, unknown>, next: Record<string, unknown>) =>
    card('patch_project', { projectName: '정기 점검', previousProject: previous, ...next });
  const stricter = edit({ reviewThreshold: 0.6 }, { reviewThreshold: 0.9 });
  const normal = edit({ normalLabel: '양품' }, { normalLabel: '긁힘' });
  it('카드는 앞뒤의 값을 말한다', () => {
    expect(lines(stricter)).toContain('재검 기준값 · 0.6 → 0.9');
    expect(lines(normal)).toContain('양품 이름표 · ‘양품’ → ‘긁힘’');
  });
  it('AD-10: 다른 종류를 모두 불량으로 보며 진행 중인 검사를 확인해야 한다고 말한다', () => {
    expect(lines(normal).join(' ')).toContain('이 이름표가 아닌 종류는 모두 불량으로 봅니다.');
    expect(lines(normal).join(' ')).toContain('진행 중인 검사가 있으면 판정을 확인하십시오.');
    expect(lines(stricter).join(' ')).not.toContain('불량으로 봅니다');
  });
});
