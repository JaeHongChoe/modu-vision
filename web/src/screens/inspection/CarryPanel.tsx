import { usePersonName } from '../TeamSession';
import { useEffect, useRef, useState } from 'react';
import { Link, useHref } from 'react-router-dom';
import { PhotoLightbox } from '../../components/PhotoLightbox';
import { ApiError, useApi, useReviewRegion, type InspectionRow } from '../../api';
import { Button, LinkButton } from '../../components/Button';
import { Pill } from '../../components/Tag';
import { useDismissibleToast } from '../../components/Toast';
import { WarningBox } from '../../components/Warning';
import { formatDateTime, formatShortId } from '../../domain/format';
import {
  carriedDecisionOf,
  decisionWord,
  inspectionOutlines,
  previousDecisionLine as previousLine,
  undoneToRecheck,
} from '../../domain/inspection';
import { inspection } from '../../messages';
import { carry as C } from '../../messages.line';
import { carryNotice as N } from '../../messages.inspect';
import { reviewNext as RN } from '../../messages.reviewnext';
import { shortcutKey } from '../../domain/reviewKeys';
import { acted, type ConfirmGuard } from './useConfirmGate';

function CarriedLine({ who, when }: { who: string | null; when: string | null | undefined }) {
  const stamp = formatDateTime(when);
  return (
    <>
      {C.carriedLine(who)}
      {stamp && (
        <>
          {' '}
          · <time dateTime={when ?? undefined}>{stamp}</time>
        </>
      )}
    </>
  );
}

/** 이어받은 판정 표시 (목록 칸 안의 작은 표지). 이어받은 판정은 조용히: 누가 · 언제 한 줄 */
export function CarryMarker({ row, sorting }: { row: InspectionRow; sorting: boolean }) {
  const person = usePersonName();
  if (row.needsReview) {
    // 이전 판정을 알 때만 "이어받지 않았다"를 말한다. 모르는 이전 서버는 표지만 보이고 설명은 한 장씩 확인에 둔다.
    const line = previousLine(row, 'row', sorting);
    return (
      <span className="carry-tag">
        <Pill tone="warn">{C.needsReviewTag}</Pill>
        {line && <span className="small"> {line}</span>}
      </span>
    );
  }
  // 앞의 판정 상태 문장에 붙지 않게 한 칸 띄운다.
  if (undoneToRecheck(row))
    return (
      <>
        {' '}
        <span className="carry-tag small">{previousLine(row, 'row', sorting)}</span>
      </>
    );
  const carried = carriedDecisionOf(row);
  if (carried)
    return (
      <span
        className="carry-tag is-quiet small muted"
        title={C.carriedLineAria(formatShortId(carried.sourceRun))}
      >
        <CarriedLine who={person(carried.reviewer) || null} when={carried.reviewedAt} />
      </span>
    );
  return null;
}

/**
 * 한 장씩 확인 화면의 이어받은 판정과 재검토 필요 설명, 영역별 확인·해제.
 * 불량으로 확인한 영역은 그 사진에 대한 불량 의견이라 합격이던 사진이 재검 대기가 된다. 근거가 바뀌었으면 서버가 409로 거절해 최신 상태를 다시 읽는다.
 */
