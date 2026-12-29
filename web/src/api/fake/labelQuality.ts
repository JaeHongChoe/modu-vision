import {
  boxAgreement,
  DEFAULT_THRESHOLD,
  labelAgreement,
  summarize,
  type ClassRow,
  type PlainBox,
} from '../../domain/labelAgreement';
import type {
  DefectBookView,
  DefectClassEntry,
  DefectReferenceView,
  LabelAgreementView,
  LabelCheckView,
  LabelQualityApi,
  LabelQualityView,
  RejectReason,
} from '../labelQuality';
import { ApiError, type Dataset, type Photo } from '../types';
import type { OrganizeApi } from '../organize';

/** 가짜 어댑터의 다른 사람 이름 (fake/access.ts의 두 사람 확인과 같다) */
const FIRST = '민수';
const ME = '나';
const PER_KIND = 6;

interface Decision {
  action: 'agree' | 'disagree';
  reasons: RejectReason[];
  note: string;
  at: string;
}

/** fake/access.ts가 동의·반려를 처리할 때 쓰는 연결 */
export interface FakeLabelHooks {
  /** 두 번째 확인 결정 전에 서버처럼 확인한다 (독립 표시, 반려 사유, 기준 미달의 의견) */
  checkDecision(
    projectId: string,
    item: string,
    action: 'agree' | 'disagree',
    reasons: RejectReason[],
    note: string,
  ): void;
  decided(
    projectId: string,
    item: string,
    action: 'agree' | 'disagree',
    reasons: RejectReason[],
    note: string,
  ): void;
  /** 반려되어 다시 확인할 사진 */
  rejected(projectId: string): {
    photoId: string;
    reasons: RejectReason[];
    note: string;
    previousLabel: string | null;
    at: string;
  }[];
}

const photoOf = (d: Dataset, pid: string): Photo | undefined =>
  Array.isArray(d.photos) ? d.photos.find((p) => p.id === pid) : d.photos[pid];

function size(d: Dataset, pid: string) {
  const p = photoOf(d, pid);
  return { width: p?.original?.width ?? 1000, height: p?.original?.height ?? 750 };
}

function classesOf(d: Dataset): string[] {
  return d.kind === 'classification' ? d.labels.map((l) => l.name) : d.classes;
}

function firstLabel(d: Dataset, pid: string): string | null {
  return d.kind === 'classification'
    ? (d.labels.find((l) => l.photoIds.includes(pid))?.name ?? null)
    : null;
}

/** 가짜 검출 박스(퍼센트)를 원본 픽셀로 */
function firstBoxes(d: Dataset, pid: string): PlainBox[] {
  if (d.kind !== 'detection') return [];
  const { width, height } = size(d, pid);
  return (d.annotations[pid]?.boxes ?? []).map((b) => ({
    cls: b.cls,
    x: (b.x * width) / 100,
    y: (b.y * height) / 100,
    w: (b.w * width) / 100,
    h: (b.h * height) / 100,
  }));
}

function polygonArea(points: [number, number][]): number {
  let s = 0;
  points.forEach(([x, y], i) => {
    const [nx, ny] = points[(i + 1) % points.length]!;
    s += x * ny - nx * y;
  });
  return Math.round(Math.abs(s) / 2);
}

