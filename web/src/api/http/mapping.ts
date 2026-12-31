import { own } from '../../domain/own';
/**
 * 서버(/api/v2) 값 → 화면 계약(types.ts) 값. 순수 함수만 둔다 (시험 대상).
 * 서버에 없는 사실은 만들지 않는다: 문장은 서버가 준 숫자와 이름으로만 짓는다.
 */
import type { CorrectionTarget, ValidationFacts } from '../generated';
import { overview } from '../../messages.operation';
import { result, server as M } from '../../messages';
import { trainingState as S } from '../../messages.trainingState';
import { trainingsAhead } from '../trainingWait';
import { sfTrain } from '../../messages.sfTrain';
import { passEvidenceFromOperating, passEvidenceFromPolicy } from '../passEvidence';
import { heldReason } from '../../domain/heldReason';
import { confidencePercent } from '../../domain/num';
import { roundFraction } from '../../domain/progress';
import {
  accuracyText,
  FEW_PHOTOS,
  outcomeHeadline,
  outcomeOf,
  resultMetrics,
} from '../../domain/resultOutcome';
import { modelInputBlocked, setupTask } from '../../domain/tasks';
import { UNLABELED } from '../../domain/dataset';
import type {
  ClassificationDataset,
  JudgeResult,
  Label,
  Photo,
  Project,
  ProjectStatus,
  ProjectSummary,
  Results,
  Speed,
  Step,
  TaskKind,
  TrainingJob,
  WrongPhoto,
} from '../types';
import type {
  ServerCounts,
  ServerEvaluation,
  ServerJob,
  ServerJobState,
  ServerJudgment,
  ServerMistake,
  ServerPhoto,
  ServerProject,
} from './serverTypes';

/* ---------- 아이디 ---------- */
const JOB_SEP = '~';

/** 화면은 작업 id만 들고 다니므로, 프로젝트 id를 함께 담아 둔다 (화면에는 불투명한 문자열). */
export const composeJobId = (projectId: string, jobId: string): string =>
  `${projectId}${JOB_SEP}${jobId}`;

export function splitJobId(id: string): { projectId: string; jobId: string } | null {
  const i = id.indexOf(JOB_SEP);
  if (i <= 0 || i === id.length - 1) return null;
  return { projectId: id.slice(0, i), jobId: id.slice(i + 1) };
}

/** 이름표 id = 이름 앞에 접두어를 붙인 것 (이름이 칸 이름 'unlabeled'와 겹쳐도 구분된다). */
const LABEL_PREFIX = 'l:';
export const labelId = (name: string): string => `${LABEL_PREFIX}${name}`;
export const labelNameOf = (id: string): string =>
  id.startsWith(LABEL_PREFIX) ? id.slice(LABEL_PREFIX.length) : id;

/* ---------- 프로젝트 ---------- */
export function isActive(state: ServerJobState | null | undefined): boolean {
  return state === 'queued' || state === 'running' || state === 'stopping';
}

export function projectStatus(p: ServerProject): ProjectStatus {
  const state = p.latestJob?.state ?? null;
  if (isActive(state)) return 'training';
  if (state === 'stopped') return 'cancelled';
  if (p.latestModelId || p.activeModelId) return 'trained';
  return 'draft';
}

/** 서버는 "지금까지 가 본 단계"를 모른다. 서버가 아는 진행(resume)에서 되돌려 계산한다. */
export function reachedSteps(resume: ServerProject['resume']): Step[] {
  if (resume === 'results') return ['start', 'data', 'train', 'result'];
  if (resume === 'train') return ['start', 'data', 'train'];
  return ['start', 'data'];
}

/** 서버는 분류 하나만 안다. 좋음/나쁨인지 종류 분류인지는 프로젝트의 `variant`에 담아 둔다 (비었으면 종류 분류). */
export function taskKindOf(variant: string | null | undefined): TaskKind {
  return variant === 'goodbad' ? 'goodbad' : 'kinds';
}

/**
 * 서버는 분류·검출·분할 프로젝트에서 사진 쌍 복원 학습도 `latestJob`으로 알린다(작업 번호가 job_enhance_로 시작).
 * 그것을 검사 모델의 학습으로 읽으면 만들기·여정 머리글이 복원 학습을 모델 학습인 것처럼 보이므로 복원 작업은 뺀다.
 */
