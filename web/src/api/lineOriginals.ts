import type { Http } from './http/client';
import type {
  LineOriginal,
  LineOriginalSettings,
  LineOriginalSettingsChange,
  LineOriginalStatus,
  LinePhoto,
  LinePhotoPage,
} from './generated';

export type { LineOriginal, LineOriginalSettings, LineOriginalStatus, LinePhoto, LinePhotoPage };

/**
 * 라인 사진의 원본 보관. 재검·불합격 사진은 사람이 다시 볼 수 있게, 합격 사진은 짧은 기간 동안
 * 되짚어 볼 수 있게 받은 그대로 보관한다 (서버 계약: backend/api/v2/line_originals.py).
 */
export function lineOriginalsService(http: Http) {
  const project = (id: string) => '/projects/' + encodeURIComponent(id);
  return {
    status: (id: string) => http.get<LineOriginalStatus>(project(id) + '/line-originals'),
    /** 관리자. 다른 곳에서 먼저 바꿨으면 ApiError('retention_changed') */
    save: (id: string, settings: LineOriginalSettingsChange) =>
      http.json<LineOriginalSettings>(project(id) + '/line-originals/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(settings),
      }),
    /** 이 판정의 사진을 볼 수 있는지, 볼 수 없으면 그 이유 */
    original: (id: string, decisionId: string) =>
      http.get<LineOriginal>(project(id) + '/line-originals/' + encodeURIComponent(decisionId)),
    photoUrl: (id: string, decisionId: string) =>
      http.url(project(id) + '/line-decisions/' + encodeURIComponent(decisionId) + '/photo'),
    /** 사람이 합격·불합격으로 확정한 라인 사진, 최근 판정부터 */
    decided: (id: string, after?: string) =>
      http.get<LinePhotoPage>(
        project(id) +
          '/field/line-photos?limit=20' +
          (after ? '&after=' + encodeURIComponent(after) : ''),
      ),
  };
}

/** 빠진 값을 서버의 기본값으로 채운다. 비교와 `expected`에는 모든 칸이 필요하다. */
export function fullSettings(s: LineOriginalSettings) {
  return {
    days: s.days,
    gigabytes: s.gigabytes ?? null,
    passes: s.passes ?? true,
    passDays: s.passDays ?? 7,
    passGigabytes: s.passGigabytes ?? null,
  };
}

export type LineOriginalsApi = ReturnType<typeof lineOriginalsService>;
