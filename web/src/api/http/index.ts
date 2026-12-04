import { passEvidenceFromOperating, passEvidenceFromPolicy } from '../passEvidence';
import type { FieldSettings, MemberAllowances, SampleCapabilities } from '../generated';
import { fieldService } from '../field';
import { httpSmart } from '../smart';
import { projectAccessHttp } from '../projectAccess';
import {
  ApiError,
  type Api,
  type Dataset,
  type FailedFile,
  type ImportInput,
  type Photo,
  type Project,
  type Step,
  type TrainingJob,
  type Unsubscribe,
} from '../types';
import type { AnomalyPrediction, AnomalyReadiness, AnomalyResults } from '../anomaly';
import type {
  InspectionCopy,
  InspectionFolders,
  InspectionRow,
  InspectionRowPage,
  InspectionRowQuery,
  InspectionRun,
  InspectionSource,
} from '../inspection';
import type {
  CandidateEstimate,
  ModelComparison,
  ModelDescription,
  ModelList,
  SearchJob,
  TrainingCatalogue,
  TrainingPreflight,
} from '../training';
import type {
  MaskEdit,
  MaskInfo,
  SegmentationPrediction,
  SegmentationReadiness,
  SegmentationResults,
} from '../segmentation';
import { readPackage } from '../../domain/zip';
import { SAMPLE_PROJECT_NAME } from '../../messages.home';
import { createHttpEvaluations, inputChangesFromServer, settleEvaluation } from './evaluationHttp';
import {
  maskInfo,
  segmentationDataset,
  segmentationReadiness,
  segmentationResults,
} from './segmentationMapping';
import { anomalyDataset, localReadiness } from './anomalyMapping';
import { readinessReason, serverNotice } from '../errors';
import { newIdempotencyKey } from '../../domain/idempotency';
import { fileAtBytes, photosIn, pinPath, planUpload } from '../../domain/uploadPlan';
import { anomaly as A, common, patch as P, server as M } from '../../messages';
import { toPixels } from '../../domain/detectionGeometry';
import { envelope } from '../../domain/rotated';
import {
  detectionAnnotation,
  detectionDataset,
  detectionJudgment,
  detectionResults,
} from './detectionMapping';
import { Http, type ClientOptions } from './client';
import { createHttpPrelabel } from './prelabelHttp';
import { createHttpSite } from './siteHttp';
import {
  isPatchPrediction,
  isPatchResults,
  patchPrediction,
  patchResults,
  type ServerPatchPrediction,
} from './patchMapping';
import {
  SERVER_SPEED,
  composeJobId,
  datasetFromServer,
  labelId as labelIdOf,
  isActive,
  judgmentFromServer,
  labelNameOf,
  projectFromServer,
  resultsFromServer,
  skippedLines,
  splitCountsOf,
  splitJobId,
  summaryFromServer,
  taskKindOf,
  trainingJobFromServer,
  UNLABELED,
  wrongId,
  type SplitCounts,
} from './mapping';
import type {
  DetectionCounts,
  DetectionEvaluation,
  DetectionJudgment,
  DetectionPhoto,
  ServerEvaluation,
  ServerJob,
  ServerJudgment,
  ServerPhoto,
  ServerPhotoPage,
  ServerCountsOnly,
  ServerEstimate,
  SegmentationCounts,
  SegmentationServerPhoto,
  ServerProject,
  ServerProjectDeleted,
} from './serverTypes';

export interface HttpApiOptions extends ClientOptions {
  /** 만들기 작업을 몇 ms마다 서버에 물어볼지 */
  pollMs?: number;
  /** 업로드 묶음 크기 (시험에서 작은 폴더로도 여러 묶음을 만들 때만 바꾼다) */
  uploadBatch?: { files?: number; bytes?: number };
}

const PAGE = 500;
/** 칸마다 처음 받는 사진 수 (화면의 첫 쪽과 같다) */
export const BIN_FIRST = 60;

/** 같은 이름이 이미 있으면 화면이 아는 코드('duplicate-label')로 바꾼다. */
async function labelCall<T>(call: () => Promise<T>): Promise<T> {
  try {
    return await call();
  } catch (e) {
    if (e instanceof ApiError && e.code === 'label_exists')
      throw new ApiError('duplicate-label', e.message);
    throw e;
  }
}

const RETRIES = 2;

const notReady = (what: string) => new ApiError('not-available', common.notAvailable(what));

/**
 * 실제 백엔드(/api/v2)에 연결하는 어댑터. 분류와 검출을 지원한다.
 * 서버에 없는 기능은 흉내 내지 않고 `capabilities`로 알려 화면이 숨기거나 "준비 중"으로 막게 한다.
 */
