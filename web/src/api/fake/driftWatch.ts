import type { DriftWatch, WatchMeasure, WatchPassList, WatchSettings } from '../generated';
import { ApiError } from '../types';

/**
 * 운영 현황 변화 감지의 가짜 서버 (합성 값). 장면은 주소의 `watch=`로 고른다.
 *   (없음)       정상: 최근 사진 200장이 평가 사진과 같은 범위
 *   caution      주의: 최근 사진의 밝기가 학습 사진의 범위를 벗어남 (알리기만 함)
 *   held         자동 합격 보류: 모델 점수와 밝기가 크게 달라져 보류, 담당자가 확인 후 해제
 *   recovered    자동 합격 보류 중이지만 측정값은 범위로 돌아옴
 *   collecting   판단 전: 사진 37장
 *   rejected     입력은 정상 범위인데 오늘 검사한 사진이 거의 모두 불합격
 * 사진은 라인 하나와 올린 사진으로 들어오며, 달라지는 것은 라인의 사진이다.
 *   no-reference 비교 기준 없음 (지정 때 기준을 만들지 못한 모델)
 * `role=team`이면 보류 해제와 보류 시점 변경 단추가 없다.
 */
export interface FakeWatchDeps {
  scene: string;
  canManage: boolean;
  activeModel: (projectId: string) => string | null;
  wait: () => Promise<void>;
}

const EDGES = [0.08, 0.11, 0.13, 0.15, 0.17, 0.19, 0.22, 0.26, 0.32];
const FLAT = Array.from({ length: 10 }, () => 0.1);
const NORMAL_RECENT = [0.09, 0.11, 0.1, 0.1, 0.12, 0.09, 0.1, 0.1, 0.09, 0.1];
const SHIFTED = [0.01, 0.02, 0.02, 0.03, 0.04, 0.06, 0.1, 0.14, 0.22, 0.36];
const DARKER = [0.34, 0.2, 0.12, 0.09, 0.07, 0.06, 0.05, 0.03, 0.02, 0.02];

const ago = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString();

function measures(scene: string, n: number): WatchMeasure[] {
  const quiet = (key: WatchMeasure['key']): WatchMeasure => ({ key, level: 0, m: 300, n });
  const small = (key: WatchMeasure['key']): WatchMeasure => ({
    key,
    level: null,
    m: 300,
    n,
    reason: 'window_small',
  });
  if (scene === 'collecting')
    return (['score', 'brightness', 'contrast', 'sharpness', 'pixels'] as const).map(small);
  const score: WatchMeasure = {
    ...quiet('score'),
    m: 120,
    value: 0.03,
    p: 0.62,
    recent: 0.17,
    reference: 0.17,
    direction: 'up',
  };
  const brightness: WatchMeasure = {
    ...quiet('brightness'),
    value: 0.02,
    p: 0.6,
    outside: 4,
    below: 2,
    above: 2,
    expected: 0.02,
    recent: 128,
    reference: 128,
    direction: 'down',
  };
  if (scene === 'caution')
    Object.assign(brightness, {
      level: 1,
      value: 0.16,
      p: 1e-6,
      outside: 32,
      below: 30,
      above: 2,
      recent: 117,
    });
  if (scene === 'held') {
    Object.assign(score, { level: 2, value: 0.41, p: 1e-9, recent: 0.31, direction: 'up' });
    Object.assign(brightness, {
      level: 2,
      value: 0.62,
      p: 1e-12,
      outside: 124,
      below: 122,
      above: 2,
      recent: 106,
    });
  }
  return [
    score,
    brightness,
    { ...quiet('contrast'), value: 0.01, p: 0.8, outside: 2, below: 1, above: 1, expected: 0.02 },
    { ...quiet('sharpness'), value: 0.02, p: 0.6, outside: 4, below: 2, above: 2, expected: 0.02 },
    { ...quiet('pixels'), value: 0, p: 1, outside: 0, below: 0, above: 0, expected: 0.02 },
    { ...quiet('reviewRate'), m: 120, value: 0.05, reference: 0.04, p: 0.4 },
    { ...quiet('rejectRate'), m: 120, value: 0.02, reference: 0.01, p: 0.2 },
  ];
}

