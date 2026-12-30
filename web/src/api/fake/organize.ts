import { searchText } from '../../domain/searchText';
import type {
  DataSnapshot,
  OrganizeApi,
  PhotoFacets,
  PhotoFilter,
  PhotoInfoCsvResult,
  PhotoAssigned,
  PhotoMatch,
  PhotoSelection,
} from '../organize';
import { ApiError, type Dataset, type Photo } from '../types';
import type { Assignable, ExcludedPhoto } from '../generated';
import { organize as M } from '../../messages.organize';
import { putPhotos, takePhotos, type ExcludedRecord } from './exclusion';
import { UNLABELED as UNLABELED_BIN } from '../../domain/dataset';

/**
 * 가짜 어댑터의 자료 정리. 서버(backend/api/v2/photo_tags.py)와 같은 규칙을 메모리에서 흉내 낸다.
 * 예시 사진에는 촬영 장비가 남긴 것처럼 카메라와 촬영 일시가 있고, LOT과 태그는 비어 있다 (사용자가 지정한다).
 */

interface Info {
  lot: string | null;
  camera: string | null;
  taken: string | null;
}

interface SnapshotRow {
  id: string;
  file: string;
  label: string | null;
  annotation: string;
  info: string;
}

interface Store {
  tags: Map<string, string[]>;
  info: Map<string, Info>;
  snapshots: { view: DataSnapshot; rows: SnapshotRow[] }[];
  seeded: Set<string>;
  /** 사진 → 맡은 사람(계정 이름) */
  assigned: Map<string, string>;
  undo: Map<string, { previous: PhotoAssigned['previous']; assigned: string | null }>;
  /** 사진 → 들어온 시각(초). 가짜 사진에는 없으므로 처음 본 순서로 하루씩 앞선 날을 준다. */
  added: Map<string, number>;
  excluded: Map<string, ExcludedRecord>;
}

const fold = (s: string) => s.toLocaleLowerCase('ko-KR');
const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));
const TAG_RULE = /[,;|\p{Cc}]/u;

function cleanTag(raw: string): [string, string] {
  const tag = raw.split(/\s+/).filter(Boolean).join(' ');
  if (!tag || tag.length > 40 || TAG_RULE.test(tag))
    throw new ApiError('invalid_tag', M.info.tagInvalid);
  return [tag, fold(tag)];
}

function parseTaken(raw: string): string | null {
  const m = /^(\d{4})[-/.:](\d{2})[-/.:](\d{2})(?:[ T](\d{2}):(\d{2})(?::(\d{2}))?)?$/.exec(
    raw.trim(),
  );
  if (!m) return null;
  const value = `${m[1]}-${m[2]}-${m[3]}T${m[4] ?? '00'}:${m[5] ?? '00'}:${m[6] ?? '00'}`;
  // 없는 날짜(13월, 2월 30일)와 시각은 서버처럼 거절한다
  const d = new Date(`${value}Z`);
  return Number.isNaN(d.getTime()) || d.toISOString().slice(0, 19) !== value ? null : value;
}

type LabelState = NonNullable<PhotoFilter['labelState']>;

/** 이 데이터에서 고를 수 있는 이름표 상태 (서버의 photo_tags.label_state와 같은 구분) */
function statesOf(ds: Dataset): LabelState[] {
  return ds.kind === 'classification'
    ? ['unlabeled', 'labeled']
    : ['unreviewed', 'reviewed', 'marked', 'empty'];
}

/** 사진 한 장이 해당하는 이름표 상태들 */
function labelStateOf(ds: Dataset, id: string, label: string | null): LabelState[] {
  if (ds.kind === 'classification') return [label ? 'labeled' : 'unlabeled'];
  const reviewed = ds.kind === 'detection' ? ds.annotations[id]?.reviewed : ds.masks[id]?.reviewed;
  if (!reviewed) return ['unreviewed'];
  const marked =
    ds.kind === 'detection'
      ? (ds.annotations[id]?.boxes.length ?? 0) > 0
      : (ds.masks[id]?.classes.length ?? 0) > 0;
  return ['reviewed', marked ? 'marked' : 'empty'];
}

