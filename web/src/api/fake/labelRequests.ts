import type {
  LabelProposal,
  LabelRequestsApi,
  LabelRequestView,
  OriginalLabel,
} from '../labelRequests';
import { friendlyMessage } from '../errors';
import { ApiError, type Dataset, type Photo, type Results } from '../types';

const ME = '나';

/**
 * 가짜 어댑터의 이름표 확인 요청. 요청하는 사람이 한 명뿐이므로 서버처럼 아무도 확정할 수 없고,
 * 요청은 취소하기 전까지 확인 대기로 남는다.
 */
export function fakeLabelRequests(
  dataset: (projectId: string) => Dataset,
  results: (projectId: string) => Promise<Results>,
  normalLabel: (projectId: string) => string | null,
): LabelRequestsApi {
  const requests = new Map<string, LabelRequestView[]>();
  let next = 0;
  const of = (id: string) => {
    let rows = requests.get(id);
    if (!rows) requests.set(id, (rows = []));
    return rows;
  };
  const photoOf = (d: Dataset, pid: string): Photo | undefined =>
    Array.isArray(d.photos) ? d.photos.find((p) => p.id === pid) : d.photos[pid];

  async function check(id: string, pid: string) {
    const d = dataset(id);
    const found = await results(id).catch(() => null);
    const mistake = found?.wrong.find((w) => w.photo.id === pid);
    const located = found?.detection?.mistakes.find((m) => m.photo.id === pid);
    const area = found?.segmentation?.photos.find((p) => p.photoId === pid);
    const scored = found?.anomaly?.photos.find((p) => p.photoId === pid);
    const file = area?.name ?? scored?.name;
    const photo =
      mistake?.photo ??
      located?.photo ??
      (file ? { id: pid, file, url: '' } : undefined) ??
      photoOf(d, pid);
    if (!photo) throw new ApiError('photo_not_found', friendlyMessage('photo_not_found', ''));
    const good = normalLabel(id);
    const boxes = d.kind === 'detection' ? (d.annotations[pid]?.boxes ?? []) : [];
    const classes: Record<string, number> = {};
    for (const box of boxes) classes[box.cls] = (classes[box.cls] ?? 0) + 1;
    for (const name of located?.classes ?? []) classes[name] ??= 1;
    for (const region of area?.missedRegions ?? []) classes[region.cls] ??= 1;
    const label =
      mistake?.truth.label ??
      scored?.label ??
      (d.kind === 'classification'
        ? (d.labels.find((l) => l.photoIds.includes(pid))?.name ?? null)
        : null);
    const current: OriginalLabel = { label, reviewed: true, classes };
    const names = scored
      ? ['good', 'defect']
      : d.kind === 'classification'
        ? [...new Set([...d.labels.map((l) => l.name), ...(good ? [good] : [])])]
        : [];
    const proposals: LabelProposal[] = names.length
      ? names.filter((name) => name !== label).map((name) => ({ kind: 'label', label: name }))
      : [
          { kind: 'revise' },
          ...(Object.keys(classes).length ? [{ kind: 'no_defect' as const }] : []),
        ];
    return {
      photo,
      current,
      proposals,
      missed: Boolean(
        (mistake && good && mistake.ai.label === good && label !== good) ||
        located?.missed ||
        (area?.defective && area.verdictAtThreshold === 'OK') ||
        (scored?.label === 'defect' && scored.verdictAtThreshold === 'OK'),
      ),
    };
  }

  return {
    async photo(id, pid) {
      const { photo, current, proposals, missed } = await check(id, pid);
      return {
        photoId: pid,
        photoName: photo.file,
        revision: 1,
        current,
        missed,
        evaluatedLabel: current.label ?? null,
        unconfirmed: false,
        proposals,
        request: of(id).find((r) => r.photoId === pid) ?? null,
      };
    },
    async list(id, state, limit, offset = 0, photoId) {
      const rows = of(id).filter((r) => photoId === undefined || r.photoId === photoId);
      const count = (value: LabelRequestView['state']) =>
        rows.filter((r) => r.state === value).length;
      const open = rows.filter((r) => r.state === 'open');
      const decided = rows.filter((r) => r.state !== 'open');
      const shown = state === 'open' ? open : state === 'decided' ? decided : [...open, ...decided];
      return {
        items: shown.slice(offset, offset + limit).map((r) => ({ ...r })),
        unreadable: [],
        total: shown.length,
        totals: {
          open: open.length,
          confirmed: 0,
          kept: 0,
          withdrawn: count('withdrawn'),
          outdated: 0,
        },
      };
    },
    async ask(id, input) {
      const reason = input.reason.trim();
      if (reason.length < 2)
        throw new ApiError('correction_reason_required', '요청 사유를 두 글자 이상 적으십시오.');
      const made: LabelRequestView[] = [];
      for (const { photoId } of input.photos) {
        if (of(id).some((r) => r.photoId === photoId && r.state === 'open'))
          throw new ApiError('label_request_open', '이미 확인을 요청한 사진입니다.');
        const { photo, current, missed } = await check(id, photoId);
        made.push({
          id: `request-${++next}`,
          photoId,
          photoName: photo.file,
          photoAvailable: true,
          revision: 1,
          original: current,
          proposal: input.proposal,
          reason,
          missed,
          evaluatedLabel: current.label ?? null,
          requestedBy: ME,
          requestedAt: new Date().toISOString(),
          state: 'open',
          mine: true,
          canWithdraw: true,
        });
      }
      of(id).unshift(...made);
      return { items: made };
    },
    async withdraw(id, requestId, note) {
      const row = of(id).find((r) => r.id === requestId);
      if (!row || row.state !== 'open')
        throw new ApiError('label_request_closed', '이미 끝난 요청입니다.');
      Object.assign(row, {
        state: 'withdrawn',
        decidedBy: ME,
        decidedAt: new Date().toISOString(),
        note: note || null,
        canWithdraw: false,
      });
      return { ...row };
    },
  };
}
