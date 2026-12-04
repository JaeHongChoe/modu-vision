import { usePersonName } from '../TeamSession';
import { SortIcon } from '../../components/icons';
import { evidence as E } from '../../messages.evidence';
import { HeldNote } from '../result/PassEvidence';
import { weak as W } from '../../messages.weak';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useInspectionUrls, type InspectionRow, type InspectionRun, type Project } from '../../api';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { Pill } from '../../components/Tag';
import { useToast } from '../../components/Toast';
import { Readings } from '../reading/Readings';
import { VerdictBadge } from '../../components/VerdictBadge';
import {
  canDecide,
  decisionWord,
  isAuditSample,
  nextPending,
  step,
  suspicionLevel,
} from '../../domain/inspection';
import { CarryPanel } from './CarryPanel';
import { inspection as M } from '../../messages';
import { formatTimeOfDay } from '../../domain/format';
import { reviewFlow as RF } from '../../messages.review';
import { undoTarget, useDecisions } from './useDecisions';

const tone = { OK: 'ok', NG: 'bad', REVIEW: 'recheck' } as const;

/**
 * 한 장씩 확인. 번호는 서버가 매긴 사진 번호라 바뀌지 않고, 순서는 재검 → 불합격 → 확정한 재검 → 합격이다.
 * 키보드: ← → (J K) 이전·다음, P 합격으로 확정, F 불합격으로 확정 (종류 분류는 1~9), Z 또는 Ctrl+Z 되돌리기, O 찾은 영역, Esc 목록.
 * 확정은 누른 즉시 서버에 감사 기록으로 남고, 되돌리기도 기록으로 남는다. 큰 사진은 지금 것과 다음 두 장만 미리 받는다.
 * 찾은 영역·후보 표시는 끌 수 있고, 끄면 사진 원본 그대로 보인다.
 */
