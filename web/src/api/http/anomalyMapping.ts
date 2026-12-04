import type { AnomalyReadiness } from '../anomaly';
import type { ClassificationDataset } from '../types';
import { anomaly as M } from '../../messages';
import type { ServerPhoto } from './serverTypes';
import { readinessReason, serverNotice } from '../errors';

/**
 * 양품 참조 프로젝트의 사진 칸. 서버가 역할별 수(roleCounts)를 주면 받아 온 사진은 칸의 앞쪽이고
 * 전체 수는 서버의 집계다(칸을 더 보거나 모두 볼 때 이어 받는다). 주지 않으면 받은 사진이 전부다.
 */
export function anomalyDataset(
  items: ServerPhoto[],
  readiness: AnomalyReadiness,
): ClassificationDataset {
  const roles = readiness.roleCounts;
  const ids = (pick: (p: ServerPhoto) => boolean) => items.filter(pick).map((p) => p.id);
  return {
    kind: 'classification',
    anomaly: localReadiness(readiness),
    labels: [
      {
        id: 'good',
        name: M.good,
        tone: 'ok',
        photoIds: ids((p) => p.label === 'good'),
        ...(roles ? { count: roles.good } : {}),
      },
      {
        id: 'defect',
        name: M.defect,
        tone: 'bad',
        photoIds: ids((p) => p.label === 'defect'),
        ...(roles ? { count: roles.defect } : {}),
      },
    ],
    unlabeled: ids((p) => !p.label),
    ...(roles ? { unlabeledCount: roles.unlabeled } : {}),
    photos: Object.fromEntries(
      items.map((p) => [
        p.id,
        {
          id: p.id,
          file: p.name,
          url: p.thumbnailUrl,
          ...(p.previewUrl || p.originalUrl ? { preview: p.previewUrl ?? p.originalUrl } : {}),
          ...(p.groupKey ? { groupKey: p.groupKey } : {}),
          ...(p.duplicateOf ? { duplicateOf: p.duplicateOf } : {}),
        },
      ]),
    ),
  };
}

/** 서버의 준비 상태 문장을 화면 용어로 (code로 고르고, 모르면 어조만 맞춘다) */
export function localReadiness(r: AnomalyReadiness): AnomalyReadiness {
  return {
    ...r,
    reason: readinessReason(r.code, r.reason),
    warnings: r.warnings.map((w, i) => serverNotice(w, r.warningCodes?.[i])),
  };
}