export function CarryPanel({
  projectId,
  runId,
  sorting,
  row,
  regionMode,
  locked,
  rejectOnly = false,
  highlighted,
  onHighlight,
  onCompare,
  takes,
}: {
  projectId: string;
  runId: string;
  sorting: boolean;
  row: InspectionRow;
  /** 방금 기록한 자리에서 다른 단추를 누른 것이 아닌가 (확정 보호) */
  takes: ConfirmGuard['takes'];
  locked: boolean;
  /** 서버가 영역의 확인·해제를 받지 않는 사진. 재검 이유는 판정 옆에 이미 있다. */
  rejectOnly?: boolean;
  regionMode: 'blind' | 'unmapped' | 'hidden' | 'visible';
  highlighted: number | null;
  onHighlight: (index: number) => void;
  onCompare: () => void;
}) {
  const person = usePersonName();
  const toast = useDismissibleToast();
  const dismiss = useRef<(() => void) | null>(null);
  // 다음 사진에서 이전 영역의 조작 안내를 따라 하지 않도록 이 사진의 알림만 닫는다.
  useEffect(() => () => dismiss.current?.(), [row.id, runId]);
  const review = useReviewRegion(projectId, runId);
  const regions = regionMode === 'blind' ? [] : (row.regionDecisions ?? []);
  const visible = regionMode === 'visible';
  const { outlines, offset } = inspectionOutlines(row);
  /** 모델이 찾은 불량의 종류. 자리와 짝지을 수 없으면 적지 않는다. */
  const kindOf = (i: number) => (offset === null ? undefined : outlines[offset + i]?.cls);
  /** 기록하는 중인 영역: 그동안 다른 영역은 바로 답할 수 있다 */
  const [saving, setSaving] = useState<ReadonlySet<number>>(new Set());
  const carried = carriedDecisionOf(row);
  const asks = row.needsReview && !rejectOnly;
  const answers = visible && !locked && !rejectOnly && regions.length > 0;
  /** 이 영역에 지금 할 수 있는 답인가. 이미 한 답은 다시 받지 않는다. */
  const canSay = (index: number, decision: 'confirm' | 'dismiss') => {
    const r = regions[index];
    if (!r || !answers || saving.has(index)) return false;
    return decision === 'confirm'
      ? !(r.decision === 'confirm' && !(r.defectStands && !r.ownDefect))
      : !(r.decision === 'dismiss' && !r.ownDefect);
  };
  const record = (index: number, decision: 'confirm' | 'dismiss', hash: string, key = false) => {
    if (!canSay(index, decision)) return;
    const act = `area:${index}:${decision}`;
    if (!key && !takes(act)) return;
    const message = (text: string) => C.regionMessage(inspection.rowNo(row.id), text);
    // 포인터로 가리킨 곳과 키보드로 누른 단추가 다르면 먼저 기록할 위치를 보여 준다.
    if (highlighted !== index) {
      onHighlight(index);
      dismiss.current = toast(message(C.regionCheckAgain(index + 1)), undefined, 'page');
      return;
    }
    if (!key) acted(act);
    const settle = (text: string) => {
      setSaving((was) => new Set([...was].filter((i) => i !== index)));
      return toast(message(text), undefined, 'page');
    };
    setSaving((was) => new Set(was).add(index));
    // 영역마다 따로 보내고 따로 답을 듣는다: 앞의 영역을 기록하는 동안 다음 영역에 답한 것이 빠지지 않는다.
    const shown = regions[index]!.decision;
    review.mutateAsync({ rowId: row.id, index, decision, evidenceHash: hash, shown }).then(
      () => {
        dismiss.current = settle(C.regionRecorded(index + 1, decision));
      },
      (e: unknown) => void settle(e instanceof ApiError ? e.message : C.regionFailed),
    );
  };
  const onKey = useRef<(e: KeyboardEvent) => void>(() => undefined);
  onKey.current = (e) => {
    const key = shortcutKey(e);
    if (!answers || e.repeat || e.altKey || e.ctrlKey || e.metaKey) return;
    if (key !== 'n' && key !== 'b' && key !== 'u') return;
    if (document.querySelector('[role="alertdialog"], [role="dialog"]')) return;
    e.preventDefault();
    if (key === 'n') return onHighlight(((highlighted ?? -1) + 1) % regions.length);
    // 표시한 영역이 없으면 record가 첫 영역을 보이기만 하고 기록하지 않는다.
    const index = highlighted ?? 0;
    record(index, key === 'b' ? 'confirm' : 'dismiss', regions[index]!.evidenceHash, true);
  };
  useEffect(() => {
    const listen = (e: KeyboardEvent) => onKey.current(e);
    window.addEventListener('keydown', listen);
    return () => window.removeEventListener('keydown', listen);
  }, []);
  if (!asks && !carried && regions.length === 0) return null;
  const source = carried ? formatShortId(carried.sourceRun) : '';
  const stateWord = (d: 'confirm' | 'dismiss' | null) =>
    d === 'confirm' ? C.stateConfirm : d === 'dismiss' ? C.stateDismiss : C.stateNone;
  return (
    <div className="stack carry-panel">
      {asks && (
        <div role="alert">
          <WarningBox
            tone="warn"
            title={C.needsReviewTitle}
            body={previousLine(row, 'body', sorting) ?? N.recheckBody(N.unknownReason)}
          >
            {row.previousDecision && (
              <SourcePhoto
                key={row.id}
                projectId={projectId}
                runId={runId}
                photoId={row.id}
                sourceRun={row.previousDecision.sourceRun}
                sourcePhotoId={row.previousDecision.sourcePhotoId}
                onCompare={onCompare}
              />
            )}
          </WarningBox>
        </div>
      )}
      {carried && (
        <div className="stack carry-quiet" role="status">
          <p className="small">
            <b>
              <CarriedLine who={person(carried.reviewer) || null} when={carried.reviewedAt} />
            </b>
            {' · '}
            {C.carriedDecision(
              sorting && !row.closureReason
                ? inspection.sortedKind(carried.decision)
                : decisionWord(carried.decision),
            )}
          </p>
          <p className="small muted">{C.carriedBody(source, null)}</p>
          <div>
            <SourcePhoto
              key={row.id}
              projectId={projectId}
              runId={runId}
              photoId={row.id}
              sourceRun={carried.sourceRun}
              sourcePhotoId={row.decisionSourcePhotoId}
              onCompare={onCompare}
            />
          </div>
        </div>
      )}
      {regions.length > 0 && (
        <div className="stack">
          <h3>{C.regionsTitle}</h3>
          <p className="small muted">{C.regionsLead}</p>
          <p className="small">
            {visible ? C.regionFocus : regionMode === 'hidden' ? C.regionHidden : C.regionUnmapped}
          </p>
          {answers && <p className="small muted">{RN.regionKeys}</p>}
          <ul className="stack review-regions">
            {regions.map((r, i) => (
              <li
                key={`${i}-${r.evidenceHash}`}
                className="row between"
                data-highlighted={highlighted === i ? true : undefined}
                onPointerEnter={() => visible && onHighlight(i)}
                onFocusCapture={() => visible && onHighlight(i)}
                onKeyDownCapture={(event) => {
                  if (event.repeat && (event.key === 'Enter' || event.key === ' '))
                    event.preventDefault();
                }}
              >
                <span>
                  {visible ? (
                    <LinkButton
                      aria-label={C.regionLocate(i + 1, kindOf(i))}
                      aria-pressed={highlighted === i}
                      onClick={() => onHighlight(i)}
                    >
                      {C.regionLine(i + 1, kindOf(i))}
                    </LinkButton>
                  ) : (
                    <b>{C.regionLine(i + 1, kindOf(i))}</b>
                  )}{' '}
                  · {saving.has(i) ? RN.regionSaving : stateWord(r.decision)}
                  {r.defectStands && r.decision !== 'confirm' && (
                    <> · {r.ownDefect ? C.stateOwnDefect : C.stateDefectStands}</>
                  )}
                  {r.decision && (
                    <span className="small muted">
                      {' '}
                      · {r.sourceRun ? C.fromRun(formatShortId(r.sourceRun)) : C.direct}
                    </span>
                  )}
                </span>
                {!rejectOnly && (
                  <span className="row">
                    <Button
                      size="sm"
                      aria-label={C.confirmAria(i + 1)}
                      disabled={!canSay(i, 'confirm')}
                      onClick={() => record(i, 'confirm', r.evidenceHash)}
                    >
                      {C.confirm}
                    </Button>
                    <Button
                      size="sm"
                      aria-label={C.dismissAria(i + 1)}
                      disabled={!canSay(i, 'dismiss')}
                      onClick={() => record(i, 'dismiss', r.evidenceHash)}
                    >
                      {C.dismiss}
                    </Button>
                  </span>
                )}
              </li>
            ))}
          </ul>
          {!rejectOnly && <p className="small muted">{C.regionNote}</p>}
        </div>
      )}
    </div>
  );
}