export function ReviewMode({
  project,
  run,
  rows,
  startId,
  ranked = false,
  rank,
  onClose,
}: {
  project: Project;
  run: InspectionRun;
  rows: InspectionRow[];
  startId: number;
  /** 목록이 불량 가능성이 높은 순서로 놓였다 */
  ranked?: boolean;
  /** 사진마다의 불량 가능성 (순서를 매긴 목록에서 지금 사진의 값을 보인다) */
  rank?: (row: InspectionRow) => number | null;
  onClose: () => void;
}) {
  const person = usePersonName();
  const toast = useToast();
  const notify = useCallback((message: string) => toast(message), [toast]);
  const { last, clear, claimed, record, undo, busy } = useDecisions(project.id, run, notify);
  const urls = useInspectionUrls(project.id, run.id, '');
  const [overlay, setOverlay] = useState(true);
  const [index, setIndex] = useState(() =>
    Math.max(
      0,
      rows.findIndex((r) => r.id === startId),
    ),
  );
  const [failed, setFailed] = useState<string | null>(null);
  const root = useRef<HTMLDivElement>(null);

  // 목록이 다시 읽혀도 보던 번호에 머문다.
  const [currentId, setCurrentId] = useState(startId);
  const found = rows.findIndex((r) => r.id === currentId);
  const at = found >= 0 ? found : Math.min(index, Math.max(0, rows.length - 1));
  const row = rows[at];

  const go = useCallback(
    (to: number) => {
      const next = rows[step(at, to - at, rows.length)];
      if (!next) return;
      setIndex(rows.indexOf(next));
      setCurrentId(next.id);
      setFailed(null);
    },
    [rows, at],
  );

  // 지금 것과 다음 두 장만 미리 받는다.
  const prefetch = useMemo(
    () => [1, 2].map((d) => rows[at + d]).filter((r): r is InspectionRow => r !== undefined),
    [rows, at],
  );
  useEffect(() => {
    for (const r of prefetch) new Image().src = shown(r, overlay, urls);
  }, [prefetch, urls, overlay]);

  const sorting = run.mode === 'sorting';
  const choices = useMemo<{ decision: string; label: string }[]>(
    () =>
      sorting
        ? run.classes.map((c) => ({ decision: c, label: c }))
        : [
            { decision: 'OK', label: M.verdict.OK },
            { decision: 'NG', label: M.verdict.NG },
          ],
    [sorting, run.classes],
  );
  const rowPending = row !== undefined && canDecide(row) && !claimed.has(row.id);

  const decide = useCallback(
    (choice: { decision: string; label: string }) => {
      if (!row || !canDecide(row) || claimed.has(row.id)) return;
      record(row, choice);
      // 단추로 확정하면 단추가 꺼져 초점이 body로 빠지므로, 키로 확정할 때와 같이 검토 영역에 둔다.
      root.current?.focus({ preventScroll: true });
      // 확정을 누르면 다음 재검 대기 사진으로 넘어간다.
      const next = nextPending(rows, at, new Set(claimed).add(row.id));
      if (next >= 0) go(next);
    },
    [row, claimed, record, rows, at, go],
  );

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (
        t instanceof HTMLInputElement ||
        t instanceof HTMLSelectElement ||
        t instanceof HTMLTextAreaElement ||
        e.altKey
      )
        return;
      // Ctrl+Z(Mac은 ⌘Z)는 되돌리기로 받는다. 다른 조합키는 브라우저에 맡긴다.
      const undoKey = (e.ctrlKey || e.metaKey) && !e.shiftKey && e.key.toLowerCase() === 'z';
      if ((e.ctrlKey || e.metaKey) && !undoKey) return;
      if (document.querySelector('[role="alertdialog"], [role="dialog"]')) return;
      const key = e.key.toLowerCase();
      if (e.key === 'ArrowRight' || key === 'j') {
        e.preventDefault();
        go(at + 1);
      } else if (e.key === 'ArrowLeft' || key === 'k') {
        e.preventDefault();
        go(at - 1);
      } else if (e.key === 'Escape') {
        e.preventDefault();
        onClose();
      } else if (key === 'o') setOverlay((v) => !v);
      else if (key === 'z') {
        const target = undoTarget(last, rows);
        if (target && undo(target)) e.preventDefault();
      } else if (!sorting && key === 'p') decide(choices[0] as { decision: string; label: string });
      else if (!sorting && key === 'f') decide(choices[1] as { decision: string; label: string });
      else if (sorting && /^[1-9]$/.test(e.key) && choices[Number(e.key) - 1])
        decide(choices[Number(e.key) - 1] as { decision: string; label: string });
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [go, at, onClose, undo, decide, sorting, choices, last, rows]);

  useEffect(() => {
    root.current?.focus({ preventScroll: true });
  }, []);

  if (!row)
    return (
      <Card pad className="stack">
        <p>{M.reviewStartNone}</p>
        <div>
          <Button onClick={onClose}>{M.reviewClose}</Button>
        </div>
      </Card>
    );

  const shownVerdict = row.needsReview ? 'REVIEW' : row.verdict;
  const word = shownVerdict ? M.verdict[shownVerdict] : (row.prediction ?? '');
  // 겹칠 것이 있을 때만 표시 단추를 보인다 (서버가 상자·영역·후보·이상 영역을 그린다).
  const hasOverlay = Boolean(
    row.boxes?.length ||
    row.regions?.length ||
    row.candidates?.length ||
    row.heatmapUrl ||
    row.overlayUrl,
  );
  const patch = row.candidates !== undefined;
  const confirmed = row.verdict === 'REVIEW' && row.decision !== null && !row.needsReview;
  return (
    <div className="review" ref={root} tabIndex={-1} aria-label={M.reviewTitle}>
      <div className="row between">
        <h2>
          {M.reviewTitle} · <span className="mono">{M.rowNo(row.id)}</span>
        </h2>
        <div className="row">
          <span className="muted" aria-live="polite">
            {M.reviewPosition(at + 1, rows.length)}
          </span>
          <Button size="sm" onClick={onClose}>
            {M.reviewClose}
          </Button>
        </div>
      </div>
      <div className="review-notes">
        {ranked ? (
          <p className="order-note" title={E.order.rankedHint}>
            <SortIcon /> {E.order.label} <b>{E.order.ranked}</b>
          </p>
        ) : (
          <p className="small muted">{M.reviewOrder}</p>
        )}
        <HeldNote project={project} held={run.automaticPassHeld ?? undefined} />
        {locationUnreliable(project, run) && (
          <p className="whole-photo-note" role="note">
            {W.reviewWholePhoto}
          </p>
        )}
      </div>

      <div className="review-grid">
        <div className="review-image">
          <ReviewImage
            key={`${row.id}:${overlay}`}
            src={shown(row, overlay, urls)}
            alt={row.name}
            onError={() => setFailed(row.name)}
          />
          {failed === row.name && (
            <p role="alert" className="small">
              {M.photoLoadFailed}
            </p>
          )}
        </div>
        <Card pad className="stack review-side">
          <p className="mono name" title={row.name}>
            {row.name}
          </p>
          <div className="row review-verdict">
            {shownVerdict ? (
              <VerdictBadge tone={tone[shownVerdict]}>{word}</VerdictBadge>
            ) : (
              <b>{word}</b>
            )}
            {patch && <Pill tone="warn">{M.experimentalTag}</Pill>}
            {ranked && rank && <Suspicion score={rank(row)} />}
          </div>
          {isAuditSample(row) && (
            <p className="audit-mark">
              <span>
                <Pill>{E.audit.tag}</Pill>
              </span>
              <span>{E.audit.why}</span>
            </p>
          )}
          {/* 확정 단추와 방금 확정 줄은 사진을 넘기거나 확정해도 제자리에 있다 (높이가 고정되어 있다). */}
          <div className="review-decide">
            <div className="row decide-buttons">
              {choices.map((c, i) => {
                const text = sorting
                  ? M.decideClass(c.label, i + 1)
                  : i === 0
                    ? M.decideOk
                    : M.decideNg;
                const key = sorting ? String(i + 1) : i === 0 ? RF.keyHint.pass : RF.keyHint.fail;
                return (
                  <button
                    key={c.decision}
                    type="button"
                    className={`btn decide-btn ${sorting ? 'kind' : i === 0 ? 'pass' : 'fail'}`}
                    disabled={busy || !rowPending}
                    aria-label={text}
                    aria-keyshortcuts={key}
                    onClick={() => decide(c)}
                  >
                    <span>{text}</span>
                    <kbd aria-hidden="true">{key}</kbd>
                  </button>
                );
              })}
            </div>
            <div className="decide-status small" role="status">
              {row.decision !== null ? (
                <>
                  <span>
                    {RF.decidedLine(
                      decisionWord(row.decision),
                      person(row.reviewer),
                      formatTimeOfDay(row.reviewedAt),
                    )}
                  </span>
                  {confirmed && (
                    <Button size="sm" disabled={busy} onClick={() => undo(row)}>
                      {M.undo}
                    </Button>
                  )}
                </>
              ) : claimed.has(row.id) ? (
                <span className="muted">{M.recording}</span>
              ) : !rowPending ? (
                <span className="muted">{RF.notDecidable}</span>
              ) : null}
            </div>
          </div>
          <div className="review-last small" role="status">
            {last && (
              <>
                <span>{M.lastRecorded(last.label)}</span>
                <span className="row">
                  <Button
                    size="sm"
                    disabled={busy}
                    onClick={() => {
                      const target = undoTarget(last, rows);
                      if (target) undo(target);
                    }}
                  >
                    {M.undo}
                  </Button>
                  <Button size="sm" onClick={clear}>
                    {M.dismiss}
                  </Button>
                </span>
              </>
            )}
          </div>
          {patch && (
            <p className="small">
              <Pill tone="warn">{M.experimentalTag}</Pill> {M.experimentalNote}
            </p>
          )}
          {row.reason && !isAuditSample(row) && (
            <p className="small">
              {M.reasonNotice}: {M.reasons[row.reason] ?? M.reasonUnknown}
            </p>
          )}
          {row.readings && <Readings readings={row.readings} />}
          <CarryPanel projectId={project.id} runId={run.id} row={row} />
          {hasOverlay && (
            <div className="stack">
              <label className="check small">
                <input
                  type="checkbox"
                  checked={overlay}
                  onChange={(e) => setOverlay(e.target.checked)}
                />
                {M.overlayOn}
              </label>
              {!overlay && <p className="small muted">{M.overlayOff}</p>}
            </div>
          )}
          <a
            className="small"
            href={urls.image(row.id, false, 2560)}
            target="_blank"
            rel="noreferrer"
          >
            {M.openOriginal}
          </a>
          {patch && <CandidateList row={row} />}
          <p className="small muted">{M.decideNote}</p>
          {confirmed && <p className="small muted">{M.undoHint}</p>}
          <div className="row">
            <Button size="sm" disabled={at === 0} onClick={() => go(at - 1)}>
              {M.reviewPrev}
            </Button>
            <Button size="sm" disabled={at >= rows.length - 1} onClick={() => go(at + 1)}>
              {M.reviewNext}
            </Button>
          </div>
          <p className="small muted">{sorting ? M.reviewKeysSorting : M.reviewKeys}</p>
        </Card>
      </div>
    </div>
  );
}

