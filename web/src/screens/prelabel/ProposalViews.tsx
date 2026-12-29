import { shortLabel } from '../../domain/exchange';
import { useLayoutEffect, useRef, useState, type RefObject } from 'react';
import { usePersonName } from '../TeamSession';
import type { Box } from '../../api/types';
import { boxCss, type StagePx } from '../../domain/boxEdit';
import { BoxCaption, CornerHandles, HeadArrow } from '../data/RotatedParts';
import { boxColorStyle } from '../../domain/boxColors';
import { Button } from '../../components/Button';
import { WarningBox } from '../../components/Warning';
import { durationText, overlappingBox, proposalBox, warningGroups } from '../../domain/prelabel';
import { useDraftCount } from '../data/LabelDrafts';
import { proposals as N } from '../../messages.proposals';
import { prelabel as M } from '../../messages.site';
import { prelabelPanel as P } from '../../messages.editor';
import type { useProposalReview } from './useProposalReview';
import '../../styles/proposals.css';

type Review = ReturnType<typeof useProposalReview>;

/** 사진 위의 사전 박스. 점선과 검수 순서 표지로 사람이 그린 박스와 구분하며 이름표로 세지 않는다. */
export function ProposalLayer({
  review,
  classes,
  stage,
}: {
  review: Review;
  /** 종류 색을 정하는 종류 순서 */
  classes: readonly string[];
  stage: StagePx | null;
}) {
  const { size, ordered, selected, editBox } = review;
  if (!size) return null;
  return (
    <>
      {ordered.map((p) => {
        const sel = p.id === selected;
        if (!sel && review.single) return null;
        const editing = sel && editBox;
        const box: Box = editing ? editBox : proposalBox(p, size);
        return (
          <button
            key={p.id}
            type="button"
            data-proposal-id={p.id}
            data-key={`pb-${p.id}`}
            className={[
              'box',
              'proposal',
              p.certainty,
              box.rotated && 'rotated',
              sel && 'sel',
              editing && 'editing',
            ]
              .filter(Boolean)
              .join(' ')}
            style={{ ...boxCss(box, size), ...boxColorStyle(classes, p.cls) }}
            aria-label={M.proposalAria(
              p.cls,
              p.certainty === 'certain' ? M.certain : M.ambiguous,
              p.score,
              sel,
            )}
            aria-pressed={sel}
            disabled={!!editBox && !sel}
            onClick={() => !editBox && review.select(p.id)}
            onFocus={() => !sel && review.select(p.id)}
          >
            {sel && (
              <BoxCaption
                box={box}
                name={`${N.tag(review.number ?? 1)} · ${p.certainty === 'certain' ? M.certain : M.ambiguous}`}
                selected={Boolean(editing)}
                proposal
                stage={stage}
                size={size}
              />
            )}
            {box.rotated && <HeadArrow rotated={box.rotated} />}
            {sel && <CornerHandles />}
          </button>
        );
      })}
    </>
  );
}

/** 확인 단추 아래에 남기는 여백 */
const BELOW_SLOT = 8;

/**
 * 안쪽 칸이 보이도록 바깥 칸만 옮긴다. 창 전체는 움직이지 않는다. below는 안쪽 칸 아래에 남길 여백이다
 * (브라우저가 스크롤 위치를 정수로 맞추므로 여백이 없으면 마지막 1픽셀이 잘릴 수 있다). 버린 변경의 문장이 바깥 칸의
 * 아래쪽에 붙어 있으면 그 문장의 위까지만 보이는 자리다: 그 뒤에 가린 단추는 보이지도 않고, 문장이 사라지면 같은
 * 자리의 누름을 받는다.
 */
function reveal(
  outer: HTMLElement | null | undefined,
  inner: HTMLElement | null | undefined,
  below = 0,
) {
  if (!outer || !inner || outer.scrollHeight <= outer.clientHeight) return;
  const o = outer.getBoundingClientRect();
  const i = inner.getBoundingClientRect();
  if (i.top < o.top) outer.scrollTop -= o.top - i.top;
  else {
    const line = outer.querySelector('.stored-dropped')?.getBoundingClientRect();
    const end = Math.min(o.bottom, line?.top ?? o.bottom);
    if (i.bottom + below > end) outer.scrollTop += i.bottom + below - end;
  }
}

/**
 * 오른쪽 상자: 이 사진의 사전 박스 목록(하나에 한 줄)과 사진 확인. 줄의 채택과 제외는 고른 줄에서만 저장한다. 다른 줄에서
 * 처음 누르면 그 사전 박스를 사진에 보이게 고르기만 한다. 채택하거나 제외한 줄은 남고 단추만 꺼진다. 아래의
 * 안내 칸은 높이를 미리 잡아 두어, 무엇을 하든 그 아래의 단추가 움직이지 않는다. 다음 사전 박스·다음 사진은 키표
 * (N·P, [ ])에 있고, 검수 기록은 접힘 안에 있다.
 */
