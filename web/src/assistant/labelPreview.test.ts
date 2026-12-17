import { describe, expect, it } from 'vitest';
import { describeApproval, describeStep } from './describe';
import { labelChanges, labelReceipt, missingPreview } from './labelPreview';
import { invalidationsFor } from './sync';
import { emptyTimeline, foldEvents, type StepItem, type ApprovalItem } from './timeline';
import { call, failed, ok } from './testEvents';

const labelPreview = {
  photos: 7,
  matchedPhotos: 5,
  emptyPhotos: 2,
  duplicatePhotos: 3,
  unmatchedFiles: 4,
  mergedClasses: 1,
  clipped: 6,
  dropped: 2,
};
const target = { format: 'labelme', applying: true, reviewed: false, labelPreview };
const request: ApprovalItem = {
  kind: 'approval',
  tool: 'import_staged_labels',
  id: 'a',
  requestId: 'r',
  text: '',
  decision: null,
  photoCount: 100,
  modelCount: 0,
  recoverable: null,
  target,
};

describe('도우미가 미리 본 이름표의 적용 범위', () => {
  it('미리 본 자료가 바뀌었을 때 다른 작업이 진행 중이라고 단정하지 않는다', () => {
    const tool = 'import_labels_folder';
    const timeline = foldEvents(emptyTimeline(), [call(tool), failed(tool, 409)]);
    const step = timeline.items.find((i): i is StepItem => i.kind === 'step')!;
    expect(describeStep(step, timeline).lines).toEqual([
      '현재 상태에서는 이 작업을 실행할 수 없습니다.',
    ]);
  });
  it('프로젝트 전체 사진 수와 미리 본 사진 수를 분리해 빈 이름표·짝·잘림·누락·중복·합치기를 알린다', () => {
    expect(describeApproval(request, emptyTimeline())).toEqual([
      '파일 형식 · LabelMe',
      '사진 7장 중 이름표 자료와 연결된 사진 5장',
      '연결되지 않은 사진 2장은 확인 대기로 남습니다.',
      '짝을 찾지 못한 파일 4개',
      '이름표가 없는 사진 2장',
      '가장자리에서 잘라 가져올 도형 6개',
      '제외할 도형 2개 · 해당 사진은 확인 대기로 남습니다.',
      '중복 사진 3장',
      '기존 이름표와 이름이 겹치는 종류 1개',
      '확인하지 않은 이름표로 가져오기 (권장)',
      '가져온 뒤에도 사람이 한 장씩 확인해야 학습에 쓰입니다.',
    ]);
  });
  it('확인 상태, 형식과 집계가 확실하지 않거나 첨부만 미리 보면 적용을 허용하지 않는다', () => {
    for (const altered of [
      { ...target, reviewed: undefined },
      { ...target, format: '다른 형식' },
      { ...target, applying: false },
      { ...target, labelPreview: undefined },
      ...[
        { photos: 0 },
        { matchedPhotos: 8 },
        { matchedPhotos: 4, emptyPhotos: 2 },
        { duplicatePhotos: -1 },
        { emptyPhotos: 8 },
        { clipped: 0.2 },
        { dropped: undefined },
      ].map((change) => ({ ...target, labelPreview: { ...labelPreview, ...change } })),
    ]) {
      const item = { ...request, target: altered };
      expect(labelChanges(item)).toBeNull();
      expect(describeApproval(item, emptyTimeline())).toEqual([missingPreview]);
    }
  });
  it('서버 폴더의 미리보기는 별도 승인하고 확인한 자료의 즉시 학습과 건너뛸 이름을 경고한다', () => {
    const folder = { ...request, tool: 'import_labels_folder' };
    expect(labelChanges(folder)).toBeNull();
    const source = {
      ...target,
      folder: '입력',
      mapping: { '점/작음': '점', 누락: null },
      firstCornerAtHead: true,
      reviewed: true,
      previewToken: '가려야 할 값',
    };
    const apply = labelChanges({ ...folder, target: source })!;
    expect(apply).toContain('입력 폴더 · 입력');
    expect(apply).toContain("'점/작음' → '점'");
    expect(apply).toContain("'누락' → 건너뛰기");
    expect(apply.join(' ')).toContain('첫 꼭짓점을 머리 쪽으로');
    expect(apply.join(' ')).not.toContain('가려야 할 값');
    expect(apply.slice(-2)).toEqual([
      '확인한 이름표로 가져오기',
      '검토를 마친 자료만 승인하십시오. 확인한 상태로 저장된 사진은 바로 학습에 쓰입니다.',
    ]);
    const preview = labelChanges({
      ...folder,
      target: { ...source, applying: false, labelPreview: undefined },
    })!;
    expect(preview).toContain('미리보기만 합니다. 가져오기는 따로 승인합니다.');
    expect(preview.join(' ')).not.toContain('바로 학습');
  });
  it.each([
    [7, 2],
    [6, 1],
    [5, 0],
  ] as const)(
    '연결된 %i장 중 실제 표시가 없는 사진만 따로 설명한다',
    (matchedPhotos, linkedEmpty) => {
      const preview = { ...labelPreview, matchedPhotos };
      const warning = '파일이 연결됐지만 적용할 이름표가 없습니다.';
      const lines = labelChanges({ ...request, target: { ...target, labelPreview: preview } })!;
      const receipt = labelReceipt({ applied: false, labelPreview: preview });
      for (const view of [lines, receipt]) {
        expect(view).toContain('이름표가 없는 사진 2장');
        if (linkedEmpty)
          expect(view).toContain(
            `그중 ${linkedEmpty}장은 ${warning} 빠진 표시가 없는지 확인하십시오.`,
          );
        else expect(view.join(' ')).not.toContain(warning);
      }
    },
  );
  it('연결된 사진이 없어도 가져오기 전임을 명시하고 저장 이후에만 자료 화면을 연결한다', () => {
    const tool = 'import_labels_folder';
    for (const applied of [false, true]) {
      const event = ok(tool, {
        labelPreview: { ...labelPreview, matchedPhotos: 0, emptyPhotos: labelPreview.photos },
        added: 4,
        skippedCount: 3,
        reviewed: false,
        applied,
      });
      const timeline = foldEvents(emptyTimeline(), [call(tool), event]);
      const step = timeline.items.find((i): i is StepItem => i.kind === 'step')!;
      const { lines } = describeStep(step, timeline);
      if (!applied) {
        expect(lines).toContain('이름표 없이 사진만 가져옵니다.');
        expect(lines).toContain('이름표가 없는 사진 7장');
        expect(lines.join(' ')).not.toContain('파일이 연결됐지만');
        expect(lines).toContain('아직 프로젝트에 가져오지 않았습니다.');
        expect(step.link).toBeNull();
        expect(invalidationsFor([event], 'p')).toEqual([]);
      } else {
        expect(lines).toEqual([
          '가져온 사진 4장',
          '가져오지 않은 파일 3개',
          '학습 전에 사진마다 이름표를 검토하십시오.',
        ]);
        expect(step.link).toBe('data');
        expect(invalidationsFor([event], 'p')).toContainEqual(['dataset', 'p']);
      }
    }
    expect(labelReceipt({ applied: true }).join(' ')).not.toContain('0장');
  });
});
