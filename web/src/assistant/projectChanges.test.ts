import { expect, it } from 'vitest';
import { projectChanges } from './projectChanges';
import { describeApproval } from './describe';
import { emptyTimeline, foldEvents, openApproval } from './timeline';

const scope = { project_id: 'p', projectName: '검사 준비' };
/** 판정 기준을 바꾸는 저장은 화면에서도 카드에서도 조기 허용을 끝낸다 */
const release = '담당자의 조기 허용을 해제합니다.';

it('프로젝트 설정 승인 전후의 이름, 초기화와 0을 구분한다', () => {
  const timeline = foldEvents(emptyTimeline(), [
    {
      type: 'approval',
      tool: 'patch_project',
      text: '프로젝트 설정 변경 작업을 승인하시겠습니까?',
      requestId: 'edit',
      target: {
        ...scope,
        previousProject: {
          name: scope.projectName,
          normalLabel: '양품',
          missRateTarget: 0.025,
          targetReviewShare: 0.12,
          directionEnabled: true,
          reviewThreshold: null,
          variant: '양불',
        },
        name: '부품 검사',
        normalLabel: null,
        missRateTarget: null,
        targetReviewShare: 0,
        directionEnabled: false,
        reviewThreshold: 0.83275,
        variant: null,
      },
    },
  ]);
  const lines = describeApproval(openApproval(timeline)!, timeline);
  expect(lines.slice(0, 7)).toEqual([
    '프로젝트 이름 · ‘검사 준비’ → ‘부품 검사’',
    '양품 이름표 · ‘양품’ → 지정 해제',
    '놓친 불량 비율 목표 · 2.5% → 기본값(5%)',
    '확인으로 보낼 양품 비율 · 12% → 0%',
    '방향 표시 · 사용 → 사용 안 함',
    '재검 기준값 · 기본값 → 0.83275',
    '검사 구분 · ‘양불’ → 지정 해제',
  ]);
  expect(lines.join(' ')).toContain('조기 허용을 해제합니다.');
  expect(lines.join(' ')).toContain('다음 학습부터 적용됩니다.');
});

it('판정 기준을 되돌리는 카드는 저장된 값과 적용될 값을 함께 적는다', () => {
  const target = { ...scope, reviewThreshold: null, previousProject: { reviewThreshold: 0.9 } };
  expect(projectChanges({ ...target, defaultReviewThreshold: 0.8 })).toEqual([
    '재검 기준값 · 0.9 → 기본값(0.8)',
    release,
  ]);
  // 값을 함께 저장하지 않은 이전 기록
  expect(projectChanges(target)).toEqual(['재검 기준값 · 0.9 → 기본값', release]);
});

it('바뀌지 않는 값은 현재 설정과 같다고만 말한다', () => {
  const same = '현재 설정과 같습니다.';
  for (const missRateTarget of [0.05, null])
    expect(
      projectChanges({ ...scope, missRateTarget, previousProject: { missRateTarget: 0.05 } }),
    ).toEqual(['놓친 불량 비율 목표 · 5% · ' + same]);
  expect(
    projectChanges({
      ...scope,
      normalLabel: '양품',
      targetReviewShare: 0.2,
      previousProject: { normalLabel: '양품', targetReviewShare: 0.1 },
    }),
  ).toEqual([
    '양품 이름표 · ‘양품’ · ' + same,
    '확인으로 보낼 양품 비율 · 10% → 20%',
    '확인으로 보낼 양품 비율은 다음 학습부터 적용됩니다.',
    release,
  ]);
});

it('승인 값이 없거나 범위와 대상 이름이 다르면 승인할 수 없다', () => {
  for (const target of [
    { ...scope, name: '새 이름' },
    { ...scope, name: '새 이름', previousProject: { name: '다른 이름' } },
    { ...scope, previousProject: { directionEnabled: true } },
    { ...scope, directionEnabled: true, previousProject: {} },
    { ...scope, missRateTarget: 0.8, previousProject: { missRateTarget: 0.1 } },
    { ...scope, missRateTarget: 0.1, previousProject: { missRateTarget: '0.1' } },
    { ...scope, variant: null, previousProject: { variant: '양불' }, invalid: '값' },
  ])
    expect(projectChanges(target)).toBeNull();
});

it('현장 설정을 함께 승인하면 생략한 기한을 유지하고 다른 기준값을 거부한다', () => {
  const expected = {
    fieldPendingHours: 48,
    fieldAuditPercent: 5,
    goodOnlyStartingMode: 'hold_until_verified',
  };
  const target = {
    ...scope,
    previousProject: { fieldSettings: expected, targetReviewShare: 0.1 },
    targetReviewShare: 0.12,
    fieldSettings: { fieldAuditPercent: 10, goodOnlyStartingMode: 'hold_until_verified', expected },
  };
  const lines = projectChanges(target)?.join(' ');
  expect(lines).toContain('5% → 10%');
  expect(lines).toContain('48시간 · 현재 설정과 같습니다.');
  expect(lines).toContain('10% → 12%');
  expect(
    projectChanges({
      ...target,
      fieldSettings: { ...target.fieldSettings, expected: { ...expected, fieldPendingHours: 24 } },
    }),
  ).toBeNull();
  // 목표가 지금 값과 같으면 서버가 요청에서 뺀다. 카드에는 현장 설정만 남는다.
  const alone = projectChanges({
    ...scope,
    previousProject: { fieldSettings: expected },
    fieldSettings: target.fieldSettings,
  });
  expect(alone).toContain('표본 확인 비율 · 5% → 10%');
  expect(alone).not.toContain(release);
  expect(
    projectChanges({
      ...scope,
      previousProject: {
        fieldSettings: { ...expected, goodOnlyStartingMode: 'pass_while_unverified' },
      },
      fieldSettings: {
        ...target.fieldSettings,
        expected: { ...expected, goodOnlyStartingMode: 'pass_while_unverified' },
      },
    }),
  ).toContain(release);
});

it('이전 버전이 저장한 느슨한 목표는 저장된 값에서 바뀐다고 적는다', () => {
  expect(
    projectChanges({
      ...scope,
      missRateTarget: 0.05,
      previousProject: { missRateTarget: 0.2 },
    })![0],
  ).toBe('놓친 불량 비율 목표 · 20% → 5%');
});