export function withoutRestorationJob(p: ServerProject, task: TaskKind): ServerProject {
  return task !== 'enhancement' && p.latestJob?.id.startsWith('job_enhance_')
    ? { ...p, latestJob: null }
    : p;
}

export function projectFromServer(
  source: ServerProject,
  task: TaskKind,
  marked: readonly Step[] = [],
): Project {
  const p = withoutRestorationJob(source, task);
  const reached = new Set<Step>([...reachedSteps(p.resume), ...marked]);
  // 다시 학습해야 해도 완료한 학습이 있으면 평가·검사 기록을 열 수 있다.
  if ((p.modelCount ?? 0) > 0 || p.lastTraining?.deletedModelId) reached.add('result');
  const out: Project = {
    ...(p.unlinkedInspections ? { unlinkedInspections: p.unlinkedInspections } : {}),
    ...(p.access ? { access: p.access } : {}),
    id: p.id,
    name: p.name,
    task,
    status: projectStatus(p),
    photoCount: p.photoCount,
    normalLabel: p.normalLabel ?? null,
    ...(typeof p.normalLabelCleared === 'boolean'
      ? { normalLabelCleared: p.normalLabelCleared }
      : {}),
    ...(p.normalLabelRequired ? { normalLabelRequired: true } : {}),
    ...(p.legacyNormalLabels ? { legacyNormalLabels: p.legacyNormalLabels } : {}),
    ...(p.classificationMode ? { classificationMode: p.classificationMode } : {}),
    reached: (['start', 'data', 'train', 'result'] as const).filter((s) => reached.has(s)),
  };
  if (p.latestJob) out.jobId = composeJobId(p.id, p.latestJob.id);
  out.lastTraining = p.lastTraining ?? null;
  out.activeModelId = p.activeModelId ?? null;
  if (p.modelFilesChangedAt) out.modelFilesChangedAt = p.modelFilesChangedAt;
  if (p.blockedModelIds?.length) out.blockedModelIds = p.blockedModelIds;
  out.latestModelId = p.latestModelId;
  out.latestAutoModelId = p.latestAutoModelId ?? null;
  out.latestSearchId = p.latestSearchId ?? null;
  out.latestPrelabelJobId = p.latestPrelabelJobId ?? null;
  if (p.directionEnabled !== undefined && p.directionEnabled !== null)
    out.directionEnabled = p.directionEnabled;
  return out;
}

const RESUME_AT = { photos: 'data', train: 'train', results: 'result' } as const;

function monthDay(iso: string | null): string {
  if (!iso) return '';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '' : M.monthDay(d.getMonth() + 1, d.getDate());
}

