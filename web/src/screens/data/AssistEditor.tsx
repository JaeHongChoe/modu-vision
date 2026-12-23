import { useStagePhoto } from '../../components/useStagePhoto';
import { KeyHelp } from './KeyHelp';
import { photoWork as W } from '../../messages.photowork';
import {
  useImperativeHandle,
  useRef,
  useState,
  type Ref,
  type PointerEvent,
  type ReactNode,
} from 'react';
import { useQuery } from '@tanstack/react-query';
import { ApiError, useApi, type Photo } from '../../api';
import type { Prompt, SmartProposal } from '../../api/generated';
import { Button } from '../../components/Button';
import { ZoomStage } from '../../components/ZoomStage';
import { boxColorStyle } from '../../domain/boxColors';
import { photoRenditions } from '../../domain/photoRenditions';
import { assist as M } from '../../messages.assist';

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
  acceptPending: Ref<() => Promise<boolean>>;
  disabled: boolean;
  children: ReactNode;
  onMode: (active: boolean) => void;
  onBusy: (v: boolean) => void;
  revision: number;
  beforeAccept?: () => Promise<void>;
  onAccepted: (proposal: SmartProposal, revision: number) => void;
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
  disabled,
  children,
  revision,
  beforeAccept,
  onAccepted,
  onBusy,
  onMode,
}: Props) {
  const { smart, site, drafts } = useApi();
  const inventory = useQuery({
    queryKey: ['gpus'],
    queryFn: () => site!.getGpus(),
    enabled: !!site && allowed && active,
  });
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
  const [local, setLocal] = useState<SmartProposal | null | undefined>();
  const start = useRef<Point | null>(null);
  const [cursor, setCursor] = useState<Point | null>(null);
  const guard = useRef(false);
  const hovering = useRef(false);
  const read = useQuery({
    queryKey: ['smart-proposal', project, photo.id],
    queryFn: () => smart!.read(project, photo.id),
    enabled: active && !!smart,
    retry: false,
    refetchOnWindowFocus: false,
    staleTime: 0,
  });
  const proposal = local === undefined ? read.data : local;
  const size = photo.original;

  const renditions = photoRenditions(photo);
  const image = useStagePhoto(photo.id, renditions.base, active && !photo.inputIssue);
  const blocked = disabled || missing || busy || read.isFetching || !!read.error || !image.ready;
  const run = async (fn: () => Promise<void>) => {
    if (guard.current || !allowed || blocked) return false;
    guard.current = true;
    setBusy(true);
    onBusy(true);
    setError('');
    try {
      await fn();
      return true;
    } catch (e) {
      setError(
        e instanceof ApiError && e.code === 'smartlabel_unavailable'
          ? M.unavailable
          : e instanceof Error
            ? e.message
            : M.failed,
      );
      return false;
    } finally {
      guard.current = false;
      setBusy(false);
      onBusy(false);
    }
  };
  const apply = async (accept: boolean) => {
    if (!proposal || !smart || !allowed) throw new Error(M.cannotApply);
    if (accept && proposal.revision !== revision) throw new Error(M.photoChanged);
    if (accept) await beforeAccept?.();
    const result = await smart.decide(project, photo.id, proposal.id, {
      action: accept ? 'accept' : 'reject',
      label,
    });
    if (accept) {
      await onAccepted(proposal, result.revision);
    }
    setLocal(null);
    setRemove(false);
  };
  const decide = (accept: boolean) => run(() => apply(accept));
  useImperativeHandle(
    acceptPending,
    () => async () =>
      !active || (!guard.current && !read.isFetching && (!proposal || (await decide(true)))),
  );
  if (photo.inputIssue)
    return (
      <div className="editor-input-issue" role="status">
        <div>
          <b>{photo.file}</b>
          <p>{W.format.reason[photo.inputIssue]}</p>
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
    void run(async () => {
      if (proposal && dragged) await apply(true);
      setLocal(await smart.prompt(project, photo.id, { ...body, tile }));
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
            setLocal(undefined);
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
              start.current = null;
              setDraft(null);
            }}
          >
            <div
              className="stage"
              tabIndex={0}
              role="group"
              aria-label={M.stageAria}
              onPointerDown={(e) => {
                if (blocked || !e.isPrimary || e.button !== 0) return;
                e.currentTarget.focus();
                e.currentTarget.setPointerCapture(e.pointerId);
                start.current = point(e);
              }}
              onPointerMove={(e) => {
                if (start.current) setDraft([start.current, point(e)]);
              }}
              onPointerUp={(e) => {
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
            {!missing && (
              <p>
                {M.lead}
                {inventory.data?.devices.length === 0 ? M.cpuOnly : M.cpuMaybe}
              </p>
            )}
            <p role={missing ? 'alert' : 'status'}>
              {missing
                ? M.unavailable
                : error ||
                  read.error?.message ||
                  (busy || read.isFetching ? M.busy : proposal ? M.ready : M.first)}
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
