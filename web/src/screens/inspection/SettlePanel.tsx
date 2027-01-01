import { PreparingRecords, preparingRecords, waitForRecords } from '../access/recordPreparation';
import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { useQuery } from '../../api/cacheWrite';
import { ApiError, useApi, useUndoInspection } from '../../api';
import type { InspectionRow, SettlementState } from '../../api/inspection';
import type { QueueItem } from '../../api/projectAccess';
import { inPanel } from '../../assistant/activity';
import { Button } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { useToast } from '../../components/Toast';
import { formatDateTime, formatTimeOfDay } from '../../domain/format';
import { decisionWord } from '../../domain/inspection';
import { shortcutKey } from '../../domain/reviewKeys';
import type { SeenRecord } from '../../domain/seenRecord';
import { inspection as M } from '../../messages';
import { lowWindow as LW } from '../../messages.lowwindow';
import { lineReview as LR, reviewFlow as RF } from '../../messages.review';
import { usePersonName } from '../TeamSession';
import { ArmedNote } from './ArmedNote';
import type { ConfirmToken } from './confirmGate';
import { acted, confirmButtonHandlers, usePendingPass, type ConfirmGuard } from './useConfirmGate';
import { useSeenPass } from './useSeenPass';

type Verdict = 'OK' | 'NG';

/** 되돌리기를 보낼 사진. 라인 기록에는 두지 않는다. */
export interface SettledPhoto {
  projectId: string;
  run: { id: string; policyRevision: string };
  row: InspectionRow;
}

/**
 * 방금 한 이견 정리를 정리한 본인이 되돌린다. 그 뒤에 다른 기록이 없을 때만 서버가 허용한다(canUndo). 정리한
 * 직후에는 Z도 이 정리를 되돌린다: 가장 나중에 한 일이 이 정리이므로 앞서 확정한 다른 사진을 되돌리지 않는다.
 */
