import { usePersonName } from '../TeamSession';
import type { Box } from '../../api/types';
import { boxCss } from '../../domain/boxEdit';
import { CornerHandles, HeadArrow, RotateHandle } from '../data/RotatedParts';
import { boxColorStyle } from '../../domain/boxColors';
import { Button } from '../../components/Button';
import { WarningBox } from '../../components/Warning';
import { durationText, proposalBox, warningText } from '../../domain/prelabel';
import { prelabel as M } from '../../messages.site';
import { prelabelPanel as P } from '../../messages.editor';
import type { useProposalReview } from './useProposalReview';

type Review = ReturnType<typeof useProposalReview>;

/** 사진 위의 사전 박스. 점선과 "확실/애매" 표지로 사람이 그린 박스와 구분하며 이름표로 세지 않는다. */
export function ProposalLayer({
  review,
  classes,
  labelInside,
}: {
  review: Review;
  /** 종류 색을 정하는 종류 순서 */
  classes: readonly string[];
  /** 이름표를 박스 안에 넣어야 하는가 (사진 위쪽 끝에 닿은 박스) */
  labelInside: (box: Box) => boolean;
}) {
  const { size, ordered, selected, editBox } = review;
  if (!size) return null;
  return (
    <>
      {ordered.map((p) => {
        const sel = p.id === selected;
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
              labelInside(box) && 'label-in',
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
            onClick={() => review.select(p.id)}
            onFocus={() => !sel && review.select(p.id)}
          >
            <span className="bl">
              {P.tag} · {p.cls} · {p.certainty === 'certain' ? M.certain : M.ambiguous}
            </span>
            {box.rotated && <HeadArrow rotated={box.rotated} />}
            {sel && <CornerHandles />}
            {sel && editing && box.rotated && <RotateHandle />}
          </button>
        );
      })}
    </>
  );
}

/**
 * 오른쪽 상자: 제안 상태와 동작 단추 세 개(채택·제외·수정 후 채택). 대기 제안을 모두 정하면 그 자리에
 * `사진 확인 완료` 하나가 나온다. 다음 제안·다음 사진은 키표(N·P, [ ])에 있고, 검수 기록과 서버 경고는 접힘 안에 있다.
 */
export function ProposalSide({ review }: { review: Review }) {
  const person = usePersonName();
  const { batch, view, ordered, current, editBox, busy } = review;
  if (!batch || !view) return null;
  const warnings = [...(batch.warnings ?? [])];
  const confirmed = batch.confirmedAt !== null;
  return (
    <div className="proposal-side stack" aria-label={M.title} role="group">
      <p className="small">
        <b>{M.proposals}</b> · {M.proposalsOf(ordered.length, batch.proposals.length)}
        <br />
        <span className="muted">{M.notCounted}</span>
      </p>
      {batch.proposals.length === 0 && <p className="small muted">{M.noProposals}</p>}
      {editBox && (
        <p className="small" role="status">
          {M.editing}
        </p>
      )}
      {ordered.length > 0 || editBox ? (
        <div className="row">
          <Button size="sm" disabled={!current || busy || !!editBox} onClick={review.accept}>
            {M.accept} <kbd>A</kbd>
          </Button>
          <Button size="sm" disabled={!current || busy || !!editBox} onClick={review.reject}>
            {M.reject} <kbd>R</kbd>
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
      ) : confirmed ? (
        <p className="small" role="status">
          {M.confirmed(person(batch.confirmedBy) || null)}
        </p>
      ) : (
        <div className="row">
          <Button size="sm" variant="primary" disabled={busy} onClick={() => void review.confirm()}>
            {M.confirmPhoto} <kbd>C</kbd>
          </Button>
        </div>
      )}
      <details className="adv">
        <summary>{P.sideMore}</summary>
        <div className="body stack">
          <p className="small muted">
            {M.counters(batch.counters)} · {M.activeTime(durationText(batch.counters.activeMs))}
          </p>
          {batch.truncated && <p className="small muted">{M.truncatedPhoto}</p>}
          {ordered.length > 0 && <p className="small muted">{M.confirmBlocked}</p>}
        </div>
      </details>
      {warnings.map((w, i) => (
        <WarningBox
          key={`${w.code}-${i}`}
          tone="warn"
          title={M.warningTitle}
          body={warningText(w)}
        />
      ))}
    </div>
  );
}