export function summaryFromServer(
  source: ServerProject,
  task: TaskKind,
  cover: Photo | null,
): ProjectSummary {
  const p = withoutRestorationJob(source, task);
  // 자동 학습과 후보 시험은 첫 작업이 생기기 전이나 후보 사이에도 진행 중이다.
  const status = isActive(p.lastTraining?.state) ? 'training' : projectStatus(p);
  const day = monthDay(p.createdAt);
  const made = day ? M.madeOn(day) : '';
  let statusText: string;
  let badge: ProjectSummary['badge'];
  if (status === 'training') {
    statusText = M.status.training(made);
    badge = { tone: 'plain', text: M.status.trainingBadge };
  } else if (modelInputBlocked(p)) {
    statusText = result.inputHold.title;
    badge = { tone: 'warn', text: result.inputHold.tag };
  } else if (p.normalLabelRequired) {
    statusText = overview.normalRequired.title;
    badge = { tone: 'warn', text: M.status.resumeBadge };
  } else if (p.lastTraining?.state === 'failed') {
    // 새 학습이 실패했으면 이전 모델이 있어도 "모델 완성"이라 하지 않는다.
    statusText = S.status.failed(made);
    badge = { tone: 'plain', text: S.status.failedBadge };
  } else if (p.lastTraining?.state === 'stopped' && status === 'trained') {
    statusText = S.status.stopped(made);
    badge = { tone: 'plain', text: M.status.trainedBadge };
  } else if (status === 'trained') {
    statusText = M.status.trained(made);
    badge = { tone: 'plain', text: M.status.trainedBadge };
  } else if (p.lastTraining?.deletedModelId) {
    statusText = M.status.deletedModel(made);
    badge = { tone: 'plain', text: M.status.resumeBadge };
  } else if (status === 'cancelled') {
    statusText = M.status.cancelled(made);
    badge = { tone: 'plain', text: M.status.resumeBadge };
  } else {
    statusText =
      p.photoCount > 0
        ? M.status.arranging(p.photoCount, made)
        : p.access && !p.access.actions.includes('label')
          ? M.status.noPhotosReadOnly(made)
          : M.status.noPhotos(made);
    badge = { tone: 'plain', text: M.status.resumeBadge };
  }
  return {
    ...(p.unlinkedInspections ? { unlinkedInspections: p.unlinkedInspections } : {}),
    ...(p.access ? { access: p.access } : {}),
    id: p.id,
    name: p.name,
    // 학습 당시의 판정 방식은 프로젝트를 처음 만들 때 고른 분류 방식과 다를 수 있다.
    task:
      p.task === 'classification' && p.normalLabelRequired
        ? 'goodbad'
        : p.task === 'classification' && p.classificationMode
          ? p.classificationMode === 'sorting'
            ? 'kinds'
            : 'goodbad'
          : (p.photoCount > 0 || p.normalLabelCleared) && p.normalLabel !== undefined
            ? setupTask(
                {
                  ...p,
                  task,
                  normalLabel: p.normalLabel,
                  normalLabelCleared: !!p.normalLabelCleared,
                  normalLabelRequired: !!p.normalLabelRequired,
                },
                p.labels.length,
              )
            : task,
    statusText,
    photoCount: p.photoCount,
    ...(p.normalLabelRequired ? { normalLabelRequired: true } : {}),
    ...(p.createdBy ? { createdBy: p.createdBy } : {}),
    ...(p.latestJob?.createdBy ? { latestTrainingBy: p.latestJob.createdBy } : {}),
    badge,
    resumeAt: status === 'training' ? 'train' : RESUME_AT[p.resume],
    latestModelId: p.latestModelId,
    activeModelId: p.activeModelId ?? null,
    ...(p.modelFilesChangedAt ? { modelFilesChangedAt: p.modelFilesChangedAt } : {}),
    cover,
    ...(p.sample ? { sample: true } : {}),
    ...(p.lastTraining ? { lastTraining: p.lastTraining } : {}),
    ...(p.readAt ? { readAt: p.readAt } : {}),
  };
}

/* ---------- 사진과 이름표 ---------- */
/** 미리 보기 주소가 없는 이전 서버는 가장 큰 섬네일을 쓴다. */
export function previewUrl(thumbnailUrl: string): string {
  if (!thumbnailUrl.includes('/thumbnail')) return thumbnailUrl;
  if (/\/models\/[^/]+\/evidence\/photos\/[^/]+\/thumbnail$/.test(thumbnailUrl))
    return thumbnailUrl.replace(/\/thumbnail$/, '/preview');
  return `${thumbnailUrl}${thumbnailUrl.includes('?') ? '&' : '?'}size=1024`;
}

/** 원본을 내보낼 수 없어도 박스·마스크 좌표는 원래 크기를 기준으로 읽는다. */
export function annotatedPhoto(p: ServerPhoto & { width: number; height: number }): Photo {
  const preview = p.previewUrl ?? previewUrl(p.thumbnailUrl);
  return {
    ...(p.inputIssue ? { inputIssue: p.inputIssue } : {}),
    id: p.id,
    file: p.name,
    ...(p.duplicateOf ? { duplicateOf: p.duplicateOf } : {}),
    url: p.thumbnailUrl,
    original: { url: p.originalUrl ?? preview, width: p.width, height: p.height },
    ...(!p.originalUrl ? { preview } : {}),
  };
}

export function photoFromServer(p: ServerPhoto, url: string, canExport = true): Photo {
  const preview = p.previewUrl ?? previewUrl(url);
  const out: Photo = { id: p.id, file: p.name, url, preview };
  if (p.inputIssue) out.inputIssue = p.inputIssue;
  // 읽기 전용인 경우에도 좌표는 원본 기준이다. 서버가 보내지 않은 원본 주소는 만들지 않는다.
  if (p.width != null && p.width > 0 && p.height != null && p.height > 0) {
    out.original = {
      url: canExport && p.originalUrl ? p.originalUrl : preview,
      width: p.width,
      height: p.height,
    };
  }
  if (p.groupKey) out.groupKey = p.groupKey;
  if (p.canDelete != null) out.canDelete = p.canDelete;
  if (p.revision != null) out.revision = p.revision;
  if (p.duplicateOf) out.duplicateOf = p.duplicateOf;
  // 현장에서 온 제안(field)은 현장 확인 화면이 따로 다룬다.
  if (p.label === null && p.pendingLabel && p.labelSource !== 'field')
    out.importedLabel = p.pendingLabel;
  return out;
}

