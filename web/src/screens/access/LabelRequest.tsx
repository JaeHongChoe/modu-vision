import * as AlertDialog from '@radix-ui/react-alert-dialog';
import { useQueryClient } from '@tanstack/react-query';
import { useQuery } from '../../api/cacheWrite';
import { useId, useState } from 'react';
import { keys, useApi, useCapabilities, useProject, type Project } from '../../api';
import {
  REQUEST_PAGE,
  type LabelProposal,
  type LabelRequestPage,
  type LabelRequestsApi,
  type LabelRequestView,
  type OriginalLabel,
} from '../../api/labelRequests';
import { useMutationWithError } from '../../api/saveMutation';
import { Button, LinkButton } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { Pill } from '../../components/Tag';
import { useToast } from '../../components/Toast';
import { useDialogReturnFocus } from '../../components/useDialogReturnFocus';
import { formatDateTime } from '../../domain/format';
import { common } from '../../messages';
import { anomalyNames } from '../../messages.labelQuality';
import { ask as M, status as S } from '../../messages.labelRequests';
import { usePersonName } from '../TeamSession';

export const requestsKey = (projectId: string) => ['label-requests', projectId] as const;

/** 정상 참조 검사의 역할 이름만 화면 말로 바꾼다. 사용자가 지은 이름표는 철자 그대로 쓴다. */
const labelName = (task: Project['task'] | undefined, name: string) =>
  task === 'anomaly' ? (anomalyNames[name] ?? name) : name;

export function originalText(task: Project['task'] | undefined, original: OriginalLabel): string {
  const rows = Object.entries(original.classes ?? {});
  if (rows.length)
    // 마스크의 수는 픽셀이라 개수로 읽히지 않게 종류만 적는다
    return S.marks(
      rows.map(([name, n]) => (task === 'segmentation' ? name : S.boxes(name, n))).join(', '),
    );
  if (original.label) return labelName(task, original.label);
  return original.reviewed && (task === 'location' || task === 'segmentation') ? S.noMarks : S.none;
}

export function changeText(
  task: Project['task'] | undefined,
  request: Pick<LabelRequestView, 'original' | 'proposal'>,
): string {
  const { proposal, original } = request;
  const to =
    proposal.kind === 'label'
      ? labelName(task, proposal.label ?? '')
      : proposal.kind === 'no_defect'
        ? S.toNoDefect
        : S.toRevise;
  return S.to(originalText(task, original), to);
}

const TONES = {
  open: 'warn',
  confirmed: 'ok',
  kept: undefined,
  withdrawn: undefined,
  outdated: undefined,
} as const;

export function RequestState({ state }: { state: LabelRequestView['state'] }) {
  return <Pill tone={TONES[state]}>{S.states[state]}</Pill>;
}

/** 사진 목록의 한 칸에 붙이는 상태. 요청이 없으면 아무것도 두지 않는다. */
export function PhotoRequestState({ request }: { request: LabelRequestView | undefined }) {
  return request ? (
    <span className="label-request-tag">
      <RequestState state={request.state} />
    </span>
  ) : null;
}

/** 요청을 한 번에 REQUEST_PAGE건씩 이어 읽는다. 읽는 사이 앞쪽이 바뀌면 겹치는 요청은 한 번만 둔다. */
export async function readRequests(
  api: LabelRequestsApi,
  projectId: string,
  limit: number,
): Promise<LabelRequestPage> {
  const first = await api.list(projectId, 'all', Math.min(limit, REQUEST_PAGE));
  const items = new Map(first.items.map((item) => [item.id, item]));
  const unreadable = [...first.unreadable];
  let read = first.items.length + first.unreadable.length;
  while (read < Math.min(limit, first.total)) {
    const next = await api.list(projectId, 'all', Math.min(limit - read, REQUEST_PAGE), read);
    const rows = next.items.length + next.unreadable.length;
    if (!rows) break;
    read += rows;
    unreadable.push(...next.unreadable.filter((row) => !unreadable.some((u) => u.id === row.id)));
    for (const item of next.items) if (!items.has(item.id)) items.set(item.id, item);
  }
  return { ...first, items: [...items.values()], unreadable };
}

/** 사진별 마지막 요청. 기다리는 요청이 앞에 오므로 먼저 나온 것이 그 사진의 현재 상태다. */
export function useLabelRequests(projectId: string) {
  const api = useApi().labelRequests;
  const query = useQuery({
    queryKey: [...requestsKey(projectId), 'all'],
    queryFn: () => readRequests(api!, projectId, Infinity),
    enabled: Boolean(api),
  });
  const latest = new Map<string, LabelRequestView>();
  for (const item of query.data?.items ?? [])
    if (!latest.has(item.photoId)) latest.set(item.photoId, item);
  // 목록을 다 읽지 못했으면 목록에 없는 사진을 요청이 없는 사진으로 보지 않는다
  const complete = Boolean(
    query.data && query.data.items.length + query.data.unreadable.length >= query.data.total,
  );
  return { supported: Boolean(api), latest, query, complete };
}

