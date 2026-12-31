import { useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import type { Photo } from '../../api/types';
import { PhotoThumb } from '../../components/PhotoThumb';
import { board } from '../../messages';
import { labelEdit as L } from '../../messages.labeledit';
import { strip as M } from '../../messages.editor';
import { usePhotoSummary } from '../../api';
import { Button, LinkButton } from '../../components/Button';
import { photoNumber } from '../../domain/num';
import { nextEditorPhoto } from '../../domain/editorPhotos';
import { formatTaken } from '../../domain/organize';
import { organize as O } from '../../messages.organize';
import { useOrganizeContext } from './useOrganize';
import { CollapseButton } from './EditorFrame';

const GAP = 8;
const PAD = 2;
/** 가로 띠(좁은 화면)의 섬네일 한 변. responsive.css의 .strip 높이와 맞춘다. */
const ROW_THUMB = 64;
const OVERSCAN = 6;
/** 이보다 적으면 모두 그린다 (찾기·보조 기술에서 모든 사진 이름이 보인다) */
const VIRTUAL_FROM = 200;

/**
 * 편집기 왼쪽(좁은 화면에서는 위)의 사진 띠. 높이가 고정된 칸으로 보이는 부분만 그리므로 사진이 수천 장이어도
 * 그리는 섬네일은 수십 개다. 위에는 `전체 · 미확인만` 전환과 `번호로 가기` 칸이 있다.
 */
export function EditorStrip({
  list,
  orderControl,
  allCount,
  total,
  loaded,
  retry,
  currentId,
  changing,
  unreviewedOnly,
  reviewed,
  onFilter,
  onPick,
  onJump,
  flag,
  ariaLabel,
  label,
  onCollapse,
}: {
  /** 띠를 접는다 (넓은 화면에서만) */
  onCollapse?: (() => void) | undefined;
  /** 지금 띠에 보이는 사진 (미확인만이면 거른 목록) */
  list: Photo[];
  /** 받아 둔 사진 수 */
  orderControl?: ReactNode;
  allCount: number;
  /** 서버가 센 전체 사진 수 */
  total: number;
  /** 모든 쪽을 받았는가 */
  loaded: boolean;
  retry: (() => void) | undefined;
  currentId: string;
  changing: boolean;
  unreviewedOnly: boolean;
  reviewed: (id: string) => boolean;
  onFilter: (unreviewedOnly: boolean) => void;
  onPick: (id: string) => void;
  /** 번호(1부터)로 간다. */
  onJump: (n: number) => void;
  flag: (p: Photo) => ReactNode;
  ariaLabel: (p: Photo) => string;
  label: string;
}) {
  // 방금 확인한 사진은 편집기에 두고, 목록에서는 빼 다음 미확인 사진만 표시한다.
  const visible = unreviewedOnly ? list.filter((p) => !reviewed(p.id)) : list;
  const checked = unreviewedOnly && reviewed(currentId);
  // 현재 사진은 편집 순서에는 남는다. 끝에서 확인한 때에는 처음 남은 사진을 연다.
  const following = checked
    ? (nextEditorPhoto(
        list,
        list.findIndex((p) => p.id === currentId),
        reviewed,
      ) ?? nextEditorPhoto(visible, -1))
    : undefined;
  const filterUnreviewed = () => {
    onFilter(true);
    if (!reviewed(currentId) && !list.find((p) => p.id === currentId)?.inputIssue) return;
    const target = nextEditorPhoto(list, -1, reviewed);
    if (target) onPick(target);
  };
  const jumpHint = M.jumpHint(total);
  const [jump, setJump] = useState('');
  const [jumpError, setJumpError] = useState<string | null>(null);
  const go = () => {
    const n = photoNumber(jump, total);
    if (n === null) return setJumpError(M.jumpInvalid(total));
    onJump(n);
    setJumpError(null);
    setJump('');
  };
  return (
    <div className="det-strip">
      {onCollapse && <CollapseButton which="strip" onClick={onCollapse} />}
      <div className="strip-tools">
        <div className="strip-filter" role="group" aria-label={M.filter}>
          <button
            type="button"
            className="chip"
            aria-pressed={!unreviewedOnly}
            onClick={() => onFilter(false)}
          >
            {M.all}
          </button>
          <button
            type="button"
            className="chip"
            aria-pressed={unreviewedOnly}
            onClick={filterUnreviewed}
          >
            {M.unreviewed}
          </button>
        </div>
        {orderControl}
        <form
          className="strip-jump"
          onSubmit={(e) => {
            e.preventDefault();
            go();
          }}
        >
          <input
            id="strip-jump"
            className="input"
            inputMode="numeric"
            style={{ flexBasis: `calc(${jumpHint.length}ch + var(--s-4))` }}
            placeholder={jumpHint}
            aria-label={M.jump}
            aria-invalid={jumpError !== null}
            aria-describedby={jumpError ? 'strip-jump-error' : undefined}
            value={jump}
            onChange={(e) => {
              setJump(e.target.value);
              setJumpError(null);
            }}
          />
          <button type="submit" className="btn sm">
            {M.jumpGo}
          </button>
        </form>
        {jumpError && (
          <p id="strip-jump-error" className="small form-error" role="alert">
            {jumpError}
          </p>
        )}
        {retry && (
          <div role="alert">
            <p className="small form-error">{M.loadFailed(allCount, total)}</p>
            <Button size="sm" onClick={retry}>
              {M.retryList}
            </Button>
          </div>
        )}
        {!loaded && !retry && (
          <p className="small muted" role="status">
            {M.loading(allCount, total)}
          </p>
        )}
        {unreviewedOnly && loaded && (
          <p role="status" className="small muted">
            {!visible.length ? M.noneUnreviewed : M.remaining(visible.length)}
          </p>
        )}
        {checked && (
          <strong className="small" role="status">
            {changing ? M.changing : M.checked}
          </strong>
        )}
        {following && (
          <Button size="sm" onClick={() => onPick(following)}>
            {M.nextUnreviewed}
          </Button>
        )}
        <StripOrganize
          currentId={currentId}
          duplicate={Boolean(list.find((p) => p.id === currentId)?.duplicateOf)}
        />
      </div>
      <VirtualStrip
        list={visible}
        currentId={currentId}
        onPick={onPick}
        flag={flag}
        ariaLabel={ariaLabel}
        label={label}
      />
    </div>
  );
}

function VirtualStrip({
  list,
  currentId,
  onPick,
  flag,
  ariaLabel,
  label,
}: {
  list: Photo[];
  currentId: string;
  onPick: (id: string) => void;
  flag: (p: Photo) => ReactNode;
  ariaLabel: (p: Photo) => string;
  label: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [frame, setFrame] = useState({ row: false, width: 0, height: 0, scroll: 0 });

  // 띠의 크기와 방향(좁은 화면에서는 가로)을 잰다. 방향은 CSS의 --strip-axis가 정한다.
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const measure = () => {
      const row = getComputedStyle(el).getPropertyValue('--strip-axis').trim() === 'x';
      setFrame((f) => ({
        ...f,
        row,
        width: el.clientWidth,
        height: el.clientHeight,
        scroll: row ? el.scrollLeft : el.scrollTop,
      }));
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const thumb = frame.row ? ROW_THUMB : Math.max(48, frame.width - PAD * 2);
  const step = thumb + GAP;
  const view = (frame.row ? frame.width : frame.height) || 620;
  const virtual = list.length >= VIRTUAL_FROM;
  const first = virtual ? Math.max(0, Math.floor(frame.scroll / step) - OVERSCAN) : 0;
  const last = virtual
    ? Math.min(list.length, Math.ceil((frame.scroll + view) / step) + OVERSCAN)
    : list.length;
  const extent = list.length ? list.length * step - GAP + PAD * 2 : 0;
  const index = list.findIndex((p) => p.id === currentId);

  // 지금 사진이 띠에 보이게 한다 (키로 넘기거나 번호로 갈 때).
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el || index < 0) return;
    const at = PAD + index * step;
    const pos = frame.row ? el.scrollLeft : el.scrollTop;
    // 보이지 않으면 띠 가운데로 가져온다 (번호로 갔을 때 앞뒤 사진도 보이게)
    if (at >= pos && at + thumb <= pos + view) return;
    const next = Math.max(0, at - (view - thumb) / 2);
    el.scrollTo(frame.row ? { left: next } : { top: next });
    setFrame((f) => ({ ...f, scroll: frame.row ? el.scrollLeft : el.scrollTop }));
  }, [index, step, thumb, view, frame.row]);

  const items = [];
  for (let i = first; i < last; i++) {
    const p = list[i] as Photo;
    const at = PAD + i * step;
    items.push(
      <div
        role="listitem"
        key={p.id}
        aria-setsize={list.length}
        aria-posinset={i + 1}
        className="strip-slot"
        style={
          frame.row
            ? { left: at, top: PAD, width: thumb, height: thumb }
            : { top: at, left: PAD, width: thumb, height: thumb }
        }
      >
        <PhotoThumb
          photo={p}
          pressed={p.id === currentId}
          pressedLabel={M.current}
          current={p.id === currentId}
          onToggle={() => onPick(p.id)}
          flag={
            p.duplicateOf ? (
              <>
                <span className="strip-duplicate">{board.duplicateFlag}</span>
                {flag(p)}
              </>
            ) : (
              flag(p)
            )
          }
          ariaLabel={ariaLabel(p)}
        />
      </div>,
    );
  }
  return (
    <div
      className="strip"
      ref={ref}
      role="list"
      aria-label={label}
      onScroll={(e) => {
        const el = e.currentTarget;
        const scroll = frame.row ? el.scrollLeft : el.scrollTop;
        if (scroll !== frame.scroll) setFrame((f) => ({ ...f, scroll }));
      }}
    >
      <div
        className="strip-track"
        style={frame.row ? { width: extent, height: thumb + PAD * 2 } : { height: extent }}
      >
        {items}
      </div>
    </div>
  );
}

