import { ApiError } from '../types';
import type { Annotation, Photo } from '../types';
import type {
  PhotoPrelabel,
  PixelBox,
  PrelabelApi,
  PrelabelBatch,
  PrelabelBudget,
  PrelabelBudgetRow,
  PrelabelCalibration,
  PrelabelJob,
  Proposal,
} from '../prelabel';
import { friendlyMessage } from '../errors';
import { envelope } from '../../domain/rotated';

interface Deps {
  speedUp: number;
  /** 검증 사진이 부족한 것처럼 보이게 한다 (시험용) */
  insufficient: boolean;
  /** 어느 예산에도 기준값이 없다 (시험용) */
  none: boolean;
  /** 첫 검수를 보낼 때 사진이 다른 곳에서 바뀐 것처럼 409를 준다 (시험용) */
  stale: boolean;
  modelOf(projectId: string): string | null;
  onJob(projectId: string, jobId: string): void;
  photos(projectId: string): { photos: Photo[]; annotations: Record<string, Annotation> };
  setAnnotation(projectId: string, photo: Photo, annotation: Annotation): void;
}

const SIZE = { width: 1000, height: 750 };
const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));
const hex = (s: string) => {
  let h = 2166136261;
  let out = '';
  for (let i = 0; out.length < 64; i++) {
    h = Math.imul(h ^ (s.charCodeAt(i % s.length) + i), 16777619) >>> 0;
    out += h.toString(16).padStart(8, '0');
  }
  return out.slice(0, 64);
};

const ROWS: PrelabelBudgetRow[] = [
  [1, 0.9, 0.412, 0.268, 1, 2, 0],
  [3, 0.7, 0.581, 0.347, 3, 35, 2],
  [5, 0.55, 0.664, 0.402, 5, 41, 3],
  [10, 0.4, 0.772, 0.473, 9, 64, 9],
].map(([budget, threshold, pointing, iou, median, p90, truncated], i) => ({
  budget: budget as PrelabelBudget,
  threshold: threshold as number,
  falsePerPhoto: [1, 3, 5, 10][i] as number,
  pointingRecall: pointing as number,
  iou50Recall: iou as number,
  medianProposals: median as number,
  p90Proposals: p90 as number,
  truncatedPhotos: truncated as number,
}));

interface PhotoState {
  version: string;
}

