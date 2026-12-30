import type {
  AccelerationApi,
  AccelerationEvent,
  AccelerationRuntime,
  AccelerationView,
  CheckReport,
  RuntimeOption,
} from '../acceleration';
import { ApiError } from '../types';

/**
 * 가짜 가속 실행. 주소의 ?accel=… 로 장면을 고른다 (쉼표로 여러 개):
 *   (없음)   OpenVINO는 측정할 수 있고 TensorRT는 설치되지 않은 서버. 확인은 기준을 충족한다.
 *   gpu      검사 전용 GPU에서 TensorRT를 측정할 수 있다.
 *   refuse   확인에서 불합격 1장이 재검으로 바뀌어 기준을 충족하지 못한다.
 *   earlier  이전 버전에서 OpenVINO를 적용한 기록이 남아 있다. 판정에는 쓰지 않는다.
 *   stale    측정한 뒤 판정 기준이 바뀌었다.
 *   none     가속 실행을 하나도 쓸 수 없다.
 *   stateful 앞서 판정한 사진에 따라 결과가 달라져 사진마다 모델을 새로 준비한다.
 *   unshown  앞 사진의 영향을 받지 않는다고 구조로 확인할 수 없어 사진마다 모델을 새로 준비한다.
 *   not-compared 가속 실행 프로그램이 없어 한 장도 비교하지 못한 확인 기록이 있다.
 *   slow     기준은 충족하지만 한 장 처리 시간은 늘어난다.
 */
export interface FakeAccelerationOptions {
  scene: string[];
  speedUp: number;
  /** 평가 사진 수 */
  photos?: number;
}

interface State {
  earlier: { runtime: AccelerationRuntime; checkId: string; at: string } | null;
  checks: CheckReport[];
  events: AccelerationEvent[];
  running: { report: CheckReport; timer: ReturnType<typeof setInterval> } | null;
}

const CPU = { kind: 'cpu' as const, name: 'x86-64 서버 CPU', cores: 32 };
const GPU = { kind: 'gpu' as const, name: 'NVIDIA GPU', index: 0 };
const VERSIONS = { onnxruntime: '1.24.1', 'onnxruntime-openvino': '1.24.1' };

export function sceneFromLocation(): string[] {
  const search = typeof location === 'undefined' ? '' : location.search;
  return (new URLSearchParams(search).get('accel') ?? '')
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean);
}

function passedReport(id: string, modelId: string, runtime: AccelerationRuntime, total: number) {
  const gpu = runtime === 'tensorrt';
  const report: CheckReport = {
    id,
    modelId,
    runtime,
    state: 'passed',
    startedAt: '2026-12-12T01:20:00+00:00',
    finishedAt: '2026-12-12T01:23:40+00:00',
    requestedBy: 'admin',
    split: 'test',
    total,
    done: total,
    unavailable: 0,
    reasons: [],
    counts: {
      compared: total,
      same: total - 2,
      stricter: 2,
      lenient: 0,
      modelLenient: 0,
      labelChanged: 0,
      regionCountChanged: 0,
      acceleratedFailed: 0,
      scoreShiftExceeded: 0,
    },
    maxPassShift: 0.00003,
    maxAbsShift: 0.00007,
    tolerance: 0.001,
    examples: [
      {
        photoId: 'p-0218',
        name: 'part-0218.png',
        truth: '불량',
        kind: 'stricter',
        referenceVerdict: 'REVIEW',
        acceleratedVerdict: 'NG',
        referenceScore: 0.61204,
        acceleratedScore: 0.61211,
      },
      {
        photoId: 'p-0244',
        name: 'part-0244.png',
        truth: '양품',
        kind: 'stricter',
        referenceVerdict: 'OK',
        acceleratedVerdict: 'REVIEW',
        referenceScore: 0.49996,
        acceleratedScore: 0.50003,
      },
    ],
    reference: { medianMs: 184.2, p95Ms: 231.5, inferenceMs: 151.8 },
    accelerated: gpu
      ? { medianMs: 39.6, p95Ms: 48.1, inferenceMs: 9.4, prepareMs: 41200 }
      : { medianMs: 96.7, p95Ms: 118.0, inferenceMs: 63.9, prepareMs: 1850 },
    speedup: gpu ? 4.65 : 1.9,
    referenceRuntime: 'cpu',
    referenceDevice: CPU,
    device: gpu ? GPU : CPU,
    versions: VERSIONS,
    photoSize: [2448, 2048],
    comparisonMode: 'classification',
    threshold: 0.5,
    defectThreshold: 0.6,
    current: true,
  };
  return report;
}