export function ProposalSide({
  review,
  boxes,
  onConfirm,
  line,
}: {
  review: Review;
  boxes: readonly Box[];
  /** 확인 단추: 편집기가 저장하고 다음 사진을 연다 (C와 같다) */
  onConfirm: () => void;
  /** 옆 칸 아래쪽에 있는 버린 변경의 문장. 바뀔 때마다 다른 수이고, 없으면 null이다. */
  line: number | null;
}) {
  const { photoId, enabled, batch, view, selected } = review;
  const anchor = useRef<HTMLSpanElement>(null);
  const list = useRef<HTMLOListElement>(null);
  const started = useRef<string | undefined>(undefined);
  const opened = useRef<string | undefined>(undefined);
  const covered = useRef<number | null>(null);
  const decided = batch && !review.ordered.length ? `${batch.jobId}:${photoId}` : undefined;
  // 사진마다 옆 칸을 맨 위에서 시작하고, 사진에서 고른 사전 박스의 줄은 늘 옆 칸 안에 보인다.
  useLayoutEffect(() => {
    const side = anchor.current?.closest<HTMLElement>('.detside');
    if (enabled && started.current !== photoId) {
      started.current = photoId;
      if (side) side.scrollTop = 0;
    }
    const row = list.current?.querySelector<HTMLElement>('li.on');
    reveal(list.current, row);
    reveal(side, row, 1);
    // 남은 사전 박스가 없는 사진을 열면 확인 단추나 답이 바로 보이게 한다.
    if (decided && (opened.current !== decided || (line !== null && line !== covered.current)))
      reveal(side, side?.querySelector<HTMLElement>('.proposal-slot'), BELOW_SLOT);
    opened.current = decided;
    covered.current = line;
  }, [photoId, enabled, selected, batch?.jobId, decided, line]);
  return (
    <>
      <span ref={anchor} hidden />
      {batch && view && (
        <ProposalPanel
          key={`${batch.jobId}:${view.photo.id}`}
          review={review}
          batch={batch}
          view={view}
          boxes={boxes}
          list={list}
          onConfirm={onConfirm}
        />
      )}
    </>
  );
}