export function useCanAsk(projectId: string) {
  const project = useProject(projectId).data;
  return Boolean(useApi().labelRequests) && (project?.access?.actions.includes('review') ?? true);
}

/** 요청 하나의 상태: 무엇을, 누가, 왜. 끝나지 않은 요청에는 원래 이름표를 쓴다는 말을 함께 둔다. */
export function RequestNote({
  projectId,
  request,
}: {
  projectId: string;
  request: LabelRequestView;
}) {
  const task = useProject(projectId).data?.task;
  const person = usePersonName();
  const shared = Boolean(useCapabilities().teamSettings);
  const closed = request.state === 'withdrawn' ? S.withdrawnBy : S.decided;
  return (
    <div className="label-request small" role="note" data-state={request.state}>
      <p className="row">
        <RequestState state={request.state} />
        <strong>{changeText(task, request)}</strong>
      </p>
      <p>{S.reason(request.reason)}</p>
      <p className="muted">
        {S.asked(person(request.requestedBy))}
        {request.decidedBy && ` · ${closed(person(request.decidedBy))}`}
        {` · ${formatDateTime(request.decidedAt ?? request.requestedAt)}`}
      </p>
      {typeof request.reducedScale === 'number' && (
        <p className="lq-miss">{S.reduced(request.reducedScale)}</p>
      )}
      {request.note && <p>{S.note(request.note)}</p>}
      {request.state === 'open' && <p>{shared ? S.waiting : `${S.waiting} ${M.single}`}</p>}
      {request.state === 'outdated' && <p>{S.outdated}</p>}
      <WithdrawRequest projectId={projectId} request={request} />
    </div>
  );
}

/** 요청한 사람이나 담당자의 요청 취소 */
export function WithdrawRequest({
  projectId,
  request,
}: {
  projectId: string;
  request: LabelRequestView;
}) {
  const api = useApi().labelRequests!;
  const cache = useQueryClient();
  const toast = useToast();
  // 목록을 다시 읽는 동안에는 결과를 먼저 알리고 단추를 잠가 둔다
  const withdraw = useMutationWithError<void, LabelRequestView>({
    mutationFn: () => api.withdraw(projectId, request.id, ''),
    onSuccess: () => toast(S.withdrawn),
    onSettled: () =>
      Promise.all([
        cache.invalidateQueries({ queryKey: requestsKey(projectId) }),
        // 고쳐 달라는 요청을 취소하면 요청하기 전의 표시로 돌아간다
        cache.invalidateQueries({ queryKey: keys.dataset(projectId) }),
      ]),
  });
  return (
    <>
      {request.canWithdraw && (
        <LinkButton disabled={withdraw.isPending} onClick={() => withdraw.mutate()}>
          {S.withdraw}
        </LinkButton>
      )}
      {withdraw.error && <FormError>{withdraw.error.message}</FormError>}
    </>
  );
}

/** 크게 보기 안의 확인 요청: 마지막 요청의 상태와 요청 단추. 사진을 넘기면 그 사진의 것으로 바뀐다. */
export function PhotoLabelRequest({
  projectId,
  photoId,
  mistake = true,
}: {
  projectId: string;
  photoId: string;
  /** 맞힌 사진에는 요청 단추를 두지 않고 이미 있는 요청의 상태만 보인다 */
  mistake?: boolean;
}) {
  const { latest, supported, complete, query } = useLabelRequests(projectId);
  const api = useApi().labelRequests;
  const can = useCanAsk(projectId);
  const listed = latest.get(photoId);
  // 목록에 없으면 그 사진 하나만 다시 묻는다. 답을 받기 전에는 요청 단추를 두지 않는다.
  const own = useQuery({
    queryKey: [...requestsKey(projectId), 'photo', photoId],
    queryFn: () => api!.photo(projectId, photoId),
    enabled: supported && !listed && !complete && !query.isPending,
  });
  const request = listed ?? own.data?.request ?? undefined;
  const known = Boolean(listed) || complete || Boolean(own.data);
  if (!supported || (!request && !(can && mistake && known))) return null;
  return (
    <div className="label-request-slot">
      {request && <RequestNote projectId={projectId} request={request} />}
      {can && mistake && known && request?.state !== 'open' && (
        <AskLabelButton key={photoId} projectId={projectId} photoId={photoId} />
      )}
    </div>
  );
}

