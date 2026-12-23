import type { Decision } from '../line';
import {
  fullSettings,
  type LineOriginalSettings,
  type LineOriginalsApi,
  type LineOriginalStatus,
} from '../lineOriginals';
import { ApiError } from '../types';

const GIB = 1024 ** 3;
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

export interface FakeLineOriginalsDeps {
  /**
   * 주소의 `line-photos=` 장면 (합성 값).
   *   (없음)   여유 있음        near · filling · full · disk-low   그 단계의 경고
   *   unknown  기다리는 사진 수를 확인하지 못함      empty   받은 라인 사진이 없음
   *   damaged  읽을 수 없는 판정 기록이 있어 정리를 멈춤
   *   unread   판정 기록을 읽지 못해 정리하지 않음   check   없는 파일, 보류한 사진, 알 수 없는 파일이 있음
   */
  scene: string;
  speedUp: number;
  isAdmin: () => boolean;
  photoUrls: (projectId: string) => string[];
  reservations: (projectId: string) => Map<string, 'training' | 'holdout'>;
}

const MISSED = {
  reason: 'limit_reached',
  message: '라인 사진 보관 한도에 도달해 원본을 보관하지 못했습니다.',
};
const UNNUMBERED =
  '부품 번호 없이 받은 사진이라 고정 평가에 넣을 수 없습니다. 학습에 쓰는 다른 사진이 같은 부품인지 확인할 수 없기 때문입니다. 이름표 후보로는 보낼 수 있습니다.';
const DAMAGED =
  '결정 기록 1건을 읽을 수 없어 어느 사진이 필요한지 확인할 수 없습니다. 기간이 지나거나 공간이 부족해도 이 프로젝트의 라인 사진은 삭제하지 않습니다. 결정 번호: line-photo-0. 서비스를 다시 시작하십시오. 그 뒤의 정리에서도 이 안내가 남으면 손상되기 전의 백업에서 이 기록을 복원하십시오.';
const EXPIRED = '보관 기간이 지나 원본을 삭제했습니다.';

/** 확정한 라인 사진 세 장: 불합격, 합격, 그리고 원본이 이미 삭제된 불합격 */
function decided(projectId: string): Decision[] {
  return (['불합격', '합격', '불합격'] as const).map((verdict, i) => ({
    decisionId: `line-photo-${i}`,
    time: `2026-12-2${2 - i}T01:00:00+00:00`,
    project: projectId,
    source: 'api',
    name: `line_${String(i + 1).padStart(3, '0')}.png`,
    verdict,
    reasons: ['low_confidence'],
    // 합격 사진은 부품 번호 없이 받았다.
    partId: verdict === '합격' ? null : `P-${i + 1}`,
    photoHash: String(i + 1).repeat(64),
    modelId: 'model1',
    overrideHistory: [
      {
        previous: null,
        decision: verdict === '합격' ? 'OK' : 'NG',
        actor: 'inspector',
        at: `2026-12-2${2 - i}T02:00:00+00:00`,
        revision: 1,
      },
    ],
  })) as unknown as Decision[];
}

