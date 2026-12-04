import { describe, expect, it } from 'vitest';
import { describeApproval, describeStep } from './describe';
import { invalidationsFor } from './sync';
import { emptyTimeline, foldEvents, toolTitle, type StepItem } from './timeline';
import { call, ok } from './testEvents';
import type { ServerEvent } from './types';

const P = 'a1b2c3d4';
const stepOf = (events: ServerEvent[]) =>
  foldEvents(emptyTimeline(), events).items.find(
    (i): i is StepItem => i.kind === 'step',
  ) as StepItem;
const labels = foldEvents(emptyTimeline(), []);

describe('새 경로의 표시 이름과 진행', () => {
  it('영역 분할·폴더 검사·모델 패키지 도구의 이름이 있다', () => {
    for (const tool of [
      'put_mask',
      'inspect_folder',
      'inspect_uploaded',
      'inspection_status',
      'inspection_results',
      'review_inspection',
      'cancel_inspection',
      'copy_inspection',
      'inspection_csv',
      'download_model_package',
    ])
      expect(toolTitle(tool), tool).not.toBe('서버 작업');
  });

  it('검사 진행은 상태와 처리한 장수, 판정별 수, 확정을 기다리는 재검 수로 말한다', () => {
    const s = stepOf([
      call('inspection_status'),
      ok('inspection_status', {
        id: 'r1',
        state: 'running',
        mode: 'inspection',
        total: 40,
        processed: 12,
        counts: { OK: 9, NG: 1, REVIEW: 2 },
        reviewCount: 2,
      }),
    ]);
    expect(describeStep(s, labels)).toEqual({
      title: '검사 진행 확인',
      lines: ['검사 중 · 40장 중 12장 처리', '합격 9장', '불합격 1장', '재검 2장', '재검 대기 2장'],
    });
  });

  it('검사 시작·재검 확정·내려받기·마스크 저장은 한 줄로 말한다', () => {
    expect(
      describeStep(stepOf([call('inspect_folder'), ok('inspect_folder', { id: 'r1' })]), labels)
        .lines[0],
    ).toContain('검사를 시작했습니다');
    expect(
      describeStep(stepOf([call('review_inspection'), ok('review_inspection', {})]), labels).lines,
    ).toEqual(['재검 사진의 판정을 확정해 기록했습니다.']);
    expect(
      describeStep(
        stepOf([
          call('download_model_package'),
          ok('download_model_package', { downloadUrl: '/x' }),
        ]),
        labels,
      ).lines[0],
    ).toContain('도우미는 내용을 보지 않습니다');
    expect(describeStep(stepOf([call('put_mask'), ok('put_mask', {})]), labels).lines).toEqual([
      '결함 마스크를 저장했습니다.',
    ]);
  });

  it('검사 중지와 복사는 승인 카드가 무엇이 바뀌는지 말한다', () => {
    const approval = (tool: string) =>
      describeApproval(
        {
          kind: 'approval',
          id: 'a',
          requestId: 'r',
          text: '',
          tool,
          target: {},
          photoCount: null,
          modelCount: null,
          recoverable: null,
          decision: null,
        },
        labels,
      );
    expect(approval('cancel_inspection')[0]).toContain('검사를 중지합니다');
    expect(approval('copy_inspection')[0]).toContain('판정별 폴더로 복사합니다');
  });
});

describe('도우미가 검사를 바꾸면 검사 화면이 다시 읽는다', () => {
  const keys = (events: ServerEvent[]) => invalidationsFor(events, P).map((k) => JSON.stringify(k));
  it('검사 시작·진행·재검 확정·중지는 검사 목록과 행을 다시 읽는다', () => {
    for (const tool of [
      'inspect_folder',
      'inspection_status',
      'review_inspection',
      'cancel_inspection',
    ])
      expect(keys([ok(tool, {})]), tool).toEqual(
        expect.arrayContaining([
          '["inspections","a1b2c3d4"]',
          '["inspection","a1b2c3d4"]',
          '["inspectionRows","a1b2c3d4"]',
        ]),
      );
  });
  it('마스크를 저장하면 사진 목록과 결과를 다시 읽는다', () => {
    expect(keys([ok('put_mask', {})])).toEqual(
      expect.arrayContaining(['["dataset","a1b2c3d4"]', '["results","a1b2c3d4"]']),
    );
  });
});
