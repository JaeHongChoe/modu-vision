import { classificationReadinessByCount } from '../../domain/checks';
import { photoWork as W } from '../../messages.photowork';
import type {
  EvaluationCharts,
  OperationsStatus,
  PassCopyIssues,
  RoutingForecast,
  UnseenPreview,
  WatchLimit,
} from '../generated';
import { createHttpCalibration } from '../calibration';
import { createHttpEvaluationSheets } from '../evaluationSheets';
import { passEvidenceFromOperating, passEvidenceFromPolicy } from '../passEvidence';
import type {
  FieldSettings,
  MemberAllowances,
  SampleCapabilities,
  TrainingRun,
} from '../generated';
import { fieldService } from '../field';
import { releaseOf } from '../release';
import { trendsService } from '../trends';
import { lineResponseService } from '../lineResponse';
import { lineOriginalsService } from '../lineOriginals';
import { accelerationService } from '../acceleration';
import { httpSmart } from '../smart';
import { httpLabelDrafts } from '../labelDrafts';
import { projectAccessHttp } from '../projectAccess';
import { smallestDefectHttp } from '../smallestDefect';
import { labelQualityHttp } from '../labelQuality';
import { labelRequestsHttp } from '../labelRequests';
import { labelUndoHttp } from '../labelUndo';
import {
  ApiError,
  type Api,
  type Dataset,
  type DeletedModelSummary,
  type DeleteProjectResult,
  type FailedFile,
  type ImportInput,
  type Photo,
  type PassTargetsChange,
  type Project,
  type Results,
  type Step,
  type TrainingJob,
  type Unsubscribe,
} from '../types';
import { hasAreas } from '../segmentation';
import type { AnomalyPrediction, AnomalyReadiness, AnomalyResults } from '../anomaly';
import type { DesignationHistory, DesignationPreview } from '../designation';
import type {
  InspectionChoice,
  InspectionCopy,
  InspectionFolders,
  InspectionRow,
  InspectionRowPage,
  UnjudgedPhotos,
  InspectionRowQuery,
  InspectionRun,
  InspectionSource,
} from '../inspection';
import type {
  AutomaticEstimate,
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
import { heldReason } from '../../domain/heldReason';
import { readPackage } from '../../domain/zip';
import { SAMPLE_PROJECT_NAME } from '../../messages.home';
import { evidence } from '../../messages.evidence';
import {
  createHttpEvaluations,
  inputChangesFromServer,
  settledResults,
  settleEvaluation,
} from './evaluationHttp';
import { httpExplanation } from './explanationHttp';
import {
  maskInfo,
  segmentationDataset,
  segmentationReadiness,
  segmentationResults,
} from './segmentationMapping';
import { anomalyDataset, localReadiness } from './anomalyMapping';
import { friendlyMessage, readinessReason, serverNotice } from '../errors';
import { isUnknownOutcome } from '../unknownOutcome';
import { newIdempotencyKey } from '../../domain/idempotency';
import { REREAD_LIMIT_MS, whileHeard, within } from '../../domain/within';
import { duplicateSelection, labelKey } from '../../domain/dataset';
import { anomalyFolderLabel, anomalyFolderRoles } from '../../domain/importRoles';
import {
  fileAtBytes,
  originalNames,
  photosIn,
  pinPath,
  planUpload,
  receivedFiles,
} from '../../domain/uploadPlan';
import { sameInspectionChoice, shownFor } from '../inspection';
import {
  anomaly as A,
  board as B,
  common,
  patch as P,
  server as M,
  modelPackage,
  result as R,
} from '../../messages';
import { toPixels } from '../../domain/detectionGeometry';
import { serverEnvelope } from '../../domain/rotated';
import {
  detectionAnnotation,
  detectionDataset,
  detectionJudgment,
  detectionResults,
} from './detectionMapping';
import { filenameOf, Http, SkippedUpload, type ClientOptions } from './client';
import { predictUpload } from './predictUpload';
import { createHttpPrelabel } from './prelabelHttp';
import { createHttpOrganize } from './organizeHttp';
import { createHttpSite } from './siteHttp';
import { createHttpTrainingInsight } from './trainingInsightHttp';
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
  photoFromServer,
  labelId as labelIdOf,
  isActive,
  judgmentFromServer,
  labelNameOf,
  projectFromServer,
  resultsFromServer,
  skippedLines,
  splitJobId,
  summaryFromServer,
  taskKindOf,
  trainingJobFromServer,
  UNLABELED,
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
import type { InspectionPhotoView } from '../photoView';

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

/**
 * 연속 확정으로 연결이 다 차면 표시용 사진이 저장 뒤에서 기다립니다.
 * 같은 서버의 연결 6개 중 2개를 사진과 목록에 쓸 수 있도록 확정은 최대 4개씩 보냅니다.
 * 빈 자리가 나면 먼저 누른 사진부터 보냅니다.
 * 본문, 로그인 확인과 요청 머리글은 대기하기 전에 Http에서 만듭니다.
 */
function decisionTransport(send: typeof fetch = (...args) => fetch(...args)): typeof fetch {
  let active = 0;
  const waiting: Array<() => void> = [];
  return async (...args) => {
    if (active < 4) active++;
    else await new Promise<void>((resolve) => waiting.push(resolve));
    try {
      return await send(...args);
    } finally {
      const next = waiting.shift();
      if (next) next();
      else active--;
    }
  };
}

const RETRIES = 2;
/** 다시 보낸 묶음을 서버가 받고 있는지 묻는 간격 */
const ASK_RECEIVING_MS = 2_000;

const notReady = (what: string) => new ApiError('not-available', common.notAvailable(what));

/**
 * 실제 백엔드(/api/v2)에 연결하는 어댑터. 분류와 검출을 지원한다.
 * 서버에 없는 기능은 흉내 내지 않고 `capabilities`로 알려 화면이 숨기거나 "준비 중"으로 막게 한다.
 */
export function createHttpApi(options: HttpApiOptions = {}): Api {
  const http = new Http(options);
  const decisions = new Http({ ...options, fetch: decisionTransport(options.fetch) });
  const pollMs = options.pollMs ?? 1000;
  const marked = new Map<string, Set<Step>>();
  const progress = new Map<string, { epoch: number; epochs: number }>(); // 작업 id → 마지막으로 안 진행
  const cancelSeq = new Map<string, number>(); // 작업 id → 멈추기를 누른 횟수

  /* ---------- 서버 읽기 ---------- */
  const fetchPhotoPage = (projectId: string, cursor: string | null, limit = PAGE) =>
    http.get<ServerPhotoPage>(
      `/projects/${projectId}/photos?limit=${limit}${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ''}&order=name`,
    );

  const photoUrl = (p: ServerPhoto): string => p.thumbnailUrl;

  /**
   * 프로젝트를 읽을 때 받은 ETag. 판정 기준·양품 이름표를 저장할 때 If-Match로 보내므로, 읽은 뒤 다른 곳에서
   * 바뀌었다면 서버가 409 policy_changed로 거절한다 (오래된 화면이 새 기준을 덮어쓰지 않는다).
   */
  const etags = new Map<string, string>();
  const ifMatch = (id: string): Record<string, string> => {
    const tag = etags.get(id);
    return tag ? { 'If-Match': tag } : {};
  };

  type ReadProject = ServerProject & Pick<Project, 'policyRevision'>;
  async function fetchProject(id: string): Promise<ReadProject> {
    const { data, headers } = await http.getWithHeaders<ServerProject>(`/projects/${id}`);
    const tag = headers.get('etag');
    if (tag) etags.set(id, tag);
    return tag
      ? { ...data, settingsRevision: tag, policyRevision: tag }
      : { ...data, policyRevision: null };
  }

  /** 저장한 값과 같은 응답의 ETag를 쓴다. 뒤따른 조회로 다른 사람의 변경까지 읽은 것으로 처리하지 않는다. */
  async function patchSettings(
    id: string,
    settings:
      | { normalLabel: string | null; unsettledMisses?: number }
      | { directionEnabled: boolean; expectedDirectionEnabled: boolean }
      | { reviewThreshold: number | null }
      | Omit<PassTargetsChange, 'expectedRevision'>,
    expectedRevision?: string,
  ) {
    const { data, headers } = await http.patchWithHeaders<ServerProject>(
      `/projects/${id}`,
      settings,
      expectedRevision
        ? { 'If-Match': expectedRevision }
        : 'normalLabel' in settings
          ? {}
          : ifMatch(id),
    );
    const tag = headers.get('etag');
    if (tag) etags.set(id, tag);
    else await fetchProject(id).catch(() => undefined); // 저장 응답에 설정 번호가 없는 이전 서버
    return tag
      ? { ...data, settingsRevision: tag, policyRevision: tag }
      : { ...data, policyRevision: null };
  }

  /** 서버가 "마지막으로 본 상태"만 들고 있을 수 있으므로, 진행 중이던 작업은 지금 상태를 한 번 더 확인한다. */
  async function freshProject(id: string): Promise<ReadProject> {
    let p = await fetchProject(id);
    if (p.latestJob && (p.latestJob.state === null || isActive(p.latestJob.state))) {
      await http.get<ServerJob>(`/projects/${id}/jobs/${p.latestJob.id}`);
      p = await fetchProject(id);
    }
    if (p.activeModelId) return p;
    // 이전 서버는 마지막 작업을 최신 모델로 주거나 검증용 후보까지 포함한다.
    // 화면의 제목과 평가·판정 요청에 같은 번호를 쓴다. 자동 학습에서 고른 모델은 유지한다.
    // null은 서버가 사용 가능한 모델이 없다고 확인한 값이다. 지운 모델도 학습 기록은 완료로 남는다.
    let latestModelId =
      p.latestModelId === undefined && p.resume === 'results' && p.latestJob?.state === 'done'
        ? p.latestJob.id
        : (p.latestModelId ?? null);
    if (
      p.latestJob?.validationOnly &&
      p.latestJob.id === latestModelId &&
      p.latestAutoModelId !== latestModelId
    ) {
      const { items } = await http.collection<ModelList>(`/projects/${id}/models`);
      latestModelId = items.find((m) => !m.validationOnly)?.id ?? null;
    }
    return { ...p, latestModelId };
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
  const toProject = (p: ReadProject): Project => {
    const out = projectFromServer(p, taskOf(p), [...(marked.get(p.id) ?? [])]);
    out.policyRevision = p.policyRevision ?? null;
    const changes = inputChangesFromServer(p.inputChanges);
    if (changes) out.inputChanges = changes;
    if (p.settingsRevision) out.settingsRevision = p.settingsRevision;
    if (typeof p.reviewThreshold === 'number') out.reviewThreshold = p.reviewThreshold;
    if (typeof p.defaultReviewThreshold === 'number')
      out.defaultReviewThreshold = p.defaultReviewThreshold;
    if (typeof p.missRateTarget === 'number') out.missRateTarget = p.missRateTarget;
    if (typeof p.targetReviewShare === 'number') out.targetReviewShare = p.targetReviewShare;
    if (Array.isArray(p.passesBeforeTightening))
      out.passesBeforeTightening = p.passesBeforeTightening.filter(
        (id): id is string => typeof id === 'string',
      );
    if (
      p.task === 'anomaly' ||
      p.task === 'classification' ||
      p.task === 'detection' ||
      p.task === 'segmentation'
    )
      out.passEvidence = passEvidenceFromPolicy(
        p.validationPolicy,
        p.activeModelId ?? p.latestModelId,
      );
    if (p.automaticPassState) out.passState = p.automaticPassState;
    if (p.task === 'anomaly' && p.validationPolicy && 'reason' in p.validationPolicy)
      out.anomalyPolicy = {
        ...(typeof p.validationPolicy.releaseRevision === 'string'
          ? { releaseRevision: p.validationPolicy.releaseRevision }
          : {}),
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

  /** 이름표와 사진 수, 그리고 서버가 그것을 센 때의 설정 번호 */
  const fetchCounts = async (projectId: string) => {
    const { data, headers } = await http.getWithHeaders<ServerCountsOnly>(
      `/projects/${projectId}/photos/counts`,
    );
    return {
      ...data,
      photoRevision: headers.get('x-mv-photo-revision'),
      settingsRevision: headers.get('x-mv-settings-revision'),
    };
  };

  /** 조건에 맞는 사진을 want장까지 쪽을 이어 받는다. */
  async function fetchFiltered(projectId: string, query: string, want: number) {
    const items: ServerPhoto[] = [];
    let cursor: string | null = null;
    do {
      const limit = Math.max(1, Math.min(PAGE, want - items.length));
      const page: ServerPhotoPage = await http.get<ServerPhotoPage>(
        `/projects/${projectId}/photos?${query}&limit=${limit}${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ''}&order=name`,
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
  function pagedDataset(
    items: ServerPhoto[],
    counts: ServerPhotoPage['counts'],
    duplicateCount: number,
  ) {
    return 'photosPerClass' in counts
      ? segmentationDataset(items as SegmentationServerPhoto[], counts, duplicateCount)
      : detectionDataset(items as DetectionPhoto[], counts as DetectionCounts, duplicateCount);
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
    const { counts, duplicateCount, inputIssues, settingsRevision, photoRevision } =
      await fetchCounts(projectId);
    const loaded = (dataset: Dataset) => ({
      dataset: {
        ...dataset,
        ...(inputIssues ? { inputIssues } : {}),
        ...(photoRevision ? { photoRevision } : {}),
      },
    });
    // 직접 연 사진을 앞에 둔다. 첫 쪽에 없으면 한 장만 더 받고,
    // 칸을 늘려 같은 사진에 도달해도 처음 위치를 유지하며 한 번만 센다.
    async function linked(items: ServerPhoto[]): Promise<ServerPhoto[]> {
      if (!target) return items;
      const found = items.find((item) => item.id === target);
      if (found) return [found, ...items.filter((item) => item.id !== target)];
      const [extra] = await fetchFiltered(projectId, 'photoId=' + encodeURIComponent(target), 1);
      return extra?.id === target ? [extra, ...items] : items;
    }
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
      return loaded({ ...anomalyDataset(await linked(pages.flat()), counts), duplicateCount });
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
      const dataset = pagedDataset(items, last.counts, last.duplicateCount);
      if (cursor)
        dataset.more = {
          cursor,
          total: (last.counts as DetectionCounts | SegmentationCounts).total,
          fresh: items.length,
        };
      return loaded(dataset);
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
          ? segmentationDataset(
              items as SegmentationServerPhoto[],
              last.counts,
              last.duplicateCount,
            )
          : 'boxesPerClass' in last.counts
            ? detectionDataset(items as DetectionPhoto[], last.counts, last.duplicateCount)
            : { ...anomalyDataset(items, last.counts as AnomalyReadiness), duplicateCount };
      return loaded(dataset);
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
          : fetchFiltered(projectId, b.query, Math.min(b.total, depthOf(projectId, b.key))),
      ),
    );
    return loaded({
      ...datasetFromServer(await linked(pages.flat()), counts, photoUrl, duplicateCount),
      settingsRevision,
    });
  }

  function requireProject(id: string): void {
    if (!id) throw new ApiError('not-found', common.projectNotFound);
  }

  async function receivedInspection(projectId: string, key: string) {
    const { items } = await http.get<{ items: { id: string }[] }>(
      `/projects/${projectId}/inspections?idempotencyKey=${encodeURIComponent(key)}`,
    );
    return items[0]
      ? http.get<InspectionRun>(`/projects/${projectId}/inspections/${items[0].id}`)
      : null;
  }

  function parseJobId(id: string): { projectId: string; jobId: string } {
    const parts = splitJobId(id);
    if (!parts) throw new ApiError('not-found', common.jobNotFound);
    return parts;
  }

  function mapJob(raw: ServerJob): TrainingJob {
    const composite = composeJobId(raw.projectId, raw.id);
    // 멈추기 응답처럼 진행 횟수를 빼고 오는 응답에서 횟수가 사라져 보이지 않게, 마지막으로 안 값을 이어 쓴다.
    const seen = progress.get(composite);
    const merged: ServerJob = {
      ...raw,
      epoch: raw.epoch ?? seen?.epoch ?? null,
      epochs: raw.epochs ?? seen?.epochs ?? null,
    };
    if (merged.epochs) progress.set(composite, { epoch: merged.epoch ?? 0, epochs: merged.epochs });
    return trainingJobFromServer(merged);
  }

  async function latestModel(
    projectId: string,
    expected?: InspectionChoice,
    changedMessage?: string,
    requestedId?: string,
  ) {
    const p = await freshProject(projectId);
    // 사용자가 지정한 모델이 있으면 그것을, 없으면 가장 최근에 학습한 모델을 쓴다.
    const id = requestedId ?? p.activeModelId ?? p.latestModelId;
    if (
      expected &&
      !sameInspectionChoice(expected, {
        modelId: id,
        trial: id !== p.activeModelId,
        revision: p.settingsRevision,
      })
    ) {
      throw new ApiError(
        'inspection_policy_changed',
        changedMessage ?? friendlyMessage('inspection_policy_changed', ''),
      );
    }
    if (!id) throw new ApiError('model-not-ready', M.errors.modelNotReady);
    return {
      modelId: id,
      task: p.task,
      trial: id !== p.activeModelId,
      canExport: p.access?.actions.includes('export') ?? true,
    };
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

  /** 서버가 받아들인 변경 뒤의 목록. 읽지 못하면 변경은 되었고 목록만 모르는 것이라고 따로 말한다. */
  async function readAfterWrite(projectId: string): Promise<Dataset> {
    const read = await within(REREAD_LIMIT_MS, () => loadDataset(projectId)).catch(() => undefined);
    if (!read) throw new ApiError('photo_list_unread', B.listUnread);
    return read.dataset;
  }

  /* ---------- 가져오기 ---------- */
  /**
   * 답을 듣지 못한 묶음의 키와 그 전송들의 작업 번호. 그 뒤에 같은 키로 보내는 것은 정한 시간까지만 기다린다. 뒤의 전송이
   * 거절되거나 끊겨도 지우지 않는다. 그 작업을 읽어 결과를 알았을 때만 지운다.
   */
  const unheardBatches = new Map<string, Set<string>>();
  /** 저장이 확인된 묶음. 처음부터 이어서 보내다 이 묶음의 답을 잃어도 저장된 것은 그대로다. */
  const storedBatches = new Map<string, ServerJob>();

  /** 답을 잃은 전송들이 어떻게 끝났는지 읽는다. 하나라도 저장했으면 그 작업, 모두 저장하지 않았으면 'none', 모르면 null */
  async function readUnheard(
    projectId: string,
    ids: Iterable<string>,
  ): Promise<ServerJob | 'none' | null> {
    const asked = [...ids];
    let unknown = asked.length === 0;
    for (const id of asked) {
      const receipt = await http
        .get<ServerJob>(`/projects/${projectId}/jobs/${id}`)
        .catch(() => null);
      if (receipt?.state === 'done') return receipt;
      if (receipt?.state !== 'failed' && receipt?.state !== 'stopped') unknown = true;
    }
    return unknown ? null : 'none';
  }

  async function waitForImport(
    projectId: string,
    jobId: string,
    heard: () => void,
    late: () => boolean,
  ): Promise<ServerJob> {
    for (;;) {
      const job = await http.get<ServerJob>(`/projects/${projectId}/jobs/${jobId}`);
      heard();
      if (late() || job.state === 'done' || job.state === 'failed' || job.state === 'stopped')
        return job;
      await sleep(Math.min(pollMs, 200));
    }
  }

  /**
   * 다시 보낸 묶음을 서버가 받아 처리하는 동안은 답이 늦어도 답이 없는 것이 아니다. 그 작업을 물어 진행 중이면 알리고, 끝났으면
   * 그 답을 쓴다. 그 밖에는 보낸 요청의 답을 기다린다.
   */
  async function received(
    projectId: string,
    jobId: string,
    answer: Promise<ServerJob>,
    heard: () => void,
    late: () => boolean,
  ): Promise<ServerJob> {
    let answered = false;
    const end = () => {
      answered = true;
    };
    answer.then(end, end);
    for (;;) {
      await sleep(ASK_RECEIVING_MS);
      if (answered || late()) return answer;
      const job = await http
        .get<ServerJob>(`/projects/${projectId}/jobs/${jobId}`)
        .catch(() => null);
      if (job?.state === 'done') return job;
      if (job && ['queued', 'running', 'stopping'].includes(job.state) && job.stage !== 'waiting')
        heard();
    }
  }

  /** 중지를 요청한 가져오기가 어떻게 끝났는지 (끝나지 않으면 잠시 뒤 포기하고 null) */
  async function settleImport(projectId: string, jobId: string): Promise<ServerJob | null> {
    // 취소한 뒤에는 결과만 알면 된다. 물을 때마다 사이를 두 배로 늘려 8초 안에 몇 번만 묻는다.
    const until = Date.now() + REREAD_LIMIT_MS;
    for (let wait = Math.min(pollMs, 200); ; wait *= 2) {
      const job = await http
        .get<ServerJob>(`/projects/${projectId}/jobs/${jobId}`)
        .catch(() => null);
      if (!job) return null;
      if (job.state === 'done' || job.state === 'failed' || job.state === 'stopped') return job;
      if (Date.now() + wait > until) return null;
      await sleep(wait);
    }
  }

  const api: Api = {
    projectAccess: projectAccessHttp(http),
    smallestDefect: smallestDefectHttp(http),
    labelQuality: labelQualityHttp(http),
    labelRequests: labelRequestsHttp(http),
    labelUndo: labelUndoHttp(http),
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
      speeds: ['빠르게', '보통', '꼼꼼하게'],
      inspection: true,
      modelPackage: true,
      projectManagement: true,
      normalLabel: true,
    },

    async listProjects(preview) {
      const projects = [];
      let first = true;
      for await (const { items } of http.pages<{ items: ServerProject[] }>(
        '/projects',
        (page) => page.items.length,
        500,
        preview?.signal,
        preview ? 5 : 100,
      )) {
        const rows = items
          .filter(
            (p) =>
              p.task === 'classification' ||
              p.task === 'detection' ||
              p.task === 'anomaly' ||
              p.task === 'segmentation' ||
              p.task === 'text_reading' ||
              p.task === 'image_enhancement',
          )
          .map((p) =>
            summaryFromServer(
              p,
              taskOf(p),
              p.coverUrl ? { id: `${p.id}-cover`, file: M.coverFile, url: p.coverUrl } : null,
            ),
          );
        if (first && items.length >= 5) preview?.first(rows.slice(0, 5));
        projects.push(...rows);
        first = false;
      }
      return projects;
    },

    async getSampleInfo() {
      // 서버는 묶음 사진과 학습 환경이 있을 때만 샘플을 알린다. 묻지 못하면 보이지 않는다.
      const caps = await http
        .get<SampleCapabilities>('/capabilities')
        .catch((): SampleCapabilities => ({
          line: { offered: false },
          automaticPass: { offered: false },
          sampleProject: false,
          unavailableTasks: {
            text_reading: common.serverUnreachable,
            image_enhancement: common.serverUnreachable,
            anomaly: common.serverUnreachable,
          },
        }));
      // 사진 수는 서버가 알려 준 묶음의 실제 장수. 이전 서버는 주지 않아 묶음의 기본 24장으로 말한다.
      const photos = caps.sampleProjectDetails?.photos;
      return {
        release: releaseOf(caps),
        available: caps.sampleProject === true,
        name: SAMPLE_PROJECT_NAME,
        photoCount: typeof photos === 'number' ? photos : 24,
        thumbs: [],
        unavailableTasks: {
          reading: caps.unavailableTasks?.text_reading,
          enhancement: caps.unavailableTasks?.image_enhancement,
          anomaly: caps.unavailableTasks?.anomaly,
        },
      };
    },

    async createProject({ task, name, teamDefaultRole }, key) {
      const p = await http.post<ServerProject>(
        '/projects',
        {
          name,
          teamDefaultRole,
          ...(task === 'location'
            ? { task: 'detection' }
            : task === 'reading'
              ? { task: 'text_reading' }
              : task === 'enhancement'
                ? { task: 'image_enhancement' }
                : task === 'anomaly' || task === 'segmentation'
                  ? { task }
                  : { task: 'classification', variant: task }),
        },
        key ? { 'Idempotency-Key': key } : undefined,
      );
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

    async projectFound(id) {
      try {
        await http.get<ServerProject>(`/projects/${id}`);
        return true;
      } catch (e) {
        if (e instanceof ApiError && e.code === 'not_found') return false;
        throw e;
      }
    },

    async renameProject(id, name, expectedName) {
      requireProject(id);
      const p = await projectCall(() =>
        http.patch<ServerProject>(`/projects/${id}`, { name: name.trim(), expectedName }),
      );
      return toProject(p);
    },

    async deleteProject(id, seen) {
      requireProject(id);
      const query = seen
        ? '?' +
          new URLSearchParams({
            expectedName: seen.name,
            expectedPhotos: String(seen.photos),
            expectedExcluded: String(seen.excluded),
            expectedModels: String(seen.models),
            expectedHolds: JSON.stringify({
              ...seen.holds,
              secondChecks: seen.secondChecks ?? null,
              undecided: seen.undecided ?? null,
            }),
            expectedUndeliveredCorrections: JSON.stringify(seen.undeliveredCorrections ?? null),
            expectedCorrectionIds: JSON.stringify(seen.correctionIds ?? []),
          })
        : '';
      const r = await projectCall(() =>
        http.delete<
          ServerProjectDeleted & {
            removed: Pick<
              DeleteProjectResult,
              | 'secondChecks'
              | 'undecided'
              | 'undeliveredCorrections'
              | 'unverifiedDecisionIds'
              | 'correctionIds'
              | 'correctionMessage'
            >;
          }
        >(`/projects/${id}${query}`),
      );
      marked.delete(id);
      const { photos, models, undeliveredCorrections, correctionIds, correctionMessage } =
        r.removed;
      return {
        name: r.name,
        photos,
        models,
        secondChecks: r.removed.secondChecks,
        undecided: r.removed.undecided,
        undeliveredCorrections,
        correctionIds,
        unverifiedDecisionIds: r.removed.unverifiedDecisionIds,
        correctionMessage,
      };
    },

    async setNormalLabel(id, label, revision, unsettledMisses) {
      requireProject(id);
      // 뒤에서 새로 읽은 번호로 대신 보내지 않는다. 사람이 본 이름표의 번호가 없으면 서버가 거절한다.
      const p = await projectCall(() =>
        patchSettings(id, { normalLabel: label, unsettledMisses }, revision ?? undefined),
      );
      return toProject(p);
    },

    async setDirectionEnabled(id, enabled) {
      requireProject(id);
      const p = await projectCall(() =>
        patchSettings(id, { directionEnabled: enabled, expectedDirectionEnabled: !enabled }),
      );
      return toProject(p);
    },

    async markStep(id, step) {
      // 서버에는 "가 본 단계"가 없다. 이 화면에서 본 것만 기억하고, 새로고침하면 서버의 진행 상태로 되돌아간다.
      const set = marked.get(id) ?? new Set<Step>();
      set.add(step);
      marked.set(id, set);
      return toProject(await fetchProject(id));
    },

    async getPhotoRevision(projectId) {
      const { headers } = await http.blobWithHeaders(`/projects/${projectId}/photos/counts`, {
        cache: 'no-store',
        headers: { Prefer: 'return=minimal' },
      });
      return headers.get('x-mv-photo-revision');
    },
    async getDataset(projectId, targetPhoto) {
      requireProject(projectId);
      return (await loadDataset(projectId, false, targetPhoto)).dataset;
    },

    async getPhotoPage(projectId, offset, limit) {
      requireProject(projectId);
      const { items, counts, duplicateCount } = await fetchPhotoPage(
        projectId,
        offset ? String(offset) : null,
        limit,
      );
      const dataset =
        'calibrationGood' in counts
          ? anomalyDataset(items, counts)
          : 'boxesPerClass' in counts || 'photosPerClass' in counts
            ? pagedDataset(items, counts, duplicateCount)
            : datasetFromServer(items, counts, photoUrl, duplicateCount);
      return { dataset, total: counts.total };
    },

    async getDatasetMore(projectId, cursor, limit) {
      let restarted = false;
      const page = await fetchPhotoPage(projectId, cursor, limit).catch((error: unknown) => {
        if (!(
          error instanceof ApiError &&
          error.code === 'invalid_request' &&
          cursor.startsWith('name:')
        ))
          throw error;
        // 편집기와 검색은 파일 이름순이다. 이어 받기 기준 사진이 삭제되면 첫 쪽부터 다시 센다.
        restarted = true;
        return fetchPhotoPage(projectId, null);
      });
      return {
        ...(restarted ? { restarted } : {}),
        dataset: pagedDataset(page.items, page.counts, page.duplicateCount),
        next: page.nextCursor,
        total: page.counts.total,
      };
    },

    async importPhotos(projectId, input: ImportInput) {
      const files = input.files ?? [];
      if (files.length === 0) throw new ApiError('no-files', M.errors.noFiles);
      const key = input.idempotencyKey ?? newIdempotencyKey();
      const uncertainBefore = () =>
        [...unheardBatches.keys()].some((id) => id.startsWith(`${key}.`));
      /** 답을 잃은 묶음이 있는 번호로 처음부터 이어서 보낸다. 저장이 확인된 앞 묶음도 정한 시간까지만 기다린다. */
      const continued = uncertainBefore();
      const first = continued
        ? await within(REREAD_LIMIT_MS, () => fetchCounts(projectId))
        : await fetchCounts(projectId);
      if (!first) throw new ApiError('unreachable', common.serverUnreachable);
      const { counts: counts0 } = first;
      const segmentation = 'photosPerClass' in counts0;
      const detection = 'boxesPerClass' in counts0 || segmentation;
      const anomaly = 'calibrationGood' in counts0;
      // 전체를 양품으로 지정하면 전송 경로에서 폴더가 사라진다. 지우기 전에 모든 묶음을 확인한다.
      if ((anomaly && input.labelId === 'good') || (segmentation && input.labelId === 'l:good')) {
        const roles = anomalyFolderRoles(files);
        if (roles.defect || roles.conflicts?.length)
          throw new ApiError(
            'import-failed',
            friendlyMessage('defect_folder', M.errors.importNone),
          );
      }
      const loneLabels = input.loneFolderLabels?.map(labelKey);
      const plan = planUpload(files, {
        flat: detection || input.labelId !== undefined,
        unlabeledPaths: input.unlabeledPaths,
        ...(anomaly && !input.labelId ? { folderLabel: anomalyFolderLabel } : {}),
        sidecars: segmentation && !input.photosOnly,
        ...(loneLabels
          ? { loneFolder: (name: string) => loneLabels.includes(labelKey(name)) }
          : {}),
        ...(options.uploadBatch?.files ? { batchFiles: options.uploadBatch.files } : {}),
        ...(options.uploadBatch?.bytes ? { batchBytes: options.uploadBatch.bytes } : {}),
      });
      const localSkipped = plan.skipped.map((x) => ({ name: x.name, reason: x.reason }));
      if (plan.files === 0)
        throw new ApiError(
          'import-failed',
          M.errors.importNone + ' ' + M.errors.importEmpty,
          skippedLines(localSkipped),
        );
      const total = plan.photos;
      const bytesTotal = plan.bytes;
      const serverSkipped: { name: string; reason: string }[] = [];
      const failed: FailedFile[] = [];
      let done = 0;
      let bytesDone = 0;
      let added = 0;
      let recordedDefects = 0;
      let lastError: ApiError | null = null;
      let failCode = 'import-failed';
      const receivedPaths: string[] = [];
      let interrupted = false;
      let retryOriginal = false;
      /** 앞의 전송은 결과를 모르는데 뒤의 전송은 거절된 까닭 */
      let refused: string | undefined;
      let uncounted = false;
      /** 다시 보낸 묶음이 한도까지 조용했다. 이 가져오기에서는 더 기다리지 않는다. */
      let silent = false;
      let failedInRow = 0;
      // 취소하면 서버에 지금 묶음의 중지를 알린다. 서버가 받던 묶음은 하나도 남기지 않는다.
      let current: string | null = null;
      /** 보냈고 아직 결과를 듣지 못한 묶음의 키 */
      let pendingBatch: string | null = null;
      const unheard = (batchKey: string, ids: Iterable<string>) =>
        unheardBatches.set(batchKey, new Set([...(unheardBatches.get(batchKey) ?? []), ...ids]));
      const cancelCurrent = () => {
        // 결과를 듣기 전에 취소했다. 끝을 다 묻지 못한 동안 다시 보내도 처음 보낸 것이 되지 않는다.
        if (pendingBatch) unheard(pendingBatch, current ? [current] : []);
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
          // 저장되었는지 모르는 묶음은 실패로 세지 않는다.
          failed: retryOriginal ? 0 : failed.filter((f) => !/\.json$/i.test(f.name)).length,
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
        const batchKey = `${key}.${b}`;
        const unheardBefore = unheardBatches.has(batchKey);
        const headers = { 'Idempotency-Key': batchKey.slice(0, 128) };
        let job: ServerJob | null = null;
        let uncertainBatch = false;
        const unanswered = new Set<string>();
        /**
         * 답을 잃은 묶음의 작업 번호를 나중에 다시 묻는다. 같은 묶음의 예약 번호가 여러 개여도 저장은 같은 키로 한 번뿐이다.
         */
        const receiptPaths = (record: ServerJob) => {
          const paths = record.receivedPaths;
          if (paths)
            input.onStoredFiles?.(b, receivedFiles(batch, paths, record.import?.skipped ?? []));
          return paths ?? null;
        };
        const askLater = () => {
          const ids = [...(unheardBatches.get(batchKey) ?? [])];
          if (!ids.length) return;
          input.onReceipt?.(b, async () => {
            const receipt = await readUnheard(projectId, ids);
            if (!receipt) return null;
            if (receipt === 'none') return [];
            storedBatches.set(batchKey, receipt);
            unheardBatches.delete(batchKey);
            return receiptPaths(receipt);
          });
        };
        /** 묶음 하나를 보내고 끝난 작업을 받는다. 기다림이 끝났거나 취소했으면 더 보내지 않고 null */
        const sendBatch = async (
          again: boolean,
          heard: () => void,
          late: () => boolean,
        ): Promise<ServerJob | null> => {
          // 먼저 작업 번호를 받아 두어야 보내는 도중에도 서버에 중지를 요청할 수 있다.
          const reserved = (
            await http.post<ServerJob>(`/projects/${projectId}/imports/reserve`, {
              paths: batch.map((file) => file.path),
            })
          ).id;
          if (late()) {
            void http.post(`/projects/${projectId}/jobs/${reserved}/cancel`).catch(() => undefined);
            return null;
          }
          heard();
          current = reserved;
          if (input.signal?.aborted) {
            cancelCurrent();
            return null;
          }
          // 한 번의 드롭은 첫 묶음에서만 양품 지정을 확인한다. 뒤의 묶음은 이미 시작한 가져오기의 일부다.
          const role =
            b === 0 && input.expectedNormalLabel !== undefined
              ? '&expectedNormalLabel=' + encodeURIComponent(input.expectedNormalLabel)
              : '';
          pendingBatch = batchKey;
          input.onSending?.(batch.map((f) => f.file));
          const answer = http.postFormWithProgress<ServerJob>(
            `/projects/${projectId}/imports?jobId=${encodeURIComponent(reserved)}${role}`,
            form,
            (loaded, all) => {
              if (late()) return;
              heard();
              const sentBytes = (loaded / all) * batchBytes;
              const i = fileAtBytes(batch, sentBytes);
              report(photosIn(batch.slice(0, i)), sentBytes, batch[i]?.name);
            },
            headers,
            input.signal,
          );
          const sent = again
            ? await Promise.race([
                answer,
                received(
                  projectId,
                  reserved,
                  answer,
                  heard,
                  () => late() || input.signal?.aborted === true,
                ),
              ])
            : await answer;
          if (late()) return null;
          heard();
          // 이미 들어간 묶음이면 서버는 처음 작업의 번호로 답한다.
          current = sent.id;
          report(photosIn(batch), batchBytes, undefined, 'checking');
          return waitForImport(
            projectId,
            sent.id,
            heard,
            () => late() || input.signal?.aborted === true,
          );
        };
        for (let attempt = 0; ; attempt++) {
          try {
            current = null;
            const again = attempt > 0 || continued;
            if (!again)
              job = await sendBatch(
                false,
                () => undefined,
                () => false,
              );
            else {
              const answer = await whileHeard(REREAD_LIMIT_MS, async (heard, late) => ({
                job: await sendBatch(true, heard, late),
              }));
              if (!answer) {
                silent = true;
                throw new ApiError('unreachable', common.serverUnreachable);
              }
              job = answer.job;
            }
            break;
          } catch (e) {
            if (input.signal?.aborted) break;
            const err =
              e instanceof ApiError ? e : new ApiError('unreachable', common.serverUnreachable);
            if (err.code === 'label_role_changed') throw err;
            const connectionLost = isUnknownOutcome(err);
            if (connectionLost && current) {
              const asked = `/projects/${projectId}/jobs/${current}`;
              const read = silent
                ? undefined
                : await within(REREAD_LIMIT_MS, () => http.get<ServerJob>(asked)).catch(() => null);
              if (read === undefined) silent = true;
              const receipt = read ?? null;
              if (receipt?.state === 'done' || receipt?.code === 'upload_interrupted') {
                job = receipt;
                break;
              }
              if (receipt?.stage !== 'waiting') {
                uncertainBatch = true;
                unanswered.add(current);
              }
            }
            if ((connectionLost || err.code === 'import_running') && attempt < RETRIES && !silent) {
              await sleep(Math.min(pollMs, 500) * (attempt + 1));
              continue;
            }
            if (connectionLost && current === null) interrupted = true;
            lastError = err;
            break;
          }
        }
        pendingBatch = null;
        // 계정 허용량에 닿으면 남은 묶음도 같은 이유로 거절되므로 바로 멈춘다 (언제 풀리는지는 오류 문장에 있다).
        const quota = lastError?.code === 'upload_quota' || lastError?.code === 'job_quota';
        if (input.signal?.aborted) {
          // 서버가 이미 기록을 시작한 묶음은 중지되지 않고 끝난다. 그 결과만 센다. 묻지 못했으면 0장이 아니라 모르는 것이다.
          const ids = [...new Set([...(current ? [current] : []), ...unanswered])];
          let unknown = unheardBefore;
          for (const id of ids) {
            const settled = await settleImport(projectId, id);
            if (settled?.state === 'done') {
              added += settled.import?.added ?? 0;
              storedBatches.set(batchKey, settled);
              const paths = receiptPaths(settled);
              if (paths) input.onReceipt?.(b, paths);
              unknown = false;
              break;
            }
            if (!settled) unknown = true;
          }
          if (unknown) {
            unheard(batchKey, ids);
            if (ids.length) askLater();
          } else unheardBatches.delete(batchKey);
          uncounted = uncertainBefore();
          break;
        }
        // 답을 잃은 전송은 그 뒤의 전송이 거절되거나 끊겨도 여전히 모르는 것이다. 그 작업을 읽어서만 정한다.
        if (uncertainBatch) unheard(batchKey, unanswered);
        if (job?.state !== 'done') {
          const ids = unheardBatches.get(batchKey);
          const read =
            ids && !silent
              ? await within(REREAD_LIMIT_MS, () => readUnheard(projectId, ids))
              : undefined;
          const stored = (read === 'none' ? null : read) ?? storedBatches.get(batchKey);
          if (read === 'none') {
            unheardBatches.delete(batchKey);
            // 읽어서 저장되지 않은 것을 알았다. 화면도 이 묶음을 모르는 것으로 두지 않는다.
            if (!stored) input.onReceipt?.(b, []);
          }
          job = stored ?? job;
        }
        if (silent) interrupted = true;
        const stopReason = lastError?.message ?? M.errors.importNone;
        if (job && job.state === 'done') {
          unheardBatches.delete(batchKey);
          storedBatches.set(batchKey, job);
          lastError = null;
          added += job.import?.added ?? 0;
          recordedDefects += job.import?.recordedDefects ?? 0;
          receivedPaths.push(...(job.receivedPaths ?? []));
          const paths = receiptPaths(job);
          if (paths) input.onReceipt?.(b, paths);
          serverSkipped.push(...originalNames(batch, job.import?.skipped ?? []));
          failedInRow = 0;
        } else if (lastError instanceof SkippedUpload || lastError?.code === 'no_images') {
          unheardBatches.delete(batchKey);
          // 이 파일들은 그대로 다시 보내도 읽을 수 없다. 다음 묶음의 정상 사진은 계속 가져온다.
          const skipped =
            lastError instanceof SkippedUpload
              ? originalNames(batch, lastError.skipped)
              : batch
                  .filter((f) => !f.sidecar)
                  .map((f) => ({ name: f.name, reason: 'unreadable' }));
          serverSkipped.push(...skipped);
          failedInRow = 0;
          lastError = null;
        } else {
          const reason = job?.error ?? stopReason;
          if (job?.code === 'upload_interrupted') interrupted = true;
          if (unheardBatches.has(batchKey)) {
            interrupted = true;
            askLater();
            const cut = lastError
              ? isUnknownOutcome(lastError)
              : job?.code === 'upload_interrupted';
            if (!cut) refused = reason;
          }
          failed.push(
            ...batch.map((f) => ({
              file: pinPath(f),
              name: interrupted ? f.path : f.name,
              reason,
            })),
          );
          failCode = lastError?.code ?? job?.state ?? failCode;
          failedInRow += 1;
          lastError = null;
        }
        current = null;
        done += photosIn(batch);
        bytesDone += batchBytes;
        report(0, 0, plan.batches[b + 1]?.[0]?.name);
        // 서버가 연달아 받지 못하면 남은 묶음도 실패할 것이므로 멈추고 다시 보내기를 권한다.
        if (interrupted || failedInRow >= 2 || quota) {
          for (let later = b + 1; later < plan.batches.length; later++) {
            const kept = storedBatches.get(`${key}.${later}`);
            if (kept) {
              added += kept.import?.added ?? 0;
              receivedPaths.push(...(kept.receivedPaths ?? []));
              continue;
            }
            failed.push(
              ...plan.batches[later]!.map((f) => ({
                file: pinPath(f),
                name: interrupted ? f.path : f.name,
                reason: failed.length ? reasonOf(failed) : stopReason,
              })),
            );
          }
          break;
        }
      }
      input.signal?.removeEventListener('abort', cancelCurrent);
      retryOriginal = uncertainBefore();

      // 사진은 이미 들어갔거나 들어갔는지 모른다. 뒤의 수를 읽지 못한 것으로 가져오기를 실패했다고 하지 않는다.
      const counted = silent
        ? undefined
        : await within(REREAD_LIMIT_MS, () => fetchCounts(projectId)).catch(() => undefined);
      const cancelled = input.signal?.aborted === true;
      const skippedAll = [...localSkipped, ...serverSkipped];
      if (!cancelled && added === 0 && failed.length === 0)
        throw new ApiError('import-failed', M.errors.importNone, skippedLines(skippedAll));
      if (
        !cancelled &&
        !interrupted &&
        added === 0 &&
        failed.filter((f) => !/\.json$/i.test(f.name)).length === total
      )
        throw new ApiError(failCode, failed[0]?.reason ?? M.errors.importNone, [
          M.errors.importAllFailed(total),
        ]);
      return {
        added,
        unlabeled: counted && 'unlabeled' in counted.counts ? counted.counts.unlabeled : 0,
        skipped: skippedAll.length,
        skippedLines: skippedLines(skippedAll),
        ...(plan.loneFolder ? { loneFolder: plan.loneFolder } : {}),
        ...(recordedDefects ? { recordedDefects } : {}),
        failed,
        cancelled,
        ...(cancelled && uncounted ? { uncounted } : {}),
        ...(interrupted ? { interrupted, receivedPaths, retryOriginal } : {}),
        ...(refused !== undefined ? { refused } : {}),
      };
    },

    async movePhotos(projectId, photoIds, target, onProgress, revisions, expectedNormal) {
      const label = target === UNLABELED ? null : labelNameOf(target);
      // 서버가 한 번에 옮긴다: 모두 옮기거나, 오류가 나면 한 장도 옮기지 않는다.
      onProgress?.(0, photoIds.length);
      if (photoIds.length > 0)
        await projectCall(() =>
          http.post(`/projects/${projectId}/photos/move`, {
            ids: photoIds,
            label,
            expectedNormal,
            revisions,
          }),
        );
      onProgress?.(photoIds.length, photoIds.length);
      return readAfterWrite(projectId);
    },

    async loadBin(projectId, bin, count, target) {
      const map = depths.get(projectId) ?? new Map<string, number>();
      map.set(
        bin,
        count === 'all' ? Number.MAX_SAFE_INTEGER : Math.max(count, depthOf(projectId, bin)),
      );
      depths.set(projectId, map);
      return (await loadDataset(projectId, false, target)).dataset;
    },

    async removePhotos(projectId, photoIds, revisions) {
      if (photoIds.length === 1)
        await projectCall(() =>
          http.delete(
            `/projects/${projectId}/photos/${encodeURIComponent(photoIds[0]!)}${revisions ? `?revision=${revisions[photoIds[0]!]}` : ''}`,
          ),
        );
      else if (photoIds.length > 1)
        await http.post(`/projects/${projectId}/photos/delete`, { ids: photoIds, revisions });
      return readAfterWrite(projectId);
    },
    async editorDuplicates(projectId, originalId) {
      const rows = await fetchFiltered(
        projectId,
        originalId ? 'photoId=' + encodeURIComponent(originalId) : 'duplicate=true',
        originalId ? 1 : Number.MAX_SAFE_INTEGER,
      );
      return (rows as (DetectionPhoto | SegmentationServerPhoto)[]).map((p) => ({
        id: p.id,
        file: p.name,
        ...(p.duplicateOf ? { duplicateOf: p.duplicateOf } : {}),
        reviewed: p.reviewed,
        revision: p.revision,
        canExclude: !!p.canDelete,
        annotation: 'boxes' in p ? { boxes: p.boxes.length } : { painted: hasAreas(maskInfo(p)) },
      }));
    },

    async listDuplicates(projectId) {
      const { counts } = await fetchCounts(projectId);
      const display = (label: string | null) =>
        'calibrationGood' in counts && (label === 'good' || label === 'defect')
          ? label === 'good'
            ? A.good
            : A.defect
          : label;
      const photos = await fetchFiltered(projectId, 'duplicate=true', Number.MAX_SAFE_INTEGER);
      return photos
        .map((p) => {
          const first = p.duplicateOriginal;
          if (!p.duplicateOf || !first?.stamp)
            throw new ApiError(
              'duplicate_changed',
              friendlyMessage('duplicate_changed', common.loadFailedTitle),
            );
          return {
            photo: photoFromServer(p, photoUrl(p)),
            name: first.name + ' ' + p.name,
            stamp: first.stamp,
            protected: first.protected,
            copy: { id: p.id, file: p.name, label: display(p.label) },
            first: { id: p.duplicateOf, file: first.name, label: display(first.label) },
            conflict: p.label !== first.label,
          };
        })
        .sort((a, b) => Number(b.conflict) - Number(a.conflict));
    },

    async removeDuplicates(projectId, choice) {
      const body = duplicateSelection(choice);
      if (!body)
        throw new ApiError(
          'duplicate_changed',
          friendlyMessage('duplicate_changed', common.loadFailedTitle),
        );
      const result = await projectCall(() =>
        http.post<{ deleted: string[] }>(`/projects/${projectId}/photos/delete`, body),
      );
      const fresh = (await loadDataset(projectId)).dataset;
      if (fresh.kind !== 'classification') throw notReady(M.soonNames.thisAction);
      return { removed: result.deleted.length, dataset: fresh };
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
              // 축 정렬 박스는 null로 알린다: 빼고 보내면 서버는 외접 사각형이 같은 회전을 그대로 둔다.
              ...(b.rotated
                ? { rotated: b.rotated, ...serverEnvelope(b.rotated, size) }
                : { rotated: null, ...toPixels(b, size) }),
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

    async setAnomalyGroup(projectId, photoId, groupKey, expectedGroupKey) {
      await http.patch(`/projects/${projectId}/photos/${photoId}`, { groupKey, expectedGroupKey });
      return (await loadDataset(projectId)).dataset;
    },
    async setAnomalyThreshold(projectId, reviewThreshold, expectedRevision) {
      const saved = await patchSettings(projectId, { reviewThreshold }, expectedRevision);
      return saved.inspectionRefusal?.message;
    },
    async setPassTargets(projectId, { expectedRevision, ...targets }, revision) {
      // 편집을 시작한 뒤 다른 조회에서 받아 둔 수정 번호로 대신 저장하지 않습니다.
      const reviewed = expectedRevision ?? revision;
      if (!reviewed || (revision && expectedRevision && expectedRevision !== revision))
        throw new ApiError('policy_version_missing', evidence.settings.noRevision);
      return toProject(await projectCall(() => patchSettings(projectId, targets, reviewed)));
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
      const { releaseRevision, ...body } = input;
      // 승인할 때 본 근거를 고정합니다. 다른 요청이 읽은 최근 프로젝트로 바꾸지 않습니다.
      const expected = releaseRevision ? { 'If-Match': releaseRevision } : ifMatch(projectId);
      await http.json(`/projects/${projectId}/models/${modelId}/auto-ok`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json', ...expected },
        body: JSON.stringify(body),
      });
    },
    async getTrainingPlan(projectId, speedName) {
      const speed = SERVER_SPEED[speedName] ?? 'fast';
      const [{ counts, inputIssues }, estimate] = await Promise.all([
        fetchCounts(projectId),
        // 예상 시간 자체는 없을 수 있으나 이 응답으로 장치·사전 학습 조건도 확인합니다.
        http.get<ServerEstimate>(`/projects/${projectId}/training/estimate?speed=${speed}`),
      ]);
      const formatBlock = inputIssues ? { blockedReason: W.format.blocked(inputIssues.total) } : {};
      // 설정된 GPU를 쓸 수 없으면 학습 화면이 시작 전에 알린다. 검출·분할은 사전 학습 파일이 없는 까닭도 함께.
      const device = estimate?.trainingDevice ? { deviceProblem: estimate.trainingDevice } : {};
      const reason = estimate?.initializationReason
        ? { initializationReason: estimate.initializationReason }
        : {};
      // 같은 서버·같은 조건으로 끝난 학습이 있을 때만 예상 시간을 보인다 (근거가 없으면 말하지 않는다).
      const time =
        estimate?.estimatedSeconds != null && estimate.basis
          ? {
              estimatedSeconds: estimate.estimatedSeconds,
              estimatedMinutes: Math.max(1, Math.round(estimate.estimatedSeconds / 60)),
              estimateRuns: estimate.basis.samples.length,
              estimateRange: estimate.basis.samples.reduce(
                ({ shortest, longest }, { seconds }) => ({
                  shortest: Math.min(shortest, seconds),
                  longest: Math.max(longest, seconds),
                }),
                { shortest: estimate.estimatedSeconds, longest: estimate.estimatedSeconds },
              ),
            }
          : { estimatedMinutes: null };
      const checks = {
        ...(estimate?.conflictingDuplicates
          ? { conflictingDuplicates: estimate.conflictingDuplicates }
          : {}),
        ...(estimate?.designationBlocker
          ? { designationBlocker: estimate.designationBlocker }
          : {}),
        ...(estimate?.fromNothing ? { fromNothing: estimate.fromNothing } : {}),
        ...(estimate?.singleReason ? { singleReason: estimate.singleReason } : {}),
        ...(estimate?.largePhotos ? { largePhotos: estimate.largePhotos } : {}),
        ...(estimate?.heldOutOutlook ? { heldOutOutlook: estimate.heldOutOutlook } : {}),
        ...(estimate?.passLineNotice ? { passLineNotice: estimate.passLineNotice } : {}),
        ...(estimate?.comparisonPassLineNotice
          ? { comparisonPassLineNotice: estimate.comparisonPassLineNotice }
          : {}),
      };
      const known = {
        ...time,
        ...checks,
        ...(estimate?.labelChecks ? { labelChecks: estimate.labelChecks } : {}),
        ...(estimate?.evaluationSample ? { evaluationSample: estimate.evaluationSample } : {}),
      };
      if ('boxesPerClass' in counts) {
        return {
          ...(estimate?.initializationWarning
            ? { initializationWarning: estimate.initializationWarning }
            : {}),
          photoCount: counts.reviewed,
          classCount: Object.values(counts.reviewedBoxesPerClass ?? counts.boxesPerClass).filter(
            (n) => n > 0,
          ).length,
          ...known,
          ...device,
          ...reason,
          ...(counts.reason
            ? { blockedReason: readinessReason(counts.code, counts.reason) ?? counts.reason }
            : {}),
          ...formatBlock,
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
          ...device,
          ...reason,
          ...(counts.reason
            ? { blockedReason: readinessReason(counts.code, counts.reason) ?? counts.reason }
            : {}),
          ...formatBlock,
        };
      }
      if ('calibrationGood' in counts) {
        const anomaly = localReadiness(counts);
        return {
          anomaly,
          photoCount: anomaly.train,
          classCount: 1,
          ...known,
          ...device,
          ...(!anomaly.ready ? { blockedReason: anomaly.reason ?? A.notReady } : {}),
          ...formatBlock,
        };
      }
      const readiness = classificationReadinessByCount(Object.entries(counts.labels));
      return {
        ...(!readiness.ready ? { blockedReason: readiness.reason } : {}),
        ...formatBlock,
        photoCount: counts.total - counts.unlabeled,
        classCount: Object.keys(counts.labels).length,
        ...known,
        ...device,
      };
    },

    async getTrainingHistory(projectId, limit = 50, before) {
      const params = new URLSearchParams({ limit: String(limit) });
      if (before) params.set('before', before);
      return (
        await http.get<{ items: TrainingRun[] }>(`/projects/${projectId}/trainings?${params}`)
      ).items;
    },

    async startTraining(projectId, options, key) {
      const speed = SERVER_SPEED[options.speed];
      if (!speed) throw new ApiError('unsupported-speed', M.errors.unsupportedSpeed(options.speed));
      const raw = await http.post<ServerJob>(
        `/projects/${projectId}/training`,
        {
          speed,
          ...(options.advanced && Object.keys(options.advanced).length > 0
            ? { advanced: options.advanced }
            : {}),
          ...(options.confirmations?.length ? { confirmations: options.confirmations } : {}),
        },
        key ? { 'Idempotency-Key': key } : undefined,
      );
      return mapJob(raw);
    },

    async getTrainingJob(id) {
      const { projectId, jobId } = parseJobId(id);
      return mapJob(await http.get<ServerJob>(`/projects/${projectId}/jobs/${jobId}`));
    },

    watchTrainingJob(id, onUpdate, onError): Unsubscribe {
      const parts = splitJobId(id);
      if (!parts) return () => undefined;
      let stopped = false;
      let timer: ReturnType<typeof setTimeout> | undefined;
      const tick = async () => {
        const seqBefore = cancelSeq.get(id) ?? 0;
        try {
          const raw = await http.get<ServerJob>(`/projects/${parts.projectId}/jobs/${parts.jobId}`);
          if (stopped) return;
          const job = mapJob(raw);
          // 멈추기를 누르기 전에 보낸 조회의 "running"이 멈추는 중 표시를 덮어쓰지 않게 한다.
          const stale = (cancelSeq.get(id) ?? 0) !== seqBefore && job.status === 'running';
          if (!stale && !stopped) onUpdate(job);
          if (job.status !== 'running' && job.status !== 'stopping') return;
        } catch (error) {
          // 마지막으로 읽은 상태를 현재 상태로 오인하지 않도록 알리고, 다음 조회는 계속한다.
          if (!stopped && error instanceof ApiError) onError?.(error);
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
    estimateAutomatic(projectId, runs) {
      return http.post<AutomaticEstimate>(
        `/projects/${projectId}/training/estimate?automaticRuns=${runs}`,
        {},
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
    async setActiveModel(projectId, modelId, input) {
      const r = await projectCall(() =>
        http.json<{ activeModelId: string }>(
          `/projects/${projectId}/models/${encodeURIComponent(modelId)}/active`,
          {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(input ?? {}),
          },
        ),
      );
      return r.activeModelId;
    },
    getDesignationPreview: (projectId, modelId) =>
      http.get<DesignationPreview>(
        `/projects/${projectId}/models/${encodeURIComponent(modelId)}/designation-preview`,
      ),
    async retryOperationalAlert(projectId, deliveryId) {
      await http.post(`/projects/${projectId}/operations-status/alerts/${deliveryId}/retry`);
    },
    async acknowledgePassCopies(projectId, input) {
      await http.post(`/projects/${projectId}/operations-status/pass-copies/acknowledge`, input);
    },
    listPassCopies: (projectId, offset) =>
      http.get<PassCopyIssues | null>(
        `/projects/${projectId}/operations-status/pass-copies?offset=${offset}`,
      ),
    async acknowledgeLedgerLoss(projectId, loss) {
      await http.post(`/projects/${projectId}/operations-status/ledger-loss/acknowledge`, loss);
    },
    async acknowledgeUpgradeNotices(projectId, items) {
      await http.post(`/projects/${projectId}/operations-status/upgrade-notices/acknowledge`, {
        items,
      });
    },
    async changePassCriterion(projectId, input, approvalRevision) {
      await http.json(`/projects/${projectId}/operations-status/pass-criterion`, {
        method: 'PUT',
        headers: {
          'Content-Type': 'application/json',
          ...(approvalRevision ? { 'If-Match': approvalRevision } : {}),
        },
        body: JSON.stringify(input),
      });
    },
    operationsStatus: (projectId, signal) =>
      http.get<OperationsStatus>(`/projects/${projectId}/operations-status`, signal),
    saveWatchLimit: (projectId, input) =>
      http.json<WatchLimit>(`/projects/${projectId}/operations-status/watch-limit`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(input),
      }),
    listDesignations: (projectId) =>
      http.get<DesignationHistory>(`/projects/${projectId}/designations`),
    startSearch(projectId, input, key) {
      return projectCall(() =>
        http.json<SearchJob>(`/projects/${projectId}/training${input.automatic ? '' : '/search'}`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'Idempotency-Key': key },
          body: JSON.stringify(
            input.automatic
              ? {
                  candidateBudget: input.maxRuns,
                  speed: input.maxRuns === 4 ? 'precise' : 'fast',
                  ...(input.confirmations?.length ? { confirmations: input.confirmations } : {}),
                }
              : input,
          ),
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
    unseen: {
      preview(projectId, models, detail) {
        const params = new URLSearchParams({ first: models[0]!, second: models[1]!, ...detail });
        return http.get<UnseenPreview>(`/projects/${projectId}/models/unseen?${params}`);
      },
      compare(projectId, body, wait) {
        return settleEvaluation(
          http,
          projectId,
          `/projects/${projectId}/models/unseen`,
          body,
          pollMs,
          wait,
        );
      },
      stop(projectId, body) {
        return http.post(`/projects/${projectId}/models/unseen/stop`, body);
      },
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
    async getInputChanges(projectId, latest) {
      const p = latest
        ? await http.get<ServerProject>(`/projects/${projectId}?latestInputs=true`)
        : await fetchProject(projectId);
      return inputChangesFromServer(p.inputChanges) ?? [];
    },

    async getDeletedModelSummary(projectId, modelId) {
      const result = await http.get<DeletedModelSummary>(
        `/projects/${encodeURIComponent(projectId)}/models/${encodeURIComponent(modelId)}/results`,
      );
      if (!result.deletedAt || result.modelId !== modelId)
        throw new ApiError('model_changed', R.modelChanged);
      const {
        deletedAt,
        cleanupPending,
        modelDisplayName,
        evaluationFacts,
        correct,
        total,
        split,
      } = result;
      return {
        modelId,
        deletedAt,
        cleanupPending,
        modelDisplayName,
        evaluationFacts,
        correct,
        total,
        split,
      };
    },

    async getResults(projectId, onWait, requestedId) {
      const { modelId, trial, task, canExport } = await latestModel(
        projectId,
        undefined,
        undefined,
        requestedId,
      );
      const selection = { modelId, trial };
      const path = `/projects/${projectId}/models/${encodeURIComponent(modelId)}/results`;
      // 실험용 패치 모델의 결과는 어느 작업에서나 같은 경로에서 다른 모양으로 온다 (family: 'patch').
      const raw = await settledResults<unknown>(
        http,
        projectId,
        task === 'classification' ? `${path}?includeCurrentLabels=true` : path,
        pollMs,
        onWait,
      );
      // 선택을 확인한 직후 다른 화면에서 지운 경우, 삭제 당시 요약을 현재 판정으로 넘기지 않는다.
      if ((raw as { deletedAt?: string }).deletedAt)
        throw new ApiError('model_deleted', friendlyMessage('model_deleted', ''));
      // 평가를 읽는 사이 운영 지정이나 최신 후보가 바뀌었는지 목록 전체를 기다리지 않고 확인합니다.
      if (!requestedId) await latestModel(projectId, selection, R.modelChanged);
      const returnedId = (raw as { modelId?: string }).modelId;
      if (requestedId && returnedId != null && returnedId !== requestedId)
        throw new ApiError('inspection_policy_changed', R.modelChanged);
      const {
        evaluationFacts,
        evaluationFiles,
        inputFormatBlocked,
        modelDisplayName,
        regionLostInTraining,
        designatedUncompared,
        unreadResults,
      } = raw as Pick<
        Results,
        | 'evaluationFacts'
        | 'evaluationFiles'
        | 'inputFormatBlocked'
        | 'modelDisplayName'
        | 'regionLostInTraining'
        | 'designatedUncompared'
        | 'unreadResults'
      >;
      const { currentEvaluation, evaluationRequired, evaluationOrientation } = raw as Pick<
        Results,
        'currentEvaluation' | 'evaluationRequired' | 'evaluationOrientation'
      >;
      const said = {
        trainingEvaluatedAt: (raw as ServerEvaluation).evaluatedAt,
        ...(currentEvaluation && { currentEvaluation }),
        ...(evaluationRequired && { evaluationRequired }),
        ...(evaluationOrientation && { evaluationOrientation }),
        ...(regionLostInTraining ? { regionLostInTraining } : {}),
        ...(designatedUncompared ? { designatedUncompared } : {}),
      };
      const empty = {
        ...said,
        selection,
        ...(unreadResults && { unreadResults }),
        evaluationFiles,
        score: null,
        headline: { before: '', highlight: '', after: '' },
        facts: [],
        advice: '',
        wrong: [],
        metrics: [],
      };
      if (inputFormatBlocked)
        return { ...empty, inputFormatBlocked, evaluationFacts, modelDisplayName };
      const frozen = Boolean((raw as { manifestDigest?: string | null }).manifestDigest);
      const resultPhotoUrl = (id: string, kind: 'thumbnail' | 'preview' | 'original' | 'mask') =>
        http.url(
          `/projects/${projectId}${frozen ? `/models/${encodeURIComponent(modelId)}/evidence` : ''}/photos/${encodeURIComponent(id)}/${kind}`,
        );
      if (isPatchResults(raw))
        return {
          patch: patchResults(raw, resultPhotoUrl, canExport, (key) =>
            http.url(
              `/projects/${projectId}/models/${encodeURIComponent(modelId)}/heatmaps/${key}`,
            ),
          ),
          ...empty,
        };
      if (task === 'detection') {
        // 저장한 평가와 지금 편집 중인 박스를 섞지 않는다. 옛 서버만 사진을 읽은 뒤 변경 여부를 다시 확인한다.
        const dataset = frozen ? null : (await loadDataset(projectId, true)).dataset;
        if (dataset && dataset.kind !== 'detection') throw notReady(M.soonNames.location);
        const ev = frozen
          ? (raw as DetectionEvaluation)
          : await http.get<DetectionEvaluation>(path);
        if (dataset && !requestedId) await latestModel(projectId, selection, R.modelChanged);
        const passEvidence = passEvidenceFromOperating(
          (raw as { operatingEvidence?: unknown }).operatingEvidence,
        );
        return {
          ...said,
          selection,
          evaluationFiles,
          ...detectionResults(ev, dataset, passEvidence?.reason, (m) => ({
            id: m.photoId,
            file: m.name,
            url: resultPhotoUrl(m.photoId, 'thumbnail'),
            preview: resultPhotoUrl(m.photoId, 'preview'),
            original: {
              width: m.width,
              height: m.height,
              url: resultPhotoUrl(m.photoId, canExport ? 'original' : 'preview'),
            },
          })),
          evaluationFacts:
            ev.countsComplete === false || (ev.truncatedPhotos ?? 0) > 0 ? null : evaluationFacts,
          ...(unreadResults && { unreadResults }),
          passEvidence,
        };
      }
      if (task === 'segmentation') {
        return {
          passEvidence: passEvidenceFromOperating(
            (raw as { operatingEvidence?: unknown }).operatingEvidence,
          ),
          segmentation: segmentationResults(raw as SegmentationResults, resultPhotoUrl, canExport),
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
      return {
        ...resultsFromServer(raw as ServerEvaluation, photoUrl, {}, canExport, evaluationFacts),
        ...said,
        selection,
        evaluationFacts,
        ...(unreadResults && { unreadResults }),
        evaluationOrientation: (raw as ServerEvaluation).evaluationOrientation,
        evaluationFiles,
        evaluationRequired: (raw as ServerEvaluation).evaluationRequired,
      };
    },

    async resolveWrongPhoto(projectId, wrongIdValue, action, correction) {
      if (action !== 'relabel') throw notReady(M.soonNames.thisAction);
      // Saving the newest revision fetched on click would overwrite an edit made after the page was displayed.
      if (!correction || !Number.isSafeInteger(correction.revision))
        throw new ApiError('revision_required', friendlyMessage('revision_required', ''));
      await http.patch(`/projects/${projectId}/photos/${encodeURIComponent(wrongIdValue)}`, {
        ...correction,
        existingLabelOnly: true,
      });
      return api.getResults(projectId);
    },

    async alignedCrop(projectId, input) {
      const file = input.file;
      if (!file) throw new ApiError('no-files', M.errors.judgeNoFile);
      const { modelId } = await latestModel(projectId, input.expected, R.judgeChanged);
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
      const { modelId, trial } = await latestModel(projectId, input.expected, R.judgeChanged);
      const started = performance.now();
      const j = await predictUpload<
        | ServerJudgment
        | DetectionJudgment
        | AnomalyPrediction
        | SegmentationPrediction
        | ServerPatchPrediction
      >(http, `/projects/${projectId}/models/${modelId}`, file);
      // 서버가 잰 처리 시간(업로드 수신 제외)이 있으면 그것을, 없으면 브라우저가 잰 왕복 시간을 쓴다.
      const serverMs = (j as { processingMs?: number }).processingMs;
      const measured = typeof serverMs === 'number' && Number.isFinite(serverMs) && serverMs >= 0;
      const ms = measured ? serverMs : performance.now() - started;
      const seconds = ms < 100 ? ms / 1000 : Math.round(ms / 100) / 10;
      if (input.expected) await latestModel(projectId, input.expected, R.judgeChanged);
      const measurement = { seconds, roundTrip: !measured, trial };
      const photo: Photo = {
        id: 'judged',
        file: file.name,
        url: j.originalUrl || URL.createObjectURL(file),
      };
      if (j.originalUrl && j.width && j.height) {
        photo.original = { url: j.originalUrl, width: j.width, height: j.height };
        // 서버는 긴 변을 최대 2048 px로 줄인다. 줄인 사진에서는 원본 색상을 읽지 않는다.
        if (Math.max(j.width, j.height) > 2048) photo.preview = j.originalUrl;
      }
      // 실험용 패치 모델: 위치 후보와 점수 분포가 온다. 투명 PNG가 아니라 사진을 합성한 JPEG이므로 따로 다룬다.
      if (isPatchPrediction(j))
        return {
          patch: patchPrediction(j),
          photo,
          marks: [],
          confidence: null,
          ...measurement,
          verdict: A.verdict[j.verdict],
          tone: j.verdict === 'OK' ? 'ok' : j.verdict === 'NG' ? 'bad' : 'recheck',
          reason: j.reason ? (P.reasons[j.reason] ?? heldReason(j.reason)) : '',
        };
      if ('overlayUrl' in j)
        return {
          segmentation: j,
          photo: { ...photo, original: { url: photo.url, width: j.width, height: j.height } },
          marks: [],
          confidence: null,
          ...measurement,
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
          ...measurement,
          verdict: A.verdict[j.verdict],
          tone: j.verdict === 'OK' ? 'ok' : j.verdict === 'NG' ? 'bad' : 'recheck',
          reason: j.processingError ? A.processingFailed : '',
        };
      const result =
        'boxes' in j ? detectionJudgment(j, photo, seconds) : judgmentFromServer(j, photo, seconds);
      return { ...result, ...measurement };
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

    async exportMask(projectId, photoId, format, expectedRevision) {
      const base = `/projects/${projectId}/photos/${encodeURIComponent(photoId)}/mask`;
      const suffix = expectedRevision === undefined ? '' : `?expectedRevision=${expectedRevision}`;
      const blob = await http.blob((format === 'png' ? base : `${base}/labelme`) + suffix);
      return { blob, filename: `${photoId}.${format === 'png' ? 'mask.png' : 'json'}` };
    },

    async getInspectionFolders(projectId): Promise<InspectionFolders> {
      const outputNames: Record<string, string> = Object.create(null);
      const inputs: NonNullable<InspectionFolders['inputs']> = [];
      const outputHolds: NonNullable<InspectionFolders['outputHolds']> = Object.create(null);
      const folders: InspectionFolders = {
        input: [],
        inputs,
        inputMarks: Object.create(null),
        outputMarks: Object.create(null),
        output: [],
        outputNames,
        outputHolds,
      };
      const count = (page: InspectionFolders) => new Set([...page.input, ...page.output]).size;
      for await (const page of http.pages<InspectionFolders>(
        `/projects/${projectId}/inspection-folders`,
        count,
      )) {
        folders.input.push(...page.input);
        inputs.push(...(page.inputs ?? []));
        folders.output.push(...page.output);
        Object.assign(folders.inputMarks!, page.inputMarks);
        Object.assign(folders.outputMarks!, page.outputMarks);
        Object.assign(outputNames, page.outputNames);
        Object.assign(outputHolds, page.outputHolds);
      }
      return folders;
    },

    receivedInspection,
    async startInspection(
      projectId,
      source: InspectionSource,
      expected,
      act,
    ): Promise<InspectionRun> {
      if (act?.retry && source.kind === 'upload') {
        const found = await receivedInspection(projectId, act.key);
        if (found) return found;
      }
      const modelId =
        act?.retry && expected?.modelId
          ? expected.modelId
          : (await latestModel(projectId, expected)).modelId;
      const headers: Record<string, string> = {};
      if (expected?.revision) headers['If-Match'] = expected.revision;
      if (act) headers['Idempotency-Key'] = act.key;
      const base = `/projects/${projectId}/models/${modelId}/inspections`;
      let started: { id: string };
      if (source.kind === 'folder') {
        started = await http.post<{ id: string }>(
          `${base}/folder`,
          { folder: source.folder, folderMark: source.folderMark },
          headers,
        );
      } else {
        const form = new FormData();
        for (const f of source.files) form.append('files', f, f.name);
        started = await http.postForm<{ id: string }>(`${base}/upload`, form, headers);
      }
      return http.get<InspectionRun>(`/projects/${projectId}/inspections/${started.id}`);
    },
    async listInspections(projectId, archive = 'available', unreadable): Promise<InspectionRun[]> {
      const items: InspectionRun[] = [];
      for await (const page of http.pages<{ items: InspectionRun[]; unreadable?: string[] }>(
        `/projects/${projectId}/inspections?archive=${archive}`,
        (p) => p.items.length + (p.unreadable?.length ?? 0),
      )) {
        if (page.unreadable) unreadable?.(page.unreadable);
        items.push(...page.items);
      }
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
      if (query.current) params.set('current', 'true');
      if (query.changedAfter != null) params.set('changedAfter', String(query.changedAfter));
      if (query.awaitingSecond) params.set('awaitingSecond', 'true');
      if (query.before != null) params.set('before', String(query.before));
      if (query.order === 'defect') params.set('order', 'defect');
      params.set('after', String(query.after ?? 0));
      params.set('limit', String(query.limit ?? 100));
      return http.get<InspectionRowPage>(
        `/projects/${projectId}/inspections/${encodeURIComponent(runId)}/photos?${params}`,
      );
    },
    decideInspection(projectId, runId, rowId, decision, guard): Promise<InspectionRow> {
      // 사진 번호(주소)와 화면이 보인 기록 번호(revision)를 함께 보낸다: 그사이 사진의 판정 기록이 바뀌었으면
      // 서버가 409(revision_conflict)로 거절하고, 다른 사진에 적용되지 않는다.
      // 사진이 보인 시간(visibleMs)은 서버가 그 확정과 같은 기록에 남기고, 0.4초 미만의 합격은 거절한다.
      // 길게 적어도 서버가 사진을 보낸 기록을 대신하지 않는다.
      return decisions.post<InspectionRow>(
        `/projects/${projectId}/inspections/${encodeURIComponent(runId)}/photos/${rowId}/decision`,
        {
          decision,
          revision: guard.revision,
          policyRevision: guard.policyRevision,
          closureReason: guard.closureReason,
          override: guard.override,
          visibleMs: shownFor(guard.visibleMs),
          seen: guard.seen,
        },
      );
    },
    closeInspectionRecord(projectId, runId, rowId, note): Promise<InspectionRow> {
      return decisions.post<InspectionRow>(
        `/projects/${projectId}/inspections/${encodeURIComponent(runId)}/photos/${rowId}/handled`,
        { note },
      );
    },
    settleInspection(projectId, runId, rowId, decision, reason, guard): Promise<InspectionRow> {
      return http.post<InspectionRow>(
        `/projects/${projectId}/inspections/${encodeURIComponent(runId)}/photos/${rowId}/settlement`,
        {
          decision,
          reason,
          revision: guard.revision,
          policyRevision: guard.policyRevision,
          visibleMs: shownFor(guard.visibleMs),
          seen: guard.seen,
        },
      );
    },
    undoInspection(projectId, runId, rowId, guard): Promise<InspectionRow> {
      const query = new URLSearchParams({
        revision: String(guard.revision),
        policyRevision: guard.policyRevision,
      });
      if (guard.records) query.set('records', guard.records);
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
    async inspectionPhotoView(projectId, runId, rowId) {
      try {
        return await http.get<InspectionPhotoView>(
          `/projects/${projectId}/inspections/${encodeURIComponent(runId)}/photos/${rowId}/view`,
        );
      } catch (e) {
        // 조각을 주지 않는 이전 서버: 줄인 사진만으로 보인다.
        if (e instanceof ApiError && ['http-404', 'http-405'].includes(e.code)) return null;
        throw e;
      }
    },
    inspectionViewUrl(projectId, runId, rowId, part, overlay, content) {
      const path = part === 'base' ? 'base.jpg' : `${part.level}/${part.col}/${part.row}.jpg`;
      const query = new URLSearchParams({ colour: '444' });
      if (overlay) query.set('overlay', 'true');
      if (content) query.set('content', content);
      return http.url(
        `/projects/${projectId}/inspections/${encodeURIComponent(runId)}/photos/${rowId}/view/${path}${query.size ? `?${query}` : ''}`,
      );
    },
    inspectionCsvUrl(projectId, runId) {
      return http.url(
        `/projects/${projectId}/inspections/${encodeURIComponent(runId)}/results.csv`,
      );
    },
    async downloadInspectionCsv(projectId, runId) {
      const { blob, headers } = await http.blobWithHeaders(
        `/projects/${projectId}/inspections/${encodeURIComponent(runId)}/results.csv`,
      );
      return { blob, filename: filenameOf(headers, `${runId}.csv`) };
    },
    listUnjudgedPhotos(projectId, runId, after = 0): Promise<UnjudgedPhotos> {
      return http.get<UnjudgedPhotos>(
        `/projects/${projectId}/inspections/${encodeURIComponent(runId)}/unjudged?after=${after}`,
      );
    },
    copyInspection(projectId, runId, folder, folderMark): Promise<InspectionCopy> {
      return http.create<InspectionCopy>(
        '검사 사진 복사가',
        `/projects/${projectId}/inspections/${encodeURIComponent(runId)}/copy`,
        { folder, folderMark },
      );
    },

    async buildModelPackage(projectId, signal, restorationId, expected) {
      const confirm = () => latestModel(projectId, expected, modelPackage.changed);
      const modelId = restorationId ?? (await confirm()).modelId;
      const blob = await http.blob(
        `/projects/${projectId}/models/${encodeURIComponent(modelId)}/package`,
        signal,
      );
      // 만드는 동안 운영 지정이나 기준이 바뀐 파일은 현재 모델의 패키지로 내보내지 않는다.
      if (!restorationId && expected) await confirm();
      return readPackage(modelId, blob);
    },
  };
  return {
    ...api,
    smart: httpSmart(http),
    drafts: httpLabelDrafts(http),
    evaluationCharts: async (projectId, shownId) => {
      const modelId = shownId ?? (await latestModel(projectId)).modelId;
      return http.get<EvaluationCharts>(
        `/projects/${encodeURIComponent(projectId)}/models/${encodeURIComponent(modelId)}/evaluation-charts`,
      );
    },
    explanation: httpExplanation(http),
    routingForecast: (projectId, modelId) =>
      http.get<RoutingForecast>(
        `/projects/${encodeURIComponent(projectId)}/models/${encodeURIComponent(modelId)}/routing-forecast`,
      ),
    labelQueue: (projectId, modelId) =>
      http.get(
        `/projects/${encodeURIComponent(projectId)}/models/${encodeURIComponent(modelId)}/label-queue`,
      ),
    prelabel: createHttpPrelabel(http),
    organize: createHttpOrganize(http),
    field: fieldService(http, pollMs),
    trends: trendsService(http),
    lineResponse: lineResponseService(http),
    lineOriginals: lineOriginalsService(http),
    acceleration: accelerationService(http),
    calibration: createHttpCalibration(http),
    evaluationSheets: createHttpEvaluationSheets(http),
    site: createHttpSite(http, async (id, expected) => (await latestModel(id, expected)).modelId),
    trainingInsight: createHttpTrainingInsight(http),
  };
}

const reasonOf = (failed: readonly FailedFile[]) =>
  failed.at(-1)?.reason ?? common.serverUnreachable;

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));