/**
 * 받아 둔 사진과 counts로 이름표 칸 데이터를 만든다. 이름표 순서는 만든 순서(counts.labelOrder).
 * 칸마다 서버가 센 전체 수(count)를 함께 둔다. 받아 둔 사진은 그 앞쪽 일부일 수 있다.
 */
export function datasetFromServer(
  photos: readonly ServerPhoto[],
  counts: ServerCounts,
  urlOf: (p: ServerPhoto) => string,
  duplicateCount?: number,
): ClassificationDataset {
  const byId: Record<string, Photo> = {};
  const byLabel = new Map<string, string[]>();
  for (const name of counts.labelOrder ?? Object.keys(counts.labels)) byLabel.set(name, []);
  const unlabeled: string[] = [];
  for (const p of photos) {
    byId[p.id] = photoFromServer(p, urlOf(p));
    if (p.label === null) unlabeled.push(p.id);
    else {
      const list = byLabel.get(p.label) ?? [];
      list.push(p.id);
      byLabel.set(p.label, list);
    }
  }
  const labels: Label[] = [...byLabel].map(([name, photoIds]) => ({
    id: labelId(name),
    name,
    photoIds,
    count: Math.max(own(counts.labels, name) ?? 0, photoIds.length),
  }));
  return {
    kind: 'classification',
    photos: byId,
    labels,
    ...(counts.importedLabels ? { importedLabels: counts.importedLabels } : {}),
    unlabeled,
    unlabeledCount: Math.max(counts.unlabeled, unlabeled.length),
    ...(duplicateCount === undefined ? {} : { duplicateCount }),
    settingsRevision: null,
  };
}

export { UNLABELED };

/* ---------- 만들기 ---------- */
export const SERVER_SPEED: Partial<Record<Speed, 'fast' | 'precise'>> = {
  빠르게: 'fast',
  보통: 'fast',
  꼼꼼하게: 'precise',
};

export interface SplitCounts {
  train: number;
  validation: number;
}

export function splitCountsOf(c: ServerCounts | Pick<ServerCounts, 'train' | 'val'>): SplitCounts {
  return { train: c.train, validation: c.val + ('test' in c ? c.test : 0) };
}

/**
 * 서버가 멈춘 것을 확인했는가: `stopped`이고, 중지 영수증이 있으면 작업자 종료와 장치 예약 반환이 모두 참.
 * 영수증이 없는 이전 서버는 `stopped`를 그대로 믿는다. 확인 전에는 화면이 "중지하는 중"을 유지한다.
 */
export function stopConfirmed(j: Pick<ServerJob, 'state' | 'cancel'>): boolean {
  if (j.state !== 'stopped') return false;
  if (!j.cancel) return true;
  return j.cancel.exitConfirmed && j.cancel.reservationReleased;
}

/**
 * 서버 작업 → 화면의 만들기 작업.
 * - 멈추기: 서버가 멈춘 것을 확인하기 전까지는 `stopping`. `cancelled`는 서버가 `stopped`라고 한 뒤에만 나온다.
 * - 단계와 지난 시간은 서버의 `stage`·`elapsedSeconds`. 남은 시간은 서버의 `timeEstimate`만 쓰고 만들지 않는다.
 */
