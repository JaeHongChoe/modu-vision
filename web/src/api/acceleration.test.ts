import { describe, expect, it, vi } from 'vitest';
import { accelerationService } from './acceleration';
import { createFakeAcceleration } from './fake/acceleration';
import { Http } from './http/client';
import { acceleration as X } from '../messages.acceleration';

describe('가속 실행 · 서버 주소', () => {
  it('상태·확인·취소·적용·해제를 모델의 가속 실행 주소로 보낸다', async () => {
    const calls: string[] = [];
    const bodies: unknown[] = [];
    const f = (async (input: RequestInfo | URL, init: RequestInit = {}) => {
      calls.push(`${init.method ?? 'GET'} ${String(input).replace('/api/v2', '')}`);
      if (typeof init.body === 'string') bodies.push(JSON.parse(init.body));
      return new Response(JSON.stringify({}), { status: 200 });
    }) as typeof fetch;
    const api = accelerationService(new Http({ fetch: f }));
    await api.status('p 1', 'm/1');
    await api.startCheck('p 1', 'm/1', 'openvino');
    await api.cancelCheck('p 1', 'm/1', 'acc_1');
    await api.apply('p 1', 'm/1', 'openvino', 'acc_1');
    await api.release('p 1', 'm/1');
    const base = '/projects/p%201/models/m%2F1/acceleration';
    expect(calls).toEqual([
      `GET ${base}`,
      `POST ${base}/checks`,
      `POST ${base}/checks/acc_1/cancel`,
      `PUT ${base}`,
      `PUT ${base}`,
    ]);
    expect(bodies).toEqual([
      { runtime: 'openvino' },
      { runtime: 'openvino', checkId: 'acc_1' },
      { runtime: null },
    ]);
  });
});

describe('가속 실행 · 가짜 서버', () => {
  async function finished(api: ReturnType<typeof createFakeAcceleration>) {
    for (let i = 0; i < 200; i++) {
      const view = await api.status('p', 'm');
      if (!view.running) return view;
      await vi.advanceTimersByTimeAsync(50);
    }
    throw new Error('확인이 끝나지 않았습니다');
  }

  it('통과한 확인을 적용하고 되돌리며 이력을 남긴다', async () => {
    vi.useFakeTimers();
    const api = createFakeAcceleration({ scene: [], speedUp: 10, photos: 12 });
    const started = await api.startCheck('p', 'm', 'openvino');
    expect(started.state).toBe('running');
    await expect(api.startCheck('p', 'm', 'openvino')).rejects.toMatchObject({
      code: 'acceleration_check_busy',
    });
    const view = await finished(api);
    const check = view.checks?.[0];
    expect(check?.state).toBe('passed');
    expect(check?.counts?.lenient).toBe(0);
    const applied = await api.apply('p', 'm', 'openvino', check?.id ?? '');
    expect(applied.applied).toMatchObject({ runtime: 'openvino', active: true });
    const released = await api.release('p', 'm');
    expect(released.applied).toBeNull();
    expect(released.events?.map((e) => e.action)).toEqual(['released', 'applied']);
    vi.useRealTimers();
  });

  it('완화된 판정이 있으면 거절하고 적용할 수 없다', async () => {
    vi.useFakeTimers();
    const api = createFakeAcceleration({ scene: ['refuse'], speedUp: 10, photos: 8 });
    await api.startCheck('p', 'm', 'openvino');
    const check = (await finished(api)).checks?.[0];
    expect(check?.state).toBe('refused');
    expect(check?.reasons).toContain('lenient_verdict');
    await expect(api.apply('p', 'm', 'openvino', check?.id ?? '')).rejects.toMatchObject({
      code: 'check_not_passed',
    });
    vi.useRealTimers();
  });

  it('설치되지 않은 실행 방식은 이유와 함께 바로 거절한다', async () => {
    const api = createFakeAcceleration({ scene: [], speedUp: 1 });
    const view = await api.status('p', 'm');
    expect(view.runtimes.find((r) => r.id === 'tensorrt')).toMatchObject({
      available: false,
      reason: 'not_installed',
    });
    await api.startCheck('p', 'm', 'tensorrt');
    const check = (await api.status('p', 'm')).checks?.[0];
    expect(check).toMatchObject({ state: 'refused', reasons: ['not_installed'] });
    expect(X.report.reasons[check?.reasons?.[0] ?? '']).toBeTruthy();
  });

  it('판정 기준이 바뀐 적용은 기준 실행으로 판정하는 상태로 보인다', async () => {
    const api = createFakeAcceleration({ scene: ['stale'], speedUp: 1 });
    const view = await api.status('p', 'm');
    expect(view.applied).toMatchObject({ active: false, problem: 'criterion_changed' });
    expect(X.problem[view.applied?.problem ?? '']).toContain('판정 기준');
    await expect(api.apply('p', 'm', 'openvino', view.checks?.[0]?.id ?? '')).rejects.toMatchObject(
      {
        code: 'check_outdated',
      },
    );
  });
});