export function fakeLabelQuality(
  dataset: (id: string) => Dataset,
  organize: OrganizeApi,
): {
  api: LabelQualityApi;
  hooks: FakeLabelHooks;
} {
  const agreements = new Map<string, Map<string, LabelAgreementView & { photoName: string }>>();
  const decisions = new Map<string, Map<string, Decision>>();
  const rejections = new Map<string, ReturnType<FakeLabelHooks['rejected']>>();
  const thresholds = new Map<string, number>();
  const books = new Map<string, Omit<DefectBookView, 'task'>>();
  let refSeq = 0;
  const of = <T>(m: Map<string, Map<string, T>>, id: string) => {
    let v = m.get(id);
    if (!v) m.set(id, (v = new Map()));
    return v;
  };
  const threshold = (id: string) => thresholds.get(id) ?? DEFAULT_THRESHOLD;

  /**
   * 검출 예시 프로젝트에는 지난 두 사람 확인 기록을 몇 건 둔다 (일치 점수 화면과 설명서 그림용).
   * 두 번째 확인자는 '관리자', 항목 이름은 지금 확인 목록과 겹치지 않는 history/n이다.
   */
  const seeded = new Set<string>();
  function seedHistory(id: string) {
    if (seeded.has(id)) return;
    seeded.add(id);
    const d = dataset(id);
    if (d.kind !== 'detection') return;
    const photos = (Array.isArray(d.photos) ? d.photos : Object.values(d.photos)).slice(
      -6,
    ) as Photo[];
    const [scratch = 'scratch', dent = 'dent'] = d.classes;
    const box = (cls: string, x: number, y: number, w = 60, h = 40) => ({ cls, x, y, w, h });
    // [먼저 박스, 두 번째 박스, 결정, 사유, 의견]
    const plans: [PlainBox[], PlainBox[], Decision['action'], RejectReason[], string][] = [
      [[box(dent, 400, 300)], [box(dent, 404, 302)], 'agree', [], ''],
      [[box(scratch, 120, 200, 160, 30)], [box(scratch, 130, 198, 150, 34)], 'agree', [], ''],
      [[], [box(dent, 610, 420, 30, 30)], 'disagree', ['missed_defect'], '작은 찍힘이 빠졌습니다.'],
      [
        [box(dent, 300, 500)],
        [box(dent, 310, 505, 70, 50)],
        'agree',
        [],
        '경계 크기라 같은 불량으로 봅니다.',
      ],
      [
        [box(scratch, 200, 100, 200, 24)],
        [box(dent, 205, 100, 190, 26)],
        'disagree',
        ['wrong_class'],
        '선 모양이라 긁힘이 아닙니다.',
      ],
      [[box(dent, 520, 260)], [box(dent, 522, 262)], 'agree', [], ''],
    ];
    const limit = threshold(id);
    const done = of(agreements, id);
    const dec = of(decisions, id);
    plans.forEach(([first, second, action, reasons, note], i) => {
      const photo = photos[i];
      if (!photo) return;
      const item = 'history/' + (i + 1);
      const at = new Date(Date.UTC(2026, 11, 5 + i, 1, 20 + i * 7)).toISOString();
      const rows = boxAgreement(first, second);
      done.set(item, {
        item,
        photoId: photo.id,
        photoName: photo.file,
        firstReviewer: FIRST,
        secondReviewer: '관리자',
        at,
        task: 'detection',
        threshold: limit,
        classes: rows,
        ...summarize(rows, limit),
        firstBoxes: first,
        secondBoxes: second,
        bookVersion: 3,
      });
      dec.set(item, { action, reasons, note, at });
    });
  }

  function pidOf(item: string): string {
    const pid = item.split('/')[2];
    if (!item.startsWith('second/photo/') || !pid)
      throw new ApiError('not_found', '검토 항목을 찾을 수 없습니다.');
    return pid;
  }

  function view(id: string, item: string): LabelCheckView {
    const d = dataset(id);
    const pid = pidOf(item);
    const photo = photoOf(d, pid);
    if (!photo) throw new ApiError('not_found', '검토 항목을 찾을 수 없습니다.');
    const result = agreements.get(id)?.get(item);
    return {
      item,
      task: d.kind,
      supported: true,
      photo: {
        id: pid,
        name: photo.file,
        ...size(d, pid),
        previewUrl: photo.preview ?? photo.original?.url ?? photo.url,
        ...(photo.original?.url && photo.original.url !== photo.preview
          ? { originalUrl: photo.original.url }
          : {}),
      },
      classes: classesOf(d),
      threshold: threshold(id),
      ...(result
        ? {
            result: {
              ...result,
              ...(d.kind === 'segmentation' ? { firstMaskUrl: d.masks[pid]?.maskUrl ?? null } : {}),
            },
          }
        : {}),
    };
  }

  function seedBook(id: string) {
    let b = books.get(id);
    if (!b) {
      const d = dataset(id);
      const classes: DefectClassEntry[] = classesOf(d).map((cls) => ({
        cls,
        definition: '',
        criteria: '',
        references: [],
      }));
      // 검출 샘플은 정의 한 개와 기준 사진 두 장으로 시작한다 (화면 캡처용).
      if (d.kind === 'detection' && classes[1]) {
        const photos = d.photos.slice(0, 3);
        Object.assign(classes[1], {
          definition: '표면이 눌려 오목하게 들어간 자국입니다.',
          criteria: '지름 1 mm 이상이거나 조명 아래에서 그림자가 보이면 불량입니다.',
          updatedBy: '관리자',
          updatedAt: '2026-12-10T09:20:00+09:00',
          references: (['defect', 'good', 'borderline'] as const).flatMap((kind, i) => {
            const p = photos[i];
            return p
              ? [
                  {
                    id: 'seed' + i,
                    kind,
                    caption:
                      kind === 'defect'
                        ? '가운데의 둥근 그림자'
                        : kind === 'good'
                          ? '반사광은 찍힘이 아닙니다'
                          : '0.8 mm 정도: 재검으로 보냅니다',
                    imageUrl: p.preview ?? p.url,
                    inputVerified: true,
                    width: 1000,
                    height: 750,
                    sourceName: p.file,
                    addedBy: '관리자',
                    addedAt: '2026-12-10T09:21:00+09:00',
                  } satisfies DefectReferenceView,
                ]
              : [];
          }),
        });
      }
      b = { version: d.kind === 'detection' ? 4 : 0, classes, orphans: [] };
      books.set(id, b);
    }
    return b;
  }

  function bookView(id: string): DefectBookView {
    const b = seedBook(id);
    const names = classesOf(dataset(id));
    const byName = new Map(b.classes.map((c) => [c.cls, c]));
    // 불량 종류가 새로 생겼으면 빈 정의를 붙인다
    const classes = names.map(
      (cls) => byName.get(cls) ?? { cls, definition: '', criteria: '', references: [] },
    );
    b.classes = classes;
    return structuredClone({ ...b, task: dataset(id).kind });
  }

  function touch(id: string) {
    const b = seedBook(id);
    b.version += 1;
    b.updatedBy = ME;
    b.updatedAt = new Date().toISOString();
  }

  const api: LabelQualityApi = {
    async check(id, item) {
      return view(id, item);
    },
    async submit(id, input) {
      const done = of(agreements, id);
      if (done.has(input.item))
        throw new ApiError('already_submitted', '이 항목의 독립 라벨은 이미 제출했습니다.');
      const d = dataset(id);
      const pid = pidOf(input.item);
      const photo = photoOf(d, pid);
      const limit = threshold(id);
      let rows: ClassRow[];
      let extra: Partial<LabelAgreementView>;
      if (d.kind === 'classification') {
        if (!input.label) throw new ApiError('invalid_label', '이름표를 선택하십시오.');
        rows = labelAgreement(firstLabel(d, pid), input.label);
        extra = { firstLabel: firstLabel(d, pid), secondLabel: input.label };
      } else if (d.kind === 'detection') {
        const second = (input.boxes ?? []).map(({ cls, x, y, w, h }) => ({ cls, x, y, w, h }));
        rows = boxAgreement(firstBoxes(d, pid), second);
        extra = { firstBoxes: firstBoxes(d, pid), secondBoxes: second };
      } else {
        // 가짜 마스크는 픽셀을 읽지 않는다: 종류가 같으면 겹친 것으로 본다
        const regions = input.regions ?? [];
        const first = new Set(d.masks[pid]?.classes ?? []);
        const classes = [...new Set([...first, ...regions.map((r) => r.cls)])].sort();
        rows = classes.map((cls) => {
          const area = regions
            .filter((r) => r.cls === cls)
            .reduce((s, r) => s + polygonArea(r.points as [number, number][]), 0);
          const a = first.has(cls) ? Math.max(area, 4000) : 0;
          const matched = Math.min(a, area);
          const union = a + area - matched;
          return {
            cls,
            unit: 'pixel' as const,
            first: a,
            second: area,
            matched,
            score: union ? matched / union : 1,
            missedByFirst: Number(area > 0 && matched === 0),
            missedBySecond: Number(a > 0 && matched === 0),
          };
        });
        extra = { secondRegions: regions };
      }
      const record = {
        item: input.item,
        photoId: pid,
        photoName: photo?.file ?? pid,
        firstReviewer: FIRST,
        secondReviewer: ME,
        at: new Date().toISOString(),
        task: d.kind,
        threshold: limit,
        classes: rows,
        ...summarize(rows, limit),
        ...extra,
        bookVersion: seedBook(id).version,
      };
      done.set(input.item, record);
      return view(id, input.item);
    },
    // 가짜 자료는 이름표를 바꾸지 않으므로 secondOnly를 알리지 않고, 화면도 이 요청을 보내지 않는다.
    async agree() {
      throw new ApiError(
        'no_second_marks',
        '이름표에 없는 내 표시가 없습니다. 화면을 다시 열어 동의하십시오.',
      );
    },
    async stats(id, days) {
      seedHistory(id);
      const records = [...of(agreements, id).values()];
      const dec = of(decisions, id);
      const limit = threshold(id);
      const classes = new Map<string, LabelQualityView['classes'][number] & { total: number }>();
      const reasons: Record<string, number> = {};
      for (const r of records) {
        const decision = dec.get(r.item);
        if (decision?.action === 'disagree')
          for (const code of decision.reasons) reasons[code] = (reasons[code] ?? 0) + 1;
        for (const row of r.classes) {
          const c = classes.get(row.cls) ?? {
            cls: row.cls,
            comparisons: 0,
            meanScore: 0,
            below: 0,
            missedByFirst: 0,
            missedBySecond: 0,
            total: 0,
          };
          c.comparisons += 1;
          c.total += row.score;
          c.below += Number(row.score < limit || row.missedByFirst > 0 || row.missedBySecond > 0);
          c.missedByFirst += row.missedByFirst;
          c.missedBySecond += row.missedBySecond;
          classes.set(row.cls, c);
        }
      }
      const rejected = [...dec.values()].filter((d) => d.action === 'disagree').length;
      const d = dataset(id);
      const confirmed =
        d.kind === 'classification'
          ? d.labels.reduce((s, l) => s + l.photoIds.length, 0)
          : d.kind === 'detection'
            ? Object.values(d.annotations).filter((a) => a.reviewed).length
            : Object.values(d.masks).filter((m) => m.reviewed).length;
      const labels =
        d.kind === 'detection'
          ? Object.values(d.annotations)
              .filter((a) => a.reviewed)
              .reduce((s, a) => s + a.boxes.length, 0)
          : confirmed;
      const scores = records.map((r) => r.overall);
      return {
        task: d.kind,
        threshold: limit,
        days,
        comparisons: records.length,
        decided: dec.size,
        rejected,
        classes: [...classes.values()]
          .map(({ total, ...c }) => ({
            ...c,
            meanScore: total / c.comparisons,
          }))
          .sort((a, b) => a.meanScore - b.meanScore || a.cls.localeCompare(b.cls)),
        people: [
          {
            person: FIRST,
            confirmed,
            imported: 0,
            confirmedRecent: Math.min(confirmed, 12),
            labels,
            secondChecks: 0,
            rejectedByThem: 0,
            checkedByOthers: records.length,
            rejectedReceived: rejected,
            meanAgreement: scores.length ? scores.reduce((s, v) => s + v, 0) / scores.length : null,
            lastAt: '2026-12-11T17:40:00+09:00',
          },
          ...['관리자', ME]
            .map((person) => {
              const mine = records.filter((r) => r.secondReviewer === person);
              const theirs = mine.filter((r) => dec.get(r.item)?.action === 'disagree').length;
              return {
                person,
                confirmed: person === ME ? 0 : 4,
                confirmedRecent: 0,
                labels: person === ME ? 0 : 4,
                secondChecks: mine.length,
                rejectedByThem: theirs,
                checkedByOthers: 0,
                rejectedReceived: 0,
                meanAgreement: null,
                lastAt: mine.length ? mine[mine.length - 1]!.at : '2026-12-02T10:05:00+09:00',
              };
            })
            .filter((p) => p.person !== ME || p.secondChecks > 0),
        ],
        reasons,
        recent: records
          .map((r) => {
            const decision = dec.get(r.item);
            return {
              item: r.item,
              photoId: r.photoId,
              photoName: r.photoName,
              firstReviewer: r.firstReviewer,
              secondReviewer: r.secondReviewer,
              overall: r.overall,
              threshold: r.threshold,
              below: r.below,
              missedByFirst: r.missedByFirst,
              decision: decision?.action ?? null,
              reasons: decision?.action === 'disagree' ? decision.reasons : [],
              note: decision?.note ?? '',
              at: r.at,
            };
          })
          .reverse(),
      };
    },
    async setThreshold(id, value) {
      if (value < 0.3 || value > 0.95)
        throw new ApiError('invalid_request', '30~95%로 정하십시오.');
      thresholds.set(id, value);
    },
    async book(id) {
      return bookView(id);
    },
    async referencePage(id, name, cursor, limit, signal, tag) {
      const { photos } = dataset(id);
      const { ids } = await organize.search(
        id,
        { ...(name ? { q: name } : {}), ...(tag ? { tags: [tag] } : {}) },
        { withPhotos: false, signal },
      );
      const matching = new Set(ids);
      const found = (Array.isArray(photos) ? photos : Object.values(photos)).filter((photo) =>
        matching.has(photo.id),
      );
      const start = Number(cursor ?? 0);
      const end = start + limit;
      return {
        photos: found.slice(start, end),
        matched: found.length,
        nextCursor: end < found.length ? String(end) : null,
      };
    },
    async editClass(id, cls, text) {
      const b = seedBook(id);
      if (text.expectedVersion !== b.version)
        throw new ApiError(
          'defect_book_changed',
          '다른 담당자가 불량 정의서를 고쳤습니다. 화면을 새로 고친 뒤 다시 입력하십시오.',
        );
      bookView(id);
      const entry = b.classes.find((c) => c.cls === cls);
      if (!entry) throw new ApiError('not_found', '불량 종류를 찾을 수 없습니다.');
      touch(id);
      Object.assign(entry, {
        definition: text.definition.trim(),
        criteria: text.criteria.trim(),
        updatedBy: ME,
        updatedAt: b.updatedAt,
      });
      return bookView(id);
    },
    async addReference(id, cls, ref) {
      bookView(id);
      const b = seedBook(id);
      const entry = b.classes.find((c) => c.cls === cls);
      if (!entry) throw new ApiError('not_found', '불량 종류를 찾을 수 없습니다.');
      if (entry.references.filter((r) => r.kind === ref.kind).length >= PER_KIND)
        throw new ApiError(
          'too_many_references',
          `한 구분에 기준 사진은 ${PER_KIND}장까지 둘 수 있습니다.`,
        );
      const d = dataset(id);
      const photo = photoOf(d, ref.photoId);
      if (!photo) throw new ApiError('not_found', '사진을 찾을 수 없습니다.');
      if (photo.inputIssue)
        throw new ApiError(photo.inputIssue, '사진과 이름표에서 원본 형식을 확인하십시오.');
      touch(id);
      entry.references.push({
        id: 'ref' + ++refSeq,
        kind: ref.kind,
        caption: ref.caption.trim(),
        imageUrl: photo.preview ?? photo.url,
        inputVerified: true,
        ...size(d, ref.photoId),
        sourceName: photo.file,
        addedBy: ME,
        addedAt: b.updatedAt!,
      });
      return bookView(id);
    },
    async removeReference(id, refId) {
      const b = seedBook(id);
      const entry = b.classes.find((c) => c.references.some((r) => r.id === refId));
      if (!entry) throw new ApiError('not_found', '기준 사진을 찾을 수 없습니다.');
      entry.references = entry.references.filter((r) => r.id !== refId);
      touch(id);
      return bookView(id);
    },
    async removeClass(id, cls) {
      const b = seedBook(id);
      b.orphans = b.orphans.filter((c) => c.cls !== cls);
      touch(id);
      return bookView(id);
    },
  };

  const hooks: FakeLabelHooks = {
    checkDecision(id, item, action, reasons, note) {
      if (!item.startsWith('second/photo/')) return;
      const record = agreements.get(id)?.get(item);
      if (!record)
        throw new ApiError('independent_label_required', '독립 라벨을 먼저 제출하십시오.');
      if (action === 'disagree') {
        if (!reasons.length)
          throw new ApiError('reject_reason_required', '반려 사유를 하나 이상 선택하십시오.');
        if (reasons.includes('other') && !note.trim())
          throw new ApiError('reject_note_required', '기타 사유의 내용을 의견에 적으십시오.');
      } else if (record.below && !note.trim())
        throw new ApiError(
          'agreement_note_required',
          '일치 점수가 기준보다 낮거나 한쪽에만 있는 불량이 있습니다. 동의하는 이유를 의견에 적으십시오.',
        );
    },
    decided(id, item, action, reasons, note) {
      if (!item.startsWith('second/photo/')) return;
      const at = new Date().toISOString();
      of(decisions, id).set(item, { action, reasons, note, at });
      if (action === 'disagree') {
        const pid = pidOf(item);
        rejections.set(id, [
          ...(rejections.get(id) ?? []).filter((r) => r.photoId !== pid),
          {
            photoId: pid,
            reasons,
            note,
            previousLabel: firstLabel(dataset(id), pid),
            at,
          },
        ]);
        // 서버처럼 반려한 사진은 확인 전 상태로 돌린다 (학습에서 빠진다)
        const d = dataset(id);
        if (d.kind === 'classification') {
          for (const l of d.labels) l.photoIds = l.photoIds.filter((p) => p !== pid);
          if (!d.unlabeled.includes(pid)) d.unlabeled = [...d.unlabeled, pid];
        } else if (d.kind === 'detection' && d.annotations[pid])
          d.annotations[pid] = { ...d.annotations[pid], reviewed: false };
        else if (d.kind === 'segmentation' && d.masks[pid])
          d.masks[pid] = { ...d.masks[pid], reviewed: false };
      }
    },
    rejected: (id) => rejections.get(id) ?? [],
  };
  return { api, hooks };
}