export function trainingJobFromServer(
  j: ServerJob,
  split: SplitCounts = j.splitCounts ? splitCountsOf(j.splitCounts) : { train: 0, validation: 0 },
): TrainingJob {
  const epochs = j.epochs && j.epochs > 0 ? j.epochs : 0;
  const epoch = Math.max(0, j.epoch ?? 0);
  const status: TrainingJob['status'] =
    j.state === 'done'
      ? 'done'
      : j.state === 'failed'
        ? 'failed'
        : j.state === 'stopped'
          ? stopConfirmed(j)
            ? 'cancelled'
            : 'stopping'
          : j.state === 'stopping'
            ? 'stopping'
            : 'running';
  const queued = j.state === 'queued';
  // 서버가 아는 단계만: 차례 기다림·학습 자료 준비 → 첫 칸(사진 정리), 시작 준비 → 2번째 칸(장치),
  // 학습 중 → 3번째, 모델 저장 → 4번째. 멈추는 중이면 보던 곳.
  // 서버는 차례가 오면 장치를 받고 학습 자료를 준비(기존 원본 보관 → 원본 확인 → 자료 만들기)한 뒤 학습한다.
  // 기다림을 장치 칸에 두면 자료 준비에서 첫 칸으로 되돌아가므로, 기다림도 첫 칸에 두고 까닭은 따로 말한다.
  const preparingStage =
    j.stage === 'transferring' || j.stage === 'verifying' || j.stage === 'preparing';
  const preparing = status === 'running' && preparingStage;
  // 준비 중에 멈추면 준비 칸에 머문다 (모든 단계에서 멈춤은 접수 → 확인의 두 단계다).
  const stage =
    status === 'done'
      ? 4
      : (preparingStage && (status === 'running' || status === 'stopping')) || queued
        ? 0
        : j.stage === 'finishing'
          ? 3
          : j.stage === 'training' || status === 'stopping'
            ? 2
            : 1;
  // 한 회차가 몇 분씩 걸리는 긴 학습에서도 막대가 움직이도록, 서버가 회차 안의 단계(step/steps)를 주면 반영한다.
  const fraction = status === 'done' ? 1 : roundFraction(j);
  const device = j.device
    ? M.deviceChosen(j.device)
    : status === 'running'
      ? sfTrain.deviceUnknown
      : M.deviceByServer;
  const out: TrainingJob = {
    id: composeJobId(j.projectId, j.id),
    sourceId: j.id,
    projectId: j.projectId,
    status,
    stage,
    stageFraction: fraction,
    // 학습 중에는 현재 회차, 검증·저장 이후에는 실제 마친 회차다. 조기 종료 시 목표 횟수를 쓰지 않는다.
    round: stage >= 3 ? epoch : epochs ? Math.min(epochs, epoch + 1) : epoch + 1,
    // 0이면 서버가 아직 총 횟수를 알려 주지 않은 것 (화면은 "총 N번"을 말하지 않는다)
    totalRounds: j.engineStage === 'scratch_first' ? 0 : epochs,
    ...(j.engineStage === 'scratch_second' ? { secondStart: true } : {}),
    trainCount: split.train,
    validationCount: split.validation,
    ...(j.splitCounts
      ? { splitCounts: j.splitCounts, validationOnly: j.validationOnly === true }
      : {}),
    deviceNote: queued
      ? ((j.waitReason ? M.waitReasons[j.waitReason] : undefined) ?? M.deviceQueued)
      : status === 'stopping'
        ? M.deviceStopping
        : device,
    // 서버가 잰 값. 남은 시간도 서버가 진행 속도나 같은 조건의 지난 학습으로 낸 값만 쓴다.
    elapsedSeconds: j.elapsedSeconds ?? null,
    timeLeft: j.timeEstimate
      ? { seconds: j.timeEstimate.remainingSeconds ?? null, basis: j.timeEstimate.basis }
      : null,
  };
  if (queued) out.queued = true;
  if (j.createdBy) out.createdBy = j.createdBy;
  if (j.error) out.error = j.error;
  if (status === 'failed' && j.failure) out.failureCause = j.failure;
  if (preparing) {
    const p = j.progress ?? {};
    out.preparation = {
      kind: j.stage as 'transferring' | 'verifying' | 'preparing',
      checked: typeof p.checked === 'number' ? p.checked : null,
      total: typeof p.total === 'number' ? p.total : null,
      seconds: typeof p.estimatedSeconds === 'number' ? p.estimatedSeconds : null,
    };
    if (out.preparation.total === 0) out.preparation.total = null;
    out.stageFraction =
      out.preparation.checked !== null && out.preparation.total
        ? Math.min(1, out.preparation.checked / out.preparation.total)
        : 0;
  }
  if (status === 'failed' && j.code)
    out.failure = { code: j.code, photoIds: [...(j.photoIds ?? [])] };
  if (queued && j.waitReason) out.waitReason = j.waitReason;
  if (queued) out.ahead = trainingsAhead(j);
  return out;
}

