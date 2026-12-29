import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useLocation, useNavigate } from 'react-router-dom';
import { photoToCheck, useApi, usePhotoAsk, type Project } from '../../api';
import { isRevisionConflict } from '../../api/errors';
import { useOperationDay } from '../../api/operationDay';
import {
  expectedClaim,
  type LineAnswer,
  type LineSettlement,
  type QueueItem,
} from '../../api/projectAccess';
import { Button, LinkButton } from '../../components/Button';
import { Card } from '../../components/Card';
import { FormError } from '../../components/FormError';
import { useShortcuts } from '../../components/ShortcutSheet';
import { LoadingBlock } from '../../components/StateMessage';
import { ZoomStage, type StageHandle } from '../../components/ZoomStage';
import { common, inspection as I } from '../../messages';
import { queue as Q } from '../../messages.access';
import { carryNotice } from '../../messages.inspect';
import { lowWindow as LW } from '../../messages.lowwindow';
import { lineReview as M, reviewFlow as R } from '../../messages.review';
import { lineOriginals } from '../../messages.lineOriginals';
import { shortcuts } from '../../messages.workscreen';
import { usePageTitle } from '../../usePageTitle';
import { useFitHeight } from '../data/useFitHeight';
import { operationStamp } from '../../domain/operationTime';
import { inputZone } from '../operation/inputAlerts';
import { LineIdentity, LinePending } from './LinePending';
import { LastSettlement, SettlePanel } from './SettlePanel';
import { useLineQueue } from './useLineQueue';
import { shownFor } from '../../api/inspection';
import type { ConfirmToken } from './confirmGate';
import { PlaceNote } from './PlaceNote';
import { acted, confirmButtonHandlers, useConfirmGate, usePendingPass } from './useConfirmGate';
import { useSeenPass } from './useSeenPass';
import { useReviewSight } from './ReviewSight';

type Verdict = LineAnswer['verdict'];
type Change = { item: QueueItem; body: LineAnswer };
/** 두 사람 확인 대상이면 한 사람의 합격은 대기로, 다른 사람의 다른 판정은 갈린 의견으로 남는다.
 *  저장한 양품 의견으로 판정이 바뀌지 않는 기록은 의견(또는 부품 확인)만 남는다. */
type Outcome = 'pending' | 'disagreed' | 'open' | 'opinion' | 'checked' | null;

