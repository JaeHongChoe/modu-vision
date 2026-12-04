import { expect, test } from 'vitest';
import { describeApproval } from './describe';
import { emptyTimeline, foldEvents, openApproval } from './timeline';
import { invalidationsFor } from './sync';

test('renders exactly the available override preview fields, including false and zero', () => {
  const timeline = foldEvents(emptyTimeline(), [
    {
      type: 'approval',
      text: '예외 변경',
      requestId: 'request',
      target: {
        project_id: 'p',
        model_id: 'm',
        enabled: false,
        reason: 'no_independent_defect_check',
        threshold: 0,
      },
      projectPhotoCount: 6,
      projectModelCount: 1,
    },
  ]);
  const approval = openApproval(timeline);
  expect(approval?.tool).toBe('anomaly_auto_ok');
  expect(describeApproval(approval!, timeline)).toEqual([
    '허용 해제',
    '대상 프로젝트 p',
    '대상 모델 m',
    '프로젝트 사진 6장',
    '프로젝트 모델 1개',
    '시험에 점수를 계산한 불량 사진이 없습니다.',
    '판정 기준 0',
  ]);
  expect(
    invalidationsFor(
      [
        {
          type: 'result',
          text: '',
          operationId: 'anomaly_auto_ok_api_v2_test_put',
          result: { modelId: 'm' },
        },
      ],
      'p',
    ),
  ).toEqual([['results', 'p']]);
});
