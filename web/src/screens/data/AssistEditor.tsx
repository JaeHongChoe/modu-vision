import { KeyHelp } from './KeyHelp';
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
import { PhotoView } from '../../components/PhotoView';
import { boxColorStyle } from '../../domain/boxColors';

type Point = [number, number];
interface Props {
  project: string;
  photo: Photo;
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
  const { smart, site } = useApi();
  const inventory = useQuery({
    queryKey: ['gpus'],
    queryFn: () => site!.getGpus(),
    enabled: !!site && allowed && active,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [remove, setRemove] = useState(false);
  const [tile, setTile] = useState(false);
  const [draft, setDraft] = useState<[Point, Point] | null>(null);
  const [local, setLocal] = useState<SmartProposal | null | undefined>();
  const start = useRef<Point | null>(null);
  const [cursor, setCursor] = useState<Point | null>(null);
  const guard = useRef(false);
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

  const blocked = disabled || busy || read.isFetching || !!read.error;
  const run = async (fn: () => Promise<void>) => {
    if (guard.current || !allowed || disabled) return false;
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
          ? '서버에서 보조 도구를 사용할 수 없습니다. 보조 도구를 끄고 직접 표시할 수 있습니다.'
          : e instanceof Error
            ? e.message
            : '제안을 처리하지 못했습니다.',
      );
      return false;
    } finally {
      guard.current = false;
      setBusy(false);
      onBusy(false);
    }
  };
  const apply = async (accept: boolean) => {
    if (!proposal || !smart || !allowed) throw new Error('제안을 처리할 수 없습니다.');
    if (accept && proposal.revision !== revision)
      throw new Error('사진이 변경되었습니다. 사진을 다시 열고 제안을 확인하십시오.');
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
      <div className="row">
        <Button
          size="sm"
          aria-pressed={active}
          disabled={busy || (!active && (disabled || !label))}
          onClick={() => {
            setLocal(undefined);
            setError('');
            onMode(!active);
          }}
        >
          보조 도구
        </Button>
      </div>
      {!active ? (
        children
      ) : (
        <div
          className="stack"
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
          <p className="small muted">
            대략 그린 박스로 결함 영역을 추정합니다. 다음 박스를 그리거나 사진을 옮기면 채택합니다.
            제외하려면 R을 누르세요.
            {inventory.data?.devices.length === 0
              ? ' 이 서버는 CPU를 사용해 제안을 만드는 데 시간이 더 걸립니다.'
              : ' CPU로 추론하면 제안을 만드는 데 시간이 더 걸립니다.'}
          </p>
          <div
            className="stage"
            style={{ aspectRatio: width / height, width: `min(100%, ${(620 * width) / height}px)` }}
            tabIndex={0}
            role="group"
            aria-label="결함 제안 영역"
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
              } else if (e.key === ' ') {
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
            onLostPointerCapture={() => {
              start.current = null;
              setDraft(null);
            }}
          >
            <PhotoView photo={photo} fullImage />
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
          <div className="row">
            <Button size="sm" disabled={blocked || !proposal} onClick={() => decide(true)}>
              채택 <kbd>A</kbd>
            </Button>
            <Button size="sm" disabled={blocked || !proposal} onClick={() => decide(false)}>
              제외 <kbd>R</kbd>
            </Button>
            <label>
              <input
                type="checkbox"
                disabled={blocked || !proposal}
                checked={remove}
                onChange={(e) => setRemove(e.target.checked)}
              />{' '}
              누른 부분 제외
            </label>
            {Math.max(width, height) > 1024 && (
              <label>
                <input
                  type="checkbox"
                  checked={tile}
                  disabled={blocked}
                  onChange={(e) => setTile(e.target.checked)}
                />{' '}
                주변만 자세히 보기
              </label>
            )}
          </div>
          <KeyHelp
            rows={[
              ['← ↑ ↓ →', '표시 위치를 옮깁니다. Shift를 누르면 크게 옮깁니다.'],
              ['Space', '박스의 시작과 끝을 지정합니다. 같은 위치를 두 번 지정하면 점을 보냅니다.'],
              ['A / Enter', '제안을 채택합니다.'],
              ['R / Esc', '제안을 제외합니다.'],
            ]}
          />
          <p className="small muted" role="status">
            {error ||
              read.error?.message ||
              (busy || read.isFetching
                ? '제안을 확인하고 있습니다.'
                : proposal
                  ? '점을 눌러 영역을 더합니다. 채택하면 이름표에 반영합니다.'
                  : '첫 제안은 서버에서 사진을 준비하는 동안 시간이 걸릴 수 있습니다.')}
          </p>
        </div>
      )}
    </>
  );
}
