import type {
  LabelDraftsApi,
  LabelDraft,
  DraftJob,
  DraftPhoto,
  ExampleStatus,
} from '../labelDrafts';
import { ApiError } from '../types';
import { draftJobResume } from '../../messages.editorFrame';

/** 가짜 어댑터가 초안에 필요한 것: 사진 크기·리비전·확인 여부·기존 라벨(픽셀 박스)과 채택 반영 */
export interface FakeDraftHost {
  task(p: string): 'detection' | 'segmentation' | 'other';
  labels(p: string): string[];
  photos(p: string): {
    id: string;
    file: string;
    width: number;
    height: number;
    revision: number;
    reviewed: boolean;
    /** 원본 픽셀 박스 [x, y, w, h]와 종류 */
    regions: { id?: string; box: [number, number, number, number]; cls: string }[];
  }[];
  accept(p: string, photoId: string, drafts: LabelDraft[]): Promise<number>;
}

const iou = (a: number[], b: number[]) => {
  const ix = Math.max(0, Math.min(a[0]! + a[2]!, b[0]! + b[2]!) - Math.max(a[0]!, b[0]!));
  const iy = Math.max(0, Math.min(a[1]! + a[3]!, b[1]! + b[3]!) - Math.max(a[1]!, b[1]!));
  const inter = ix * iy;
  return inter / (a[2]! * a[3]! + b[2]! * b[3]! - inter || 1);
};

/**
 * 가짜 초안: 비슷한 곳은 예시 박스를 가로·세로로 옮긴 자리 (사진 안, 기존 라벨과 겹치지 않는 곳),
 * 박스→영역은 박스 안에 꼭짓점 8개의 테두리. 확인한 사진이 3장 이상이면 시험 결과를 "켜짐"으로 낸다.
 */
