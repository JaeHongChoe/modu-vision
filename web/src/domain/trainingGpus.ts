import type { GPUDevice, GPUInventory } from '../api/gpu';

/** 선택은 물리 번호로 저장하고, 서버 시작 시 지정한 CUDA 기기는 논리 번호로 찾는다.
 * 지금 다른 작업이 점유했는지는 별도 상태다. 여기서는 설정상 허용하는 장치만 센다. */
export function trainingGpus(
  devices: readonly Pick<GPUDevice, 'index' | 'logicalIndex'>[],
  training: GPUInventory['training'],
  allowed: readonly number[] | null = null,
): number[] {
  if (training && training.state !== 'ok') return [];
  const pin = training?.preference.match(/^cuda:(\d+)$/);
  return devices
    .filter(
      ({ index, logicalIndex }) =>
        logicalIndex !== null &&
        (!pin || logicalIndex === Number(pin[1])) &&
        (training?.visibleDevices == null || logicalIndex < training.visibleDevices) &&
        (allowed === null || allowed.includes(index)),
    )
    .map(({ index }) => index);
}