export function createHttpApi(options: HttpApiOptions = {}): Api {
  const http = new Http(options);
  const pollMs = options.pollMs ?? 1000;
  const marked = new Map<string, Set<Step>>();
  const splits = new Map<string, SplitCounts>(); // 작업 id → 학습/확인 사진 수
  const progress = new Map<string, { epoch: number; epochs: number }>(); // 작업 id → 마지막으로 안 진행
  const cancelSeq = new Map<string, number>(); // 작업 id → 멈추기를 누른 횟수
  const resolved = new Map<string, Record<string, string>>(); // 프로젝트 id → 틀린 사진 처리 문구

  /* ---------- 서버 읽기 ---------- */
  const fetchPhotoPage = (projectId: string, cursor: string | null, limit = PAGE) =>
    http.get<ServerPhotoPage>(
      `/projects/${projectId}/photos?limit=${limit}${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ''}`,
    );

  const photoUrl = (p: ServerPhoto): string => p.thumbnailUrl;

  /**
   * 프로젝트를 읽을 때 받은 ETag. 판정 기준·정상 이름표를 저장할 때 If-Match로 보내므로, 읽은 뒤 다른 곳에서
   * 바뀌었다면 서버가 409 policy_changed로 거절한다 (오래된 화면이 새 기준을 덮어쓰지 않는다).
   */
  const etags = new Map<string, string>();
  const ifMatch = (id: string): Record<string, string> => {
    const tag = etags.get(id);
    return tag ? { 'If-Match': tag } : {};
  };

  async function fetchProject(id: string): Promise<ServerProject> {
    const { data, headers } = await http.getWithHeaders<ServerProject>(`/projects/${id}`);
    const tag = headers.get('etag');
    if (tag) etags.set(id, tag);
    return data;
  }

  /** 서버가 "마지막으로 본 상태"만 들고 있을 수 있으므로, 진행 중이던 작업은 지금 상태를 한 번 더 확인한다. */
  async function freshProject(id: string): Promise<ServerProject> {
    let p = await fetchProject(id);
    if (p.latestJob && (p.latestJob.state === null || isActive(p.latestJob.state))) {
      await http.get<ServerJob>(`/projects/${id}/jobs/${p.latestJob.id}`);
      p = await fetchProject(id);
    }
    return p;
  }

  const taskOf = (p: ServerProject) =>
    p.task === 'anomaly'
      ? 'anomaly'
      : p.task === 'detection'
        ? 'location'
        : p.task === 'segmentation'
          ? 'segmentation'
          : p.task === 'text_reading'
            ? 'reading'
            : p.task === 'image_enhancement'
              ? 'enhancement'
              : taskKindOf(p.variant);

  /** 이 브라우저에서 샘플로 만든 프로젝트 (이름을 바꾼 뒤에도 안내한다) */
  const samples = new Set<string>();
  const toProject = (p: ServerProject): Project => {
    const out = projectFromServer(p, taskOf(p), [...(marked.get(p.id) ?? [])]);
    const changes = inputChangesFromServer(p.inputChanges);
    if (changes) out.inputChanges = changes;
    if (typeof p.reviewThreshold === 'number') out.reviewThreshold = p.reviewThreshold;
    if (typeof p.missRateTarget === 'number') out.missRateTarget = p.missRateTarget;
    if (typeof p.targetReviewShare === 'number') out.targetReviewShare = p.targetReviewShare;
    if (
      p.task === 'anomaly' ||
      p.task === 'classification' ||
      p.task === 'detection' ||
      p.task === 'segmentation'
    )
      out.passEvidence = passEvidenceFromPolicy(p.validationPolicy, p.latestModelId);
    if (p.task === 'anomaly' && p.validationPolicy && 'reason' in p.validationPolicy)
      out.anomalyPolicy = {
        reason: p.validationPolicy.reason ?? null,
        autoOkOverride:
          (p.validationPolicy.autoOkOverride as NonNullable<
            Project['anomalyPolicy']
          >['autoOkOverride']) ?? null,
      };
    // 서버가 기록한 표지를 따른다. 표지를 주지 않는 이전 서버만 이 브라우저의 기억과 이름으로 짐작한다.
    if (
      p.sample === true ||
      (p.sample === undefined && (samples.has(p.id) || p.name === SAMPLE_PROJECT_NAME))
    )
      out.sample = true;
    return out;
  };

  const fetchCounts = (projectId: string) =>
    http.get<ServerCountsOnly>(`/projects/${projectId}/photos/counts`);

  /** 조건에 맞는 사진을 want장까지 쪽을 이어 받는다. */
  async function fetchFiltered(projectId: string, query: string, want: number) {
    const items: ServerPhoto[] = [];
    let cursor: string | null = null;
    do {
      const limit = Math.max(1, Math.min(PAGE, want - items.length));
      const page: ServerPhotoPage = await http.get<ServerPhotoPage>(
        `/projects/${projectId}/photos?${query}&limit=${limit}${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ''}`,
      );
      items.push(...page.items);
      cursor = page.nextCursor;
    } while (cursor && items.length < want);
    return items;
  }

  /** 프로젝트 → 칸 → 받아 둘 사진 수. 다시 읽을 때도 사용자가 펼친 만큼은 그대로 받는다. */
  const depths = new Map<string, Map<string, number>>();
  const depthOf = (projectId: string, bin: string) => depths.get(projectId)?.get(bin) ?? BIN_FIRST;

  /** 검출·분할 사진 한 쪽을 화면 모양으로 */
  function pagedDataset(items: ServerPhoto[], counts: ServerPhotoPage['counts']) {
    return 'photosPerClass' in counts
      ? segmentationDataset(items as SegmentationServerPhoto[], counts)
      : detectionDataset(items as DetectionPhoto[], counts as DetectionCounts);
  }

  /**
   * all이 아니면 검출·분할은 첫 쪽과 첫 미확인 사진이 든 쪽까지만 받고 나머지는 more로 남긴다
   * (편집기는 바로 열리고 useDatasetMore가 배경에서 이어 받는다). 결과 화면처럼 모든 사진이 필요하면 all.
   */
  async function loadDataset(
    projectId: string,
    all = false,
    target?: string,
  ): Promise<{ dataset: Dataset }> {
    const { counts, duplicateCount } = await fetchCounts(projectId);
    if ('calibrationGood' in counts && counts.roleCounts) {
      // 양품 참조: 서버가 역할별 수를 주므로 분류처럼 칸마다 앞쪽만 받고, 더 보기·모두 보기 때 이어 받는다.
      const roles = counts.roleCounts;
      const bins = [
        { key: 'good', total: roles.good },
        { key: 'defect', total: roles.defect },
        { key: UNLABELED, total: roles.unlabeled },
      ];
      const pages = await Promise.all(
        bins.map((b) =>
          b.total === 0
            ? Promise.resolve([] as ServerPhoto[])
            : fetchFiltered(
                projectId,
                `role=${b.key}`,
                Math.min(b.total, depthOf(projectId, b.key)),
              ),
        ),
      );
      return { dataset: anomalyDataset(pages.flat(), counts) };
    }
    if ('boxesPerClass' in counts || 'photosPerClass' in counts) {
      const items: ServerPhoto[] = [];
      let cursor: string | null = null;
      let last: ServerPhotoPage;
      const unreviewed = () => items.some((p) => (p as DetectionPhoto).reviewed === false);
      do {
        last = await fetchPhotoPage(projectId, cursor);
        items.push(...last.items);
        cursor = last.nextCursor;
      } while (cursor && (all || (target ? !items.some((p) => p.id === target) : !unreviewed())));
      const dataset = pagedDataset(items, last.counts);
      if (cursor)
        dataset.more = {
          cursor,
          total: (last.counts as DetectionCounts | SegmentationCounts).total,
          fresh: items.length,
        };
      return { dataset };
    }
    if ('calibrationGood' in counts) {
      // (역할별 수가 없는 이전 서버의) 양품 참조 칸은 모든 사진을 쓴다.
      const items: ServerPhoto[] = [];
      let cursor: string | null = null;
      let last: ServerPhotoPage;
      do {
        last = await fetchPhotoPage(projectId, cursor);
        items.push(...last.items);
        cursor = last.nextCursor;
      } while (cursor);
      const dataset =
        'photosPerClass' in last.counts
          ? segmentationDataset(items as SegmentationServerPhoto[], last.counts)
          : 'boxesPerClass' in last.counts
            ? detectionDataset(items as DetectionPhoto[], last.counts)
            : anomalyDataset(items, last.counts as AnomalyReadiness);
      return { dataset };
    }
    // 분류: 칸마다 서버에서 앞쪽만 받고, 더 보기·전체 선택 때 이어 받는다.
    const bins: { key: string; query: string; total: number }[] = [
      ...Object.entries(counts.labels).map(([name, total]) => ({
        key: labelIdOf(name),
        query: `label=${encodeURIComponent(name)}`,
        total,
      })),
      { key: UNLABELED, query: 'label=', total: counts.unlabeled },
    ];
    const pages = await Promise.all(
      bins.map((b) =>
        b.total === 0
          ? Promise.resolve([] as ServerPhoto[])
          : fetchFiltered(
              projectId,
              b.query,
              target ? b.total : Math.min(b.total, depthOf(projectId, b.key)),
            ),
      ),
    );
    return { dataset: datasetFromServer(pages.flat(), counts, photoUrl, duplicateCount) };
  }

  function requireProject(id: string): void {
    if (!id) throw new ApiError('not-found', common.projectNotFound);
  }

  function parseJobId(id: string): { projectId: string; jobId: string } {
    const parts = splitJobId(id);
    if (!parts) throw new ApiError('not-found', common.jobNotFound);
    return parts;
  }

  async function splitFor(projectId: string, composite: string): Promise<SplitCounts> {
    const known = splits.get(composite);
    if (known) return known;
    const { counts } = await fetchCounts(projectId);
    const s = splitCountsOf(
      'calibrationGood' in counts
        ? { train: counts.train, val: counts.calibrationGood }
        : (counts as ServerCountsOnly['counts'] & { train: number; val: number }),
    );
    splits.set(composite, s);
    return s;
  }

  async function mapJob(raw: ServerJob): Promise<TrainingJob> {
    const composite = composeJobId(raw.projectId, raw.id);
    // 멈추기 응답처럼 진행 횟수를 빼고 오는 응답에서 횟수가 사라져 보이지 않게, 마지막으로 안 값을 이어 쓴다.
    const seen = progress.get(composite);
    const merged: ServerJob = {
      ...raw,
      epoch: raw.epoch ?? seen?.epoch ?? null,
      epochs: raw.epochs ?? seen?.epochs ?? null,
    };
    if (merged.epochs) progress.set(composite, { epoch: merged.epoch ?? 0, epochs: merged.epochs });
    return trainingJobFromServer(merged, await splitFor(raw.projectId, composite));
  }

  async function latestModel(projectId: string) {
    const p = await freshProject(projectId);
    // 사용자가 지정한 모델이 있으면 그것을, 없으면 가장 최근에 학습한 모델을 쓴다.
    let id =
      p.activeModelId ?? p.latestModelId ?? (p.latestJob?.state === 'done' ? p.latestJob.id : null);
    // 후보 시험이 만든 모델(검증 사진으로만 평가)은 지정하지 않으면 쓰지 않는다. 서버의 latestModelId는
    // 후보를 포함하므로, 사용자가 직접 학습한 가장 최근 모델을 모델 목록에서 찾는다.
    const candidate = p.latestJob?.validationOnly === true && p.latestJob.id === id;
    if (!p.activeModelId && candidate) {
      const { items } = await http.collection<ModelList>(`/projects/${projectId}/models`);
      id = items.find((m) => !m.validationOnly)?.id ?? null;
    }
    if (!id) throw new ApiError('model-not-ready', M.errors.modelNotReady);
    return { modelId: id, task: p.task };
  }

  /** 학습·가져오기 중인 프로젝트를 건드리면 서버가 409를 준다. 무엇을 하면 되는지 말해 준다. */
  async function projectCall<T>(call: () => Promise<T>): Promise<T> {
    try {
      return await call();
    } catch (e) {
      if (e instanceof ApiError && (e.code === 'training_running' || e.code === 'import_running'))
        throw new ApiError(e.code, M.errors.projectBusy);
      throw e;
    }
  }

  /* ---------- 가져오기 ---------- */
  async function waitForImport(projectId: string, jobId: string): Promise<ServerJob> {
    for (;;) {
      const job = await http.get<ServerJob>(`/projects/${projectId}/jobs/${jobId}`);
      if (job.state === 'done' || job.state === 'failed' || job.state === 'stopped') return job;
      await sleep(Math.min(pollMs, 200));
    }
  }

  /** 중지를 요청한 가져오기가 어떻게 끝났는지 (끝나지 않으면 잠시 뒤 포기하고 null) */
  async function settleImport(projectId: string, jobId: string): Promise<ServerJob | null> {
    for (let i = 0; i < 50; i++) {
      const job = await http
        .get<ServerJob>(`/projects/${projectId}/jobs/${jobId}`)
        .catch(() => null);
      if (!job) return null;
      if (job.state === 'done' || job.state === 'failed' || job.state === 'stopped') return job;
      await sleep(Math.min(pollMs, 200));
    }
    return null;
  }

  const api: Api = {
    projectAccess: projectAccessHttp(http),
    capabilities: {
      teamSettings: import.meta.env.VITE_TEAM_AUTH === '1',
      readFiles: true,
      removePhotos: true,
      removeDuplicates: true,
      emptyLabels: true,
      locationTask: true,
      anomalyTask: true,
      segmentationTask: true,
      sampleProject: false,
      trainingEstimate: true,
      trainingOptions: false,
      speeds: ['빠르게', '꼼꼼하게'],
      inspection: true,
      modelPackage: true,
      projectManagement: true,
      normalLabel: true,
    },

    async listProjects() {
      const { items } = await http.collection<{ items: ServerProject[] }>('/projects');
      return items
        .filter(
          (p) =>
            p.task === 'classification' ||
            p.task === 'detection' ||
            p.task === 'anomaly' ||
            p.task === 'segmentation',
        )
        .map((p) =>
          summaryFromServer(
            p,
            taskOf(p),
            p.coverUrl ? { id: `${p.id}-cover`, file: M.coverFile, url: p.coverUrl } : null,
          ),
        );
    },

    async getSampleInfo() {
      // 서버는 묶음 사진과 학습 환경이 있을 때만 샘플을 알린다. 묻지 못하면 보이지 않는다.
      const caps = await http
        .get<SampleCapabilities>('/capabilities')
        .catch((): SampleCapabilities => ({ sampleProject: false }));
      // 사진 수는 서버가 알려 준 묶음의 실제 장수. 이전 서버는 주지 않아 묶음의 기본 24장으로 말한다.
      const photos = caps.sampleProjectDetails?.photos;
      return {
        available: caps.sampleProject === true,
        name: SAMPLE_PROJECT_NAME,
        photoCount: typeof photos === 'number' ? photos : 24,
        thumbs: [],
      };
    },

    async createProject({ task, name }) {
      const p = await http.post<ServerProject>('/projects', {
        name,
        ...(task === 'location'
          ? { task: 'detection' }
          : task === 'reading'
            ? { task: 'text_reading' }
            : task === 'enhancement'
              ? { task: 'image_enhancement' }
              : task === 'anomaly' || task === 'segmentation'
                ? { task }
                : { task: 'classification', variant: task }),
      });
      return toProject(p);
    },

    async createSampleProject() {
      // 사용자마다 하나. 이미 있으면 서버가 같은 프로젝트를 돌려준다.
      const p = await http.post<ServerProject>('/sample-project');
      samples.add(p.id);
      return toProject(p);
    },

    async getProject(id) {
      requireProject(id);
      return toProject(await freshProject(id));
    },

    async renameProject(id, name) {
      requireProject(id);
      const p = await projectCall(() =>
        http.patch<ServerProject>(`/projects/${id}`, { name: name.trim() }),
      );
      return toProject(p);
    },

    async deleteProject(id) {
      requireProject(id);
      const r = await projectCall(() => http.delete<ServerProjectDeleted>(`/projects/${id}`));
      marked.delete(id);
      return { name: r.name, photos: r.removed.photos, models: r.removed.models };
    },

    async setNormalLabel(id, label) {
      requireProject(id);
      const p = await projectCall(() =>
        http.patch<ServerProject>(`/projects/${id}`, { normalLabel: label }, ifMatch(id)),
      );
      await fetchProject(id).catch(() => undefined); // 저장하면 ETag가 바뀌므로 새 값을 받아 둔다
      return toProject(p);
    },

    async setDirectionEnabled(id, enabled) {
      requireProject(id);
      const p = await projectCall(() =>
        http.patch<ServerProject>(`/projects/${id}`, { directionEnabled: enabled }, ifMatch(id)),
      );
      await fetchProject(id).catch(() => undefined);
      return toProject(p);
    },

    async markStep(id, step) {
      // 서버에는 "가 본 단계"가 없다. 이 화면에서 본 것만 기억하고, 새로고침하면 서버의 진행 상태로 되돌아간다.
      const set = marked.get(id) ?? new Set<Step>();
      set.add(step);
      marked.set(id, set);
      return toProject(await fetchProject(id));
    },

    async getDataset(projectId, targetPhoto) {
      requireProject(projectId);
      return (await loadDataset(projectId, false, targetPhoto)).dataset;
    },

    async getDatasetMore(projectId, cursor) {
      const page = await fetchPhotoPage(projectId, cursor);
      return { dataset: pagedDataset(page.items, page.counts), next: page.nextCursor };
    },

    async importPhotos(projectId, input: ImportInput) {
      const files = input.files ?? [];
      if (files.length === 0) throw new ApiError('no-files', M.errors.noFiles);
      const { counts: counts0 } = await fetchCounts(projectId);
      const segmentation = 'photosPerClass' in counts0;
      const detection = 'boxesPerClass' in counts0 || segmentation;
      const anomaly = 'calibrationGood' in counts0;
      const plan = planUpload(files, {
        flat: detection || input.labelId !== undefined,
        sidecars: segmentation,
        ...(options.uploadBatch?.files ? { batchFiles: options.uploadBatch.files } : {}),
        ...(options.uploadBatch?.bytes ? { batchBytes: options.uploadBatch.bytes } : {}),
      });
      const localSkipped = plan.skipped.map((x) => ({ name: x.name, reason: x.reason }));
      if (plan.files === 0)
        throw new ApiError('import-failed', M.errors.importNone, [
          M.errors.importEmpty,
          ...skippedLines(localSkipped),
        ]);
      const total = plan.photos;
      const bytesTotal = plan.bytes;
      const key = input.idempotencyKey ?? newIdempotencyKey();
      const serverSkipped: { name: string; reason: string }[] = [];
      const failed: FailedFile[] = [];
      let done = 0;
      let bytesDone = 0;
      let added = 0;
      let lastError: ApiError | null = null;
      let failCode = 'import-failed';
      let failedInRow = 0;
      // 취소하면 서버에 지금 묶음의 중지를 알린다. 서버가 받던 묶음은 하나도 남기지 않는다.
      let current: string | null = null;
      const cancelCurrent = () => {
        if (current)
          void http.post(`/projects/${projectId}/jobs/${current}/cancel`).catch(() => undefined);
      };
      input.signal?.addEventListener('abort', cancelCurrent, { once: true });
      const report = (
        extraFiles: number,
        extraBytes: number,
        currentName?: string,
        phase: 'sending' | 'checking' = 'sending',
      ) =>
        input.onProgress?.({
          done: Math.min(total, done + extraFiles),
          total,
          bytesDone: bytesDone + extraBytes,
          bytesTotal,
          failed: failed.filter((f) => !/\.json$/i.test(f.name)).length,
          phase,
          ...(currentName ? { current: currentName } : {}),
        });
      report(0, 0, plan.batches[0]?.[0]?.name);

      for (let b = 0; b < plan.batches.length; b++) {
        if (input.signal?.aborted) break;
        const batch = plan.batches[b] ?? [];
        const batchBytes = batch.reduce((n, f) => n + f.size, 0);
        const form = new FormData();
        for (const f of batch) form.append('files', f.file, f.path.split('/').at(-1));
        for (const f of batch) form.append('relativePaths', f.path);
        if (input.labelId)
          form.append('label', anomaly ? input.labelId : labelNameOf(input.labelId));
        // 드롭 하나에 키 하나, 묶음마다 끝에 번호. 같은 드롭을 다시 보내면 이미 들어간 묶음은 서버가 다시 넣지 않는다.
        const headers = { 'Idempotency-Key': `${key}.${b}`.slice(0, 128) };
        let job: ServerJob | null = null;
        for (let attempt = 0; ; attempt++) {
          try {
            // 먼저 작업 번호를 받아 두어야 보내는 도중에도 서버에 중지를 요청할 수 있다.
            current = (await http.post<ServerJob>(`/projects/${projectId}/imports/reserve`)).id;
            if (input.signal?.aborted) {
              cancelCurrent();
              break;
            }
            const sent = await http.postFormWithProgress<ServerJob>(
              `/projects/${projectId}/imports?jobId=${encodeURIComponent(current)}`,
              form,
              (loaded, all) => {
                const sentBytes = (loaded / all) * batchBytes;
                const i = fileAtBytes(batch, sentBytes);
                report(photosIn(batch.slice(0, i)), sentBytes, batch[i]?.name);
              },
              headers,
              input.signal,
            );
            report(photosIn(batch), batchBytes, undefined, 'checking');
            job = await waitForImport(projectId, sent.id);
            break;
          } catch (e) {
            if (input.signal?.aborted) break;
            const err =
              e instanceof ApiError ? e : new ApiError('unreachable', common.serverUnreachable);
            // 연결이 끊겼거나 다른 가져오기가 끝나기를 기다려야 하면 같은 키로 다시 보낸다.
            if (
              (err.code === 'unreachable' || err.code === 'import_running') &&
              attempt < RETRIES
            ) {
              await sleep(Math.min(pollMs, 500) * (attempt + 1));
              continue;
            }
            lastError = err;
            break;
          }
        }
        // 계정 허용량에 닿으면 남은 묶음도 같은 이유로 거절되므로 바로 멈춘다 (언제 풀리는지는 오류 문장에 있다).
        const quota = lastError?.code === 'upload_quota' || lastError?.code === 'job_quota';
        if (input.signal?.aborted) {
          // 서버가 이미 기록을 시작한 묶음은 중지되지 않고 끝난다. 그 결과만 센다.
          if (current) {
            const settled = await settleImport(projectId, current);
            if (settled?.state === 'done') added += settled.import?.added ?? 0;
          }
          break;
        }
        if (job && job.state === 'done') {
          added += job.import?.added ?? 0;
          serverSkipped.push(...(job.import?.skipped ?? []));
          failedInRow = 0;
        } else {
          const reason = job?.error ?? lastError?.message ?? M.errors.importNone;
          // 묶음 안의 사진이 모두 읽을 수 없는 경우(no_images)는 건너뜀, 그 밖에는 다시 보낼 수 있는 실패
          if (lastError?.code === 'no_images')
            serverSkipped.push(...batch.map((f) => ({ name: f.name, reason: 'unreadable' })));
          else failed.push(...batch.map((f) => ({ file: pinPath(f), name: f.name, reason })));
          failCode = lastError?.code ?? job?.state ?? failCode;
          failedInRow += 1;
          lastError = null;
        }
        current = null;
        done += photosIn(batch);
        bytesDone += batchBytes;
        report(0, 0, plan.batches[b + 1]?.[0]?.name);
        // 서버가 연달아 받지 못하면 남은 묶음도 실패할 것이므로 멈추고 다시 보내기를 권한다.
        if (failedInRow >= 2 || quota) {
          for (const rest of plan.batches.slice(b + 1))
            failed.push(
              ...rest.map((f) => ({ file: pinPath(f), name: f.name, reason: reasonOf(failed) })),
            );
          break;
        }
      }
      input.signal?.removeEventListener('abort', cancelCurrent);

      const { counts } = await fetchCounts(projectId);
      const cancelled = input.signal?.aborted === true;
      const skippedAll = [...localSkipped, ...serverSkipped];
      if (!cancelled && added === 0 && failed.length === 0)
        throw new ApiError('import-failed', M.errors.importNone, skippedLines(skippedAll));
      if (
        !cancelled &&
        added === 0 &&
        failed.filter((f) => !/\.json$/i.test(f.name)).length === total
      )
        throw new ApiError(failCode, failed[0]?.reason ?? M.errors.importNone, [
          M.errors.importAllFailed(total),
        ]);
      return {
        added,
        unlabeled: 'unlabeled' in counts ? counts.unlabeled : 0,
        skipped: skippedAll.length,
        skippedLines: skippedLines(skippedAll),
        failed,
        cancelled,
      };
    },

    async movePhotos(projectId, photoIds, target, onProgress) {
      const label = target === UNLABELED ? null : labelNameOf(target);
      // 서버가 한 번에 옮긴다: 모두 옮기거나, 오류가 나면 한 장도 옮기지 않는다.
      onProgress?.(0, photoIds.length);
      if (photoIds.length > 0)
        await projectCall(() =>
          http.post(`/projects/${projectId}/photos/move`, { ids: photoIds, label }),
        );
      onProgress?.(photoIds.length, photoIds.length);
      return (await loadDataset(projectId)).dataset;
    },

    async loadBin(projectId, bin, count) {
      const map = depths.get(projectId) ?? new Map<string, number>();
      map.set(
        bin,
        count === 'all' ? Number.MAX_SAFE_INTEGER : Math.max(count, depthOf(projectId, bin)),
      );
      depths.set(projectId, map);
      return (await loadDataset(projectId)).dataset;
    },

    async removePhotos(projectId, photoIds) {
      if (photoIds.length > 0)
        await http.post(`/projects/${projectId}/photos/delete`, { ids: photoIds });
      return (await loadDataset(projectId)).dataset;
    },
    async removeDuplicates(projectId) {
      const ids = (await fetchFiltered(projectId, 'duplicate=true', Number.MAX_SAFE_INTEGER)).map(
        (p) => p.id,
      );
      if (ids.length === 0) {
        const { dataset } = await loadDataset(projectId);
        if (dataset.kind !== 'classification') throw notReady(M.soonNames.thisAction);
        return { removed: 0, dataset };
      }
      await projectCall(() => http.post(`/projects/${projectId}/photos/delete`, { ids }));
      const fresh = (await loadDataset(projectId)).dataset;
      if (fresh.kind !== 'classification') throw notReady(M.soonNames.thisAction);
      return { removed: ids.length, dataset: fresh };
    },
    async addLabel(projectId, name) {
      await labelCall(() => http.post(`/projects/${projectId}/labels`, { name: name.trim() }));
      return (await loadDataset(projectId)).dataset;
    },
    async renameLabel(projectId, id, name) {
      await labelCall(() =>
        http.patch(`/projects/${projectId}/labels?label=${encodeURIComponent(labelNameOf(id))}`, {
          name: name.trim(),
        }),
      );
      return (await loadDataset(projectId)).dataset;
    },
    async deleteLabel(projectId, id) {
      await labelCall(() =>
        http.delete(`/projects/${projectId}/labels?label=${encodeURIComponent(labelNameOf(id))}`),
      );
      return (await loadDataset(projectId)).dataset;
    },
    async saveAnnotation(projectId, photo, annotation) {
      const size = photo.original;
      if (!size || annotation.revision === undefined) throw notReady(M.soonNames.save);
      const saved = await http.json<{ photo: DetectionPhoto; counts: DetectionCounts }>(
        `/projects/${projectId}/photos/${photo.id}/annotation`,
        {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            revision: annotation.revision,
            reviewed: annotation.reviewed,
            boxes: annotation.boxes.map((b) => ({
              id: b.id,
              cls: b.cls,
              // 회전 박스는 픽셀 좌표와 그 외접 사각형(서버가 1e-3 안에서 같아야 받는다)을 보낸다.
              ...(b.rotated ? { rotated: b.rotated, ...envelope(b.rotated) } : toPixels(b, size)),
            })),
          }),
        },
      );
      return {
        annotation: detectionAnnotation(saved.photo),
        readiness: {
          ...saved.counts,
          reason: readinessReason(saved.counts.code, saved.counts.reason),
        },
      };
    },

    async setAnomalyGroup(projectId, photoId, groupKey) {
      await http.patch(`/projects/${projectId}/photos/${photoId}`, { groupKey });
      return (await loadDataset(projectId)).dataset;
    },
    async setAnomalyThreshold(projectId, reviewThreshold) {
      await http.patch(`/projects/${projectId}`, { reviewThreshold }, ifMatch(projectId));
      await fetchProject(projectId).catch(() => undefined);
    },
    async setPassTargets(projectId, targets) {
      await projectCall(() =>
        http.patch<ServerProject>(`/projects/${projectId}`, targets, ifMatch(projectId)),
      );
      // 새 ETag와 새 목표로 다시 판단한 근거를 함께 받는다.
      return toProject(await fetchProject(projectId));
    },
    getAllowances: () => http.get<MemberAllowances>('/server/member-allowances'),
    getFieldSettings: (projectId) =>
      http.get<FieldSettings>(`/projects/${projectId}/review/field-settings`),
    setFieldSettings: (projectId, settings) =>
      http.json<FieldSettings>(`/projects/${projectId}/review/field-settings`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(settings),
      }),
    async setAnomalyOverride(projectId, modelId, input) {
      await http.json(`/projects/${projectId}/models/${modelId}/auto-ok`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(input),
      });
    },
    async getTrainingPlan(projectId, speedName) {
      const speed = SERVER_SPEED[speedName] ?? 'fast';
      const [{ counts }, estimate] = await Promise.all([
        fetchCounts(projectId),
        http
          .get<ServerEstimate>(`/projects/${projectId}/training/estimate?speed=${speed}`)
          .catch(() => null),
      ]);
      // 같은 서버·같은 조건으로 끝난 학습이 있을 때만 예상 시간을 보인다 (근거가 없으면 말하지 않는다).
      const known =
        estimate?.estimatedSeconds != null && estimate.basis
          ? {
              estimatedMinutes: Math.max(1, Math.round(estimate.estimatedSeconds / 60)),
              estimateRuns: estimate.basis.samples.length,
            }
          : { estimatedMinutes: null };
      if ('boxesPerClass' in counts) {
        return {
          ...(estimate?.initializationWarning
            ? { initializationWarning: estimate.initializationWarning }
            : {}),
          photoCount: counts.reviewed,
          classCount: Object.values(counts.boxesPerClass).filter((n) => n > 0).length,
          ...known,
          ...(counts.reason
            ? { blockedReason: readinessReason(counts.code, counts.reason) ?? counts.reason }
            : {}),
        };
      }
      if ('photosPerClass' in counts) {
        return {
          ...(estimate?.initializationWarning
            ? { initializationWarning: estimate.initializationWarning }
            : {}),
          photoCount: counts.reviewed,
          classCount: Object.values(counts.photosPerClass).filter((n) => n > 0).length,
          ...known,
          ...(counts.reason
            ? { blockedReason: readinessReason(counts.code, counts.reason) ?? counts.reason }
            : {}),
        };
      }
      if ('calibrationGood' in counts) {
        const anomaly = localReadiness(counts);
        return {
          anomaly,
          photoCount: anomaly.train,
          classCount: 1,
          ...known,
          ...(!anomaly.ready ? { blockedReason: anomaly.reason ?? A.notReady } : {}),
        };
      }
      return {
        photoCount: counts.total - counts.unlabeled,
        classCount: Object.keys(counts.labels).length,
        ...known,
      };
    },

    async startTraining(projectId, options) {
      const speed = SERVER_SPEED[options.speed];
      if (!speed) throw new ApiError('unsupported-speed', M.errors.unsupportedSpeed(options.speed));
      const raw = await http.post<ServerJob>(`/projects/${projectId}/training`, {
        speed,
        ...(options.advanced && Object.keys(options.advanced).length > 0
          ? { advanced: options.advanced }
          : {}),
      });
      const composite = composeJobId(projectId, raw.id);
      splits.delete(composite);
      return mapJob(raw);
    },

    async getTrainingJob(id) {
      const { projectId, jobId } = parseJobId(id);
      return mapJob(await http.get<ServerJob>(`/projects/${projectId}/jobs/${jobId}`));
    },

    watchTrainingJob(id, onUpdate): Unsubscribe {
      const parts = splitJobId(id);
      if (!parts) return () => undefined;
      let stopped = false;
      let timer: ReturnType<typeof setTimeout> | undefined;
      const tick = async () => {
        const seqBefore = cancelSeq.get(id) ?? 0;
        try {
          const raw = await http.get<ServerJob>(`/projects/${parts.projectId}/jobs/${parts.jobId}`);
          if (stopped) return;
          const job = await mapJob(raw);
          // 멈추기를 누르기 전에 보낸 조회의 "running"이 멈추는 중 표시를 덮어쓰지 않게 한다.
          const stale = (cancelSeq.get(id) ?? 0) !== seqBefore && job.status === 'running';
          if (!stale && !stopped) onUpdate(job);
          if (job.status !== 'running' && job.status !== 'stopping') return;
        } catch {
          /* 잠깐 연결이 끊겨도 계속 물어본다 */
        }
        if (!stopped) timer = setTimeout(() => void tick(), pollMs);
      };
      void tick();
      return () => {
        stopped = true;
        if (timer) clearTimeout(timer);
      };
    },

    async cancelTrainingJob(id) {
      const { projectId, jobId } = parseJobId(id);
      const raw = await http.post<ServerJob>(`/projects/${projectId}/jobs/${jobId}/cancel`);
      cancelSeq.set(id, (cancelSeq.get(id) ?? 0) + 1);
      return mapJob(raw);
    },

    getTrainingCatalogue(projectId) {
      return http.get<TrainingCatalogue>(`/projects/${projectId}/training/catalogue`);
    },
    preflightTraining(projectId, speedName, advanced) {
      return http.post<TrainingPreflight>(`/projects/${projectId}/training/preflight`, {
        speed: SERVER_SPEED[speedName] ?? 'fast',
        ...(advanced && Object.keys(advanced).length > 0 ? { advanced } : {}),
      });
    },
    estimateCandidate(projectId, advanced) {
      return http.post<CandidateEstimate>(
        `/projects/${projectId}/training/estimate?validationOnly=true`,
        { advanced },
      );
    },
    describeModel(projectId, modelId, description) {
      return projectCall(() =>
        http.patch<ModelDescription>(
          `/projects/${projectId}/models/${encodeURIComponent(modelId)}`,
          description,
        ),
      );
    },
    async listModels(projectId) {
      const list = await http.collection<ModelList>(`/projects/${projectId}/models`);
      // 사진 쌍 복원 모델은 검사 모델이 아니다(서버는 사용 중으로 지정할 수 없다고 거절한다). 복원 화면이 따로 읽는다.
      return {
        ...list,
        items: list.items.filter(
          (m) => (m as { family?: string | null }).family !== 'image_enhancement',
        ),
      };
    },
    async setActiveModel(projectId, modelId) {
      const r = await projectCall(() =>
        http.json<{ activeModelId: string }>(
          `/projects/${projectId}/models/${encodeURIComponent(modelId)}/active`,
          { method: 'PUT' },
        ),
      );
      return r.activeModelId;
    },
    startSearch(projectId, input, key) {
      return projectCall(() =>
        http.json<SearchJob>(`/projects/${projectId}/training/search`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'Idempotency-Key': key },
          body: JSON.stringify(input),
        }),
      );
    },
    getSearch(projectId, searchId) {
      return http.get<SearchJob>(`/projects/${projectId}/jobs/${encodeURIComponent(searchId)}`);
    },
    cancelSearch(projectId, searchId) {
      return http.post<SearchJob>(
        `/projects/${projectId}/jobs/${encodeURIComponent(searchId)}/cancel`,
      );
    },
    compareModels(projectId, modelIds, onWait) {
      return settleEvaluation<ModelComparison>(
        http,
        projectId,
        `/projects/${projectId}/models/compare`,
        { models: modelIds },
        pollMs,
        onWait,
      );
    },
    evaluations: createHttpEvaluations(http, pollMs),
    async getInputChanges(projectId) {
      return inputChangesFromServer((await fetchProject(projectId)).inputChanges) ?? [];
    },

    async getResults(projectId) {
      const { modelId, task } = await latestModel(projectId);
      const path = `/projects/${projectId}/models/${modelId}/results`;
      // 실험용 패치 모델의 결과는 어느 작업에서나 같은 경로에서 다른 모양으로 온다 (family: 'patch').
      const raw = await http.get<unknown>(path);
      const empty = {
        score: null,
        headline: { before: '', highlight: '', after: '' },
        facts: [],
        advice: '',
        wrong: [],
        metrics: [],
      };
      if (isPatchResults(raw))
        return {
          patch: patchResults(raw, (id) =>
            http.url(`/projects/${projectId}/photos/${encodeURIComponent(id)}/thumbnail`),
          ),
          ...empty,
        };
      if (task === 'detection') {
        // Read annotations first so a newer edit is reflected by the evaluation's stale flag.
        const { dataset } = await loadDataset(projectId, true);
        if (dataset.kind !== 'detection') throw notReady(M.soonNames.location);
        const ev = await http.get<DetectionEvaluation>(path);
        const passEvidence = passEvidenceFromOperating(
          (raw as { operatingEvidence?: unknown }).operatingEvidence,
        );
        return {
          ...detectionResults(ev, dataset, passEvidence ? passEvidence.reason : undefined),
          passEvidence,
        };
      }
      if (task === 'segmentation') {
        return {
          passEvidence: passEvidenceFromOperating(
            (raw as { operatingEvidence?: unknown }).operatingEvidence,
          ),
          segmentation: segmentationResults(raw as SegmentationResults, (id, kind) =>
            http.url(
              `/projects/${projectId}/photos/${encodeURIComponent(id)}/${kind === 'mask' ? 'mask' : kind}`,
            ),
          ),
          ...empty,
        };
      }
      if (task === 'anomaly') {
        const anomaly = raw as AnomalyResults;
        const operating = (raw as { operatingEvidence?: unknown }).operatingEvidence;
        // 서버가 사진 지움 여부를 thumbnailUrl·previewUrl의 null로 알려 준다. 값이 없는 이전 서버는 사진 id로 경로를 만든다.
        const photo = (id: string, kind: 'thumbnail' | 'preview') =>
          http.url(`/projects/${projectId}/photos/${encodeURIComponent(id)}/${kind}`);
        const fromServer = (value: string | null | undefined, fallback: string | undefined) =>
          value === null ? undefined : (value ?? fallback);
        return {
          anomaly: {
            ...anomaly,
            calibration: {
              ...anomaly.calibration,
              warning: anomaly.calibration.warning
                ? serverNotice(anomaly.calibration.warning, anomaly.calibration.warningCode)
                : null,
            },
            // 요청한 모델의 운영 근거(지금 목표)가 있으면 그것이 지금의 근거다. 없으면 학습 때 정책 기록.
            ...(operating !== undefined
              ? {
                  passEvidence: passEvidenceFromOperating(operating),
                  passEvidenceCurrent: true,
                }
              : {
                  passEvidence: passEvidenceFromPolicy(
                    anomaly as unknown as Record<string, unknown>,
                  ),
                }),
            photos: anomaly.photos.map((p) => {
              const thumbnailUrl = fromServer(
                p.thumbnailUrl,
                p.originalUrl ? photo(p.photoId, 'thumbnail') : undefined,
              );
              const previewUrl = fromServer(
                p.previewUrl,
                p.originalUrl ? photo(p.photoId, 'preview') : undefined,
              );
              const { thumbnailUrl: _t, previewUrl: _p, ...rest } = p;
              void _t;
              void _p;
              return {
                ...rest,
                ...(thumbnailUrl ? { thumbnailUrl } : {}),
                ...(previewUrl ? { previewUrl } : {}),
              };
            }),
          },
          ...empty,
        };
      }
      return resultsFromServer(raw as ServerEvaluation, photoUrl, resolved.get(projectId) ?? {});
    },

    async resolveWrongPhoto(projectId, wrongIdValue, action) {
      if (action !== 'relabel') throw notReady(M.soonNames.thisAction);
      const { modelId } = await latestModel(projectId);
      const ev = await http.get<ServerEvaluation>(
        `/projects/${projectId}/models/${modelId}/results`,
      );
      const m = ev.mistakes.find((x) => wrongId(x) === wrongIdValue);
      if (!m?.photo) throw new ApiError('not-found', common.photoNotFound);
      await http.patch(`/projects/${projectId}/photos/${m.photo.id}`, { label: m.prediction });
      const done = { ...(resolved.get(projectId) ?? {}) };
      done[wrongIdValue] = M.resolvedRelabel(m.prediction);
      resolved.set(projectId, done);
      return api.getResults(projectId);
    },

    async alignedCrop(projectId, input) {
      const file = input.file;
      if (!file) throw new ApiError('no-files', M.errors.judgeNoFile);
      const { modelId } = await latestModel(projectId);
      const form = new FormData();
      form.append('file', file, file.name);
      const res = await http.postFormWithHeaders(
        `/projects/${projectId}/models/${encodeURIComponent(modelId)}/aligned-crop?mode=axis`,
        form,
      );
      const num = (k: string) => {
        const v = Number(res.headers.get(k));
        return res.headers.get(k) !== null && Number.isFinite(v) ? v : null;
      };
      return {
        blob: res.blob,
        angle: num('X-Axis-Angle'),
        confidence: num('X-Axis-Confidence'),
      };
    },

    async listTestSamples() {
      return [];
    },

    async judgePhoto(projectId, input) {
      const file = input.file;
      if (!file) throw new ApiError('no-files', M.errors.judgeNoFile);
      const { modelId } = await latestModel(projectId);
      const form = new FormData();
      form.append('file', file, file.name);
      const started = performance.now();
      const j = await http.postForm<
        | ServerJudgment
        | DetectionJudgment
        | AnomalyPrediction
        | SegmentationPrediction
        | ServerPatchPrediction
      >(`/projects/${projectId}/models/${modelId}/predict`, form);
      // 서버가 잰 처리 시간(업로드 수신 제외)이 있으면 그것을, 없으면 브라우저가 잰 왕복 시간을 쓴다.
      const serverMs = (j as { processingMs?: number }).processingMs;
      const seconds =
        typeof serverMs === 'number'
          ? Math.round(serverMs / 100) / 10
          : Math.round(((performance.now() - started) / 1000) * 10) / 10;
      const photo: Photo = { id: 'judged', file: file.name, url: URL.createObjectURL(file) };
      // 실험용 패치 모델: 위치 후보와 점수 분포가 온다. 투명 PNG가 아니라 사진을 합성한 JPEG이므로 따로 다룬다.
      if (isPatchPrediction(j))
        return {
          patch: patchPrediction(j),
          photo,
          marks: [],
          confidence: null,
          seconds,
          verdict: A.verdict[j.verdict],
          tone: j.verdict === 'OK' ? 'ok' : j.verdict === 'NG' ? 'bad' : 'recheck',
          reason: j.reason ? (P.reasons[j.reason] ?? '') : '',
        };
      if ('overlayUrl' in j)
        return {
          segmentation: j,
          photo: { ...photo, original: { url: photo.url, width: j.width, height: j.height } },
          marks: [],
          confidence: null,
          seconds,
          verdict: A.verdict[j.verdict],
          tone: j.verdict === 'OK' ? 'ok' : j.verdict === 'NG' ? 'bad' : 'recheck',
          reason: '',
        };
      if ('regions' in j)
        return {
          anomaly: j,
          photo,
          marks: [],
          confidence: null,
          seconds,
          verdict: A.verdict[j.verdict],
          tone: j.verdict === 'OK' ? 'ok' : j.verdict === 'NG' ? 'bad' : 'recheck',
          reason: j.processingError ? A.processingFailed : '',
        };
      return 'boxes' in j
        ? detectionJudgment(j, photo, seconds)
        : judgmentFromServer(j, photo, seconds);
    },

    async saveMask(projectId, photoId, edit: MaskEdit) {
      const saved = await http.json<{
        photo: SegmentationServerPhoto;
        counts: SegmentationCounts;
      }>(`/projects/${projectId}/photos/${encodeURIComponent(photoId)}/mask`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(edit),
      });
      const mask: MaskInfo = maskInfo(saved.photo);
      const readiness: SegmentationReadiness = segmentationReadiness(saved.counts);
      return { mask, readiness };
    },

    async exportMask(projectId, photoId, format) {
      const base = `/projects/${projectId}/photos/${encodeURIComponent(photoId)}/mask`;
      const blob = await http.blob(format === 'png' ? base : `${base}/labelme`);
      return { blob, filename: `${photoId}.${format === 'png' ? 'mask.png' : 'json'}` };
    },

    async getInspectionFolders(projectId): Promise<InspectionFolders> {
      const folders: InspectionFolders = { input: [], output: [] };
      const count = (page: InspectionFolders) => new Set([...page.input, ...page.output]).size;
      for await (const page of http.pages<InspectionFolders>(
        `/projects/${projectId}/inspection-folders`,
        count,
      )) {
        folders.input.push(...page.input);
        folders.output.push(...page.output);
      }
      return folders;
    },

    async startInspection(projectId, source: InspectionSource): Promise<InspectionRun> {
      const { modelId } = await latestModel(projectId);
      const base = `/projects/${projectId}/models/${modelId}/inspections`;
      let started: { id: string };
      if (source.kind === 'folder') {
        started = await http.post<{ id: string }>(`${base}/folder`, { folder: source.folder });
      } else {
        const form = new FormData();
        for (const f of source.files) form.append('files', f, f.name);
        started = await http.postForm<{ id: string }>(`${base}/upload`, form);
      }
      return http.get<InspectionRun>(`/projects/${projectId}/inspections/${started.id}`);
    },
    async listInspections(projectId, archive = 'available'): Promise<InspectionRun[]> {
      const { items } = await http.collection<{ items: InspectionRun[] }>(
        `/projects/${projectId}/inspections?archive=${archive}`,
      );
      return items;
    },
    getInspection(projectId, runId): Promise<InspectionRun> {
      return http.get<InspectionRun>(
        `/projects/${projectId}/inspections/${encodeURIComponent(runId)}`,
      );
    },
    cancelInspection(projectId, runId): Promise<InspectionRun> {
      return http.post<InspectionRun>(
        `/projects/${projectId}/inspections/${encodeURIComponent(runId)}/cancel`,
      );
    },
    listInspectionRows(
      projectId,
      runId,
      query: InspectionRowQuery = {},
    ): Promise<InspectionRowPage> {
      const params = new URLSearchParams();
      if (query.verdict) params.set('verdict', query.verdict);
      if (query.order === 'defect') params.set('order', 'defect');
      params.set('after', String(query.after ?? 0));
      params.set('limit', String(query.limit ?? 100));
      return http.get<InspectionRowPage>(
        `/projects/${projectId}/inspections/${encodeURIComponent(runId)}/photos?${params}`,
      );
    },
    decideInspection(projectId, runId, rowId, decision, guard): Promise<InspectionRow> {
      return http.post<InspectionRow>(
        `/projects/${projectId}/inspections/${encodeURIComponent(runId)}/photos/${rowId}/decision`,
        { decision, revision: guard.revision, policyRevision: guard.policyRevision },
      );
    },
    undoInspection(projectId, runId, rowId, guard): Promise<InspectionRow> {
      const query = new URLSearchParams({
        revision: String(guard.revision),
        policyRevision: guard.policyRevision,
      });
      return http.delete<InspectionRow>(
        `/projects/${projectId}/inspections/${encodeURIComponent(runId)}/photos/${rowId}/decision?${query}`,
      );
    },
    inspectionImageUrl(projectId, runId, rowId, overlay, size) {
      const query = new URLSearchParams();
      if (size) query.set('size', String(size));
      if (overlay) query.set('overlay', 'true');
      const q = query.toString();
      return http.url(
        `/projects/${projectId}/inspections/${encodeURIComponent(runId)}/photos/${rowId}/image${q ? `?${q}` : ''}`,
      );
    },
    inspectionCsvUrl(projectId, runId) {
      return http.url(
        `/projects/${projectId}/inspections/${encodeURIComponent(runId)}/results.csv`,
      );
    },
    copyInspection(projectId, runId, folder): Promise<InspectionCopy> {
      return http.post<InspectionCopy>(
        `/projects/${projectId}/inspections/${encodeURIComponent(runId)}/copy`,
        { folder },
      );
    },

    async buildModelPackage(projectId, signal) {
      const { modelId } = await latestModel(projectId);
      const blob = await http.blob(
        `/projects/${projectId}/models/${encodeURIComponent(modelId)}/package`,
        signal,
      );
      return readPackage(modelId, blob);
    },
  };
  return {
    ...api,
    smart: httpSmart(http),
    labelQueue: (projectId, modelId) =>
      http.get(
        `/projects/${encodeURIComponent(projectId)}/models/${encodeURIComponent(modelId)}/label-queue`,
      ),
    prelabel: createHttpPrelabel(http),
    field: fieldService(http),
    site: createHttpSite(http, async (id) => (await latestModel(id)).modelId),
  };
}

const reasonOf = (failed: readonly FailedFile[]) =>
  failed.at(-1)?.reason ?? common.serverUnreachable;

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));