export function fakeLabelDrafts(
  host: FakeDraftHost,
  delayMs = 60,
  scene: { interrupted?: boolean } = {},
): LabelDraftsApi {
  const store = new Map<string, LabelDraft[]>(); // `${project}/${photo}`
  const jobs = new Map<string, DraftJob & { project: string }>();
  /** 서버처럼: 프로젝트의 마지막 작업 (돌고 있거나 막 끝난 것). 재시작으로 멈춘 작업을 흉내 낼 수 있다. */
  const latest = (p: string): DraftJob | null => {
    const mine = [...jobs.values()].filter((j) => j.project === p);
    const last = mine[mine.length - 1];
    if (last) return publicJob(last);
    if (!scene.interrupted) return null;
    return {
      id: 'interrupted',
      kind: 'examples',
      state: 'failed',
      stage: 'finished',
      completed: 1,
      total: 4,
      made: 0,
      error: draftJobResume.interrupted,
    };
  };
  const publicJob = (job: DraftJob & { project: string }): DraftJob => {
    const rest: Partial<DraftJob & { project: string }> = { ...job };
    delete rest.project;
    return rest as DraftJob;
  };
  const examples = new Map<string, ExampleStatus>();
  const wait = () => new Promise<void>((r) => setTimeout(r, delayMs));
  const photoOf = (p: string, id: string) => {
    const photo = host.photos(p).find((x) => x.id === id);
    if (!photo) throw new ApiError('not_found', '사진을 찾을 수 없습니다.');
    return photo;
  };
  const check = (p: string) => {
    const t = host.task(p);
    if (t !== 'detection' && t !== 'segmentation')
      throw new ApiError('invalid_task', '위치 또는 영역 프로젝트를 선택하십시오.');
    return t;
  };
  const view = (p: string, id: string): DraftPhoto => {
    const photo = photoOf(p, id);
    const labels = host.labels(p);
    const list = (store.get(p + '/' + id) ?? []).filter(
      (d) =>
        labels.includes(d.cls) &&
        !photo.regions.some((r) => r.cls === d.cls && iou(r.box, [d.x, d.y, d.w, d.h]) >= 0.5),
    );
    store.set(p + '/' + id, list);
    return {
      photoId: id,
      file: photo.file,
      width: photo.width,
      height: photo.height,
      revision: photo.revision,
      reviewed: photo.reviewed,
      drafts: list,
    };
  };
  const draft = (
    cls: string,
    box: number[],
    source: LabelDraft['source'],
    polygon: boolean,
  ): LabelDraft => {
    const [x, y, w, h] = box.map(Math.round) as [number, number, number, number];
    const k = Math.max(1, Math.round(Math.min(w, h) / 4));
    return {
      id: crypto.randomUUID().replace(/-/g, ''),
      cls,
      x,
      y,
      w,
      h,
      polygons: polygon
        ? [
            [
              [x + k, y],
              [x + w - k, y],
              [x + w, y + k],
              [x + w, y + h - k],
              [x + w - k, y + h],
              [x + k, y + h],
              [x, y + h - k],
              [x, y + k],
            ],
          ]
        : null,
      score: 0.9,
      source,
      createdAt: new Date().toISOString(),
    };
  };
  const place = (
    p: string,
    id: string,
    cls: string,
    box: number[],
    source: LabelDraft['source'],
  ) => {
    const photo = photoOf(p, id);
    const [x, y, w, h] = box as [number, number, number, number];
    const taken = [
      ...photo.regions.map((r) => r.box as number[]),
      ...(store.get(p + '/' + id) ?? []).map((d) => [d.x, d.y, d.w, d.h]),
      box,
    ];
    const made: LabelDraft[] = [];
    for (const [dx, dy] of [
      [1.6, 0],
      [0, 1.6],
      [-1.6, 0],
      [0, -1.6],
    ] as const) {
      const next = [Math.round(x + dx * w), Math.round(y + dy * h), w, h];
      if (next[0]! < 0 || next[1]! < 0 || next[0]! + w > photo.width || next[1]! + h > photo.height)
        continue;
      if (taken.some((t) => iou(t, next) >= 0.3)) continue;
      taken.push(next);
      made.push(draft(cls, next, source, host.task(p) === 'segmentation'));
    }
    store.set(p + '/' + id, [...(store.get(p + '/' + id) ?? []), ...made]);
    return made.length;
  };
  const runJob = (
    p: string,
    kind: DraftJob['kind'],
    total: number,
    work: (j: DraftJob) => void,
  ) => {
    const job: DraftJob & { project: string } = {
      id: crypto.randomUUID(),
      project: p,
      kind,
      state: 'running',
      stage: kind === 'examples' ? 'checking' : 'drafting',
      completed: 0,
      total,
      made: 0,
      error: null,
      examples: null,
    };
    jobs.set(job.id, job);
    setTimeout(() => {
      work(job);
      if (job.state === 'running') job.state = 'done';
      job.stage = 'finished';
    }, delayMs * 3);
    return publicJob(job);
  };
  const status = (p: string): ExampleStatus => {
    const confirmed = host.photos(p).filter((x) => x.reviewed && x.regions.length);
    if (confirmed.length < 3)
      return { state: 'too_few', confirmedPhotos: confirmed.length, minimumPhotos: 3 };
    const labels = confirmed.slice(-12).reduce((n, x) => n + x.regions.length, 0);
    return {
      state: 'on',
      confirmedPhotos: confirmed.length,
      minimumPhotos: 3,
      checkedPhotos: Math.min(12, confirmed.length),
      sensitivity: 'normal',
      checks: [
        { sensitivity: 'high', drafts: labels * 2, correct: labels, labels, found: labels },
        {
          sensitivity: 'normal',
          drafts: labels,
          correct: Math.round(labels * 0.8),
          labels,
          found: Math.round(labels * 0.8),
        },
        {
          sensitivity: 'low',
          drafts: Math.round(labels / 2),
          correct: Math.round(labels / 2),
          labels,
          found: Math.round(labels / 2),
        },
      ],
      minimumPrecision: 0.5,
      minimumRecall: 0.3,
    };
  };
  return {
    async engines(p) {
      check(p);
      return {
        similar: {
          engine: 'template',
          name: '정규화 상호 상관 (OpenCV)',
          licence: 'Apache-2.0 (OpenCV) · 모델 파일 없음',
        },
        outline: {
          // 가짜 서버의 보조 도구(smart)는 언제나 제안을 만든다.
          engine: 'sam',
          name: 'SAM 2.1 Hiera Tiny',
          licence: 'Apache-2.0 (Meta) · 관리자 설치',
        },
      };
    },
    async list(p, limit = 100) {
      check(p);
      await wait();
      const views = host
        .photos(p)
        .map((x) => view(p, x.id))
        .filter((v) => v.drafts.length);
      return {
        photos: views.slice(0, limit),
        photoCount: views.length,
        draftCount: views.reduce((n, v) => n + v.drafts.length, 0),
        job: latest(p),
      };
    },
    async photo(p, id) {
      check(p);
      return view(p, id);
    },
    async similar(p, body) {
      check(p);
      await wait();
      const source = photoOf(p, body.photoId);
      let cls = body.label ?? '';
      let box: number[] | undefined = body.box ?? undefined;
      if (body.boxId != null) {
        const found = source.regions.find((r) => r.id === body.boxId);
        if (!found) throw new ApiError('not_found', '박스를 찾을 수 없습니다.');
        cls = found.cls;
        box = found.box;
      } else if (body.point) {
        const [px, py] = body.point;
        const found = source.regions.find(
          ({ box: [x, y, w, h] }) => px >= x && py >= y && px < x + w && py < y + h,
        );
        if (!found) throw new ApiError('invalid_region', '칠한 영역을 누르십시오.');
        cls = found.cls;
        box = found.box;
      }
      if (!box || !host.labels(p).includes(cls))
        throw new ApiError('invalid_label', '불량 종류를 선택하십시오.');
      const exact = box;
      if (body.photoIds.length === 1) {
        place(p, body.photoIds[0]!, cls, exact, 'similar');
        return { job: null, photos: [view(p, body.photoIds[0]!)] };
      }
      return {
        job: runJob(p, 'similar', body.photoIds.length, (job) => {
          for (const id of body.photoIds) {
            job.made += place(p, id, cls, exact, 'similar');
            job.completed++;
          }
        }),
        photos: [],
      };
    },
    async convert(p, body) {
      if (check(p) !== 'segmentation')
        throw new ApiError(
          'invalid_task',
          '영역 분할 프로젝트에서 박스를 영역으로 바꿀 수 있습니다.',
        );
      if (!host.labels(p).includes(body.label))
        throw new ApiError('invalid_label', '불량 종류를 선택하십시오.');
      await wait();
      const made = body.boxes.map((b) => draft(body.label, [...b], 'convert', true));
      store.set(p + '/' + body.photoId, [...(store.get(p + '/' + body.photoId) ?? []), ...made]);
      return view(p, body.photoId);
    },
    async examples(p) {
      check(p);
      const s = status(p);
      return s.state === 'too_few' ? s : (examples.get(p) ?? { ...s, state: 'unchecked' });
    },
    async startExamples(p, photoIds) {
      check(p);
      return runJob(p, 'examples', photoIds.length, (job) => {
        const s = status(p);
        if (s.state === 'too_few') examples.delete(p);
        else examples.set(p, s);
        job.examples = s;
        if (s.state !== 'on') return;
        const first = host.photos(p).find((x) => x.reviewed && x.regions.length)!.regions[0]!;
        for (const id of photoIds) {
          const target = photoOf(p, id);
          if (!target.reviewed && !(store.get(p + '/' + id) ?? []).length) {
            const made = draft(first.cls, first.box, 'examples', host.task(p) === 'segmentation');
            store.set(p + '/' + id, [made]);
            job.made++;
          }
          job.completed++;
        }
      });
    },
    async job(p, id) {
      const job = jobs.get(id);
      if (!job || job.project !== p)
        throw new ApiError('not_found', '초안 작업을 찾을 수 없습니다.');
      return publicJob(job);
    },
    async cancel(p, id) {
      const job = jobs.get(id);
      if (!job || job.project !== p)
        throw new ApiError('not_found', '초안 작업을 찾을 수 없습니다.');
      job.state = 'stopped';
      return publicJob(job);
    },
    async decide(p, body) {
      check(p);
      await wait();
      const photos = [];
      const conflicts = [];
      for (const item of body.items) {
        const photo = host.photos(p).find((x) => x.id === item.photoId);
        if (!photo) {
          conflicts.push({
            photoId: item.photoId,
            code: 'photo_missing' as const,
            message: '사진이 없습니다.',
          });
          continue;
        }
        if (photo.revision !== item.revision) {
          conflicts.push({
            photoId: item.photoId,
            code: 'revision_conflict' as const,
            message: '다른 곳에서 라벨이 바뀌었습니다. 사진을 다시 열어 확인하십시오.',
          });
          continue;
        }
        const list = view(p, item.photoId).drafts;
        const wanted = new Set([...(item.accept ?? []), ...(item.reject ?? [])]);
        if ([...wanted].some((id) => !list.some((d) => d.id === id))) {
          conflicts.push({
            photoId: item.photoId,
            code: 'draft_missing' as const,
            message: '이미 처리했거나 더 이상 맞지 않는 초안이 있습니다. 목록을 새로 고치십시오.',
          });
          continue;
        }
        const reject = new Set(item.reject ?? []);
        const accepted = list.filter(
          (d) => (item.accept ?? []).includes(d.id) && !reject.has(d.id),
        );
        const revision = accepted.length
          ? await host.accept(p, item.photoId, accepted)
          : photo.revision;
        store.set(
          p + '/' + item.photoId,
          list.filter((d) => !wanted.has(d.id)),
        );
        photos.push({
          photoId: item.photoId,
          revision,
          accepted: accepted.length,
          rejected: wanted.size - accepted.length,
        });
      }
      return { photos, conflicts };
    },
  };
}