export function createFakeOrganize(
  datasetOf: (projectId: string) => Dataset,
  options: {
    actor?: string;
    speedUp?: number;
    /** 맡길 수 있는 사람 (팀 장면). 없으면 단일 사용자 설치처럼 null */
    people?: Assignable[];
    /** 사진 제외·되돌리기가 데이터를 바꾼다 */
    setDataset?: (projectId: string, dataset: Dataset) => void;
  } = {},
): OrganizeApi {
  const stores = new Map<string, Store>();
  let assignment = 0;
  const forgetAssignments = (store: Store, ids: string[]) => {
    const changed = new Set(ids);
    for (const [revision, batch] of store.undo) {
      if (batch.previous.some((g) => g.ids.some((id) => changed.has(id))))
        store.undo.delete(revision);
    }
  };
  const delay = () => sleep(Math.max(0, 120 / (options.speedUp ?? 1)));

  /** 사진 목록 순서와 사진마다의 이름표 (칸 방식은 이름표 id, 그 밖은 null) */
  function catalogue(
    projectId: string,
  ): { photo: Photo; label: string | null; annotation: string }[] {
    const ds = datasetOf(projectId);
    if (ds.kind === 'classification') {
      const labelOf = new Map<string, string>();
      for (const l of ds.labels) for (const id of l.photoIds) labelOf.set(id, l.id);
      return Object.values(ds.photos).map((photo) => {
        const label = labelOf.get(photo.id) ?? null;
        return { photo, label, annotation: JSON.stringify([label]) };
      });
    }
    return ds.photos.map((photo) => ({
      photo,
      label: null,
      annotation: JSON.stringify(
        (ds.kind === 'detection' ? ds.annotations[photo.id] : ds.masks[photo.id]) ?? null,
      ),
    }));
  }

  function storeOf(projectId: string): Store {
    let s = stores.get(projectId);
    if (!s) {
      s = {
        tags: new Map(),
        info: new Map(),
        snapshots: [],
        seeded: new Set(),
        assigned: new Map(),
        undo: new Map(),
        added: new Map(),
        excluded: new Map(),
      };
      stores.set(projectId, s);
    }
    // 새로 들어온 예시 사진에는 촬영 장비가 남긴 정보처럼 카메라와 촬영 일시를 둔다.
    const all = catalogue(projectId);
    all.forEach(({ photo }, i) => {
      if (s.seeded.has(photo.id)) return;
      s.seeded.add(photo.id);
      // 처음 본 사진은 오늘에서 (전체 수 − 순서)일 앞에 들어온 것으로 둔다: 가져온 날짜 조건을 걸 수 있게
      s.added.set(photo.id, Math.floor(Date.now() / 1000) - (all.length - i) * 86_400);
      const day = String(1 + (i % 6)).padStart(2, '0');
      const hour = String(8 + (i % 9)).padStart(2, '0');
      s.info.set(photo.id, {
        lot: null,
        camera: `시험 카메라 ${1 + (i % 2)}`,
        taken: `2026-11-${day}T${hour}:15:00`,
      });
    });
    return s;
  }

  const infoOf = (s: Store, id: string): Info =>
    s.info.get(id) ?? { lot: null, camera: null, taken: null };
  const tagsOf = (s: Store, id: string) => s.tags.get(id) ?? [];
  const infoKey = (s: Store, id: string) =>
    JSON.stringify([[...tagsOf(s, id)].sort(), infoOf(s, id)]);

  function matches(projectId: string, f: PhotoFilter) {
    const s = storeOf(projectId);
    const snapshot = f.snapshot ? s.snapshots.find((x) => x.view.id === f.snapshot) : undefined;
    if (f.snapshot && !snapshot) throw new ApiError('not_found', '저장한 시점을 찾을 수 없습니다.');
    if (f.batch) throw new ApiError('not_found', '가져온 묶음을 찾을 수 없습니다.');
    const then = new Map(snapshot?.rows.map((r) => [r.id, r]));
    const wantTags = (f.tags ?? []).map((t) => cleanTag(t)[1]);
    const low = f.takenFrom ?? '0000';
    const high = f.takenTo ? `${f.takenTo}T99` : '9999';
    const ds = datasetOf(projectId);
    if (f.labelState && !statesOf(ds).includes(f.labelState))
      throw new ApiError('invalid_filter', '이 검사 유형에서 고를 수 없는 이름표 상태입니다.');
    return catalogue(projectId).filter(({ photo, annotation, label }) => {
      const info = infoOf(s, photo.id);
      const tags = tagsOf(s, photo.id).map(fold);
      if (f.q?.trim() && !searchText(photo.file).includes(searchText(f.q.trim()))) return false;
      if (wantTags.some((t) => !tags.includes(t))) return false;
      if (f.untagged && tags.length) return false;
      if (f.lot && fold(info.lot ?? '') !== fold(f.lot.trim())) return false;
      if (f.camera && fold(info.camera ?? '') !== fold(f.camera.trim())) return false;
      if ((f.takenFrom || f.takenTo) && !(info.taken && info.taken >= low && info.taken < high))
        return false;
      if (f.missing && info[f.missing] !== null) return false;
      if (f.labelState && !labelStateOf(ds, photo.id, label).includes(f.labelState)) return false;
      const added = s.added.get(photo.id) ?? 0;
      if (f.addedFrom != null && added < f.addedFrom) return false;
      if (f.addedTo != null && added >= f.addedTo) return false;
      if (f.reviewer && f.reviewer !== options.actor) return false;
      if (f.checker) return false;
      if (f.assignee && s.assigned.get(photo.id) !== f.assignee) return false;
      if (f.leftOut) return false; // 예시 자료에는 학습 사진과 겹치는 시험 사진이 없다
      if (f.unassigned && s.assigned.has(photo.id)) return false;
      if (snapshot) {
        const row = then.get(photo.id);
        if (f.snapshotScope === 'added') return !row;
        if (f.snapshotScope === 'changed') return Boolean(row && row.annotation !== annotation);
        if (f.snapshotScope === 'infoChanged')
          return Boolean(row && row.annotation === annotation && row.info !== infoKey(s, photo.id));
        return Boolean(row);
      }
      return true;
    });
  }

  const revision = (ids: string[]) => JSON.stringify([...ids].sort());

  function chosen(projectId: string, selection: PhotoSelection): string[] {
    if ((selection.ids == null) === (selection.filter == null))
      throw new ApiError('invalid_selection', '사진 목록과 조건 중 하나만 보내십시오.');
    if (selection.ids) {
      const known = new Set(catalogue(projectId).map((c) => c.photo.id));
      return [...new Set(selection.ids)].filter((id) => known.has(id));
    }
    const ids = matches(projectId, selection.filter ?? {}).map((c) => c.photo.id);
    if (selection.selectionRevision && selection.selectionRevision !== revision(ids))
      throw new ApiError('selection_changed', M.bar.selectionChanged);
    return ids;
  }

  function counts(values: (string | null)[]) {
    const out = new Map<string, { value: string; count: number }>();
    for (const v of values) {
      if (v === null) continue;
      const k = fold(v);
      const row = out.get(k) ?? { value: v, count: 0 };
      row.count += 1;
      out.set(k, row);
    }
    return [...out.values()].sort((a, b) => b.count - a.count || a.value.localeCompare(b.value));
  }

  function summaryOf(projectId: string, sid: string) {
    const s = storeOf(projectId);
    const snap = s.snapshots.find((x) => x.view.id === sid);
    if (!snap) throw new ApiError('not_found', '저장한 시점을 찾을 수 없습니다.');
    const now = new Map(catalogue(projectId).map((c) => [c.photo.id, c]));
    let removed = 0;
    let changed = 0;
    let infoChanged = 0;
    let unchanged = 0;
    for (const row of snap.rows) {
      const c = now.get(row.id);
      if (!c) removed += 1;
      else if (c.annotation !== row.annotation) changed += 1;
      else if (infoKey(s, row.id) !== row.info) infoChanged += 1;
      else unchanged += 1;
    }
    const kept = new Set(snap.rows.map((r) => r.id));
    const added = [...now.keys()].filter((id) => !kept.has(id)).length;
    return { snap, diff: { added, removed, changed, infoChanged, unchanged } };
  }

  return {
    async facets(projectId): Promise<PhotoFacets> {
      await delay();
      const s = storeOf(projectId);
      const all = catalogue(projectId);
      const ds = datasetOf(projectId);
      const infos = all.map((c) => infoOf(s, c.photo.id));
      const taken = infos
        .map((i) => i.taken)
        .filter((t): t is string => Boolean(t))
        .sort();
      return {
        total: all.length,
        tags: counts(all.flatMap((c) => tagsOf(s, c.photo.id))),
        untagged: all.filter((c) => !tagsOf(s, c.photo.id).length).length,
        lots: counts(infos.map((i) => i.lot)),
        cameras: counts(infos.map((i) => i.camera)),
        missing: {
          lot: infos.filter((i) => !i.lot).length,
          camera: infos.filter((i) => !i.camera).length,
          taken: infos.filter((i) => !i.taken).length,
        },
        taken: { first: taken[0] ?? null, last: taken.at(-1) ?? null },
        batches: [],
        snapshots: s.snapshots.map((x) => ({
          id: x.view.id,
          name: x.view.name,
          created: x.view.created,
        })),
        labelStates: Object.fromEntries(
          statesOf(ds).map((k) => [
            k,
            all.filter((c) => labelStateOf(ds, c.photo.id, c.label).includes(k)).length,
          ]),
        ),
        added: all.length
          ? {
              first: Math.min(...all.map((c) => s.added.get(c.photo.id) ?? Infinity)),
              last: Math.max(...all.map((c) => s.added.get(c.photo.id) ?? 0)),
            }
          : { first: null, last: null },
        reviewers: [],
        checkers: [],
        assignees: counts(all.map((c) => s.assigned.get(c.photo.id) ?? null)).map((v) => ({
          value: v.value,
          name: options.people?.find((p) => p.value === v.value)?.name ?? v.value,
          count: v.count,
        })),
        unassigned: all.filter((c) => !s.assigned.has(c.photo.id)).length,
      };
    },

    async search(projectId, filter, { withPhotos }): Promise<PhotoMatch> {
      await delay();
      const found = matches(projectId, filter);
      const ds = datasetOf(projectId);
      const photos: Record<string, Photo> = {};
      if (withPhotos) for (const c of found) photos[c.photo.id] = c.photo;
      return {
        total: ds.kind === 'classification' ? Object.keys(ds.photos).length : ds.photos.length,
        matched: found.length,
        selectionRevision: revision(found.map((c) => c.photo.id)),
        ids: found.map((c) => c.photo.id),
        labelOf: Object.fromEntries(found.map((c) => [c.photo.id, c.label])),
        photos,
      };
    },

    async countBins(projectId, filter) {
      await delay();
      const found = matches(projectId, filter);
      const ds = datasetOf(projectId);
      const bins: Record<string, number> = {};
      for (const c of found) bins[c.label ?? ''] = (bins[c.label ?? ''] ?? 0) + 1;
      return {
        total: ds.kind === 'classification' ? Object.keys(ds.photos).length : ds.photos.length,
        matched: found.length,
        selectionRevision: revision(found.map((c) => c.photo.id)),
        bins,
      };
    },

    async binPhotos(projectId, filter, bin, count) {
      await delay();
      return matches(projectId, filter)
        .filter((c) => (c.label ?? UNLABELED_BIN) === bin)
        .slice(0, count)
        .map((c) => c.photo);
    },

    async binIds(projectId, filter, bin) {
      await delay();
      return matches(projectId, filter)
        .filter((c) => (c.label ?? UNLABELED_BIN) === bin)
        .map((c) => c.photo.id);
    },

    async summary(projectId, selection, proposed = {}) {
      await delay();
      const s = storeOf(projectId);
      const ids = chosen(projectId, selection);
      const infos = ids.map((id) => infoOf(s, id));
      const taken = infos
        .map((i) => i.taken)
        .filter((t): t is string => Boolean(t))
        .sort();
      return {
        photos: ids.length,
        selectionRevision: revision(ids),
        assignmentCounts: Object.fromEntries(
          counts(ids.map((id) => s.assigned.get(id) ?? null)).map((c) => [c.value, c.count]),
        ),
        infoRevisions: Object.fromEntries(
          (['lot', 'camera', 'taken'] as const).map((k) => [
            k,
            JSON.stringify(infos.map((i) => i[k])),
          ]),
        ),
        overwritten: infos.filter((i) =>
          (['lot', 'camera', 'taken'] as const).some(
            (k) => k in proposed && i[k] && i[k] !== proposed[k],
          ),
        ).length,
        tags: counts(ids.flatMap((id) => tagsOf(s, id))),
        lots: counts(infos.map((i) => i.lot)),
        cameras: counts(infos.map((i) => i.camera)),
        taken: { first: taken[0] ?? null, last: taken.at(-1) ?? null },
        missing: {
          lot: infos.filter((i) => !i.lot).length,
          camera: infos.filter((i) => !i.camera).length,
          taken: infos.filter((i) => !i.taken).length,
        },
      };
    },

    async applyInfo(projectId, change) {
      await delay();
      const s = storeOf(projectId);
      const adding = (change.addTags ?? []).map(cleanTag);
      const removing = (change.removeTags ?? []).map((t) => cleanTag(t)[1]);
      const fields = (['lot', 'camera', 'taken'] as const).map((k) => [k, change[k]] as const);
      const values: Partial<Info> = {};
      for (const [k, c] of fields) {
        if (c?.mode !== 'set') continue;
        const raw = (c.value ?? '').trim();
        const value = k === 'taken' ? parseTaken(raw) : raw.split(/\s+/).join(' ') || null;
        if (!value) throw new ApiError('invalid_photo_info', M.info.valueMissing(M.info.field[k]));
        values[k] = value;
      }
      if (
        !adding.length &&
        !removing.length &&
        fields.every(([, c]) => (c?.mode ?? 'keep') === 'keep')
      )
        throw new ApiError('nothing_to_change', M.info.nothing);
      const ids = chosen(projectId, change.selection);
      if (!ids.length) throw new ApiError('no_photos', M.bar.noMatch);
      if (
        change.expectedInfo &&
        fields.some(
          ([k, c]) =>
            c &&
            c.mode !== 'keep' &&
            change.expectedInfo?.[k] !== JSON.stringify(ids.map((id) => infoOf(s, id)[k])),
        )
      )
        throw new ApiError(
          'photo_info_changed',
          '촬영 정보가 바뀌었습니다. 현재 값을 다시 확인하십시오.',
        );
      for (const id of ids) {
        const next = tagsOf(s, id).filter((t) => !removing.includes(fold(t)));
        for (const [tag, folded] of adding)
          if (!next.some((t) => fold(t) === folded)) next.push(tag);
        if (next.length > 50)
          throw new ApiError('too_many_tags', '사진 한 장에는 태그를 50개까지 붙일 수 있습니다.');
      }
      for (const id of ids) {
        const next = tagsOf(s, id).filter((t) => !removing.includes(fold(t)));
        for (const [tag, folded] of adding)
          if (!next.some((t) => fold(t) === folded)) next.push(tag);
        s.tags.set(id, next);
        const info = { ...infoOf(s, id) };
        for (const [k, c] of fields) {
          if (c?.mode === 'set') info[k] = values[k] ?? null;
          else if (c?.mode === 'clear') info[k] = null;
        }
        s.info.set(id, info);
      }
      return { photos: ids.length };
    },

    async importInfoCsv(projectId, file, apply, previewToken): Promise<PhotoInfoCsvResult> {
      await delay();
      const s = storeOf(projectId);
      const text = (await file.text()).replace(/^\uFEFF/, '');
      const lines = text.split(/\r?\n/);
      const sep = (lines[0] ?? '').includes(';') && !(lines[0] ?? '').includes(',') ? ';' : ',';
      const aliases: Record<string, string[]> = {
        file: ['파일', '파일이름', '파일명', '사진', 'file', 'filename', 'name'],
        lot: ['lot', 'lot번호', '로트'],
        camera: ['카메라', 'camera'],
        taken: ['촬영일', '촬영일시', 'taken', 'date'],
        tags: ['태그', 'tags', 'tag'],
      };
      const header = (lines[0] ?? '').split(sep).map((h) => fold(h.replace(/[\s_\-.]/g, '')));
      const columns: Record<string, number> = {};
      header.forEach((h, i) => {
        const key = Object.keys(aliases).find((k) => aliases[k]?.includes(h));
        if (key && !(key in columns)) columns[key] = i;
      });
      if (!('file' in columns) || Object.keys(columns).length < 2)
        throw new ApiError(
          'csv_header',
          "첫 줄에 '파일' 열과 LOT, 카메라, 촬영일, 태그 중 하나 이상의 열을 적으십시오.",
        );
      const byName = new Map<string, string[]>();
      for (const c of catalogue(projectId)) {
        const k = fold(c.photo.file);
        byName.set(k, [...(byName.get(k) ?? []), c.photo.id]);
      }
      const problems: PhotoInfoCsvResult['problems'] = [];
      const selected = new Map<string, Set<string>>();
      const planned: { id: string; cells: string[] }[] = [];
      let rows = 0;
      lines.slice(1).forEach((line, i) => {
        if (!line.trim()) return;
        rows += 1;
        const cells = line.split(sep);
        const name = (cells[columns.file as number] ?? '').trim().split(/[\\/]/).at(-1) ?? '';
        const ids = byName.get(fold(name)) ?? [];
        if (ids.length !== 1) {
          problems.push({ line: i + 2, name, reason: ids.length ? 'ambiguous' : 'not_found' });
          return;
        }
        const taken = columns.taken === undefined ? '' : (cells[columns.taken] ?? '').trim();
        if (taken && !parseTaken(taken)) {
          problems.push({ line: i + 2, name, reason: 'invalid_value' });
          return;
        }
        const id = ids[0]!;
        const combined = new Set(selected.get(id) ?? tagsOf(s, id).map(fold));
        if (columns.tags !== undefined) {
          for (const tag of (cells[columns.tags] ?? '').split(/[;|]/))
            if (tag.trim()) combined.add(cleanTag(tag)[1]);
        }
        if (combined.size > 50) {
          problems.push({ line: i + 2, name, reason: 'too_many_tags' });
          return;
        }
        selected.set(id, combined);
        planned.push({ id, cells });
      });
      const overwritten = new Set<string>();
      const before = planned.map(({ id, cells }) =>
        (['lot', 'camera', 'taken'] as const).map((k) => {
          const column = columns[k];
          const value = column === undefined ? '' : cells[column]?.trim();
          if (!value) return null;
          const old = infoOf(s, id)[k];
          if (old && old !== (k === 'taken' ? parseTaken(value) : value)) overwritten.add(id);
          return old;
        }),
      );
      const token = JSON.stringify([projectId, columns, planned, before, problems]);
      if (apply && previewToken !== token)
        throw new ApiError(
          'csv_preview_changed',
          '적용할 사진이나 값이 바뀌었습니다. 새 미리보기를 확인하십시오.',
        );
      if (apply)
        for (const { id, cells } of planned) {
          const cell = (k: string) =>
            columns[k] === undefined ? '' : (cells[columns[k]] ?? '').trim();
          const info = { ...infoOf(s, id) };
          if (cell('lot')) info.lot = cell('lot');
          if (cell('camera')) info.camera = cell('camera');
          if (cell('taken')) info.taken = parseTaken(cell('taken'));
          s.info.set(id, info);
          const tags = tagsOf(s, id);
          for (const raw of cell('tags')
            .split(/[;|]/)
            .filter((t) => t.trim())) {
            const [tag, folded] = cleanTag(raw);
            if (!tags.some((t) => fold(t) === folded)) tags.push(tag);
          }
          s.tags.set(id, tags);
        }
      return {
        applied: apply,
        rows,
        matched: planned.length,
        matchedPhotos: selected.size,
        previewToken: token,
        overwritten: overwritten.size,
        columns: Object.keys(columns).sort((a, b) => (columns[a] ?? 0) - (columns[b] ?? 0)),
        problems: problems.slice(0, 50),
        problemCount: problems.length,
      };
    },

    async listSnapshots(projectId) {
      await delay();
      return [...storeOf(projectId).snapshots].reverse().map((x) => ({ ...x.view, diff: null }));
    },

    async snapshot(projectId, id) {
      await delay();
      const { snap, diff } = summaryOf(projectId, id);
      return { ...snap.view, diff };
    },

    async createSnapshot(projectId, body) {
      await delay();
      const s = storeOf(projectId);
      const name = body.name.split(/\s+/).filter(Boolean).join(' ');
      if (!name) throw new ApiError('invalid_snapshot_name', '시점 이름을 입력하십시오.');
      if (s.snapshots.some((x) => fold(x.view.name) === fold(name)))
        throw new ApiError(
          'snapshot_name_taken',
          '같은 이름의 시점이 있습니다. 다른 이름을 입력하십시오.',
        );
      const all = catalogue(projectId);
      if (!all.length)
        throw new ApiError('no_photos', '사진이 없어 자료 시점을 저장할 수 없습니다.');
      const ds = datasetOf(projectId);
      const labels: Record<string, number> = Object.create(null);
      if (ds.kind === 'classification') {
        for (const l of ds.labels) if (l.photoIds.length) labels[l.name] = l.photoIds.length;
      } else {
        for (const p of ds.photos) {
          const mask = ds.kind === 'segmentation' ? ds.masks[p.id] : undefined;
          const classes =
            ds.kind === 'detection'
              ? (ds.annotations[p.id]?.boxes ?? []).map((b) => b.cls)
              : mask?.defectPixels
                ? Object.keys(mask.defectPixels)
                : (mask?.classes ?? []);
          for (const cls of new Set(classes)) labels[cls] = (labels[cls] ?? 0) + 1;
        }
      }
      const view: DataSnapshot = {
        id: `s_${crypto.randomUUID().replace(/-/g, '')}`,
        name,
        note: body.note?.trim() || null,
        created: Date.now() / 1000,
        author: options.actor ?? null,
        summary: {
          total: all.length,
          labels,
          splits: { train: 0, val: 0, test: 0, none: all.length },
          ...(ds.kind === 'classification'
            ? {}
            : {
                reviewed:
                  ds.kind === 'detection'
                    ? ds.photos.filter((p) => ds.annotations[p.id]?.reviewed).length
                    : ds.photos.filter((p) => ds.masks[p.id]?.reviewed).length,
              }),
          tagged: all.filter((c) => tagsOf(s, c.photo.id).length).length,
          withLot: all.filter((c) => infoOf(s, c.photo.id).lot).length,
        },
      };
      s.snapshots.push({
        view,
        rows: all.map((c) => ({
          id: c.photo.id,
          file: c.photo.file,
          label: c.label,
          annotation: c.annotation,
          info: infoKey(s, c.photo.id),
        })),
      });
      return {
        ...view,
        diff: { added: 0, removed: 0, changed: 0, infoChanged: 0, unchanged: all.length },
      };
    },

    async deleteSnapshot(projectId, id) {
      await delay();
      const s = storeOf(projectId);
      const at = s.snapshots.findIndex((x) => x.view.id === id);
      if (at < 0) throw new ApiError('not_found', '저장한 시점을 찾을 수 없습니다.');
      s.snapshots.splice(at, 1);
    },

    async exportSnapshot(projectId, id) {
      await delay();
      const { snap } = summaryOf(projectId, id);
      const s = storeOf(projectId);
      const now = new Map(catalogue(projectId).map((c) => [c.photo.id, c]));
      const quote = (v: string) => (/[",\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v);
      const lines = ['사진 번호,파일,이름표,지금과 비교'];
      for (const row of snap.rows) {
        const c = now.get(row.id);
        const state = !c
          ? '삭제됨'
          : c.annotation !== row.annotation
            ? '이름표 바뀜'
            : infoKey(s, row.id) !== row.info
              ? '태그·정보 바뀜'
              : '같음';
        lines.push([row.id, row.file, row.label ?? '', state].map(quote).join(','));
      }
      return {
        blob: new Blob(['\uFEFF' + lines.join('\n')], { type: 'text/csv' }),
        filename: `${snap.view.name}.csv`,
      };
    },

    async people() {
      await delay();
      return options.people ?? null;
    },

    async assign(projectId, selection, person, prepareUndo = false, expectedAssigned) {
      await delay();
      if (!options.people)
        throw new ApiError('team_required', '사진 맡기기는 팀 서버에서 쓸 수 있습니다.');
      if (person !== null && !options.people.some((p) => p.value === person))
        throw new ApiError(
          'invalid_person',
          '이 프로젝트에서 라벨링할 수 있는 사람에게만 맡길 수 있습니다.',
        );
      const s = storeOf(projectId);
      const ids = chosen(projectId, selection);
      if (!ids.length) throw new ApiError('no_photos', '조건에 맞는 사진이 없습니다.');
      if (
        expectedAssigned !== undefined &&
        ids.filter((id) => s.assigned.has(id) && s.assigned.get(id) !== person).length >
          expectedAssigned
      )
        throw new ApiError(
          'assignment_increased',
          '이미 맡은 사람이 있는 사진이 늘었습니다. 수량을 다시 확인하십시오.',
        );
      forgetAssignments(
        s,
        ids.filter((id) => (s.assigned.get(id) ?? null) !== person),
      );
      const groups = new Map<string | null, string[]>();
      for (const id of [...ids].sort()) {
        const before = s.assigned.get(id) ?? null;
        if (before !== person) groups.set(before, [...(groups.get(before) ?? []), id]);
        if (person === null) s.assigned.delete(id);
        else s.assigned.set(id, person);
      }
      const previous = [...groups].map(([p, list]) => ({ person: p, ids: list }));
      if (!prepareUndo || !previous.length) return { photos: ids.length, previous };
      const undoRevision = (++assignment).toString(16).padStart(32, '0');
      s.undo.set(undoRevision, { previous: structuredClone(previous), assigned: person });
      return { photos: ids.length, previous, undoRevision };
    },

    async undoAssignment(projectId, revision) {
      await delay();
      const s = storeOf(projectId);
      const batch = s.undo.get(revision);
      const current = new Set(catalogue(projectId).map((p) => p.photo.id));
      if (
        !batch ||
        batch.previous.some(
          (g) =>
            (g.person !== null && !options.people?.some((p) => p.value === g.person)) ||
            g.ids.some((id) => !current.has(id) || (s.assigned.get(id) ?? null) !== batch.assigned),
        )
      )
        throw new ApiError(
          'assignment_changed',
          '사진이나 맡김이 달라져 되돌리지 않았습니다. 맡은 사람과 권한을 다시 확인하십시오.',
        );
      s.undo.delete(revision);
      for (const { person, ids } of batch.previous) {
        for (const id of ids) {
          if (person === null) s.assigned.delete(id);
          else s.assigned.set(id, person);
        }
      }
      const ids = batch.previous.flatMap((g) => g.ids).sort();
      return { photos: ids.length, previous: [{ person: batch.assigned, ids }] };
    },

    async exclude(projectId, selection) {
      await delay();
      const ids = selection.ids ?? chosen(projectId, selection);
      const s = storeOf(projectId);
      const taken = takePhotos(datasetOf(projectId), ids);
      if (!taken) throw new ApiError('not_found', '사진을 찾을 수 없습니다.');
      forgetAssignments(s, ids);
      options.setDataset?.(projectId, taken.dataset);
      for (const r of taken.records) s.excluded.set(r.photo.id, r);
      return {
        excluded: [...ids],
        revisions: Object.fromEntries(
          taken.records.map((r) => [r.photo.id, r.photo.revision ?? 0]),
        ),
      };
    },

    async restore(projectId, ids) {
      await delay();
      const s = storeOf(projectId);
      const records = ids.map((id) => s.excluded.get(id));
      if (records.some((r) => !r))
        throw new ApiError('not_found', '제외한 사진을 찾을 수 없습니다.');
      options.setDataset?.(projectId, putPhotos(datasetOf(projectId), records as ExcludedRecord[]));
      for (const id of ids) s.excluded.delete(id);
      return { restored: [...ids], labelsAdded: [] };
    },

    async listExcluded(projectId) {
      await delay();
      const s = storeOf(projectId);
      const ds = datasetOf(projectId);
      const items: ExcludedPhoto[] = [...s.excluded.values()]
        .sort((a, b) => b.at - a.at)
        .map((r) => ({
          id: r.photo.id,
          name: r.photo.file,
          label:
            ds.kind === 'classification'
              ? (ds.labels.find((l) => l.id === r.bin)?.name ?? null)
              : null,
          revision: r.photo.revision ?? 0,
          excludedAt: r.at,
          excludedBy: options.actor ?? null,
          thumbnailUrl: r.photo.url,
          canRestore: true,
        }));
      return { total: items.length, items, nextCursor: null };
    },

    async purgeExcluded(projectId, ids) {
      await delay();
      const s = storeOf(projectId);
      if (ids.some((id) => !s.excluded.has(id)))
        throw new ApiError('not_found', '제외한 사진을 찾을 수 없습니다.');
      for (const id of ids) s.excluded.delete(id);
      return { deleted: [...ids] };
    },
  };
}