/** 서버가 그린 사진 주소. 표시를 끄면 겹침 없는 사진(원본 그대로, 긴 변 2048 px)이다. */
function shown(
  row: InspectionRow,
  overlay: boolean,
  urls: { image: (rowId: number, overlay: boolean, size?: number) => string },
): string {
  if (overlay) return row.overlayPreviewUrl ?? urls.image(row.id, true);
  return row.previewUrl ?? urls.image(row.id, false);
}

function CandidateList({ row }: { row: InspectionRow }) {
  const found = row.candidates ?? [];
  return (
    <div className="stack">
      <h3>{M.candidateTitle}</h3>
      {found.length === 0 ? (
        <p className="small muted">{M.candidateNone}</p>
      ) : (
        <ol className="small keylist">
          {found.slice(0, 12).map((c, i) => (
            <li key={`${c.x}:${c.y}:${i}`}>
              {M.candidateLine(
                i + 1,
                Math.round(c.x),
                Math.round(c.y),
                Math.round(c.width),
                Math.round(c.height),
                c.peakScore.toFixed(3),
              )}
            </li>
          ))}
        </ol>
      )}
      <p className="small muted">{M.candidateNote}</p>
    </div>
  );
}

function ReviewImage({ src, alt, onError }: { src: string; alt: string; onError: () => void }) {
  const [ratio, setRatio] = useState<number | null>(null);
  return (
    <div className="heat-frame" style={{ ['--ratio' as string]: String(ratio ?? 1.5) }}>
      <div className="heat-image">
        <img
          src={src}
          alt={alt}
          draggable={false}
          onLoad={(e) => setRatio(e.currentTarget.naturalWidth / e.currentTarget.naturalHeight)}
          onError={onError}
        />
      </div>
    </div>
  );
}

