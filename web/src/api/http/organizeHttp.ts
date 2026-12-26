import type { OrganizeApi, PhotoMatch } from '../organize';
import type {
  AssignablePeople,
  DataSnapshot,
  DataSnapshotList,
  PhotoFilter,
  PhotoSearchBody,
  PhotoSearchPage,
} from '../generated';
import { ApiError, type Photo } from '../types';
import { UNLABELED } from '../../domain/dataset';
import type { Http } from './client';
import { labelNameOf, photoFromServer } from './mapping';
import type { ServerPhoto } from './serverTypes';

const base = (projectId: string) => `/projects/${encodeURIComponent(projectId)}`;
/** 칸 방식에서 맞는 사진을 이어 받는 한 쪽의 크기 (서버 최대) */
const PAGE = 500;

function photoOf(raw: Record<string, unknown>): Photo {
  const p = raw as unknown as ServerPhoto;
  return photoFromServer(p, p.thumbnailUrl);
}

/** 파일 이름: Content-Disposition의 filename*를 먼저 읽는다 */
function filenameOf(headers: Headers, fallback: string): string {
  const value = headers.get('content-disposition') ?? '';
  const star = /filename\*=UTF-8''([^;]+)/i.exec(value);
  if (star?.[1]) {
    try {
      return decodeURIComponent(star[1]);
    } catch {
      /* 그대로 둔다 */
    }
  }
  return /filename="([^"]+)"/i.exec(value)?.[1] ?? fallback;
}

/** 화면의 칸 열쇠 → 서버의 칸 (이름표 이름, 양품 기준은 good·defect, 이름표 없음은 '') */
const serverBin = (bin: string) => (bin === UNLABELED ? '' : labelNameOf(bin));

export function createHttpOrganize(http: Http): OrganizeApi {
  const post = (projectId: string, body: PhotoSearchBody, signal?: AbortSignal) =>
    http.json<PhotoSearchPage>(`${base(projectId)}/photo-search`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...body, order: 'name' }),
      ...(signal ? { signal } : {}),
    });
  return {
    facets: (projectId) => http.get(`${base(projectId)}/photo-facets`),

    async search(projectId, filter, { withPhotos, signal }) {
      const send = (cursor: string | null, first: boolean) =>
        http.json<PhotoSearchPage>(`${base(projectId)}/photo-search`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            filter,
            cursor,
            limit: withPhotos ? PAGE : 0,
            order: 'name',
            withIds: first,
          }),
          ...(signal ? { signal } : {}),
        });
      const first = await send(null, true);
      const ids = first.ids ?? [];
      const labelOf: PhotoMatch['labelOf'] = {};
      ids.forEach((id, i) => (labelOf[id] = first.labels?.[i] ?? null));
      const photos: Record<string, Photo> = {};
      let page: PhotoSearchPage = first;
      for (;;) {
        for (const item of page.items) {
          const photo = photoOf(item);
          photos[photo.id] = photo;
        }
        if (!withPhotos || !page.nextCursor) break;
        page = await send(page.nextCursor, false);
      }
      return {
        total: first.total,
        matched: first.matched,
        ...(first.selectionRevision ? { selectionRevision: first.selectionRevision } : {}),
        ids,
        labelOf,
        photos,
      };
    },

    async countBins(projectId, filter: PhotoFilter) {
      const page = await post(projectId, { filter, limit: 0, bins: true });
      return {
        total: page.total,
        matched: page.matched,
        ...(page.selectionRevision ? { selectionRevision: page.selectionRevision } : {}),
        bins: page.binCounts ?? {},
      };
    },

    async binPhotos(projectId, filter, bin, count) {
      const out: Photo[] = [];
      let cursor: string | null = null;
      do {
        const limit = Math.max(1, Math.min(PAGE, count - out.length));
        const page: PhotoSearchPage = await post(projectId, {
          filter,
          bin: serverBin(bin),
          cursor,
          limit,
        });
        out.push(...page.items.map(photoOf));
        cursor = page.nextCursor;
      } while (cursor && out.length < count);
      return out;
    },

    async binIds(projectId, filter, bin) {
      return (
        (await post(projectId, { filter, bin: serverBin(bin), limit: 0, withIds: true })).ids ?? []
      );
    },

    summary: (projectId, selection) =>
      http.post(`${base(projectId)}/photo-organize/summary`, { selection }),

    applyInfo: (projectId, change) => http.post(`${base(projectId)}/photo-organize/apply`, change),

    importInfoCsv(projectId, file, apply) {
      const form = new FormData();
      form.append('file', file, file.name);
      return http.postForm(`${base(projectId)}/photo-organize/csv?apply=${apply}`, form);
    },

    async listSnapshots(projectId) {
      return (await http.get<DataSnapshotList>(`${base(projectId)}/snapshots`)).items;
    },

    snapshot: (projectId, id) =>
      http.get<DataSnapshot>(`${base(projectId)}/snapshots/${encodeURIComponent(id)}`),

    createSnapshot: (projectId, body) => http.post(`${base(projectId)}/snapshots`, body),

    deleteSnapshot: (projectId, id) =>
      http.deleteEmpty(`${base(projectId)}/snapshots/${encodeURIComponent(id)}`),

    async exportSnapshot(projectId, id) {
      const { blob, headers } = await http.blobWithHeaders(
        `${base(projectId)}/snapshots/${encodeURIComponent(id)}/export`,
      );
      return { blob, filename: filenameOf(headers, 'snapshot.csv') };
    },

    async people(projectId) {
      try {
        return (await http.get<AssignablePeople>(`${base(projectId)}/photo-organize/people`))
          .people;
      } catch (e) {
        // 단일 사용자 설치에는 맡길 사람이 없다
        if (e instanceof ApiError && e.code === 'team_required') return null;
        throw e;
      }
    },

    assign: (projectId, selection, person, prepareUndo = false) =>
      http.post(
        `${base(projectId)}/photo-organize/assign${prepareUndo ? '?prepareUndo=true' : ''}`,
        { selection, person },
      ),
    undoAssignment: (projectId, undoRevision) =>
      http.post(`${base(projectId)}/photo-organize/assign`, { undoRevision }),

    exclude: (projectId, selection) => http.post(`${base(projectId)}/photos/exclude`, selection),

    restore: (projectId, ids) => http.post(`${base(projectId)}/photos/restore`, { ids }),

    listExcluded: (projectId, cursor) =>
      http.get(
        `${base(projectId)}/photos/excluded?limit=60${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ''}`,
      ),

    purgeExcluded: (projectId, ids) =>
      http.post(`${base(projectId)}/photos/excluded/delete`, { ids }),
  };
}