/** 라인 사진은 검사 묶음의 행 번호가 없다. 배정과 판정은 같은 결정 번호로 다시 대조한다. */
export function LineReview({ project, decisionId }: { project: Project; decisionId: string }) {
  const id = project.id;
  const api = useApi().projectAccess;
  const cache = useQueryClient();
  const navigate = useNavigate();
  usePageTitle(Q.kinds.line, project.name);
  const { query, canInspect, enabled, first, current, total, open, shared } = useLineQueue(
    project,
    'line/' + decisionId,
  );
  const calendar = useOperationDay(id, enabled);
  const clock = calendar.error ? undefined : calendar.data;
  const zone = clock?.legacy ? undefined : clock?.timeZone;
  const [image, setImage] = useState<'loading' | 'failed' | 'ready'>('loading');
  const ask = usePhotoAsk();
  const [armed, setArmed] = useState<number | null>(null);
  const pendingPass = usePendingPass(armed);
  const [saved, setSaved] = useState<(Change & { outcome: Outcome }) | null>(null);
  // 사진을 보관하지 않은 기록의 합격: 부품을 직접 확인했다는 표시와 확인한 내용
  const [partChecked, setPartChecked] = useState(false);
  const [note, setNote] = useState('');
  const [needStatement, setNeedStatement] = useState(false);
  const noteId = useId();
  const [pendingList, setPendingList] = useState(false);
  const fit = useRef<HTMLDivElement>(null);
  useFitHeight(fit, { reserve: 16, min: 300 });
  const leave = () => navigate('/');
  const release = useMutation({
    mutationFn: () =>
      api!.act(id, {
        item: 'line/' + decisionId,
        action: 'release',
        expectedClaim: current && expectedClaim(current),
      }),
    onSuccess: leave,
    onSettled: () => void cache.invalidateQueries({ queryKey: ['review-queue', id] }),
  });
  const save = useMutation({
    mutationFn: async ({ body, item }: Change) => {
      if (!shared) return api!.confirmLine!(id, decisionId, body);
      if (body.verdict)
        return api!.confirmLine!(id, decisionId, { ...body, expectedClaim: expectedClaim(item) });
      // 맡기는 확정과 함께 끝났다. 되돌리기는 저장한 판정 번호만으로 보내고, 되돌린 기록을 이어서 보도록 다시 맡는다.
      // 다시 맡지 못해도 되돌리기는 저장되었다. 그때에는 화면이 맡기 단추를 보인다.
      const undone = await api!.confirmLine!(id, decisionId, body);
      await api!.act(id, { item: item.id, action: 'claim' }).catch(() => undefined);
      return undone;
    },
    onSuccess: (result, { item, body }) => {
      // 방금 확정한 사진은 대기 목록에서 사라진다. 되돌릴 때에는 저장된 판정의 번호를 쓴다.
      const latest = result.overrideHistory.at(-1);
      // 다른 사람의 불합격이 남아 있는 기록의 합격도 확정이 아니라 다른 의견으로 기록된다.
      const outcome: Outcome =
        latest?.secondCheck === 'disagreed' || latest?.event === 'disagreement'
          ? 'disagreed'
          : body.verdict === 'OK' && latest?.opinion === 'OK'
            ? latest.partChecked
              ? 'checked'
              : 'opinion'
            : result.reasons.includes('second_check_pending')
              ? 'pending'
              : null;
      setSaved(
        body.verdict ? { item, outcome, body: { ...body, revision: result.revision } } : null,
      );
    },
    onSettled: async () => {
      await Promise.all(
        // 판정이 거절되었을 때에도 표시가 필요한지 다시 묻는다: 그 사이에 합격이 보류되었을 수 있다.
        [
          'review-queue',
          'decisions',
          'project',
          'projects',
          'operations-status',
          'results',
          'line-pass-basis',
        ].map((key) =>
          cache.invalidateQueries({ queryKey: key === 'projects' ? [key] : [key, id] }),
        ),
      );
    },
  });

  /**
   * 담당자의 이견 정리: 남길 판정과 사유를 기록하면 기록은 대기 목록에서 빠진다. 양품으로 정리해도 불량
   * 의견이 남아 있으면 합격이 아니므로 화면에 남아 그 까닭을 보인다.
   */
  const manager = !project.access || project.access.actions.includes('manage');
  const settle = useMutation({
    mutationFn: (v: LineSettlement) => api!.settleLine!(id, decisionId, v),
    onSuccess: (result, { verdict }) => {
      if (!current || !result.reasons.includes('settlement_open')) return void leave();
      setSaved({
        item: current,
        outcome: 'open',
        body: { verdict, revision: result.overrideHistory.length },
      });
    },
    onSettled: async () => {
      await Promise.all(
        ['review-queue', 'decisions', 'project', 'projects', 'operations-status', 'results'].map(
          (key) => cache.invalidateQueries({ queryKey: key === 'projects' ? [key] : [key, id] }),
        ),
      );
    },
  });
  const failed = save.error || release.error;
  const busy = save.isPending || open.isPending || release.isPending;
  const item = saved?.item ?? (save.error || save.isPending ? save.variables?.item : current);
  const valid = enabled && /^[\w-]{1,128}$/.test(decisionId);
  const ready = valid && query.isFetchedAfterMount && !!item && item.id === 'line/' + decisionId;
  const revision = item?.revision;
  const rejectOnly = item?.reason === 'stored_unreadable';
  const noPhoto = item?.photoAvailable === false;
  // 표시가 필요한지는 서버가 정한다. 답을 받기 전이거나 받지 못하면 표시를 요구한다.
  const basis = useQuery({
    queryKey: ['line-pass-basis', id, decisionId, revision],
    queryFn: () => api!.linePassBasis!(id, decisionId),
    enabled: Boolean(ready && noPhoto && api?.linePassBasis),
    staleTime: 0,
  });
  const needsStatement =
    noPhoto && !(basis.data?.statement === false && basis.isFetchedAfterMount && !basis.isError);
  // 이유가 있으면 보관하지 않은(또는 기간이 지나 삭제한) 사진이다. 손상된 사진과 구별해 적는다.
  const unreadable = noPhoto && item?.photoUnreadable === true && !item.originalNote;
  const noPhotoTitle = unreadable ? M.noPhoto.unreadableTitle : M.noPhoto.title;
  const sender = item?.lineSender;
  const shown = noPhoto || image === 'ready';
  const mine = !shared || Boolean(current?.claimedBy);
  const canDecide =
    ready &&
    mine &&
    !saved &&
    !busy &&
    !failed &&
    !query.error &&
    shown &&
    typeof revision === 'number' &&
    Number.isSafeInteger(revision) &&
    revision >= 0;
  const confirm = canDecide && armed === revision;
  // 한 장씩 확인과 같은 확정 보호: 사진(사진을 보관하지 않은 부품은 그 확인 양식)이 다 그려져 0.4초 보인 뒤,
  // 키를 뗀 뒤의 누름만 이 결정 번호에 적용한다.
  const shownKey =
    ready && shown && typeof revision === 'number' ? `${decisionId}@${revision}` : null;
  const gate = useConfirmGate(shownKey, undefined, 'f');
  useEffect(() => {
    if (!gate.open || gate.refused) setArmed(null);
  }, [gate.open, gate.refused]);
  const stage = useRef<StageHandle>(null);
  const sight = useReviewSight({
    projectId: id,
    photo: noPhoto ? null : decisionId,
    stage,
    continues: `line/${id}`,
  });
  const seenFrom = useMemo(
    () => (noPhoto ? null : { stage, smallest: sight.smallest, overlay: false }),
    [noPhoto, sight.smallest],
  );
  const disarm = useCallback(() => setArmed(null), []);
  const seenPass = useSeenPass(seenFrom, confirm, disarm);
  const passReady = pendingPass && seenPass.ready;
  const guard = { ...gate, photo: shownKey };
  // 의견이 갈린 사진에는 되돌릴 확정이 남아 있지 않다.
  const canUndo =
    ready &&
    !!saved &&
    saved.outcome !== 'disagreed' &&
    saved.outcome !== 'open' &&
    !busy &&
    !failed;
  const decide = (verdict: Verdict, token?: ConfirmToken | null) => {
    if (!item) return;
    if (verdict === null) {
      if (!canUndo || !saved) return;
      acted('undo');
      save.mutate({ item, body: { verdict, revision: saved.body.revision } });
      return;
    }
    if (!canDecide || (verdict === 'OK' && (rejectOnly || !passReady))) return;
    const statement = needsStatement && verdict === 'OK';
    if (statement && !(partChecked && note.trim())) {
      // 사진을 본 사람이 없는 부품이다. 직접 확인했다는 표시와 내용 없이는 합격으로 보내지 않는다.
      setNeedStatement(true);
      setArmed(null);
      return;
    }
    const pressed = seenPass.press(verdict === 'OK', true);
    if (pressed.ask) {
      setArmed(revision);
      return;
    }
    setArmed(null);
    acted(verdict);
    // 사진(또는 확인 양식)이 보인 시간을 같은 기록에 남긴다. 합격은 서버가 사진을 보낸 기록으로 받는다.
    const visibleMs = shownFor(token?.visibleMs);
    save.mutate({
      item,
      body: statement
        ? { revision, verdict, partChecked: true, note: note.trim(), visibleMs }
        : { revision, verdict, visibleMs, seen: pressed.seen },
    });
  };
  useShortcuts(
    Q.kinds.line,
    rejectOnly ? shortcuts.lineReview.filter(([key]) => key !== 'P') : shortcuts.lineReview,
    ready && shown ? 'view' : null,
  );
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (
        e.defaultPrevented ||
        e.altKey ||
        e.isComposing ||
        e.repeat ||
        busy ||
        (e.target instanceof HTMLElement &&
          (e.target.isContentEditable || e.target.closest('input,select,textarea'))) ||
        document.querySelector('[role="dialog"],[role="alertdialog"]')
      )
        return;
      const key = e.key.toLowerCase();
      if ((e.metaKey || e.ctrlKey) && (key !== 'z' || e.shiftKey)) return;
      if (key === 'escape') leave();
      else if (key === 'p' || key === 'f') {
        e.preventDefault();
        const token = shownKey === null ? null : gate.press(e, shownKey);
        if (token) decide(key === 'p' ? 'OK' : 'NG', token);
        return;
      } else if (key === 'z') decide(null);
      else return;
      e.preventDefault();
    };
    const clearPass = () => setArmed(null);
    window.addEventListener('keydown', onKey);
    window.addEventListener('blur', clearPass);
    return () => {
      window.removeEventListener('keydown', onKey);
      window.removeEventListener('blur', clearPass);
    };
  });

  const { pathname } = useLocation();
  const reload = () => navigate(pathname, { replace: true });
  const photoName = item?.photoName || M.image;
  const error = failed ?? query.error ?? open.error;
  const header = (
    <div className="row between">
      <div className="row">
        <h1 className="h3">{Q.kinds.line}</h1>
        {enabled && !query.error && query.isFetchedAfterMount && !busy && total > 0 && (
          <span className="small muted">{M.more(total)}</span>
        )}
      </div>
      <div className="row">
        {ready && !saved && (
          <LinkButton
            disabled={busy}
            onClick={() => {
              setArmed(null);
              open.reset();
              setPendingList(true);
            }}
          >
            {M.list}
          </LinkButton>
        )}
        {shared && ready && current?.claimedBy && !saved && !failed && (
          <LinkButton disabled={busy} onClick={() => release.mutate()}>
            {Q.release}
          </LinkButton>
        )}
        <Button disabled={busy} onClick={leave}>
          {I.reviewToday}
        </Button>
      </div>
    </div>
  );
  return (
    <section className="screen inspection">
      <div className="review">
        {header}
        {ready && !noPhoto && sight.note}
        {pendingList && valid && (
          <LinePending
            id={id}
            clock={clock}
            current={'line/' + decisionId}
            claimed={shared && !!current?.claimedBy}
            busy={busy}
            error={open.error}
            select={(item) => open.mutate(item)}
            close={() => setPendingList(false)}
          />
        )}
        {!valid ? (
          <FormError>{canInspect ? M.unavailable : M.readOnly}</FormError>
        ) : !ready || !item ? (
          query.isFetching ? (
            <LoadingBlock />
          ) : (
            <Card pad className="stack">
              <FormError>{error?.message || M.unavailable}</FormError>
              {query.error && <Button onClick={() => void query.refetch()}>{common.retry}</Button>}
            </Card>
          )
        ) : (
          <div className="review-grid" ref={fit}>
            <div
              ref={gate.viewport}
              className="review-image"
              aria-busy={!noPhoto && image === 'loading'}
            >
              {noPhoto ? (
                <div className="stack review-image-failed" role="group" aria-label={noPhotoTitle}>
                  <p>
                    <b>{noPhotoTitle}</b>
                  </p>
                  <p className="small">{unreadable ? M.noPhoto.unreadableLead : M.noPhoto.lead}</p>
                  <dl className="facts-list">
                    <dt>{M.noPhoto.part}</dt>
                    <dd>{item.partId || M.noPhoto.unknown}</dd>
                    <dt>{M.noPhoto.sender}</dt>
                    <dd>
                      {sender
                        ? sender.name
                          ? M.noPhoto.senderNamed(sender.name, sender.id)
                          : M.noPhoto.senderNumber(sender.id)
                        : M.noPhoto.unknown}
                    </dd>
                    <dt>
                      {M.noPhoto.received}
                      {zone && ` (${inputZone(clock)})`}
                    </dt>
                    <dd>{(zone && operationStamp(item.at, zone, true)) || M.noPhoto.unknown}</dd>
                    <dt>{M.noPhoto.automatic}</dt>
                    <dd>{item.automaticResult || M.noPhoto.unknown}</dd>
                    <dt>{M.noPhoto.reason}</dt>
                    <dd>{item.reasonText || M.noPhoto.unknown}</dd>
                    {item.originalNote && (
                      <>
                        <dt>{lineOriginals.review}</dt>
                        <dd>{item.originalNote}</dd>
                      </>
                    )}
                  </dl>
                </div>
              ) : image === 'failed' ? (
                <div className="stack review-image-failed">
                  <p role="alert" className="small">
                    {I.photoLoadFailed} {I.photoDecisionBlocked} {M.missing}
                  </p>
                  <Button size="sm" onClick={() => setImage('loading')}>
                    {common.retry}
                  </Button>
                </div>
              ) : (
                <ZoomStage
                  fill
                  {...sight.stageProps}
                  image={null}
                  losslessSource
                  src={photoToCheck(api!.linePhotoUrl!(id, decisionId), ask)}
                  name={photoName}
                  alt={photoName}
                  resetKey={decisionId}
                  adjustScope="inspection-review"
                  onImageLoad={() => setImage('ready')}
                  onImageError={() => {
                    setImage('failed');
                    setArmed(null);
                    // 보관한 사진을 읽을 수 없는 기록이면 목록이 그렇게 답한다. 그러면 부품 확인 양식으로 바뀐다.
                    void cache.invalidateQueries({ queryKey: ['review-queue', id] });
                  }}
                />
              )}
              {!noPhoto && image === 'loading' && (
                <span className="review-loading small" role="status">
                  {I.photoLoading}
                </span>
              )}
            </div>
            <Card pad className="stack review-side">
              <p className="mono name" title={photoName}>
                {photoName}
              </p>
              <div className="small">
                <LineIdentity item={item} zone={zone} />
                {item.at && zone && <p className="muted">{inputZone(clock)}</p>}
                {item.partId && <p className="line-part">{M.part(item.partId)}</p>}
              </div>
              {!noPhoto && sight.sideNote}
              {rejectOnly ? (
                <p className="small" role="alert">
                  {item.reasonText}
                </p>
              ) : noPhoto ? (
                <div className="stack-sm">
                  <p className="small">{needsStatement ? M.noPhoto.rule : M.noPhoto.ruleGiven}</p>
                  {!saved && needsStatement && (
                    <>
                      {item.secondCheckOn && <p className="small">{M.noPhoto.secondCheck}</p>}
                      <label className="check">
                        <input
                          type="checkbox"
                          checked={partChecked}
                          disabled={busy}
                          onChange={(e) => {
                            setPartChecked(e.target.checked);
                            setNeedStatement(false);
                            setArmed(null);
                          }}
                        />
                        {M.noPhoto.checked}
                      </label>
                      <div className="field">
                        <label className="flabel" htmlFor={noteId}>
                          {M.noPhoto.noteLabel}
                        </label>
                        <textarea
                          id={noteId}
                          className="input"
                          rows={2}
                          maxLength={1000}
                          disabled={busy}
                          aria-invalid={needStatement}
                          aria-describedby={`${noteId}-hint`}
                          value={note}
                          onChange={(e) => {
                            setNote(e.target.value);
                            setNeedStatement(false);
                            setArmed(null);
                          }}
                        />
                        <span
                          id={`${noteId}-hint`}
                          className={needStatement ? 'form-error' : 'hint'}
                          role={needStatement ? 'alert' : undefined}
                        >
                          {needStatement ? M.noPhoto.required : M.noPhoto.noteHint}
                        </span>
                      </div>
                    </>
                  )}
                </div>
              ) : (
                <p>{M.independent}</p>
              )}
              <div className="review-decide">
                <div className="row decide-buttons">
                  {(['OK', 'NG'] as const).map((v) => {
                    const pass = v === 'OK';
                    if (pass && rejectOnly) return null;
                    const key = pass ? R.keyHint.pass : R.keyHint.fail;
                    const label = pass ? I.decideOk : I.decideNg;
                    return (
                      <button
                        key={v}
                        type="button"
                        className={
                          'btn decide-btn ' + (pass ? (confirm ? 'pass armed' : 'pass') : 'fail')
                        }
                        disabled={!canDecide || !(pass ? gate.open && passReady : gate.rejectOpen)}
                        aria-label={label}
                        aria-keyshortcuts={key}
                        aria-describedby={pass && confirm ? 'line-pass-note' : undefined}
                        {...confirmButtonHandlers(guard, shownKey, (token) => decide(v, token), {
                          reject: !pass,
                          act: v,
                        })}
                      >
                        <span>{label}</span>
                        <kbd aria-hidden="true">{key}</kbd>
                      </button>
                    );
                  })}
                </div>
                <div className="decide-status small" role="status" data-place={LW.samePlace}>
                  <PlaceNote by={gate.refused} />
                  {save.isPending ? (
                    save.variables.body.verdict ? (
                      M.waiting
                    ) : (
                      R.undoing
                    )
                  ) : confirm ? (
                    <span className="decide-armed" id="line-pass-note">
                      {seenPass.notice(
                        noPhoto
                          ? R.passArmedPart(R.keyHint.pass)
                          : R.passArmedIndependent(R.keyHint.pass),
                        R.passButton,
                      )}
                    </span>
                  ) : saved && !failed ? (
                    <strong>
                      {saved.outcome === 'pending'
                        ? M.savedPending
                        : saved.outcome === 'disagreed'
                          ? M.savedDisagreed
                          : saved.outcome === 'open'
                            ? carryNotice.recheckReason.settlement_open
                            : saved.outcome === 'opinion'
                              ? M.savedOpinion
                              : saved.outcome === 'checked'
                                ? M.savedCheck
                                : M.saved(saved.body.verdict === 'OK')}
                    </strong>
                  ) : gate.covered && !noPhoto && canDecide ? (
                    LW.notInView
                  ) : null}
                </div>
              </div>
              {manager && !saved && <LastSettlement state={item.disagreement?.settlement} />}
              {manager &&
                item.disagreement?.settlement?.toSettle &&
                !saved &&
                typeof revision === 'number' && (
                  <SettlePanel
                    standing={item.disagreement.decision}
                    opinion={item.disagreement.opinion}
                    busy={settle.isPending}
                    error={settle.error}
                    asks={{
                      guard: { ...guard, seen: seenFrom },
                      state: item.disagreement.settlement,
                    }}
                    noPhoto={noPhoto}
                    onSettle={(verdict, reason, visibleMs, seen) =>
                      settle.mutate({
                        revision,
                        verdict,
                        reason,
                        ...(verdict === 'OK' && { visibleMs: shownFor(visibleMs) }),
                        ...(verdict === 'OK' && (noPhoto ? { partChecked: true } : { seen })),
                      })
                    }
                  />
                )}
              {error && (
                <div className="stack">
                  <FormError>{isRevisionConflict(error) ? M.stale : error.message}</FormError>
                  <Button disabled={busy} onClick={reload}>
                    {M.reload}
                  </Button>
                </div>
              )}
              {saved && !failed ? (
                <>
                  <div className="row">
                    {first && first.id !== item.id && !query.error && (
                      <Button variant="primary" disabled={busy} onClick={() => open.mutate(first)}>
                        {M.next}
                      </Button>
                    )}
                    <Button
                      disabled={!canUndo}
                      aria-keyshortcuts="Z"
                      onClick={() => gate.takes('undo') && decide(null)}
                    >
                      {I.undo} <kbd>Z</kbd>
                    </Button>
                  </div>
                  {!busy && !error && total === 0 && <p role="status">{M.done}</p>}
                </>
              ) : (
                !mine &&
                !failed &&
                current && (
                  <Button disabled={busy} onClick={() => open.mutate(current)}>
                    {Q.claim}
                  </Button>
                )
              )}
              <p className="small muted">{M.notice}</p>
            </Card>
          </div>
        )}
      </div>
    </section>
  );
}