/* ---------- 가져오기 ---------- */

export function skippedLines(skipped: readonly { name: string; reason: string }[]): string[] {
  return skipped.map((s) =>
    M.skipLine(s.name, M.skipReason[s.reason] ?? M.skipReason['other'] ?? ''),
  );
}

/* ---------- 결과 ---------- */
const splitWord = M.splitWord;

/** 정답 줄마다 한 문장. 맞힌 수와 어느 이름표로 잘못 봤는지만 말한다. */
export function confusionFacts(c: { labels: string[]; cells: number[][] }): Results['facts'] {
  const out: Results['facts'] = [];
  c.labels.forEach((name, i) => {
    const row = c.cells[i] ?? [];
    const n = row.reduce((a, b) => a + b, 0);
    if (n === 0) return;
    const hit = row[i] ?? 0;
    if (hit === n) {
      out.push({ tone: 'ok', text: M.confusionAll(name, n) });
      return;
    }
    const wrong = row
      .map((v, j) => ({ v, name: c.labels[j] ?? '' }))
      .filter((x, j) => j !== i && x.v > 0)
      .map((x) => M.confusionWrong(x.v, x.name))
      .join(', ');
    out.push({ tone: 'bad', text: M.confusionSome(name, n, hit, wrong) });
  });
  return out;
}

export function resultAdvice(
  e: Pick<ServerEvaluation, 'total' | 'usedForSelection' | 'split'> & {
    wrong: number;
    stale?: boolean;
  },
): string {
  const parts: string[] = [];
  if (e.stale) parts.push(M.staleAdvice);
  if (e.usedForSelection) parts.push(M.usedForSelection(splitWord(e.split)));
  else parts.push(M.heldOut);
  if (e.total > 0 && e.total < FEW_PHOTOS) parts.push(M.fewSamples(e.total));
  parts.push(e.wrong > 0 ? M.nextWithWrong : M.nextNoWrong);
  return parts.join(' ');
}

const BLANK_PHOTO =
  'data:image/svg+xml;utf8,' +
  encodeURIComponent(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10" fill="#d8d8d8"/></svg>',
  );

export function wrongId(m: ServerMistake): string {
  return m.photo?.id ?? `name:${m.name}`;
}

export function wrongFromMistake(
  m: ServerMistake,
  photo: Photo | undefined,
  resolution?: string,
  current?: CorrectionTarget | null,
): WrongPhoto {
  const p = photo ?? { id: wrongId(m), file: m.name, url: BLANK_PHOTO };
  const w: WrongPhoto = {
    id: wrongId(m),
    photo: p,
    marks: [],
    truth: { label: m.truth },
    ai: { label: m.prediction },
    confidence: m.confidence === null ? 0 : confidencePercent(m.confidence),
    // 이전 기록은 확신도를 정수로 적었다. 이름표에 들어 있는 글자는 건드리지 않는다.
    reason:
      m.confidence === null
        ? m.summary
        : m.summary.replace(
            /\(확신도 \d+%\)(?=\. (검증|시험) 사진입니다\.$)/,
            `(확신도 ${confidencePercent(m.confidence)}%)`,
          ),
    ...(m.kind ? { kind: m.kind } : {}),
    ...(current && !current.predictionAvailable ? { predictionGone: true } : {}),
    actions: m.photo ? [{ action: 'relabel', label: M.relabelAction(m.prediction) }] : [],
  };
  if (current === null) {
    w.actions = [];
    w.currentLabelNote = M.removedInput;
  } else if (current) {
    if (current.label === m.prediction) {
      w.resolution = M.resolvedRelabel(m.prediction);
      w.actions = [];
    } else {
      if (current.label !== m.truth) w.currentLabelNote = M.currentCorrection(current.label);
      if (current.predictionAvailable) {
        w.correction = { label: m.prediction, revision: current.revision };
      } else {
        w.actions = [];
        w.currentLabelNote = [w.currentLabelNote, M.unavailablePrediction]
          .filter(Boolean)
          .join(' · ');
      }
    }
  } else {
    if (resolution) w.resolution = resolution;
    if (p.revision != null) w.correction = { label: m.prediction, revision: p.revision };
  }
  return w;
}

