import { createElement as h } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { StaticRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { describeApproval, describeStep } from './describe';
import { labelChanges, labelReceipt, missingPreview } from './labelPreview';
import { approvalPreview } from './approvalPreview';
import { RunTimeline } from './RunTimeline';
import type { ServerEvent } from './types';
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
      expect(describeApproval(item, emptyTimeline())).toEqual([
        '이름표 미리보기와 확인 상태를 확인할 수 없습니다. 거절한 뒤 다시 미리 보십시오.',
      ]);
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

  // 이미 있는 사진에 이름표를 넣는 가져오기: 7장 중 5장에 넣고(2장은 바꾸고, 그중 1장은 지우고), 2장은 그대로 둔다.
  const onto = {
    ...labelPreview,
    matchedPhotos: 7,
    emptyPhotos: 1,
    duplicatePhotos: 6,
    clipped: 0,
    dropped: 0,
    unmatchedFiles: 0,
    mergedClasses: 0,
    eligiblePhotos: 5,
    eligibleMatches: 5,
    attached: 4,
    new: 1,
    keptConfirmed: 1,
    keptUnconfirmed: 1,
    replaced: 2,
    replacedConfirmed: 1,
    cleared: 1,
    protected: 0,
    repeated: 0,
    skippedCopies: 0,
    addedCopies: 0,
    confirmedEmpty: 1,
    unknownNames: 0,
    faultyLines: 0,
  };
  const card = (change: object) => ({
    ...request,
    target: { ...target, reviewed: true, labelPreview: { ...onto, ...change } },
  });

  it('이미 있는 사진에 넣을 수, 그대로 둘 수, 바꾸거나 지울 수를 카드가 말한다', () => {
    const lines = labelChanges(card({}))!;
    expect(lines.slice(1, 8)).toEqual([
      '사진 7장 중 이름표 자료와 연결된 사진 7장',
      '이름표를 넣을 기존 사진 4장 · 새로 추가할 사진 1장',
      '이미 이름표가 있어 그대로 두는 사진: 확인 1장 · 미확인 1장',
      '이름표를 바꿀 사진 2장 (그중 확인한 사진 1장)',
      '그중 1장은 지금 있는 표시를 지우고 불량 없음으로 저장합니다.',
      '표시 없이 불량 없음으로 확인할 사진 1장',
      '이름표가 없는 사진 1장',
    ]);
    expect(lines.join(' ')).not.toContain('중복 사진');
    expect(labelChanges(card({ skippedCopies: 6 }))).toContain(
      '이미 있는 사진과 같은 사진 6장은 건너뜁니다.',
    );
    expect(labelChanges(card({ addedCopies: 6 }))).toContain(
      '이미 있는 사진과 같은 사진 6장도 하나 더 추가합니다.',
    );
  });
  it('그대로 두는 사진 때문에 줄어든 수를 잘못된 집계로 보지 않고, 맞지 않는 수는 승인하지 않는다', () => {
    // 이미 있는 사진 두 장에는 짝이 없다: 가져올 사진이 아니므로 확인 대기로도 세지 않는다.
    const lines = labelChanges(card({ matchedPhotos: 5 }))!;
    expect(lines.join(' ')).not.toContain('연결되지 않은 사진');
    for (const wrong of [
      { attached: 5 },
      { replacedConfirmed: 3 },
      { cleared: 3 },
      { replaced: 5 },
      { eligibleMatches: 6 },
      { keptConfirmed: undefined },
      { unknownNames: -1 },
    ])
      expect(labelChanges(card(wrong))).toBeNull();
  });
  it.each([
    ['모르는 이름', { unknownNames: 2 }, '정해야 하는 이름이 2개'],
    ['읽을 수 없는 줄', { faultyLines: 3 }, '읽을 수 없는 줄이 3개'],
  ])(
    '%s이 있으면 카드를 승인할 수 없고 가져오기 화면으로 가라는 문장이 있다',
    (_, change, said) => {
      const inProject = (altered: object) => {
        const one = card(altered);
        return { ...one, target: { ...one.target, project_id: 'p' } };
      };
      const item = inProject(change);
      const why = missingPreview(item);
      expect(why).toContain(said);
      expect(why).toContain('‘이름표 가져오기’에서');
      expect(labelChanges(item)).toBeNull();
      expect(approvalPreview(item, 'p')).toEqual({ warning: why });
      expect(describeApproval(item, emptyTimeline())).toEqual([why]);
      const receipt = labelReceipt({ applied: false, labelPreview: { ...onto, ...change } });
      expect(receipt).toContain(why);
      const shown = (target: object) =>
        renderToStaticMarkup(
          h(
            StaticRouter,
            { location: '/' },
            h(RunTimeline, {
              timeline: foldEvents(emptyTimeline(), [
                {
                  type: 'approval',
                  requestId: 'r',
                  text: '',
                  tool: item.tool!,
                  target,
                } as ServerEvent,
              ]),
              state: 'approval',
              project: 'p',
              projectName: '검사',
              choices: {},
              isAdmin: false,
              unavailable: false,
              onAnswer: async () => null,
              onDecide: async () => null,
              onAttach: async () => true,
              onStopTraining: async () => null,
              trainingJob: null,
              settingsHref: '/admin/assistant',
            }),
          ),
        );
      expect(shown(item.target)).toContain(why);
      // 승인할 수 없는 카드의 단추는 어느 작업에서나 눌리지 않는 상태로 그린다.
      const approve = /<button[^>]*disabled=""[^>]*>(<[^>]+>)*승인하고 실행/;
      expect(shown(item.target)).toMatch(approve);
      expect(shown(inProject({}).target)).toContain('승인하고 실행');
      expect(shown(inProject({}).target)).not.toMatch(approve);
    },
  );
  it('파일의 사진이 모두 이미 있어 바꿀 것이 없으면 승인할 것이 없다', () => {
    const nothing = { attached: 0, new: 0, eligiblePhotos: 0, eligibleMatches: 0 };
    const none = { ...nothing, replaced: 0, replacedConfirmed: 0, cleared: 0, emptyPhotos: 0 };
    expect(labelChanges(card(none))).toBeNull();
    expect(missingPreview(card(none))).toContain('새로 추가하거나 바꿀 것이 없습니다.');
  });
  it('저장한 뒤에는 기존 사진에 넣은 수와 바꾸거나 지운 수를 말한다', () => {
    const done = { applied: true, reviewed: true, labelPreview: onto };
    expect(labelReceipt({ ...done, added: 1 }).slice(0, 4)).toEqual([
      '기존 사진 4장에 이름표를 저장하고 사진 1장을 새로 추가했습니다.',
      '이미 이름표가 있어 그대로 둔 사진: 확인 1장 · 미확인 1장',
      '이름표를 바꾼 사진 2장 (그중 확인한 사진 1장)',
      '그중 1장은 있던 표시를 지우고 불량 없음으로 저장했습니다.',
    ]);
    const only = { ...onto, new: 0, eligiblePhotos: 4, eligibleMatches: 4 };
    const [first] = labelReceipt({ ...done, labelPreview: only, added: 0 });
    expect(first).toBe('기존 사진 4장에 이름표를 저장했습니다. 새로 추가한 사진은 없습니다.');
  });
});