export function createFakePrelabel(deps: Deps): PrelabelApi {
  const calibrated = new Set<string>();
  const jobs = new Map<string, PrelabelJob & { started: number; ids: string[]; project: string }>();
  const batches = new Map<string, PrelabelBatch[]>(); // `${project}:${photo}` → 최근 순
  const events = new Set<string>();
  const photoState = new Map<string, PhotoState>();
  let seq = 0;
  let staleOnce = deps.stale;

  const state = (project: string, photo: string): PhotoState => {
    const key = `${project}:${photo}`;
    let s = photoState.get(key);
    if (!s) photoState.set(key, (s = { version: hex(key) }));
    return s;
  };
  const speed = (ms: number) => ms / deps.speedUp;

  function advance(job: PrelabelJob & { started: number; ids: string[]; project: string }) {
    if (job.state !== 'running' && job.state !== 'queued') return;
    const total = Math.max(1, job.ids.length || 20);
    const done = Math.min(total, Math.floor((Date.now() - job.started) / speed(450)));
    job.completedPhotos = done;
    job.stage = job.budget === null ? 'calibrating' : 'proposing';
    job.state = 'running';
    if (job.cancellation.requested && done >= 1) {
      job.state = 'stopped';
      job.stage = 'stopped';
      job.cancellation.exitConfirmed = true;
    } else if (done >= total) {
      job.state = 'done';
      job.stage = 'done';
      if (job.budget === null) calibrated.add(job.modelId);
    }
    if (job.budget !== null) makeBatches(job, job.state === 'done' ? total : done);
  }

  function makeBatches(job: PrelabelJob & { ids: string[]; project: string }, upTo: number) {
    for (const [i, photoId] of job.ids.slice(0, upTo).entries()) {
      const key = `${job.project}:${photoId}`;
      const list = batches.get(key) ?? [];
      if (list.some((b) => b.jobId === job.id)) continue;
      const count = [2, 3, 0, 1][i % 4] as number;
      // 회전 박스로 이름표를 만든 프로젝트는 두 번째 제안을 회전 제안으로 만든다 (회전 박스 모델의 제안)
      const rotatedMode = Object.values(deps.photos(job.project).annotations).some((a) =>
        a.boxes.some((b) => b.rotated),
      );
      const proposals: Proposal[] = Array.from({ length: count }, (_, n) => {
        const base = {
          id: `${job.id}-${i}-${n}`,
          cls: n % 2 ? '찍힘' : '긁힘',
          x: 90 + n * 260 + i * 7,
          y: 150 + n * 90,
          w: 170 + n * 20,
          h: 120,
          score: 0.93 - n * 0.19,
          certainty: (n === 0 ? 'certain' : 'ambiguous') as Proposal['certainty'],
          status: 'pending' as const,
        };
        if (!(rotatedMode && n === 1)) return base;
        const rotated = {
          cx: base.x + base.w / 2,
          cy: base.y + base.h / 2,
          width: 190,
          height: 44,
          angle: -25,
        };
        const e = envelope(rotated);
        return { ...base, rotated, x: e.x, y: e.y, w: e.w, h: e.h };
      });
      list.unshift({
        jobId: job.id,
        photoId,
        photoVersion: state(job.project, photoId).version,
        modelId: job.modelId,
        budget: job.budget as PrelabelBudget,
        threshold: 0.7,
        createdAt: new Date().toISOString(),
        confirmedAt: null,
        confirmedBy: null,
        truncated: false,
        proposals,
        warnings:
          i % 4 === 1
            ? [{ code: 'large_box', ratio: 0.74 }, { code: 'duplicate_across_splits' }]
            : [],
        counters: { shown: 0, accepted: 0, edited: 0, rejected: 0, added: 0, activeMs: 0 },
      });
      batches.set(key, list);
    }
  }

  const view = (project: string, photoId: string): PhotoPrelabel => {
    const { annotations } = deps.photos(project);
    const s = state(project, photoId);
    const ann = annotations[photoId];
    const list = batches.get(`${project}:${photoId}`) ?? [];
    return {
      photo: {
        id: photoId,
        // 서버처럼 사진의 리비전은 하나다: 목록의 것과 같다.
        revision: ann?.revision ?? 0,
        photoVersion: s.version,
        ...SIZE,
        reviewed: ann?.reviewed ?? false,
        boxes: (ann?.boxes ?? []).map((b) => ({
          id: b.id,
          cls: b.cls,
          x: (b.x / 100) * SIZE.width,
          y: (b.y / 100) * SIZE.height,
          w: (b.w / 100) * SIZE.width,
          h: (b.h / 100) * SIZE.height,
        })),
      },
      batch: list[0] ? JSON.parse(JSON.stringify(list[0])) : null,
      warnings: [],
      history: list.map((b) => ({
        jobId: b.jobId,
        modelId: b.modelId,
        createdAt: b.createdAt,
        confirmedAt: b.confirmedAt,
      })),
    };
  };

  const snapshot = (j: PrelabelJob): PrelabelJob => ({
    id: j.id,
    state: j.state,
    stage: j.stage,
    modelId: j.modelId,
    budget: j.budget,
    completedPhotos: j.completedPhotos,
    totalPhotos: j.totalPhotos,
    error: j.error,
    cancellation: { ...j.cancellation },
  });

  return {
    async getCalibration(projectId, modelId): Promise<PrelabelCalibration> {
      await sleep(speed(120));
      if (deps.insufficient)
        return {
          modelId,
          status: 'insufficient_validation',
          budgets: [],
          validationPhotos: 12,
          defectivePhotos: 3,
          minimumPhotos: 20,
          minimumDefectivePhotos: 5,
          photosNeeded: 134,
        };
      if (!calibrated.has(modelId)) return { modelId, status: 'not_calibrated', budgets: [] };
      void projectId;
      return {
        modelId,
        status: 'ready',
        budgets: deps.none ? ROWS.map((row) => ({ ...row, threshold: null })) : ROWS,
        validationPhotos: 195,
        defectivePhotos: 80,
        calibratedAt: new Date().toISOString(),
      };
    },
    async startPrelabel(projectId, input) {
      await sleep(speed(150));
      const { photos, annotations } = deps.photos(projectId);
      const budget = input.budget ?? null;
      if (budget !== null && !calibrated.has(input.modelId))
        throw new ApiError('calibration_required', friendlyMessage('calibration_required', ''));
      const ids =
        budget === null
          ? []
          : photos
              .filter(
                (p) => !annotations[p.id]?.reviewed && !(annotations[p.id]?.boxes.length ?? 0),
              )
              .map((p) => p.id);
      if (budget !== null && !ids.length)
        throw new ApiError('no_prelabel_photos', friendlyMessage('no_prelabel_photos', ''));
      const job = {
        id: `prelabel_${++seq}`,
        state: 'running' as const,
        stage: budget === null ? 'calibrating' : 'proposing',
        modelId: input.modelId,
        budget,
        completedPhotos: 0,
        totalPhotos: budget === null ? 195 : ids.length,
        error: null,
        cancellation: { requested: false, exitConfirmed: false },
        started: Date.now(),
        ids,
        project: projectId,
      };
      jobs.set(job.id, job);
      deps.onJob(projectId, job.id);
      return snapshot(job);
    },
    async getPrelabelJob(_projectId, jobId) {
      const job = jobs.get(jobId);
      if (!job) throw new ApiError('not_found', '작업을 찾을 수 없습니다.');
      advance(job);
      return snapshot(job);
    },
    async cancelPrelabelJob(_projectId, jobId) {
      const job = jobs.get(jobId);
      if (!job) throw new ApiError('not_found', '작업을 찾을 수 없습니다.');
      job.cancellation.requested = true;
      advance(job);
      return snapshot(job);
    },
    async getPhotoPrelabel(projectId, photoId) {
      for (const j of jobs.values()) if (j.project === projectId) advance(j);
      return view(projectId, photoId);
    },
    async reviewPrelabel(projectId, photoId, jobId, input) {
      await sleep(speed(60));
      const key = `${projectId}:${photoId}`;
      const list = batches.get(key) ?? [];
      const batch = list.find((b) => b.jobId === jobId);
      if (!batch) throw new ApiError('not_found', '사전 박스 결과를 찾을 수 없습니다.');
      const s = state(projectId, photoId);
      const opKey = `${key}:${input.operationId}`;
      if (events.has(opKey)) return view(projectId, photoId);
      if (staleOnce && input.action !== 'shown') {
        staleOnce = false;
        // 응답 전 다른 사진으로 넘어가는 검수 경로도 재현할 수 있게 한다.
        await sleep(1600);
        const { photos, annotations } = deps.photos(projectId);
        const moved = annotations[photoId] ?? { reviewed: false, boxes: [] };
        const at = photos.find((p) => p.id === photoId);
        if (at)
          deps.setAnnotation(projectId, at, { ...moved, revision: (moved.revision ?? 0) + 1 });
        throw new ApiError('prelabel_stale', friendlyMessage('prelabel_stale', ''));
      }
      const revision = deps.photos(projectId).annotations[photoId]?.revision ?? 0;
      if (input.revision !== revision || input.photoVersion !== s.version || batch !== list[0])
        throw new ApiError('prelabel_stale', friendlyMessage('prelabel_stale', ''));
      const proposal = input.proposalId
        ? batch.proposals.find((p) => p.id === input.proposalId)
        : undefined;
      if (input.proposalId && !proposal)
        throw new ApiError('not_found', '사전 박스를 찾을 수 없습니다.');
      if (proposal && proposal.status !== 'pending')
        throw new ApiError('proposal_decided', friendlyMessage('proposal_decided', ''));
      const { photos, annotations } = deps.photos(projectId);
      const photo = photos.find((p) => p.id === photoId);
      const prior = annotations[photoId] ?? { reviewed: false, boxes: [] };
      const c = batch.counters;
      const addBox = (b: PixelBox) => {
        if (!photo) return;
        deps.setAnnotation(projectId, photo, {
          reviewed: false,
          revision: (prior.revision ?? 0) + 1,
          boxes: [
            ...prior.boxes,
            {
              id: b.id,
              cls: b.cls,
              x: (b.x / SIZE.width) * 100,
              y: (b.y / SIZE.height) * 100,
              w: (b.w / SIZE.width) * 100,
              h: (b.h / SIZE.height) * 100,
              ...(b.rotated ? { rotated: b.rotated } : {}),
            },
          ],
        });
        batch.confirmedAt = null;
        batch.confirmedBy = null;
      };
      if (input.action === 'shown') c.shown = batch.proposals.length;
      if (input.action === 'certainty' && proposal) proposal.certainty = 'ambiguous';
      if (input.action === 'reject' && proposal) {
        proposal.status = 'rejected';
        c.rejected += 1;
      }
      if ((input.action === 'accept' || input.action === 'edit_accept') && proposal) {
        const b = input.box ?? proposal;
        proposal.status = input.action === 'accept' ? 'accepted' : 'edited';
        proposal.labelId = proposal.id;
        c.accepted += 1;
        c.edited += input.action === 'edit_accept' ? 1 : 0;
        addBox({
          id: proposal.id,
          cls: proposal.cls,
          x: b.x,
          y: b.y,
          w: b.w,
          h: b.h,
          ...(b.rotated ? { rotated: b.rotated } : {}),
        });
      }
      if (input.action === 'add' && input.box) {
        c.added += 1;
        addBox(input.box);
      }
      if (input.action === 'confirm') {
        if (batch.proposals.some((p) => p.status === 'pending'))
          throw new ApiError('proposals_pending', friendlyMessage('proposals_pending', ''));
        if (photo) {
          deps.setAnnotation(projectId, photo, {
            ...prior,
            reviewed: true,
            revision: (prior.revision ?? 0) + 1,
          });
        }
        batch.confirmedAt = new Date().toISOString();
        batch.confirmedBy = 'worker';
      }
      c.activeMs += input.activeMs ?? 0;
      events.add(opKey);
      return view(projectId, photoId);
    },
  };
}