export function AskLabelButton({
  projectId,
  photoId,
  suggested,
  disabled,
}: {
  projectId: string;
  photoId: string;
  suggested?: string;
  disabled?: boolean;
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button size="sm" disabled={disabled} onClick={() => setOpen(true)}>
        {M.open}
      </Button>
      {open && (
        <AskLabelDialog
          projectId={projectId}
          photo={{ id: photoId, suggested }}
          onClose={() => setOpen(false)}
        />
      )}
    </>
  );
}

/** 여러 장을 한 번에 양품으로 옮기려다 거절된 경우: 놓친 불량만 요청하고 나머지는 옮긴다. */
export interface AskBatch {
  photos: { photoId: string; revision: number }[];
  label: string;
  rest: number;
  /** 놓친 불량이 어느 사진인지 창에서 바로 본다 */
  pictures?: { id: string; file: string; url: string }[];
}

/** 창에 함께 보이는 사진 수. 나머지는 장수로 적혀 있다. */
const ASK_PICTURES = 4;

/**
 * 이름표 확인 요청 창. 지금 이름표와 제안, 사유를 적어 다른 사람에게 맡긴다.
 * 이름표는 여기서 바뀌지 않는다. 확정은 다른 사람이 오늘 화면에서 사진을 열어 한다.
 */
