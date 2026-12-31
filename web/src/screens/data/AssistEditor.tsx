import { useChangedSuggestions } from '../../components/useChangedSuggestions';
import { useStagePhoto } from '../../components/useStagePhoto';
import { KeyHelp } from './KeyHelp';
import { photoWork as W } from '../../messages.photowork';
import {
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
  type Ref,
  type PointerEvent,
  type ReactNode,
} from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { beginRequest, storeWrite, useQuery } from '../../api/cacheWrite';
import { ApiError, useApi, useReloadEditedPhoto, type Photo } from '../../api';
import type { Prompt, SmartProposal } from '../../api/generated';
import { Button } from '../../components/Button';
import { ZoomStage } from '../../components/ZoomStage';
import { boxColorStyle } from '../../domain/boxColors';
import { photoRenditions } from '../../domain/photoRenditions';
import { assist as M } from '../../messages.assist';
import type { AssistLeave } from './useAssistLeave';
import { useRefusedDrag } from './useDrawnEarly';
import type { EarlyCause } from '../../messages.labeledit';

/** 이 시간이 지나도 제안이 오지 않으면 기다리지 않아도 된다고 알린다 */
const LATE_MS = 5000;

type Point = [number, number];
interface Props {
  project: string;
  photo: Photo;
  /** 편집기와 배율·자리를 잇는 이름 */
  viewKey: string;
  label: string;
  classes: string[];
  mask?: boolean;
  allowed: boolean;
  active: boolean;
  /** 사진을 떠날 때 부른다: 남은 제안을 채택하고, 채택하지 못했으면 그 까닭을 돌려준다 */
  acceptPending: Ref<() => Promise<AssistLeave>>;
  /** 방금 떠난 사진의 제안을 채택하지 않은 까닭 (다음 동작까지 보인다) */
  note?: string;
  /** 이 사진에 아직 저장하지 않은 변경이 있다 */
  changed?: boolean;
  disabled: boolean;
  children: ReactNode;
  onMode: (active: boolean) => void;
  onBusy: (v: boolean) => void;
  revision: number;
  beforeAccept?: () => Promise<void>;
  onAccepted: (proposal: SmartProposal, revision: number) => void;
  /** 기다리면 풀리는 이유로 끈 박스를 받지 않았다 */
  onRefused: (cause: EarlyCause) => void;
}
export function AssistEditor({
  project,
  photo,
  viewKey,
  label,
  classes,
  mask,
  allowed,
  active,
  acceptPending,
  note,
  changed = false,
  disabled,
  children,
  revision,
  beforeAccept,
  onAccepted,
  onRefused,
  onBusy,
  onMode,
}: Props) {
  const { smart, drafts } = useApi();
  const qc = useQueryClient();
  const { mutate: reload } = useReloadEditedPhoto(project);
  // 도구를 고른 때에 이 서버가 제안을 만들 수 있는지 안다. 첫 박스를 그린 뒤에야 알리지 않는다 (초안과 같은 조회).
  const engines = useQuery({
    queryKey: ['label-drafts', project, 'engines'],
    queryFn: () => drafts!.engines(project),
    enabled: !!drafts && allowed && active,
  });
  const missing = engines.data !== undefined && engines.data.outline.engine !== 'sam';
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [remove, setRemove] = useState(false);
  const [tile, setTile] = useState(false);
  const [draft, setDraft] = useState<[Point, Point] | null>(null);
  /** 제안을 기다리는 중. 채택·제외(busy)와 달리 아무것도 잠그지 않는다: 도구를 끄거나 다른 사진으로 갈 수 있다. */
  const [waiting, setWaiting] = useState(false);
  const [late, setLate] = useState(false);
  /** 이 사진의 표시가 바뀌어 앞서 만든 제안을 거두었다 */
  const [gone, setGone] = useState(false);
  /** 지금 기다리는 요청. 도구를 끄거나 사진을 떠나면 앞선 요청의 결과를 이 화면에 알리지 않는다. */
  const turn = useRef(0);
  /** 거두는 요청. 새 제안은 그 뒤에 청한다: 서버는 만드는 사이 남은 제안이 바뀌면 새 제안을 거절한다. */
  const withdrawn = useRef<Promise<unknown>>(undefined);
  const start = useRef<Point | null>(null);
  const [cursor, setCursor] = useState<Point | null>(null);
  const guard = useRef(false);
  const hovering = useRef(false);
  const proposalKey = ['smart-proposal', project, photo.id];
  const read = useQuery({
    queryKey: proposalKey,
    queryFn: () => smart!.read(project, photo.id),
    enabled: active && !!smart,
    retry: false,
    refetchOnWindowFocus: false,
    staleTime: 0,
  });
  // 다시 읽는 동안에는 전에 읽어 둔 제안을 보이지 않는다: 보이지 않은 제안은 사진을 옮겨도 채택하지 않는다.
  const latest = (read.isSuccess && !read.isFetching && read.data) || null;
  // 제안은 만든 때의 표시에 대한 것이다. 사진의 표시가 바뀌었으면 채택하지 않고, 사람을 붙잡지도 않는다.
  const outdated = !!latest && !busy && (changed || latest.revision !== revision);
  const proposal = outdated ? null : latest;
  const suggestion = useChangedSuggestions(
    active ? photo.id : undefined,
    read.isFetching
      ? undefined
      : proposal
        ? mask
          ? proposal.maskPng
          : proposal.tightBox.join(',')
        : '',
    setError,
  );
  const spentId = outdated && latest.revision < revision ? latest.id : null;
  const aheadId = outdated && latest.revision > revision ? latest.id : null;
  const replaced = proposal?.replaces?.filter((c) => c !== label) ?? [];
  const size = photo.original;

  const renditions = photoRenditions(photo);
  const image = useStagePhoto(photo.id, renditions.base, active && !photo.inputIssue);
  const asking = waiting || read.isFetching;
  const blocked = disabled || missing || busy || asking || !!read.error || !image.ready;
  /** 도구가 없거나 읽지 못했거나 사진을 받지 못한 이유는 화면에 이미 있다. */
  const early: EarlyCause | null =
    !blocked || missing || read.error || image.failed
      ? null
      : !image.ready
        ? 'photo'
        : asking
          ? 'proposal'
          : 'saving';
  const refusedDrag = useRefusedDrag(onRefused);
  /**
   * 서버가 지금 가진 제안. 기다리던 화면을 떠난 뒤에 온 답도 여기에 두어, 그 사진으로 돌아오면 보인다. since는 그 답을 낸 요청이
   * 시작한 차례다: 그 뒤에 물은 답이나 정한 것이 이미 있으면 넣지 않고 다시 읽는다. 거절한 제안이 그 전에 물은 답으로 돌아오지
   * 않는다 (V56).
   */
  const keep = (value: SmartProposal | null, since: number, reread = true) => {
    const stored = storeWrite(qc, proposalKey, value, { since, reread }) !== undefined;
    if (stored)
      suggestion.expectLocal(value ? (mask ? value.maskPng : value.tightBox.join(',')) : '');
    return stored;
  };
  /** 쓸 수 없는 제안을 서버에서도 거둔다. 거두지 못하면 사진을 다시 열 때 다시 거둔다. */
  const withdraw = (id: string) => {
    setGone(true);
    // 거두는 요청이 서버에 닿기 전에 다시 읽으면 거둔 제안이 돌아온다. 끝낸 조회를 다시 읽지 않는다.
    keep(null, beginRequest(), false);
    withdrawn.current = smart
      ?.decide(project, photo.id, id, { action: 'reject' })
      .catch(() => undefined);
  };
  useEffect(() => {
    if (spentId) withdraw(spentId);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 제안마다 한 번만 거둔다
  }, [spentId]);
  // 이 화면이 읽은 뒤에 다른 사람이 저장한 표시로 만든 제안이다. 그 표시를 먼저 받아 보인다.
  useEffect(() => {
    if (aheadId && !changed) reload(photo.id);
  }, [aheadId, changed, photo.id, reload]);
  useEffect(() => {
    if (!asking) return;
    const timer = setTimeout(() => setLate(true), LATE_MS);
    return () => {
      clearTimeout(timer);
      setLate(false);
    };
  }, [asking]);
  const forget = () => {
    turn.current++;
    setWaiting(false);
  };
  useEffect(
    () => () => {
      turn.current++;
    },
    [],
  );
  const said = (e: unknown) =>
    e instanceof ApiError && e.code === 'smartlabel_unavailable'
      ? M.unavailable
      : e instanceof Error
        ? e.message
        : M.failed;
  const run = async <T,>(fn: () => Promise<T>) => {
    if (guard.current || !allowed || blocked) return undefined;
    guard.current = true;
    setBusy(true);
    onBusy(true);
    setError('');
    try {
      return await fn();
    } catch (e) {
      setError(said(e));
      return undefined;
    } finally {
      guard.current = false;
      setBusy(false);
      onBusy(false);
    }
  };
  const apply = async (accept: boolean) => {
    if (!proposal || !smart || !allowed) throw new Error(M.cannotApply);
    if (accept) await beforeAccept?.();
    setRemove(false);
    const since = beginRequest();
    try {
      const result = await smart.decide(project, photo.id, proposal.id, {
        action: accept ? 'accept' : 'reject',
        label,
      });
      if (accept) await onAccepted(proposal, result.revision);
      keep(null, since);
      return 'done';
    } catch (e) {
      if (accept && e instanceof ApiError && e.code === 'label_request_open') {
        setError(said(e));
        return 'left';
      }
      // 다른 사람이 먼저 이 사진의 표시를 바꿨거나 이 제안을 처리했다.
      if (!(e instanceof ApiError) || !['revision_conflict', 'not_found'].includes(e.code)) throw e;
      if (accept) withdraw(proposal.id);
      else void qc.invalidateQueries({ queryKey: proposalKey });
      reload(photo.id);
      return 'void';
    }
  };
  const decide = (accept: boolean) =>
    suggestion.refused() ? Promise.resolve('stay' as const) : run(() => apply(accept));
  useImperativeHandle(acceptPending, () => async (): Promise<AssistLeave> => {
    if (!active) return 'go';
    if (guard.current) return 'stay';
    if (waiting) return 'left';
    if (outdated || gone) return 'void';
    if (!proposal) return 'go';
    if (disabled || missing) return 'left';
    const done = await decide(true);
    return done === 'done' ? 'go' : (done ?? 'stay');
  });
  if (photo.inputIssue)
    return (
      <div className="editor-input-issue" role="status">
        <div>
          <b>{photo.file}</b>
          <p>{W.format.reason[photo.inputIssue]}</p>
          {active && note && <p>{note}</p>}
        </div>
      </div>
    );
  if (!allowed || !smart || !size) return <>{children}</>;
  const { width, height } = size;
  const point = (e: PointerEvent<HTMLDivElement>): Point => {
    const rect = e.currentTarget.getBoundingClientRect();
    return [
      Math.round(Math.min(width - 1, Math.max(0, ((e.clientX - rect.left) * width) / rect.width))),
      Math.round(
        Math.min(height - 1, Math.max(0, ((e.clientY - rect.top) * height) / rect.height)),
      ),
    ];
  };
  const ask = async (body: Prompt) => {
    const mine = ++turn.current;
    setWaiting(true);
    try {
      await withdrawn.current;
      const since = beginRequest();
      const next = await smart.prompt(project, photo.id, body);
      // 새 제안이 왔으니 거둔 제안의 문장은 끝난다. 남으면 새 제안이 바꿀 종류를 가리고, 사진을 옮길 때 채택하지 않는다.
      if (keep(next, since)) setGone(false);
    } catch (e) {
      if (mine !== turn.current) return;
      if (e instanceof ApiError && e.code === 'revision_conflict') {
        setError(M.promptLost);
        reload(photo.id);
        void qc.invalidateQueries({ queryKey: proposalKey });
      } else setError(said(e));
    } finally {
      if (mine === turn.current) setWaiting(false);
    }
  };
  const submit = ([x, y]: Point, [r, b]: Point, subtract: boolean) => {
    start.current = null;
    setDraft(null);
    const dragged = Math.abs(x - r) > 1 && Math.abs(y - b) > 1;
    const body: Prompt = dragged
      ? { box: [Math.min(x, r), Math.min(y, b), Math.max(x, r), Math.max(y, b)] }
      : {
          [proposal && (remove || subtract) ? 'negative' : 'positive']: [[r, b]],
          refine: !!proposal,
        };
    if (proposal && dragged && suggestion.refused()) return;
    setGone(false);
    void run(async () => {
      if (proposal && dragged) await apply(true);
      return true;
    }).then((ok) => {
      if (ok) void ask({ ...body, tile });
    });
  };
  const box = draft
    ? ([
        Math.min(draft[0][0], draft[1][0]),
        Math.min(draft[0][1], draft[1][1]),
        Math.abs(draft[0][0] - draft[1][0]),
        Math.abs(draft[0][1] - draft[1][1]),
      ] as const)
    : proposal?.tightBox;
  return (
    <>
      <div className="row assist-toggle-row">
        <Button
          size="sm"
          aria-pressed={active}
          disabled={busy || (!active && (disabled || !label))}
          title={M.toggleTitle}
          onClick={() => {
            forget();
            // 켤 때 지우면, 도구를 끈 사이에 거둔 제안을 말하지 않는다.
            if (active) setGone(false);
            setError('');
            onMode(!active);
          }}
        >
          {M.toggle}
        </Button>
      </div>
      {!active ? (
        children
      ) : (
        <div
          className="assist-pane"
          onKeyDown={(e) => {
            if (
              e.altKey ||
              e.metaKey ||
              e.ctrlKey ||
              e.repeat ||
              e.target instanceof HTMLInputElement
            )
              return;
            const k = e.key.toLowerCase();
            if (
              proposal &&
              (k === 'a' ||
                k === 'r' ||
                k === 'escape' ||
                (k === 'enter' && e.target === e.currentTarget.querySelector('.stage')))
            ) {
              e.preventDefault();
              decide(k === 'a' || k === 'enter');
            }
          }}
        >
          <ZoomStage
            image={{ width, height }}
            src={renditions.base}
            baseLongSide={renditions.baseLongSide}
            detailSrc={renditions.detail}
            alt={photo.file}
            name={photo.file}
            mode="editor"
            stable
            notice={image.notice}
            {...image.stage}
            adjustScope={mask ? 'mask-editor' : 'detection-editor'}
            rememberKey={viewKey}
            onGestureStart={() => {
              refusedDrag.cancel();
              start.current = null;
              setDraft(null);
            }}
          >
            <div
              className="stage"
              tabIndex={0}
              role="group"
              aria-label={M.stageAria}
              aria-busy={(!image.ready && !image.failed) || early !== null}
              onPointerDown={(e) => {
                refusedDrag.press(e, early);
                if (blocked || !e.isPrimary || e.button !== 0) return;
                e.currentTarget.focus();
                e.currentTarget.setPointerCapture(e.pointerId);
                start.current = point(e);
              }}
              onPointerMove={(e) => {
                if (start.current) setDraft([start.current, point(e)]);
              }}
              onPointerUp={(e) => {
                refusedDrag.release(e, start.current ? early : null);
                if (start.current && !blocked) submit(start.current, point(e), e.shiftKey);
              }}
              onKeyDown={(e) => {
                if (blocked || e.ctrlKey || e.metaKey || e.altKey) return;
                const pos: Point = cursor ?? [Math.floor(width / 2), Math.floor(height / 2)];
                const step = e.shiftKey ? 10 : 1;
                const delta: Record<string, Point> = {
                  ArrowLeft: [-step, 0],
                  ArrowRight: [step, 0],
                  ArrowUp: [0, -step],
                  ArrowDown: [0, step],
                };
                const d = delta[e.key];
                if (d) {
                  e.preventDefault();
                  const next: Point = [
                    Math.max(0, Math.min(width - 1, pos[0] + d[0])),
                    Math.max(0, Math.min(height - 1, pos[1] + d[1])),
                  ];
                  setCursor(next);
                  if (start.current) setDraft([start.current, next]);
                } else if (e.key === ' ' && (!hovering.current || start.current || cursor)) {
                  // 포인터가 사진 위에 있으면 Space는 사진 보기의 이동(Space+끌기)이다.
                  e.preventDefault();
                  e.stopPropagation();
                  if (start.current) submit(start.current, pos, e.shiftKey);
                  else {
                    start.current = pos;
                    setCursor(pos);
                    setDraft([pos, pos]);
                  }
                }
              }}
              onPointerEnter={() => (hovering.current = true)}
              onPointerLeave={() => (hovering.current = false)}
              onLostPointerCapture={() => {
                refusedDrag.cancel();
                start.current = null;
                setDraft(null);
              }}
            >
              {cursor && (
                <span
                  aria-hidden="true"
                  style={{
                    position: 'absolute',
                    left: (100 * cursor[0]) / width + '%',
                    top: (100 * cursor[1]) / height + '%',
                    transform: 'translate(-50%,-50%)',
                    color: 'var(--accent)',
                  }}
                >
                  ✛
                </span>
              )}
              {mask && proposal && !draft && (
                <svg
                  className="layer"
                  width="100%"
                  height="100%"
                  viewBox={`0 0 ${width} ${height}`}
                  aria-hidden="true"
                >
                  <defs>
                    <mask id="assist-area">
                      <image
                        width={width}
                        height={height}
                        href={'data:image/png;base64,' + proposal.maskPng}
                      />
                    </mask>
                  </defs>
                  <rect
                    width={width}
                    height={height}
                    fill="var(--accent)"
                    opacity=".4"
                    mask="url(#assist-area)"
                  />
                  {proposal.polygons.map((p, i) => (
                    <polygon
                      key={i}
                      points={p.map((v) => v.join(',')).join(' ')}
                      fill="none"
                      stroke="var(--accent)"
                      strokeDasharray="6 4"
                      strokeWidth="2"
                      vectorEffect="non-scaling-stroke"
                    />
                  ))}
                </svg>
              )}
              {box && (!mask || draft) && (
                <div
                  className="box proposal"
                  style={{
                    ...boxColorStyle(classes, label),
                    left: (100 * box[0]) / width + '%',
                    top: (100 * box[1]) / height + '%',
                    width: (100 * box[2]) / width + '%',
                    height: (100 * box[3]) / height + '%',
                  }}
                />
              )}
            </div>
          </ZoomStage>
          {/* 안내와 진행 상태는 사진 아래에 둔다: 사진을 가리지 않고, 문장이 바뀌어도 사진 칸이 움직이지 않는다 */}
          <div className="assist-status">
            {note ? (
              <p role="status">{note}</p>
            ) : (
              !missing && (
                <p>
                  {M.lead}
                  {engines.data?.outline.device === 'cpu' && M.cpuOnly}
                </p>
              )
            )}
            <p role={missing ? 'alert' : 'status'}>
              {missing
                ? M.unavailable
                : error ||
                  read.error?.message ||
                  (late
                    ? M.late
                    : gone || (outdated && !aheadId)
                      ? M.gone
                      : aheadId
                        ? M.photoChanged
                        : busy || asking
                          ? M.busy
                          : replaced.length
                            ? M.replaces(replaced, label)
                            : proposal
                              ? M.ready
                              : M.first)}
            </p>
          </div>
          <div className="assist-actions">
            <Button size="sm" disabled={blocked || !proposal} onClick={() => decide(true)}>
              {M.accept} <kbd>A</kbd>
            </Button>
            <Button size="sm" disabled={blocked || !proposal} onClick={() => decide(false)}>
              {M.reject} <kbd>R</kbd>
            </Button>
            <label>
              <input
                type="checkbox"
                disabled={blocked || !proposal}
                checked={remove}
                onChange={(e) => setRemove(e.target.checked)}
              />{' '}
              {M.subtract}
            </label>
            {Math.max(width, height) > 1024 && (
              <label>
                <input
                  type="checkbox"
                  checked={tile}
                  disabled={blocked}
                  onChange={(e) => setTile(e.target.checked)}
                />{' '}
                {M.tile}
              </label>
            )}
            <KeyHelp
              screen="assistEditor"
              viewer="editor"
              rows={[[...M.keys.move], [...M.keys.space], [...M.keys.accept], [...M.keys.reject]]}
            />
          </div>
        </div>
      )}
    </>
  );
}