describe('가속 실행 · 문구', () => {
  it('종류 분류, 미세한 차이, 경계와 처리 속도를 구별한다', () => {
    expect(X.sorting.passedBody(48)).toContain('고른 이름표가 모두 같고');
    expect(X.sorting.passedBody(48)).not.toMatch(/합격|재검/);
    expect(X.report.shift(0.000001, 0.000001, 0.001)).toContain('0.000001');
    expect(X.report.shift(0.0001, 0.0002, 0.001, true)).toContain('확신도');
    expect(X.report.shift(0.00000011920928955078125, 0.0000012516975402832031, 0.001)).toBe(
      '가장 큰 점수 차이 약 0.000001252 (합격 쪽 약 0.0000001192, 기본 허용 오차 0.001)',
    );
    expect(X.report.score(0.00000011920928955078125)).toBe('0.00000011920928955078125');
    expect(X.report.threshold(0.8859336376190186, false)).toBe('0.8859336376190186');
    expect(X.report.threshold(0.6, true)).toBe('60%');
    expect(X.report.threshold(0.8859336376190186, true)).toBe('88.59336376190186%');
    expect(X.report.cond.thresholds.classification).toBe('판정 기준(양품 확신도)');
    expect(X.report.speedWarning(1.1)).toBeNull();
    expect(X.report.speedWarning(1)).toContain('같습니다');
    expect(X.report.speedWarning(0.82)).toContain('느렸습니다');
    expect(X.report.speedup(0)).toContain('미만');
    expect(X.report.speedup(undefined)).toBe('—');
  });
  it('서버가 주는 거절·전환 이유를 모두 문장으로 옮긴다', () => {
    for (const code of [
      'criterion_changed',
      'lenient_verdict',
      'score_shift',
      'reference_failed',
      'accelerated_failed',
      'runtime_not_used',
      'photos_unavailable',
      'no_evaluation_photos',
      'not_installed',
      'no_inspection_gpu',
      'initialisation_failed',
    ])
      expect(X.report.reasons[code], code).toMatch(/(니다|십시오)\.$/);
    for (const code of [
      'criterion_changed',
      'check_superseded',
      'check_unreadable',
      'model_files_changed',
      'runtime_version_changed',
      'device_changed',
      'graph_not_checked',
      'run_failed',
    ]) {
      expect(X.problem[code], code).toMatch(/(니다|십시오)\.$/);
      expect(X.fallbackReasons[code], code).toBeTruthy();
      expect(X.fallbackReasons[code], code).not.toContain('십시오');
    }
    expect(X.device({ kind: 'gpu', index: 0, name: 'NVIDIA GPU' })).toBe(
      'GPU 0 (CUDA 번호) · NVIDIA GPU',
    );
    expect(X.device({ kind: 'gpu', index: null })).toBe('검사 전용 GPU 미지정');
    expect(X.report.ms(184.24)).toBe('184 ms');
    expect(X.report.ms(9.44)).toBe('9.4 ms');
  });
});