export function AskLabelDialog({
  projectId,
  photo,
  batch,
  onClose,
  onSent,
}: {
  projectId: string;
  photo?: { id: string; suggested?: string };
  batch?: AskBatch;
  onClose: () => void;
  onSent?: () => void;
}) {
  const api = useApi().labelRequests!;
  const task = useProject(projectId).data?.task;
  const shared = Boolean(useCapabilities().teamSettings);
  const cache = useQueryClient();
  const toast = useToast();
  const returnFocus = useDialogReturnFocus(true);
  const id = useId();
  const [reason, setReason] = useState('');
  const [picked, setPicked] = useState<string | null>(null);
  const check = useQuery({
    queryKey: [...requestsKey(projectId), 'photo', photo?.id],
    queryFn: () => api.photo(projectId, photo!.id),
    enabled: Boolean(photo),
    // 다른 사람이 방금 고친 이름표로 요청하지 않도록 열 때마다 읽는다
    staleTime: 0,
    gcTime: 0,
  });
  const data = check.isFetching ? undefined : check.data;
  const proposals = data?.proposals ?? [];
  const labelled = proposals.some((p) => p.kind === 'label');
  const suggested = proposals.find((p) => p.label && p.label === photo?.suggested)?.label;
  const only = proposals.length === 1 ? (proposals[0]!.label ?? proposals[0]!.kind) : null;
  const chosen = picked ?? suggested ?? only ?? '';
  const proposal: LabelProposal | undefined = batch
    ? { kind: 'label', label: batch.label }
    : proposals.find((p) => (p.label ?? p.kind) === chosen);
  // 여러 장 가운데 이미 확인을 기다리는 사진은 다시 요청하지 않는다
  const { latest, query: requests } = useLabelRequests(projectId);
  const asked = batch?.photos.filter((p) => latest.get(p.photoId)?.state !== 'open') ?? [];
  const already = (batch?.photos.length ?? 0) - asked.length;
  const restOnly = Boolean(batch) && asked.length === 0;
  const waiting = data?.request?.state === 'open' ? data.request : null;
  const clean = reason.trim();
  const send = useMutationWithError<void, Awaited<ReturnType<typeof api.ask>> | { items: [] }>({
    mutationFn: async () =>
      restOnly
        ? { items: [] }
        : api.ask(projectId, {
            photos: batch ? asked : [{ photoId: data!.photoId, revision: data!.revision }],
            proposal: proposal!,
            reason: clean,
          }),
    onSuccess: (made) => {
      if (made.items.length) toast(M.sent(made.items.length));
      onClose();
      onSent?.();
    },
    onError: () => {
      if (photo) void check.refetch();
    },
    onSettled: () =>
      Promise.all([
        cache.invalidateQueries({ queryKey: [...requestsKey(projectId), 'all'] }),
        cache.invalidateQueries({ queryKey: [...requestsKey(projectId), 'page'] }),
        cache.invalidateQueries({ queryKey: [...requestsKey(projectId), 'photo'] }),
        cache.invalidateQueries({ queryKey: ['review-queue', projectId] }),
      ]),
  });
  const blocked = batch
    ? requests.isPending || (restOnly && !batch.rest)
    : !data || data.unconfirmed || Boolean(waiting);
  const ready =
    !blocked && Boolean(proposal) && (restOnly || clean.length >= M.minReason) && !send.isPending;
  return (
    <AlertDialog.Root open onOpenChange={(next) => !next && onClose()}>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="overlay" />
        <AlertDialog.Content
          className="dialog-base modal"
          onCloseAutoFocus={returnFocus}
          // 크게 보기 위에 열린 창의 글자 입력이 사진 넘기기 단축키로 전달되지 않게 한다
          onKeyDown={(e) => e.stopPropagation()}
        >
          <form
            className="modal-in"
            onSubmit={(e) => {
              e.preventDefault();
              if (ready) send.mutate();
            }}
          >
            <AlertDialog.Title asChild>
              <h2>{M.title}</h2>
            </AlertDialog.Title>
            <AlertDialog.Description asChild>
              <div className="stack">
                <p>{M.effect}</p>
                {!shared && <p className="small">{M.single}</p>}
              </div>
            </AlertDialog.Description>
            {batch ? (
              <div className="stack">
                <p>
                  <strong>{M.photos(batch.photos.length)}</strong>{' '}
                  <Pill tone="bad">{M.missed}</Pill> {M.proposal}: {batch.label}
                </p>
                {batch.pictures && batch.pictures.length > 0 && (
                  <ul
                    className="ask-pictures"
                    data-alone={batch.pictures.length === 1 || undefined}
                  >
                    {batch.pictures.slice(0, ASK_PICTURES).map((p) => (
                      <li key={p.id}>
                        <img src={p.url} alt={p.file} />
                        <span className="small mono">{p.file}</span>
                      </li>
                    ))}
                  </ul>
                )}
                {already > 0 && <p className="small">{M.already(already)}</p>}
                {batch.rest > 0 && (
                  <p className="small">{restOnly ? M.restOnly(batch.rest) : M.rest(batch.rest)}</p>
                )}
              </div>
            ) : check.error ? (
              <FormError>{check.error.message}</FormError>
            ) : !data ? (
              <p className="small muted" role="status">
                {common.loading}
              </p>
            ) : (
              <>
                <dl className="ask-facts">
                  <dt>{M.current}</dt>
                  <dd>
                    <strong>{originalText(task, data.current)}</strong>{' '}
                    {data.missed && <Pill tone="bad">{M.missed}</Pill>}
                  </dd>
                  <dd className="small mono">{data.photoName}</dd>
                  {data.evaluatedLabel && data.evaluatedLabel !== data.current.label && (
                    <dd className="small">{M.evaluated(labelName(task, data.evaluatedLabel))}</dd>
                  )}
                </dl>
                {waiting ? (
                  <RequestNote projectId={projectId} request={waiting} />
                ) : data.unconfirmed ? (
                  <p role="status">{M.unconfirmed}</p>
                ) : labelled ? (
                  <label className="field" htmlFor={id + '-label'}>
                    <span className="flabel">{M.proposalLabel}</span>
                    <select
                      id={id + '-label'}
                      className="input"
                      value={chosen}
                      onChange={(e) => setPicked(e.target.value)}
                    >
                      {!chosen && <option value="">{M.choose}</option>}
                      {proposals.map((p) => (
                        <option key={p.label} value={p.label ?? ''}>
                          {labelName(task, p.label ?? '')}
                        </option>
                      ))}
                    </select>
                  </label>
                ) : (
                  <fieldset className="ask-choice">
                    <legend className="flabel">{M.proposal}</legend>
                    {proposals.map((p) => (
                      <label key={p.kind} className="check">
                        <input
                          type="radio"
                          name={id + '-kind'}
                          checked={chosen === p.kind}
                          onChange={() => setPicked(p.kind)}
                        />
                        <span>
                          {p.kind === 'revise' ? M.revise : M.noDefect}
                          <span className="hint">
                            {p.kind === 'revise' ? M.reviseHint : M.noDefectHint}
                          </span>
                        </span>
                      </label>
                    ))}
                  </fieldset>
                )}
              </>
            )}
            {!blocked && !restOnly && (
              <label className="field" htmlFor={id + '-reason'}>
                <span className="flabel">{M.reason}</span>
                <textarea
                  id={id + '-reason'}
                  className="input"
                  maxLength={500}
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  aria-describedby={id + '-hint'}
                />
                <span className="hint" id={id + '-hint'}>
                  {M.reasonHint}
                </span>
              </label>
            )}
            {send.error && <FormError>{send.error.message}</FormError>}
            <div className="modal-acts">
              <AlertDialog.Cancel asChild>
                <Button type="button">{M.cancel}</Button>
              </AlertDialog.Cancel>
              {!waiting && !(restOnly && !batch?.rest) && (
                <Button type="submit" variant="primary" disabled={!ready}>
                  {restOnly ? M.moveRest : M.submit}
                </Button>
              )}
            </div>
          </form>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}
