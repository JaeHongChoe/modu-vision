import type {
  ClassificationDataset,
  Dataset,
  DetectionDataset,
  Label,
  Project,
} from '../api/types';
import { checks as M, errors } from '../messages';
import { weak } from '../messages.weak';
import {
  ambiguousLabel,
  boxCountsByClass,
  duplicatePairCount,
  labelSize,
  reviewedCount,
  unlabeledSize,
} from './dataset';

export const MIN_PHOTOS_TO_BUILD = 5;
/** 이름표마다 권하는 사진 수. 학습 화면의 안내와 같은 수이다. */
export const RECOMMENDED_PHOTOS = weak.fewPhotos.enough;
export const MIN_REVIEWED_PHOTOS = 10;
export const RECOMMENDED_BOXES = 15;
/** 가장 많은 이름표가 가장 적은 이름표의 이 배수 이상이면 불균형으로 알린다. */
export const IMBALANCE_RATIO = 3;

export type WarningAction =
  | { kind: 'dedupe'; label: string }
  | { kind: 'addMore'; label: string; labelId: string }
  | { kind: 'selectUnlabeled'; label: string };

export interface DataWarning {
  id: string;
  tone: 'warn' | 'info' | 'ok';
  title: string;
  body: string;
  action?: WarningAction;
}

/** 사진 수가 가장 많은 이름표와 가장 적은 이름표의 차이 (둘 다 사진이 있을 때만) */
export function labelImbalance(
  ds: ClassificationDataset,
): { most: Label; least: Label; ratio: number } | null {
  const withPhotos = ds.labels.filter((l) => labelSize(l) > 0);
  if (withPhotos.length < 2) return null;
  const sorted = [...withPhotos].sort((a, b) => labelSize(b) - labelSize(a));
  const most = sorted[0] as Label;
  const least = sorted.at(-1) as Label;
  const ratio = labelSize(most) / labelSize(least);
  return ratio >= IMBALANCE_RATIO ? { most, least, ratio } : null;
}

/** 사진이 가장 적은 이름표가 ``enough``장보다 적으면 그 이름표. 사진이 없는 이름표는 다른 안내가 먼저 막는다. */
export function fewestPhotos(ds: ClassificationDataset, enough: number): Label | null {
  const least = [...ds.labels].sort((a, b) => labelSize(a) - labelSize(b))[0];
  return least && labelSize(least) > 0 && labelSize(least) < enough ? least : null;
}

/** 자동 점검: 중복, 불균형, 적은 이름표, 이름표 없는 사진. 문제가 없으면 "준비 완료" 하나. */
export function classificationWarnings(
  ds: ClassificationDataset,
  normalLabel: string | null = null,
): DataWarning[] {
  const repeated = ambiguousLabel(ds.labels.map((l) => l.name));
  const out: DataWarning[] = [];
  if (repeated)
    out.push({
      id: 'ambiguous',
      title: M.repeatedLabel(repeated),
      body: M.renameRepeated,
      tone: 'warn',
    });
  const imb = repeated ? null : labelImbalance(ds);
  if (imb) {
    const defectIsRare =
      normalLabel !== null && imb.most.name === normalLabel && imb.least.name !== normalLabel;
    out.push({
      id: 'imbalance',
      tone: 'warn',
      title: M.imbalanceTitle,
      body: M.imbalanceBody(
        imb.most.name,
        labelSize(imb.most),
        imb.least.name,
        labelSize(imb.least),
        Math.round(imb.ratio),
        defectIsRare,
      ),
      action: { kind: 'addMore', label: M.addMore(imb.least.name), labelId: imb.least.id },
    });
  }
  const dups = duplicatePairCount(ds);
  if (dups > 0)
    out.push({
      id: 'dups',
      tone: 'warn',
      title: M.duplicatesTitle(dups),
      body: M.duplicatesBody,
      action: { kind: 'dedupe', label: M.dedupe },
    });
  for (const l of ds.labels) {
    const n = labelSize(l);
    if (repeated || n >= RECOMMENDED_PHOTOS) continue;
    out.push({
      id: `few-${l.id}`,
      tone: 'warn',
      title: M.fewTitle(l.name, n),
      body: M.fewBody(RECOMMENDED_PHOTOS, MIN_PHOTOS_TO_BUILD, n),
      // 불균형 경고가 같은 이름표에 사진 추가를 이미 권하면 단추를 겹치지 않는다.
      ...(imb?.least.id === l.id
        ? {}
        : { action: { kind: 'addMore', label: M.addMore(l.name), labelId: l.id } as const }),
    });
  }
  if (unlabeledSize(ds) > 0)
    out.push({
      id: 'unlabeled',
      tone: 'info',
      title: M.unlabeledTitle(unlabeledSize(ds)),
      body: ds.labels.length ? M.unlabeledBody : M.noLabels,
      action: { kind: 'selectUnlabeled', label: M.selectAll },
    });
  if (out.length === 0)
    out.push({
      id: 'ok',
      tone: 'ok',
      title: M.okTitle,
      body: M.okBody,
    });
  return out;
}

export function editorDuplicateWarning(ds: Dataset | undefined): DataWarning | undefined {
  if (!ds || ds.kind === 'classification' || !ds.duplicateCount) return;
  return {
    id: 'dups',
    tone: 'warn',
    title: M.duplicatesTitle(ds.duplicateCount),
    body: M.editorDuplicatesBody,
  };
}