function refusedReport(id: string, modelId: string, runtime: AccelerationRuntime, total: number) {
  const report = passedReport(id, modelId, runtime, total);
  return {
    ...report,
    state: 'refused' as const,
    reasons: ['lenient_verdict', 'score_shift'],
    current: false,
    counts: {
      ...report.counts,
      same: total - 3,
      stricter: 1,
      lenient: 1,
      scoreShiftExceeded: 2,
    },
    maxPassShift: 0.0213,
    maxAbsShift: 0.0213,
    examples: [
      {
        photoId: 'p-0131',
        name: 'part-0131.png',
        truth: '불량',
        kind: 'lenient',
        referenceVerdict: 'NG',
        acceleratedVerdict: 'REVIEW',
        referenceScore: 0.5104,
        acceleratedScore: 0.4891,
      },
      {
        photoId: 'p-0077',
        name: 'part-0077.png',
        truth: '불량',
        kind: 'score_shift',
        referenceVerdict: 'NG',
        acceleratedVerdict: 'NG',
        referenceScore: 0.8312,
        acceleratedScore: 0.8205,
      },
    ],
  };
}

export function createFakeAcceleration(options: FakeAccelerationOptions): AccelerationApi {
  const scene = new Set(options.scene);
  const total = options.photos ?? 48;
  const states = new Map<string, State>();
  let serial = 0;

  const state = (projectId: string, modelId: string): State => {
    const id = `${projectId}/${modelId}`;
    let s = states.get(id);
    if (!s) {
      s = { earlier: null, checks: [], events: [], running: null };
      if (scene.has('earlier') || scene.has('stale')) {
        const report = passedReport('acc_seed01', modelId, 'openvino', total);
        s.checks.push({ ...report, current: !scene.has('stale') });
        if (scene.has('earlier')) {
          s.earlier = { runtime: 'openvino', checkId: report.id, at: '2026-12-12T01:25:10+00:00' };
          s.events.push({
            at: '2026-12-12T01:25:10+00:00',
            actor: 'admin',
            action: 'applied',
            runtime: 'openvino',
            checkId: report.id,
            stricter: report.counts?.stricter ?? null,
          });
        }
      }
      if (scene.has('not-compared'))
        s.checks.push({
          ...passedReport('acc_seed02', modelId, 'openvino', total),
          state: 'refused',
          reasons: ['not_installed'],
          current: false,
          done: 0,
          counts: { compared: 0 },
          examples: [],
          maxPassShift: null,
          maxAbsShift: null,
          reference: {},
          accelerated: {},
          speedup: null,
        });
      states.set(id, s);
    }
    return s;
  };

  const runtimes = (): RuntimeOption[] => [
    {
      id: 'tensorrt',
      available: scene.has('gpu'),
      reason: scene.has('gpu') ? null : 'not_installed',
      device: GPU,
    },
    {
      id: 'openvino',
      available: !scene.has('none') && !scene.has('gpu'),
      reason: scene.has('none') || scene.has('gpu') ? 'not_installed' : null,
      device: CPU,
    },
  ];

  const view = (projectId: string, modelId: string): AccelerationView => {
    const s = state(projectId, modelId);
    return {
      modelId,
      task: 'classification',
      operating: true,
      supported: true,
      unsupportedReason: null,
      evaluationPhotos: total,
      split: 'test',
      referenceRuntime: 'cpu',
      referenceDevice: CPU,
      runtimes: runtimes(),
      earlierApproval: s.earlier
        ? {
            runtime: s.earlier.runtime,
            checkId: s.earlier.checkId,
            appliedAt: s.earlier.at,
            appliedBy: 'admin',
            reason: 'measurement_only',
          }
        : null,
      sessionReuse: {
        state: scene.has('stateful') ? 'differs' : scene.has('unshown') ? 'not_shown' : 'reused',
        refused: scene.has('unshown') ? ['RandomNormalLike'] : [],
        photos: total,
        differing: scene.has('stateful') ? 7 : 0,
        checkedAt: '2026-12-12T01:10:00+00:00',
      },
      inspection: scene.has('gpu')
        ? {
            device: 'cuda:0',
            reason: 'gpu',
            message: '검사 판정은 GPU 0(NVIDIA RTX A2000)에서 실행합니다.',
            gpuName: 'NVIDIA RTX A2000',
            checkedAt: '2026-12-12T01:00:00+00:00',
          }
        : {
            device: 'cpu',
            reason: 'no_gpu',
            message:
              '이 서버에서 사용할 수 있는 NVIDIA GPU를 찾지 못해 검사 판정은 CPU에서 실행합니다.',
            fix: 'GPU를 쓰려면 nvidia-smi가 서비스 계정에서 오류 없이 실행되는지 확인하십시오.',
            checkedAt: '2026-12-12T01:00:00+00:00',
          },
      install: [
        {
          id: 'tensorrt',
          installed: scene.has('gpu'),
          licence: 'NVIDIA TensorRT 소프트웨어 사용권 계약(독점, 재배포 제한)',
          licenceUrl: 'https://docs.nvidia.com/deeplearning/tensorrt/latest/reference/sla.html',
          acceptanceRequired: true,
          commands: [],
          blockedReason: scene.has('gpu') ? null : 'gpu_inspection_required',
        },
        {
          id: 'openvino',
          installed: !scene.has('none') && !scene.has('gpu'),
          licence: 'ONNX Runtime MIT, Intel OpenVINO Apache-2.0',
          licenceUrl: 'https://github.com/intel/onnxruntime/blob/main/LICENSE',
          acceptanceRequired: false,
          commands:
            scene.has('none') && !scene.has('gpu')
              ? ['cd /opt/modu-vision', 'deploy/install-runtime openvino', 'deploy/teamctl restart']
              : [],
          blockedReason: scene.has('gpu') ? 'gpu_inspection_active' : null,
        },
      ],
      running: s.running ? { ...s.running.report } : null,
      checks: s.checks.map((c) => ({ ...c })).reverse(),
      events: [...s.events].reverse(),
    };
  };

  return {
    status: async (p, m) => view(p, m),
    startCheck: async (p, m, runtime) => {
      for (const s of states.values())
        if (s.running)
          throw new ApiError(
            'acceleration_check_busy',
            '다른 동등성 확인이 진행 중입니다. 끝난 뒤 다시 시도하십시오.',
          );
      const option = runtimes().find((r) => r.id === runtime);
      const s = state(p, m);
      serial += 1;
      const id = `acc_${String(serial).padStart(6, '0')}`;
      const finished = scene.has('refuse')
        ? refusedReport(id, m, runtime, total)
        : passedReport(id, m, runtime, total);
      if (scene.has('slow')) {
        finished.accelerated = { ...finished.accelerated, medianMs: 224.6, p95Ms: 252.4 };
        finished.speedup = 0.82;
      }
      const report: CheckReport = {
        ...finished,
        state: 'running',
        startedAt: new Date().toISOString(),
        finishedAt: null,
        done: 0,
        reasons: [],
        examples: [],
        current: false,
      };
      if (!option?.available) {
        s.checks.push({
          ...report,
          state: 'refused',
          reasons: [option?.reason ?? 'not_installed'],
          finishedAt: new Date().toISOString(),
          counts: {},
          reference: {},
          accelerated: {},
          speedup: null,
        });
        return { ...report, state: 'refused' };
      }
      const timer = setInterval(
        () => {
          const running = s.running;
          if (!running) return;
          running.report.done = Math.min(total, (running.report.done ?? 0) + 4);
          if ((running.report.done ?? 0) >= total) {
            clearInterval(running.timer);
            s.checks.push({
              ...finished,
              startedAt: report.startedAt,
              finishedAt: new Date().toISOString(),
            });
            s.running = null;
          }
        },
        Math.max(20, 250 / options.speedUp),
      );
      s.running = { report, timer };
      return { ...report };
    },
    cancelCheck: async (p, m, checkId) => {
      const s = state(p, m);
      if (!s.running || s.running.report.id !== checkId)
        throw new ApiError('acceleration_check_finished', '진행 중인 확인이 아닙니다.');
      clearInterval(s.running.timer);
      const cancelled = {
        ...s.running.report,
        state: 'cancelled' as const,
        finishedAt: new Date().toISOString(),
      };
      s.checks.push(cancelled);
      s.running = null;
      return cancelled;
    },
    release: async (p, m, seen) => {
      const s = state(p, m);
      if (seen && (s.earlier?.runtime !== seen.runtime || s.earlier?.checkId !== seen.checkId))
        throw new ApiError(
          'acceleration_changed',
          '가속 적용 기록이 바뀌었습니다. 현재 기록을 다시 확인하십시오.',
        );
      if (s.earlier) {
        s.events.push({
          at: new Date().toISOString(),
          actor: 'admin',
          action: 'released',
          runtime: s.earlier.runtime,
          checkId: s.earlier.checkId,
        });
        s.earlier = null;
      }
      return view(p, m);
    },
  };
}