/** 지금 사진의 불량 가능성: 순서가 왜 이런지 보이게 한다 (점수는 title) */
function Suspicion({ score }: { score: number | null }) {
  const level = suspicionLevel(score);
  if (!level || score === null) return null;
  return (
    <span
      className={`suspicion ${level} small`}
      title={level === 'must' ? E.order.mustTitle : E.order.score(Math.round(score * 100))}
    >
      {E.order.column} {E.order.level[level]}
    </span>
  );
}

/**
 * 검출·영역 분할에서 서버가 "위치를 충분히 찾지 못했다"고 판단한 모델(operatingEvidence.reason =
 * insufficient_localization)이면 표시된 위치를 믿지 말고 사진 전체를 보라고 말한다. 기준값은 서버가 정하고
 * 계약에 숫자로 주지 않으므로 화면은 사유만 읽는다. 근거의 모델과 검사의 모델이 다르면 말하지 않는다.
 */
export function locationUnreliable(
  project: Pick<Project, 'task' | 'passEvidence'>,
  run: Pick<InspectionRun, 'modelId'>,
): boolean {
  const e = project.passEvidence;
  return (
    (project.task === 'location' || project.task === 'segmentation') &&
    e?.reason === 'insufficient_localization' &&
    (e.modelId === null || e.modelId === run.modelId)
  );
}