export function createFakeWatch(deps: FakeWatchDeps) {
  const scenes = new Map<string, string>();
  const settings = new Map<string, WatchSettings>();
  const released = new Map<string, { at: string; note: string; photos: number }>();
  const rechecked = new Map<string, { at: string; photos: number }>();
  const EARLIER = 42;
  const sceneOf = (id: string) => scenes.get(id) ?? deps.scene;

  const view = (id: string): DriftWatch => {
    const model = deps.activeModel(id);
    const scene = sceneOf(id);
    const held = scene === 'held' || scene === 'recovered';
    const n = scene === 'collecting' ? 37 : 200;
    const list = measures(scene === 'recovered' ? '' : scene, n);
    const chart =
      scene === 'collecting' || scene === 'no-reference'
        ? null
        : {
            key: (scene === 'caution' ? 'brightness' : 'score') as WatchMeasure['key'],
            edges: EDGES,
            reference: FLAT,
            recent: scene === 'held' ? SHIFTED : scene === 'caution' ? DARKER : NORMAL_RECENT,
          };
    const release = released.get(id);
    return {
      state: !model
        ? 'no_model'
        : held
          ? 'held'
          : scene === 'caution'
            ? 'caution'
            : scene === 'collecting'
              ? 'collecting'
              : scene === 'no-reference'
                ? 'no_reference'
                : 'normal',
      modelId: model,
      level:
        scene === 'collecting' || scene === 'no-reference'
          ? null
          : scene === 'held'
            ? 2
            : scene === 'caution'
              ? 1
              : 0,
      input: 'line:1',
      inputName: '검사대 1',
      inputs:
        scene === 'no-reference'
          ? []
          : [
              {
                key: 'line:1',
                name: '검사대 1',
                state:
                  scene === 'collecting'
                    ? 'collecting'
                    : scene === 'held'
                      ? 'severe'
                      : scene === 'caution'
                        ? 'caution'
                        : 'normal',
                level:
                  scene === 'collecting'
                    ? null
                    : scene === 'held'
                      ? 2
                      : scene === 'caution'
                        ? 1
                        : 0,
                photos: n,
                unscored: 1,
                issues: [],
                windowFrom: ago(180),
                windowTo: ago(2),
                changedAt: null,
                cleared: scene !== 'collecting',
              },
              {
                key: 'run',
                name: null,
                state: 'normal',
                level: 0,
                photos: 200,
                unscored: 0,
                issues: [],
                windowFrom: ago(600),
                windowTo: ago(90),
                changedAt: null,
                cleared: scene !== 'collecting',
              },
            ],
      passHold:
        scene === 'collecting'
          ? 'drift_collecting'
          : scene === 'no-reference'
            ? 'drift_no_reference'
            : null,
      issues: [],
      dailyRejections:
        scene === 'rejected'
          ? '오늘 검사한 20장 중 18장이 불합격입니다. 촬영 조건과 모델을 확인하십시오.'
          : null,
      unscored: scene === 'no-reference' ? 0 : 1,
      photos: n,
      required: 100,
      window: 200,
      windowFrom: ago(180),
      windowTo: ago(2),
      since: release?.at ?? ago(60 * 24 * 3),
      changedAt: scene === 'caution' ? ago(42) : scene === 'held' ? ago(35) : null,
      hold: held
        ? {
            holdId: 'incident',
            placedAt: ago(35),
            level: 2,
            measures: ['score', 'brightness'],
            photos: 200,
            inputs: [
              {
                key: 'line:1',
                name: '검사대 1',
                measures: ['score', 'brightness'],
                startedAt: ago(75),
                estimated: true,
              },
            ],
            passes: { photos: rechecked.has(id) ? 0 : EARLIER, unavailable: 0 },
            recheck: rechecked.has(id) ? { ...rechecked.get(id)!, actor: 'admin' } : null,
          }
        : null,
      recovered: scene === 'recovered',
      measures: scene === 'no-reference' ? [] : list,
      chart,
      settings: settings.get(id) ?? { holdAt: 'severe', revision: 0 },
      canManage: deps.canManage,
      reference:
        scene === 'no-reference'
          ? null
          : {
              builtAt: ago(60 * 24 * 3),
              evaluationPhotos: 160,
              scorePhotos: 120,
              inputPhotos: 300,
              inputSource: 'training',
            },
      history: [
        ...(held ? [{ event: 'placed' as const, at: ago(35), level: 2 }] : []),
        ...(rechecked.has(id)
          ? [{ event: 'rechecked' as const, actor: 'admin', ...rechecked.get(id)! }]
          : []),
        ...(release ? [{ event: 'released' as const, actor: 'admin', ...release }] : []),
      ],
    };
  };

  return {
    async watch(id: string) {
      await deps.wait();
      return view(id);
    },
    async saveWatch(id: string, next: WatchSettings) {
      await deps.wait();
      const current = settings.get(id) ?? { holdAt: 'severe', revision: 0 };
      if ((next.revision ?? 0) !== current.revision)
        throw new ApiError(
          'revision_conflict',
          '다른 곳에서 보류 시점을 바꿨습니다. 최신 값을 확인하십시오.',
        );
      const saved = { holdAt: next.holdAt, revision: (current.revision ?? 0) + 1 };
      settings.set(id, saved);
      return saved;
    },
    async releaseHold(id: string, note: string, holdId: string) {
      await deps.wait();
      if (!deps.canManage)
        throw new ApiError(
          'forbidden',
          '변화 감지의 자동 합격 보류는 관리 담당자만 바꾸거나 해제할 수 있습니다.',
        );
      const scene = sceneOf(id);
      if ((scene !== 'held' && scene !== 'recovered') || view(id).hold?.holdId !== holdId)
        throw new ApiError(
          'not_held',
          '변화 감지로 보류한 자동 합격이 없습니다. 화면을 새로 고치십시오.',
        );
      released.set(id, {
        at: new Date().toISOString(),
        note,
        photos: rechecked.has(id) ? 0 : EARLIER,
      });
      scenes.set(id, 'collecting');
      return view(id);
    },
    async earlierPasses(id: string): Promise<WatchPassList> {
      await deps.wait();
      const total = view(id).hold?.passes?.photos ?? 0;
      return {
        total,
        photos: Array.from({ length: total }, (_, i) => ({
          decisionId: `pass-${i + 1}`,
          name: `part-${String(total - i).padStart(3, '0')}.png`,
          time: ago(36 + i),
          input: 'line:1',
          inputName: '검사대 1',
          partId: `P-${1000 + total - i}`,
          imageUrl: null,
        })),
      };
    },
    async recheckPasses(id: string, holdId: string) {
      await deps.wait();
      if (!deps.canManage || view(id).hold?.holdId !== holdId)
        throw new ApiError(
          'not_held',
          '보류 상태가 바뀌었습니다. 화면을 새로 고치고 현재 보류 사유를 확인하십시오.',
        );
      if (!rechecked.has(id)) rechecked.set(id, { at: new Date().toISOString(), photos: EARLIER });
      return view(id);
    },
    async buildReference(id: string) {
      await deps.wait();
      scenes.set(id, 'collecting');
      return view(id);
    },
  };
}
