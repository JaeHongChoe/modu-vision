import { describe, expect, it } from 'vitest';
import { gpu } from '../messages.line';
import { trainingGpus } from './trainingGpus';

const devices = [
  { index: 0, logicalIndex: null },
  { index: 1, logicalIndex: 1 },
  { index: 2, logicalIndex: 0 },
];
const active = { state: 'ok', preference: 'cuda', visibleDevices: 2 } as const;

describe('학습에 허용된 GPU', () => {
  it('실행 전후 상태와 배정 대기를 작업자가 읽을 수 있게 표시합니다', () => {
    expect(gpu.waitReasonText.device_reserved).toBe('장치 배정 대기');
    expect(gpu.waitReasonText.priority).toBe('배정 순서 대기');
    for (const status of [
      'accepted',
      'preparing',
      'queued',
      'running',
      'stopping',
      'detached',
      'disconnected',
    ]) {
      expect(gpu.queueState[status]).toMatch(/[가-힣]/);
    }
  });
  it('물리 장치 목록에서 보이는 장치와 관리자가 허용한 번호의 교집합만 센다', () => {
    expect(trainingGpus(devices, active, null)).toEqual([1, 2]);
    expect(trainingGpus(devices, active, [0, 2])).toEqual([2]);
    expect(trainingGpus(devices, active, [0])).toEqual([]);
    expect(trainingGpus(devices, active, [])).toEqual([]);
    expect(trainingGpus(devices, active, [9])).toEqual([]);
  });
  it('서버의 CUDA 지정 번호와 학습 환경의 장치 수는 논리 번호를 기준으로 한다', () => {
    const pinned = { ...active, preference: 'cuda:0' };
    expect(trainingGpus(devices, pinned)).toEqual([2]);
    expect(trainingGpus(devices, pinned, [1])).toEqual([]);
    expect(trainingGpus(devices, { ...active, visibleDevices: 1 })).toEqual([2]);
  });
  it.each(['cpu', 'unavailable', 'unchecked'] as const)(
    '%s 상태를 사용 가능으로 세지 않는다',
    (state) => {
      expect(trainingGpus(devices, { ...active, state })).toEqual([]);
    },
  );
});