function ProposalPanel({
  review,
  batch,
  view,
  boxes,
  list,
  onConfirm,
}: {
  review: Review;
  batch: NonNullable<Review['batch']>;
  view: NonNullable<Review['view']>;
  boxes: readonly Box[];
  list: RefObject<HTMLOListElement>;
  onConfirm: () => void;
}) {
  const person = usePersonName();
  const { all, ordered, current, editBox, panelDrawn } = review;
  useLayoutEffect(() => panelDrawn(), [panelDrawn]);
  const slot = useRef<HTMLDivElement>(null);
  // 마지막 하나를 정하면, 무엇으로 저장되는지 말하는 안내와 확인 단추가 옆 칸 안에 보이게 한다.
  const undecided = ordered.length > 0;
  const asked = useRef(undecided);
  useLayoutEffect(() => {
    if (undecided) asked.current = true;
    else if (asked.current && !review.busy) {
      asked.current = false;
      reveal(slot.current?.closest<HTMLElement>('.detside'), slot.current, BELOW_SLOT);
    }
  }, [undecided, review.busy]);
  const names = [...new Set(all.map((p) => p.cls))];
  const busy = review.busy || review.paused;
  const overlap = overlappingBox(
    boxes,
    editBox ?? (current && review.size ? proposalBox(current, review.size) : null),
  );
  const confirmed = view.photo.reviewed && batch.confirmedAt !== null;
  const by = person(batch.confirmedBy) || null;
  // 답은 화면이 아니라 서버에 저장된 박스로 말한다.
  const saved = view.photo.boxes.length;
  const drafts = useDraftCount(review.projectId, view.photo.id);
  // 채택하면 사라지는 안내(초안, 경고)는 이 사진을 보는 동안 자리를 남겨 아래의 단추가 움직이지 않게 한다.
  const [both, setBoth] = useState(false);
  if (drafts > 0 && !both) setBoth(true);
  const warnings = warningGroups(batch.warnings ?? []);
  const [seen, setSeen] = useState<readonly string[]>([]);
  const fresh = warnings.filter((w) => !seen.includes(w.body)).map((w) => w.body);
  if (fresh.length) setSeen([...seen, ...fresh]);
  return (
    <div className="proposal-side stack" aria-label={M.title} role="group">
      <p className="small">
        <b>{M.proposals}</b> · {N.count(ordered.length, all.length)}
      </p>
      {all.length > 0 && both && (
        <p className="small proposal-order" data-gone={drafts === 0 || undefined}>
          {N.modelFirst}
        </p>
      )}
      {all.length > 0 && (
        <>
          <p className="sr proposal-current" aria-live="polite">
            {current && review.number
              ? N.selection(review.number, current.cls, current.score)
              : N.allDecided}
          </p>
          <ol className="proposal-list" aria-label={N.list} ref={list}>
            {all.map((p, i) => {
              const on = p.id === current?.id;
              const done = p.status !== 'pending';
              const off = done || busy || !!editBox;
              return (
                <li
                  key={p.id}
                  data-proposal-row={p.id}
                  className={[on && 'on', done && 'done'].filter(Boolean).join(' ') || undefined}
                >
                  <button
                    type="button"
                    className="proposal-pick"
                    aria-pressed={on}
                    disabled={off}
                    onClick={() => review.select(p.id)}
                  >
                    <span className="proposal-name" title={p.cls}>
                      {i + 1}. {shortLabel(p.cls, names, true)}
                    </span>
                    <span className="proposal-state">
                      {p.status === 'pending'
                        ? N.rowScore(p.certainty === 'certain' ? M.certain : M.ambiguous, p.score)
                        : N.state[p.status]}
                    </span>
                  </button>
                  <Button
                    size="sm"
                    disabled={off}
                    aria-label={N.acceptAria(i + 1)}
                    title={on || off ? undefined : N.pickFirst}
                    onClick={() => (on ? review.accept() : review.select(p.id))}
                  >
                    {M.accept} <kbd aria-hidden="true">A</kbd>
                  </Button>
                  <Button
                    size="sm"
                    disabled={off}
                    aria-label={N.rejectAria(i + 1)}
                    title={on || off ? undefined : N.pickFirst}
                    onClick={() => (on ? review.reject() : review.select(p.id))}
                  >
                    {M.reject} <kbd aria-hidden="true">R</kbd>
                  </Button>
                </li>
              );
            })}
          </ol>
          <div className="row proposal-tools">
            <Button
              size="sm"
              disabled={busy || !!editBox || ordered.length < 2}
              aria-label={N.previous}
              title={N.previous}
              onClick={() => review.next(-1)}
            >
              ← <kbd>P</kbd>
            </Button>
            <Button
              size="sm"
              disabled={busy || !!editBox || ordered.length < 2}
              aria-label={N.next}
              title={N.next}
              onClick={() => review.next()}
            >
              → <kbd>N</kbd>
            </Button>
            {editBox ? (
              <Button size="sm" variant="primary" disabled={busy} onClick={review.commitEdit}>
                {M.editAccept} <kbd>Enter</kbd>
              </Button>
            ) : (
              <Button size="sm" disabled={!current || busy} onClick={review.startEdit}>
                {M.editAccept} <kbd>E</kbd>
              </Button>
            )}
          </div>
        </>
      )}
      <div className="proposal-slot stack" ref={slot}>
        {review.busy ? (
          <p role="status" className="small muted">
            {M.savingReview}
          </p>
        ) : editBox ? (
          <p className="small" role="status">
            {N.editing}
          </p>
        ) : null}
        {overlap !== null && !review.busy && !editBox && (
          <p className="prelabel-note warn small" role="status">
            {M.overlap(overlap)}
          </p>
        )}
        {ordered.length > 0 ? (
          !review.busy &&
          !editBox &&
          overlap === null && (
            <p className="small muted">
              {N.pendingFirst} {M.notCounted}
            </p>
          )
        ) : confirmed ? (
          <p className="small" role="status">
            {saved ? N.confirmedBoxes(by, saved) : N.confirmedNone(by)}
          </p>
        ) : (
          !review.busy && (
            <>
              {boxes.length === 0 && <p className="small">{N.noneAccepted}</p>}
              <div className="row">
                <Button size="sm" variant="primary" disabled={busy} onClick={onConfirm}>
                  {boxes.length ? M.confirmPhoto : N.confirmNone} <kbd>C</kbd>
                </Button>
              </div>
            </>
          )
        )}
      </div>
      {all.length > 1 && (
        <div className="proposal-cycle">
          <Button
            size="sm"
            disabled={busy || !!editBox || ordered.length < 2}
            aria-pressed={review.single}
            onClick={() => review.setSingle(!review.single)}
          >
            {N.selectOnly}
          </Button>
        </div>
      )}
      {seen.map((body) => {
        const now = warnings.find((w) => w.body === body);
        return (
          <div key={body} className="proposal-warning" data-gone={!now || undefined}>
            <WarningBox tone="warn" title={M.warningTitle(now?.count ?? 1)} body={body} />
          </div>
        );
      })}
      <details className="adv">
        <summary>{P.sideMore}</summary>
        <div className="body stack">
          <p className="small muted">
            {M.counters(batch.counters)} · {M.activeTime(durationText(batch.counters.activeMs))}
          </p>
          {all.length > 0 && <p className="small muted">{N.order}</p>}
          {batch.truncated && <p className="small muted">{N.truncated}</p>}
        </div>
      </details>
    </div>
  );
}
