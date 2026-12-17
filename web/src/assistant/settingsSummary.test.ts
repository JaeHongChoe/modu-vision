import { describe, expect, it } from 'vitest';
import { describeApproval, describeStep } from './describe';
import { emptyTimeline, foldEvents, openApproval, toolTitle, type StepItem } from './timeline';
import { gpuSummary, gpuChange, roleName, stepScope } from './settingsSummary';
import { call, ok } from './testEvents';
import { invalidationsFor } from './sync';

const target = {
  scope: '설치 서버 전체',
  current: { allowedGpuIndices: null, maxConcurrentJobs: 2 },
  allowedGpuIndices: [],
  maxConcurrentJobs: 3,
};
describe('도우미의 운영·관리 확인', () => {
  it('열린 프로젝트에 관계없이 서버 공통 설정에는 이전 값과 다음 값을 모두 적는다', () => {
    const t = foldEvents(emptyTimeline(), [
      { type: 'approval', text: '변경 승인', requestId: 'g', tool: 'set_gpu_settings', target },
    ]);
    expect(describeApproval(openApproval(t)!, t)).toEqual([
      '현재 · 보이는 GPU를 모두 사용 · 동시 학습 상한 2건',
      '변경 후 · GPU 배정 중지 · 동시 학습 상한 3건',
      '저장한 설정은 다음 GPU 배정부터 적용됩니다. 진행 중인 학습은 계속됩니다.',
      '고른 GPU가 없으면 GPU 배정이 중지됩니다. 허용한 장치가 생길 때까지 학습은 대기열에 남습니다.',
    ]);
    const step = foldEvents(emptyTimeline(), [
      { ...call('get_gpu_settings'), operationTitle: 'GPU 허용 범위와 동시 작업 수 확인' },
      ok('get_gpu_settings', target.current),
    ]).items[0] as StepItem;
    expect(stepScope(step, '프로젝트', 'p')).toContain('설치 서버 전체');
    expect(describeStep(step, t)).toEqual({
      title: 'GPU 허용 범위와 동시 작업 수 확인',
      lines: [
        '보이는 GPU를 모두 사용 · 동시 학습 상한 2건',
        '저장된 설정은 GPU로 학습할 때 적용됩니다.',
      ],
    });
  });
  it('미확인 값을 전체 허용이나 배정 중지로 취급하지 않고 승인을 막는다', () => {
    for (const field of [
      { current: undefined },
      { scope: undefined },
      { allowedGpuIndices: undefined },
      { allowedGpuIndices: [-1] },
      { allowedGpuIndices: [1, 1] },
      { maxConcurrentJobs: 0 },
    ]) {
      expect(gpuChange({ ...target, ...field })).toBeNull();
    }
    expect(gpuSummary({ allowedGpuIndices: [1, 3], maxConcurrentJobs: 1 })).toBe(
      '허용한 GPU 번호 1, 3 · 동시 학습 상한 1건',
    );
    expect(gpuSummary({ allowedGpuIndices: null, maxConcurrentJobs: 0 })).toContain('상한 0건');
  });
  it('접근 설정과 같은 역할 이름을 쓰고 프로젝트 목록을 새로 만든 프로젝트처럼 보이지 않는다', () => {
    const t = foldEvents(emptyTimeline(), [
      call('list_projects'),
      {
        type: 'approval',
        text: '역할 변경 승인',
        requestId: 'r',
        tool: 'assign_role',
        target: { username: '시험', previousRole: 'manager', nextRole: 'labeller' },
      },
    ]);
    expect(stepScope(t.items[0] as StepItem)).toContain('이 계정이 볼 수 있는 프로젝트');
    expect(describeApproval(openApproval(t)!, t)).toEqual(['시험 · 담당자 → 라벨러']);
    expect(['team', 'viewer', 'inspector', null, undefined].map(roleName)).toEqual([
      '팀원',
      '보기 전용',
      '검사자',
      '역할 없음',
      '역할 확인 필요',
    ]);
    expect(toolTitle('__proto__')).toBe('서버 작업');
  });
  it('승인한 설정의 최신 값을 같은 화면에서 다시 읽는다', () => {
    expect(invalidationsFor([ok('set_gpu_settings', {})], null)).toEqual([
      ['gpus'],
      ['serverQueue'],
    ]);
    for (const tool of ['assign_role', 'set_access'])
      expect(invalidationsFor([ok(tool, {})], 'p')).toContainEqual(['access', 'p']);
    expect(invalidationsFor([ok('configure', {})], 'p')).toContainEqual(['webhook', 'p']);
  });
});