function SettlementUndo({
  photo,
  fresh,
  takes,
}: {
  photo: SettledPhoto;
  fresh: boolean;
  takes: ConfirmGuard['takes'];
}) {
  const { projectId, run, row } = photo;
  const toast = useToast();
  const undo = useUndoInspection(projectId, run.id);
  const send = () => {
    if (undo.isPending) return;
    acted('settle-undo');
    undo.mutate(
      {
        rowId: row.id,
        guard: {
          revision: row.decisionRevision,
          policyRevision: run.policyRevision,
          records: 'undo',
        },
      },
      {
        onSuccess: (left) =>
          toast(
            `${M.rowNo(row.id)} · ${left.settlement?.toSettle ? M.settle.undone : M.settle.undoneOther}`,
          ),
      },
    );
  };
  const latest = useRef(send);
  latest.current = send;
  useEffect(() => {
    if (!fresh) return;
    const onKey = (e: KeyboardEvent) => {
      if (
        shortcutKey(e) !== 'z' ||
        e.altKey ||
        e.shiftKey ||
        inPanel(e) ||
        document.querySelector('[role="alertdialog"], [role="dialog"]')
      )
        return;
      // 한 장씩 확인의 Z(방금 확정한 다른 사진을 되돌린다)보다 먼저 받는다.
      e.preventDefault();
      e.stopImmediatePropagation();
      if (!e.repeat) latest.current();
    };
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, [fresh]);
  return (
    <>
      {/* 정리한 판정이 확정이면 '확정 되돌리기' 단추가 같은 일을 하므로 단추를 하나만 둔다. */}
      {row.undoRecords !== 'undo' && (
        <div>
          <Button
            size="sm"
            disabled={undo.isPending}
            onClick={() => takes('settle-undo') && send()}
          >
            {M.settle.undo} {fresh && <kbd aria-hidden="true">Z</kbd>}
          </Button>
        </div>
      )}
      {undo.error && <FormError>{undo.error.message}</FormError>}
    </>
  );
}

/**
 * 담당자가 마지막으로 정리한 이견. 정리해도 사람마다의 의견은 남으므로 이견은 이력에 계속 보인다. 같은 정리를
 * 다시 묻지 않고, 그 뒤에 다른 의견이 나왔을 때만 새 정리를 받는다 (서버의 toSettle).
 */
export function LastSettlement({
  state,
  photo,
  takes,
}: {
  state?: SettlementState | null;
  photo?: SettledPhoto;
  /** 방금 기록한 자리에서 다른 단추를 누른 것이 아닌가 (확정 보호). 없으면 되돌리기를 두지 않는다. */
  takes?: ConfirmGuard['takes'];
}) {
  const person = usePersonName();
  const last = state?.last;
  /** 이 사진을 열었을 때의 정리. 그 뒤에 한 정리만 '방금 한 정리'다. */
  const opened = useRef(last?.at ?? null);
  if (!last) return null;
  const title = M.settle.last(
    decisionWord(last.decision),
    person(last.by) || null,
    formatDateTime(last.at),
  );
  return (
    <div className="stack">
      <h3>{M.settle.lastTitle}</h3>
      <p className="small">{title}</p>
      {last.reason && <p className="small">{M.settle.lastReason(last.reason)}</p>}
      {state.canSettle && (
        <p className="small muted">
          {last.disputedSince ? M.settle.changedSince : M.settle.unchanged}
        </p>
      )}
      {photo && takes && last.canUndo && (
        <SettlementUndo photo={photo} fresh={(last.at ?? null) !== opened.current} takes={takes} />
      )}
    </div>
  );
}

/** 정리를 받기 전에 확인할 것: 사진이 보인 시간, 이 사진의 의견, 다른 사람의 맡기 */
export interface SettleAsks {
  /** 한 장씩 확인·라인 확인의 확정 보호. 합격 정리는 이 보호를 거친 누름만 받는다. */
  guard: ConfirmGuard;
  state?: SettlementState | null;
  /** 다른 사람이 맡은 검사 사진: 정리를 받지 않는다 */
  held?: { projectId: string; photo: string } | null;
}

/** 이 사진을 맡은 항목 (재검·이어받지 못한 사진·두 사람 확인) */
export const holds = (item: Pick<QueueItem, 'id'>, photo: string) =>
  item.id === `inspection/${photo}` ||
  item.id === `blocked/${photo}` ||
  item.id.startsWith(`second/inspection/${photo}/`);

/** 다른 사람이 맡아 정리할 수 없는 사진: 늦어도 언제 풀리는지와 넘겨받는 곳을 한 문장으로 말한다. */
function Held({ projectId, photo }: { projectId: string; photo: string }) {
  const access = useApi().projectAccess;
  const claims = useQuery({
    ...waitForRecords,
    queryKey: ['review-queue', projectId, 'claimed'],
    queryFn: () => access!.queue(projectId, { includeClaimed: true, claimedOnly: true }),
    enabled: Boolean(access),
    refetchInterval: 30_000,
  });
  if (preparingRecords(claims.failureReason))
    return <PreparingRecords error={claims.failureReason} />;
  const until = claims.data?.items.find((item) => holds(item, photo))?.claimExpiresAt;
  return <p role="status">{M.settle.held(until ? formatTimeOfDay(until) : null)}</p>;
}

/**
 * 담당자의 이견 정리. 서로 다른 두 의견(먼저 기록한 의견과 다른 사람의 의견)을 보이고, 남길 판정과
 * 사유를 받아 기록한다. 기록한 판정과 사유는 판정 이력에 남는다. 검사 사진과 라인 기록이 함께 쓴다.
 */
export function SettlePanel({
  standing,
  opinion,
  busy,
  error,
  asks,
  noPhoto = false,
  onSettle,
}: {
  /** 먼저 기록한 의견 (OK·NG). 재검인 사진에는 효력이 있는 판정이 없다. */
  standing: string;
  /** 다른 사람의 의견 (다른 사람의 확정을 되돌리려 해 기록된 이견이면 없다) */
  opinion?: string | null;
  busy: boolean;
  error?: unknown;
  asks: SettleAsks;
  /** 볼 수 있는 사진이 없는 라인 기록: 합격 정리는 부품을 직접 확인했다는 표시가 있어야 하고, 정리 사유가 확인한 내용이다 */
  noPhoto?: boolean;
  /** visibleMs: 합격으로 정리한 누름까지 사진이 보인 시간 (ms). seen: 누른 순간 화면에 있던 것 */
  onSettle: (decision: Verdict, reason: string, visibleMs?: number, seen?: SeenRecord) => void;
}) {
  const [choice, setChoice] = useState<Verdict | null>(null);
  const [reason, setReason] = useState('');
  const [partChecked, setPartChecked] = useState(false);
  /** 합격 정리의 첫 누름을 받았다: 무엇이 기록되는지 읽은 뒤 한 번 더 눌러야 기록한다 */
  const [armed, setArmed] = useState(false);
  const pendingPass = usePendingPass(armed ? 1 : null);
  const { guard, state, held } = asks;
  // 첫 확정과 같은 사유(일부만 봄, 원본을 보지 못함)도 이 안내에서 말한다. 합격 정리는 사유가 없어도 한 번 더 묻는다.
  const disarm = useCallback(() => setArmed(false), []);
  const seenPass = useSeenPass(guard.seen ?? null, armed, disarm);
  const passReady = pendingPass && seenPass.ready;
  useEffect(() => {
    if (!guard.open || guard.refused) setArmed(false);
  }, [guard.open, guard.refused]);
  const title = useId();
  const hint = useId();
  const statement = noPhoto && choice === 'OK';
  const ready = choice !== null && reason.trim().length > 0 && !busy && (!statement || partChecked);
  const failure =
    error instanceof ApiError && error.code === 'nothing_to_settle'
      ? M.settle.nothing
      : error instanceof Error
        ? error.message
        : null;
  const pass = choice === 'OK';
  const settlePass = (token: ConfirmToken) => {
    if (!ready || !pass || !passReady) return;
    const pressed = seenPass.press(true, true);
    if (pressed.ask) return setArmed(true);
    setArmed(false);
    acted('settle:OK');
    onSettle('OK', reason.trim(), token.visibleMs, pressed.seen);
  };
  if (held)
    return (
      <div className="stack">
        <h3>{M.settle.title}</h3>
        <Held {...held} />
      </div>
    );
  return (
    <form
      className={'stack settle-form' + (statement ? ' settle-form-part' : '')}
      // 알림이 사유 칸과 단추를 가리지 않게 한다 (Toast의 KEEP_CLEAR)
      data-keep-clear=""
      aria-labelledby={title}
      onSubmit={(e) => {
        e.preventDefault();
        // 불합격은 한 번에 기록한다. 합격은 아래 단추의 확정 보호를 거친 누름만 받는다.
        if (!ready || pass || !guard.takes('settle:NG')) return;
        acted('settle:NG');
        onSettle(choice, reason.trim(), undefined, seenPass.record(false));
      }}
    >
      <h3 id={title}>{M.settle.title}</h3>
      <p className="small">
        {opinion
          ? M.settle.both(decisionWord(standing), decisionWord(opinion))
          : M.settle.one(decisionWord(standing))}
      </p>
      <p className="small muted">{M.settle.note}</p>
      <fieldset className="row">
        <legend className="small">{M.settle.choice}</legend>
        {(['OK', 'NG'] as const).map((value) => (
          <label key={value} className="row small">
            <input
              type="radio"
              name={title + '-choice'}
              value={value}
              checked={choice === value}
              onChange={() => {
                setChoice(value);
                setArmed(false);
              }}
            />
            {decisionWord(value)}
          </label>
        ))}
      </fieldset>
      {statement && (
        <label className="check">
          <input
            type="checkbox"
            checked={partChecked}
            disabled={busy}
            onChange={(e) => {
              setPartChecked(e.target.checked);
              setArmed(false);
            }}
          />
          {LR.noPhoto.checked}
        </label>
      )}
      <label className="field">
        {M.settle.reason}
        <textarea
          className="input"
          maxLength={500}
          aria-describedby={hint}
          value={reason}
          onChange={(e) => {
            setReason(e.target.value);
            setArmed(false);
          }}
        />
        <span id={hint} className="small muted">
          {statement ? LR.noPhoto.settleHint : M.settle.reasonHint}
        </span>
      </label>
      {failure && <FormError>{failure}</FormError>}
      <div>
        <Button
          type="submit"
          disabled={!ready || (pass && (!guard.open || !passReady))}
          aria-describedby={armed ? hint + '-armed' : undefined}
          {...(pass
            ? confirmButtonHandlers(guard, guard.photo, settlePass, { act: 'settle:OK' })
            : {})}
        >
          {busy ? M.settle.saving : armed ? M.settle.submitAgain : M.settle.submit}
        </Button>
      </div>
      {armed ? (
        <ArmedNote
          id={hint + '-armed'}
          text={seenPass.notice(
            (noPhoto ? LR.noPhoto.settleArmed : M.settle.passArmed)(state?.rejects ?? 0),
            RF.passButton,
          )}
        />
      ) : (
        <div className="small muted" role="status">
          {pass && guard.covered ? LW.notInView : pass && guard.early ? RF.tooEarly : null}
        </div>
      )}
    </form>
  );
}