export function createFakeLineOriginals(deps: FakeLineOriginalsDeps): LineOriginalsApi {
  const saved = new Map<string, LineOriginalSettings>();
  const settings = (id: string) => fullSettings(saved.get(id) ?? { days: 30, gigabytes: null });
  const { scene } = deps;
  const status = (id: string): LineOriginalStatus => {
    const current = settings(id);
    const limit = (current.gigabytes ?? 40) * GIB;
    const passLimit = current.passes
      ? Math.min(limit, (current.passGigabytes ?? (limit * 0.75) / GIB) * GIB)
      : 0;
    // 보관을 끈 직후에는 다음 정리까지 파일이 남아 있다.
    const passUsed =
      scene === 'empty' || scene === 'full'
        ? 0
        : current.passes
          ? Math.round(passLimit * 0.98)
          : 120 * 1024 ** 2;
    const base = {
      settings: current,
      limitBytes: limit,
      passes: {
        limitBytes: passLimit,
        usedBytes: passUsed,
        photos: Math.round(passUsed / (3 * 1024 ** 2)),
        oldestAt: passUsed ? Date.UTC(2026, 11, 20, 4) / 1000 : null,
        recentWanted: scene === 'empty' ? 0 : 10368,
        recentNotKept: scene === 'full' ? [{ ...MISSED, count: 10368 }] : [],
        recentRemovedForSpace: passUsed ? 9100 : 0,
      },
      recentWanted: 0,
      recentNotKept: [],
      recentRemovedForSpace: 0,
      missingPhotos: scene === 'check' ? 3 : 0,
      undecidedSoon:
        scene === 'unknown'
          ? null
          : { days: 7, rejected: scene === 'empty' ? 0 : 42, unscored: scene === 'empty' ? 0 : 3 },
      undecidedRemoved:
        scene === 'near'
          ? [{ kind: 'rejected' as const, cause: 'space' as const, count: 210 }]
          : [],
      check: {
        at: Date.UTC(2026, 11, 22, 3) / 1000,
        ledgerRead: scene !== 'unread' && scene !== 'damaged',
        off:
          scene === 'damaged'
            ? { project: id, records: 1, decisions: ['line-photo-0'], message: DAMAGED }
            : null,
        heldPhotos: scene === 'check' ? 2 : 0,
        unknownPhotos: scene === 'check' ? 5 : 0,
        unknownBytes: scene === 'check' ? 15 * 1024 ** 2 : 0,
      },
    };
    if (scene === 'empty')
      return {
        ...base,
        usedBytes: 0,
        photos: 0,
        oldestAt: null,
        waitingPhotos: 0,
        waitingBytes: 0,
        level: 'ok',
      };
    const share =
      scene === 'near' ? 0.86 : scene === 'filling' ? 0.93 : scene === 'full' ? 1 : 0.18;
    const waiting = scene === 'full' ? 1 : scene === 'filling' ? 0.84 : 0.02;
    const photos = Math.round((limit * share) / (3 * 1024 ** 2));
    return {
      ...base,
      usedBytes: Math.round(limit * share),
      photos,
      oldestAt: Date.UTC(2026, 11, 2) / 1000,
      waitingPhotos: scene === 'unknown' ? null : Math.round((limit * waiting) / (3 * 1024 ** 2)),
      waitingBytes: scene === 'unknown' ? null : Math.round(limit * waiting),
      level:
        scene === 'near' || scene === 'filling' || scene === 'full'
          ? scene
          : scene === 'disk-low'
            ? 'disk_low'
            : 'ok',
      recentWanted: 1152,
      recentNotKept: scene === 'full' ? [{ ...MISSED, count: 37 }] : [],
      recentRemovedForSpace: scene === 'near' ? 210 : 0,
    };
  };
  const photo = (id: string, decisionId: string) => {
    const urls = deps.photoUrls(id);
    const n = [...decisionId].reduce((sum, c) => sum + c.charCodeAt(0), 0);
    return urls[n % Math.max(1, urls.length)] ?? '';
  };
  return {
    async status(id) {
      await sleep(60 / deps.speedUp);
      return status(id);
    },
    async save(id, { expected, ...change }) {
      await sleep(80 / deps.speedUp);
      if (!deps.isAdmin()) throw new ApiError('forbidden', '관리자만 할 수 있는 작업입니다.');
      const current = settings(id);
      if (expected && JSON.stringify(fullSettings(expected)) !== JSON.stringify(current))
        throw new ApiError(
          'retention_changed',
          '다른 곳에서 라인 사진 보관 설정을 바꿨습니다. 저장된 설정을 다시 확인하십시오.',
        );
      const next = fullSettings(change);
      saved.set(id, next);
      return next;
    },
    async original(_id, decisionId) {
      await sleep(40 / deps.speedUp);
      return decisionId === 'line-photo-2'
        ? { state: 'removed', reason: 'expired', message: EXPIRED }
        : { state: 'kept', reason: null, message: null };
    },
    photoUrl: photo,
    async decided(id) {
      await sleep(60 / deps.speedUp);
      const reserved = deps.reservations(id);
      const items = scene === 'empty' ? [] : decided(id);
      return {
        nextCursor: null,
        items: items.map((decision, i) => ({
          decision: {
            ...decision,
            reservedTraining: reserved.get(decision.decisionId) === 'training',
            reservedHoldout: reserved.get(decision.decisionId) === 'holdout',
          },
          originalAvailable: i !== 2,
          originalReason: i === 2 ? EXPIRED : null,
          holdoutReason: decision.partId ? null : UNNUMBERED,
        })) as unknown as Awaited<ReturnType<LineOriginalsApi['decided']>>['items'],
      };
    },
  };
}