export function resultsFromServer(
  e: ServerEvaluation,
  urlOf: (p: ServerPhoto) => string,
  resolved: Readonly<Record<string, string>> = {},
  canExport = false,
  facts?: ValidationFacts | null,
): Results {
  const word = splitWord(e.split);
  const outcome = outcomeOf(e.split, e.total, facts);
  const accuracy = accuracyText(e);
  const explained = new Map((e.explanationPhotos ?? []).map((p) => [p.photoId, p]));
  const wrong = e.mistakes.map((m) => {
    const w = wrongFromMistake(
      m,
      m.photo ? photoFromServer(m.photo, urlOf(m.photo), canExport) : undefined,
      resolved[wrongId(m)],
      e.currentLabels && m.photo ? (e.currentLabels[m.photo.id] ?? null) : undefined,
    );
    const map = m.photo ? explained.get(m.photo.id) : undefined;
    if (map) w.explanationUrl = map.explanationUrl;
    if (typeof map?.answeredGood === 'boolean') w.answeredGood = map.answeredGood;
    return w;
  });
  const empty = e.total === 0;
  const lines = e.confusion
    ? confusionFacts(e.confusion)
    : empty
      ? []
      : [
          {
            tone: e.correct === e.total ? ('ok' as const) : ('bad' as const),
            text: M.factSimple(word, e.total, e.correct),
          },
        ];
  const out: Results = {
    score: accuracy,
    cohort: e.split,
    ...(outcome && !empty ? { outcome } : {}),
    tally: { correct: e.correct, total: e.total },
    ...(e.stale ? { stale: true } : {}),
    headline: empty
      ? { before: M.noEvaluation, highlight: '', after: '' }
      : {
          before: outcome ? outcomeHeadline(word, outcome) : M.headline(word, e.total, e.correct),
          highlight: '',
          after: '',
        },
    facts: lines,
    advice: resultAdvice({ ...e, wrong: e.mistakes.length, stale: e.stale ?? false }),
    wrong,
    metrics: [
      ...resultMetrics(word, e, accuracy, outcome),
      {
        value: e.usedForSelection ? M.metricSelectionValue.yes : M.metricSelectionValue.no,
        description: M.metricSelectionDesc,
        term: M.metricSelectionTerm,
      },
    ],
  };
  if (e.confusion) out.confusion = e.confusion;
  else out.metricsNote = M.noConfusion;
  // 요청한 모델의 운영 근거(지금 목표)를 먼저 쓰고, 없는 이전 서버는 결과의 정책 기록을 쓴다.
  const evidence =
    e.operatingEvidence !== undefined
      ? passEvidenceFromOperating(e.operatingEvidence)
      : passEvidenceFromPolicy(e.validationPolicy, e.modelId);
  if (evidence) out.passEvidence = evidence;
  return out;
}

/* ---------- 판정 ---------- */
/**
 * 서버는 예측한 이름표와 확신도를 늘 주고, 정상으로 아는 이름표가 있을 때만 합격/불합격(`verdict`)을 준다.
 * 판정이 없으면 예측한 이름표 자체를 도장으로 보여 주고 합격·불합격이라고 말하지 않는다.
 */
export function judgmentFromServer(
  j: ServerJudgment,
  photo: Photo,
  seconds: number | null,
): JudgeResult {
  const confidence = j.confidence === null ? null : confidencePercent(j.confidence);
  const base = M.judgeBase(j.prediction, confidence);
  if (j.verdict === null)
    return {
      photo,
      marks: [],
      verdict: j.prediction,
      tone: 'kind',
      confidence,
      reason: base,
      seconds,
    };
  // 양품 후보라도 자동 합격 보류로 재검할 수 있다.
  if (j.verdict === 'REVIEW')
    return {
      photo,
      marks: [],
      verdict: M.judgeVerdictReview,
      tone: 'recheck',
      confidence,
      reason: [
        base,
        j.heldModelGood ? M.judgeHeld : null,
        heldReason(j.reason) || (j.heldModelGood ? null : M.judgeReview),
      ]
        .filter(Boolean)
        .join(' '),
      seconds,
    };
  const text = j.verdict === 'OK' ? M.judgeVerdictOk : M.judgeVerdictBad;
  return {
    photo,
    marks: [],
    verdict: text,
    tone: j.verdict === 'OK' ? 'ok' : 'bad',
    confidence,
    reason: `${base} ${M.judgeNormal(j.prediction, j.verdict === 'OK', text)}`,
    seconds,
  };
}
