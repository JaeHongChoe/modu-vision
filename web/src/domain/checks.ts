import type { ClassificationDataset, DetectionDataset, Label } from '../api/types';
import { checks as M } from '../messages';
import {
  boxCountsByClass,
  duplicatePairCount,
  labelSize,
  reviewedCount,
  unlabeledSize,
} from './dataset';

export const MIN_PHOTOS_TO_BUILD = 5;
export const RECOMMENDED_PHOTOS = 20;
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

/** 자동 점검: 중복, 불균형, 적은 이름표, 이름표 없는 사진. 문제가 없으면 "준비 완료" 하나. */
export function classificationWarnings(
  ds: ClassificationDataset,
  normalLabel: string | null = null,
): DataWarning[] {
  const out: DataWarning[] = [];
  const imb = labelImbalance(ds);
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
    if (n >= RECOMMENDED_PHOTOS) continue;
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
      body: M.unlabeledBody,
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

export function detectionWarnings(ds: DetectionDataset): DataWarning[] {
  const out: DataWarning[] = [];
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

/** 다음 단계로 갈 수 있는지: 이름표 2개 이상, 모든 이름표에 5장 이상. */
export function classificationReadiness(ds: ClassificationDataset): Readiness {
  const usable = ds.labels.reduce((n, l) => n + labelSize(l), 0);
  if (ds.labels.length < 2) return { ready: false, reason: M.needTwoLabels };
  const thin = ds.labels.find((l) => labelSize(l) < MIN_PHOTOS_TO_BUILD);
  if (thin)
    return {
      ready: false,
      reason: M.needMorePhotos(thin.name, MIN_PHOTOS_TO_BUILD),
    };
  return {
    ready: true,
    reason: M.readyClassification(usable, ds.labels.length),
  };
}

/** 위치 찾기: 박스를 확인한 사진이 10장 이상이면 된다. */
export function detectionReadiness(ds: DetectionDataset): Readiness {
  const n = reviewedCount(ds);
  return n >= MIN_REVIEWED_PHOTOS
    ? { ready: true, reason: M.readyDetection(n) }
    : { ready: false, reason: M.needReviewed(MIN_REVIEWED_PHOTOS, n) };
}