export function detectionWarnings(ds: DetectionDataset): DataWarning[] {
  const duplicate = editorDuplicateWarning(ds);
  const out: DataWarning[] = duplicate ? [duplicate] : [];
  const counts = boxCountsByClass(ds);
  for (const c of ds.classes) {
    const n = counts[c] ?? 0;
    if (n < RECOMMENDED_BOXES)
      out.push({
        id: `boxes-${c}`,
        tone: 'warn',
        title: M.boxesTitle(c, n),
        body: M.boxesBody(RECOMMENDED_BOXES),
      });
  }
  const unseen = ds.photos.length - reviewedCount(ds);
  if (unseen > 0)
    out.push({
      id: 'unseen',
      tone: 'info',
      title: M.unseenTitle(unseen),
      body: M.unseenBody,
    });
  return out;
}

export interface Readiness {
  ready: boolean;
  reason: string;
}

/** 실제 불량이 한 장도 없을 때 가능한 합성 실험 안내. 일반 학습 준비 상태는 바꾸지 않습니다. */
export function synthesisEntry(
  project: Pick<Project, 'task' | 'normalLabel' | 'access' | 'legacyNormalLabels'> | undefined,
  ds: Dataset | undefined,
) {
  if (
    !project ||
    !ds ||
    ds.inputIssues ||
    (project.access && !project.access.actions.includes('operate'))
  )
    return null;
  if (project.task === 'segmentation' && ds.kind === 'segmentation') {
    const { reviewed, photosPerClass, code } = ds.readiness;
    if (
      code !== 'not_enough_masks' ||
      reviewed < MIN_REVIEWED_PHOTOS ||
      Object.values(photosPerClass).some((n) => n !== 0)
    )
      return null;
    return ds.classes.some((c) => c !== 'background') ? 'available' : 'needClass';
  }
  if (
    project.task !== 'goodbad' ||
    ds.kind !== 'classification' ||
    ds.anomaly ||
    ambiguousLabel(ds.labels.map((label) => label.name))
  )
    return null;
  const labels = ds.labels.filter((label) => labelSize(label) > 0);
  const label = labels[0];
  if (!label || labels.length !== 1 || labelSize(label) < MIN_PHOTOS_TO_BUILD) return null;
  if (
    project.normalLabel === label.name ||
    (!project.normalLabel && project.legacyNormalLabels?.includes(label.name))
  )
    return 'available';
  return !project.normalLabel && (!project.access || project.access.actions.includes('manage'))
    ? 'needNormal'
    : null;
}

/**
 * 학습 전에 양품 이름표를 물어야 하는가: 양품/불량 분류를 골랐는데 양품이 정해지지 않았고 아직 학습하지 않았을 때.
 * 이름이 양품처럼 보여도 묻는다. 그 이름은 질문에서 제안할 뿐이다 (NormalQuestion).
 */
export function asksNormalLabel(
  project: Pick<
    Project,
    | 'task'
    | 'normalLabel'
    | 'normalLabelRequired'
    | 'legacyNormalLabels'
    | 'activeModelId'
    | 'latestModelId'
  >,
  labels: readonly string[],
  answered: { declined: boolean },
): boolean {
  return (
    project.task === 'goodbad' &&
    labels.length >= 2 &&
    !project.normalLabel &&
    !project.normalLabelRequired &&
    project.legacyNormalLabels == null &&
    !project.activeModelId &&
    !project.latestModelId &&
    !answered.declined
  );
}

/** 다음 단계로 갈 수 있는지: 이름표 2개 이상, 모든 이름표에 5장 이상. */
export function classificationReadiness(ds: ClassificationDataset): Readiness {
  return classificationReadinessByCount(ds.labels.map((l) => [l.name, labelSize(l)]));
}

export function classificationReadinessByCount(labels: [string, number][]): Readiness {
  const repeated = ambiguousLabel(labels.map(([name]) => name));
  if (repeated) return { ready: false, reason: M.repeatedLabel(repeated) + ' ' + M.renameRepeated };
  if (labels.length < 2) return { ready: false, reason: M.needTwoLabels };
  const thin = labels.find(([, count]) => count < MIN_PHOTOS_TO_BUILD);
  if (thin)
    return {
      ready: false,
      reason: M.needMorePhotos(thin[0], MIN_PHOTOS_TO_BUILD, thin[1]),
    };
  return {
    ready: true,
    reason: M.readyClassification(
      labels.reduce((sum, [, count]) => sum + count, 0),
      labels.length,
    ),
  };
}

/** 위치 찾기: 서버처럼 확인된 사진의 박스만 센다. */
export function detectionReadiness(ds: DetectionDataset): Readiness {
  const n = reviewedCount(ds);
  if (n < MIN_REVIEWED_PHOTOS)
    return { ready: false, reason: M.needReviewed(MIN_REVIEWED_PHOTOS, n) };
  if (!Object.values(ds.annotations).some((a) => a.reviewed && a.boxes.length > 0))
    return { ready: false, reason: errors.readiness.no_defect_boxes! };
  return { ready: true, reason: M.readyDetection(n) };
}