/**
 * 자료 정리: 조건이 걸려 있으면 그 사실과 지우기, 그리고 지금 사진의 태그·촬영 정보와 지정 단추.
 * 편집기 목록(앞뒤 이동·번호로 가기)은 DataScreen이 조건에 맞는 사진만 넘겨 준다.
 */
function StripOrganize({ currentId, duplicate }: { currentId: string; duplicate: boolean }) {
  const organize = useOrganizeContext();
  const summary = usePhotoSummary(
    organize?.projectId ?? '',
    { ids: [currentId] },
    Boolean(organize && currentId),
  );
  if (!organize) return null;
  const s = summary.data;
  const S = O.info.strip;
  const lines = s
    ? [
        s.tags.length ? S.tags(s.tags.map((t) => t.value)) : null,
        s.lots[0] ? S.lot(s.lots[0].value) : null,
        s.cameras[0] ? S.camera(s.cameras[0].value) : null,
        s.taken.first ? S.taken(formatTaken(s.taken.first) ?? '') : null,
      ].filter((line): line is string => line !== null)
    : [];
  return (
    <>
      {organize.active && (
        <p className="strip-organize" role="status">
          {S.filtered(organize.matched)}{' '}
          <LinkButton disabled={organize.editorHeld} onClick={organize.clear}>
            {S.clear}
          </LinkButton>
        </p>
      )}
      {currentId && (
        <div className="strip-info" aria-label={S.region} role="group">
          {s && (lines.length ? lines.map((line) => <p key={line}>{line}</p>) : <p>{S.none}</p>)}
          {duplicate && organize.reviewCopy && (
            <Button
              size="sm"
              disabled={organize.editorHeld || organize.work?.busy}
              onClick={() => organize.reviewCopy?.(currentId)}
            >
              {L.pair}
            </Button>
          )}
          {organize.canEdit && (
            <Button
              size="sm"
              disabled={organize.editorHeld || organize.work?.busy}
              onClick={() => organize.editInfo({ selection: { ids: [currentId] }, kind: 'one' })}
            >
              {O.info.open}
            </Button>
          )}
        </div>
      )}
    </>
  );
}