/** 같은 이름의 다른 사진이나 이번 검사 번호로 지난 사진을 추측하지 않습니다. */
function SourcePhoto({
  projectId,
  runId,
  photoId,
  sourceRun,
  sourcePhotoId,
  onCompare,
}: {
  projectId: string;
  runId: string;
  photoId: number;
  sourceRun: string;
  sourcePhotoId?: number | null;
  onCompare: () => void;
}) {
  const api = useApi();
  const [index, setIndex] = useState<number | null>(null);
  const path = `/p/${projectId}/operate/inspect/${encodeURIComponent(sourceRun)}`;
  const href = useHref(path);
  if (!sourcePhotoId || !Number.isSafeInteger(sourcePhotoId) || sourcePhotoId < 1)
    return (
      <LinkButton
        title={N.sourceLink}
        onClick={() => {
          onCompare();
          window.open(href, '_blank', 'noopener,noreferrer');
        }}
      >
        {N.openPrevious}
      </LinkButton>
    );
  const photo = (run: string, id: number, previous: boolean) => ({
    id: `${run}-${id}`,
    file: N.photo(formatShortId(run), id, previous),
    url: api.inspectionImageUrl(projectId, run, id, false, 2560),
  });
  return (
    <>
      <LinkButton
        aria-haspopup="dialog"
        onClick={() => {
          onCompare();
          setIndex(0);
        }}
      >
        {N.comparePrevious}
      </LinkButton>
      {index !== null && (
        <PhotoLightbox
          photos={[photo(sourceRun, sourcePhotoId, true), photo(runId, photoId, false)]}
          index={index}
          onIndex={setIndex}
          onClose={() => setIndex(null)}
          caption={() => N.readOnly}
          controls={() => (
            <div className="row">
              <Button
                size="sm"
                aria-pressed={index === 0}
                variant={index === 0 ? 'primary' : 'default'}
                onClick={() => setIndex(0)}
              >
                {N.previousPhoto}
              </Button>
              <Button
                size="sm"
                aria-pressed={index === 1}
                variant={index === 1 ? 'primary' : 'default'}
                onClick={() => setIndex(1)}
              >
                {N.currentPhoto}
              </Button>
              <Link className="link small" target="_blank" rel="noreferrer" to={path}>
                {N.sourceLink}
              </Link>
            </div>
          )}
        />
      )}
    </>
  );
}
