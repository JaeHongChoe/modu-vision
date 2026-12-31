import { usePersonName } from '../TeamSession';
import { ApiError } from '../../api/types';
import { isRevisionConflict, friendlyMessage } from '../../api/errors';
import type { Decision } from '../../api/line';
import { FieldComparisonResult, comparisonComplete } from './FieldComparisonResult';
import { CandidateReview } from './CandidateReview';
import { WaitingTruths } from './WaitingTruths';
import { useEffect, useId, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { useMutation, useQuery } from '../../api/cacheWrite';
import { useApi } from '../../api/context';
import { useRelease } from '../../api/release';
import { useModels, useProject } from '../../api/hooks';
import { DesignateDialog } from '../operation/DesignateDialog';
import { useDecisions } from '../../api/lineHooks';
import { useDecidedLinePhotos } from '../../api/lineOriginalsHooks';
import { Button, LinkButton } from '../../components/Button';
import { Card } from '../../components/Card';
import { FormError } from '../../components/FormError';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { PageHead } from '../../components/PageHeading';
import { WarningBox } from '../../components/Warning';
import { VerdictBadge } from '../../components/VerdictBadge';
import { formatShortId, formatUnix } from '../../domain/format';
import { directConfirmation } from '../../domain/operationToday';
import { photoOfDecision } from '../../domain/fieldNotice';
import { numberedModelTitle } from '../../domain/modelNames';
import { training as T } from '../../messages';
import type { Verdict, EvaluationStage } from '../../api/types';
import { record as recordMessages } from '../../messages.record';
import { common } from '../../messages';
import { field as M, fieldVerdict } from '../../messages.field';
import { lineOriginals } from '../../messages.lineOriginals';
import { Pill } from '../../components/Tag';
import { ConfirmDialog } from '../../components/Dialogs';
import { fieldCandidateStatus, unreportedTestCount } from '../../domain/training';
import type { FieldCounts, FieldHoldout } from '../../api/generated';
import { usePageTitle } from '../../usePageTitle';
import { NotOffered, notOffered } from '../StorageReadNotice';

const TONE: Record<string, Verdict> = { OK: 'ok', NG: 'bad', REVIEW: 'recheck' };

export function FieldScreen({ id }: { id: string }) {
  usePageTitle(M.title);
  const service = useApi().field!;
  const task = useProject(id).data?.task;
  const classification = task === 'goodbad' || task === 'kinds';
  const [reviewOpen, setReviewOpen] = useState(false);
  const q = useQuery({ queryKey: ['field', id], queryFn: () => service.summary(id) });
  const head = (
    <PageHead
      back={{ to: `/p/${id}/operate/model`, label: M.back }}
      title={M.title}
      lead={M.lead}
    />
  );
  if (q.error)
    return (
      <section className="screen">
        {head}
        <ErrorBlock message={q.error.message} onRetry={() => void q.refetch()} />
        {q.data &&
          q.error instanceof ApiError &&
          ['unreachable', 'unavailable', 'http-503'].includes(q.error.code) && (
            <SendSection key={id} id={id} holdout={q.data.holdout} paused />
          )}
      </section>
    );
  if (!q.data)
    return (
      <section className="screen">
        {head}
        <LoadingBlock />
      </section>
    );
  const s = q.data;
  const since = formatUnix(s.since);
  return (
    <section className="screen">
      {head}
      <Card pad className="stack" aria-labelledby="field-summary">
        <div className="card-head">
          <div>
            <h2 id="field-summary" className="h3">
              {M.summary.title}
            </h2>
            <p className="small muted">{since ? M.summary.since(since) : M.summary.sinceAll}</p>
          </div>
        </div>
        {!s.trial &&
        !s.unverifiedCount &&
        s.confirmed === 0 &&
        !Object.values(s.byDecision).some(Boolean) ? (
          <p className="muted">{M.summary.empty}</p>
        ) : (
          <>
            <CandidateCounts s={s} />
            {s.trial && <CandidateCounts s={s.trial} trial />}
            {!!s.unverifiedCount && (
              <p className="small">{M.summary.unverified(s.unverifiedCount)}</p>
            )}
            <p className="small muted">{M.summary.basis}</p>
          </>
        )}
        {s.suggestRetraining && (
          <WarningBox
            tone="info"
            title={M.retrain.title}
            body={
              s.reasons.includes('confirmed_field_photos_at_least_10')
                ? M.retrain.ten
                : M.retrain.some
            }
          >
            <Link className="btn primary" to={`/p/${id}/train`}>
              {M.retrain.action}
            </Link>
          </WarningBox>
        )}
      </Card>
      <div className="adv-entry">
        <div>
          <h2>{M.driftCard.title}</h2>
          <p className="small muted">{M.driftCard.lead}</p>
        </div>
        <Link className="btn" to={`/p/${id}/operate/drift`}>
          {M.driftCard.open}
        </Link>
      </div>
      <SendSection key={id} id={id} holdout={s.holdout} />
      {classification && (
        <details className="adv" onToggle={(e) => setReviewOpen(e.currentTarget.open)}>
          <summary>
            {M.review.summary} <span className="muted small">— {M.review.note}</span>
          </summary>
          <div className="body">{reviewOpen && <CandidateReview id={id} />}</div>
        </details>
      )}
      <CompareSection
        id={id}
        activeModelId={s.activeModelId}
        holdout={s.holdout}
        refresh={() => void q.refetch()}
      />
    </section>
  );
}

function CandidateCounts({ s, trial = false }: { s: FieldCounts; trial?: boolean }) {
  const decisions = Object.entries(s.byDecision).filter(([, count]) => count > 0);
  const count = decisions.reduce((n, [, value]) => n + value, 0);
  if (!count && !s.confirmed) return null;
  return (
    <div className="stack">
      {trial ? (
        <div className="row">
          <Pill tone="warn">{M.summary.trial}</Pill>
          <span className="small">{M.summary.trialScope(count)}</span>
        </div>
      ) : (
        <h3 className="h4">{M.summary.scope(count)}</h3>
      )}
      <div className="stat-row">
        <div>
          <b>{M.summary.count(s.confirmed)}</b>
          <span>{trial ? M.summary.trialConfirmed : M.summary.confirmed}</span>
        </div>
        <div>
          <b>{M.summary.count(s.byAgreement.disagree ?? 0)}</b>
          <span>{M.summary.disagree}</span>
        </div>
        <div>
          <b>{M.summary.count(s.byAgreement.agree ?? 0)}</b>
          <span>{M.summary.agree}</span>
        </div>
      </div>
      {decisions.length > 0 && (
        <div className="row">
          <span className="small muted">{M.summary.byDecision}</span>
          <ul className="inline-list">
            {decisions.map(([key, value]) => (
              <li key={key}>
                <VerdictBadge tone={Object.hasOwn(TONE, key) ? TONE[key]! : 'kind'}>
                  {`${fieldVerdict(key)} ${M.summary.count(value)}`}
                </VerdictBadge>
              </li>
            ))}
          </ul>
        </div>
      )}
      {(s.byAgreement.unknown ?? 0) > 0 && (
        <p className="small muted">{M.summary.unknown(s.byAgreement.unknown ?? 0)}</p>
      )}
    </div>
  );
}

/** `original`은 라인 사진에만 있다: 보관한 원본이 없으면 보낼 수 없고, 그 이유를 같이 받는다. */
function choice(
  row: Decision,
  original?: { available: boolean; reason: string | null; unpinned: string | null },
) {
  const latest = row.overrideHistory.at(-1);
  const revision = latest?.revision;
  const line = row.source === 'api';
  const source = line ? null : photoOfDecision(row.decisionId);
  return {
    decisionId: row.decisionId,
    source,
    line,
    missing: original && !original.available ? (original.reason ?? lineOriginals.photo.none) : null,
    /** 고정 평가에 넣을 수 없는 이유. 이름표 후보로는 보낼 수 있다. */
    unpinned: original?.unpinned ?? null,
    shortNumber: source
      ? formatShortId(source.runId) + '-' + source.photoId
      : line
        ? (row.partId ?? formatShortId(row.decisionId))
        : row.decisionId,
    number: source
      ? M.send.selection(formatShortId(source.runId), source.photoId)
      : line
        ? lineOriginals.send.number(formatShortId(row.decisionId)) +
          (row.partId ? ' · ' + row.partId : '')
        : row.decisionId,
    digest: row.photoHash,
    name: row.name,
    verdict:
      row.sorting && typeof latest?.decision === 'string' && !latest.closureReason
        ? fieldVerdict(latest.decision, true)
        : row.verdict,
    trial: Boolean(row.trial),
    sorting: Boolean(row.sorting),
    reserved: Boolean(row.reservedHoldout),
    training: Boolean(row.reservedTraining),
    closed: Boolean(latest?.closureReason),
    revision:
      typeof revision === 'number' && Number.isInteger(revision) && revision > 0 ? revision : null,
  };
}
type Choice = ReturnType<typeof choice>;

function SendSection({
  id,
  holdout,
  paused = false,
}: {
  id: string;
  holdout: FieldHoldout | null | undefined;
  paused?: boolean;
}) {
  const person = usePersonName();
  const service = useApi().field!;
  const qc = useQueryClient();
  const pickId = useId();
  const [after, setAfter] = useState<string>();
  const [selection, setSelection] = useState<Choice>();
  const selected = selection?.decisionId ?? '';
  const [held, setHeld] = useState<Record<string, Choice>>({});
  const [refusal, setRefusal] = useState<{ key: string; message: string }>();
  const refusedRow = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (!refusal) return;
    refusedRow.current?.focus({ preventScroll: true });
    refusedRow.current?.scrollIntoView({ block: 'center' });
  }, [refusal, paused]);
  const [removed, setRemoved] = useState('');
  const [freezeConfirm, setFreezeConfirm] = useState(false);
  const [open, setOpen] = useState(false);
  const lineApi = useApi().lineOriginals;
  const lineOffered = useRelease().line;
  const [fromLine, setFromLine] = useState(false);
  const inspected = useDecisions(open && !fromLine ? id : undefined, {
    limit: 20,
    reviewedOnly: true,
    ...(after ? { after } : {}),
  });
  const lined = useDecidedLinePhotos(open && fromLine ? id : undefined, after);
  const records = fromLine ? lined : inspected;
  const usable = (r: Decision) =>
    directConfirmation(r) && Boolean(r.overrideHistory.at(-1)?.decision);
  const eligible = fromLine
    ? (lined.data?.items ?? [])
        .filter((row) => usable(row.decision as Decision))
        .map((row) =>
          choice(row.decision as Decision, {
            available: row.originalAvailable,
            reason: row.originalReason ?? null,
            unpinned: row.holdoutReason ?? null,
          }),
        )
    : (inspected.data?.items ?? [])
        .filter((r) => r.source !== 'api' && usable(r))
        .map((r) => choice(r));
  const picked = eligible.find(
    (row) => row.decisionId === selected && row.revision === selection?.revision,
  );
  const listed =
    !!picked?.digest && !holdout && Object.values(held).some((row) => row.digest === picked.digest);
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ['decisions', id] });
    void qc.invalidateQueries({ queryKey: ['field', id] });
    void qc.invalidateQueries({ queryKey: ['fieldPending', id] });
  };
  const reloadChanged = (error: Error) => {
    if (!(error instanceof ApiError)) return;
    if (!isRevisionConflict(error) && error.code !== 'needs_review') {
      if (
        ['reserved_holdout', 'invalid_holdout', 'already_frozen'].includes(error.code) ||
        error.details[0]
      )
        refresh();
      return;
    }
    setSelection(undefined);
    setFreezeConfirm(false);
    const key = error.details[0];
    if (key && Object.hasOwn(held, key)) {
      const next = { ...held };
      setRemoved(next[key]!.name);
      setRefusal(undefined);
      delete next[key];
      setHeld(next);
    }
    refresh();
  };
  const send = useMutation({
    mutationFn: (flagged: boolean) => {
      if (picked?.revision == null)
        throw new ApiError('revision_required', friendlyMessage('revision_required', ''));
      return service.send(id, picked.decisionId, flagged, picked.revision);
    },
    onError: reloadChanged,
    onSuccess: () => {
      refresh();
      void qc.invalidateQueries({ queryKey: ['dataset', id] });
    },
  });
  const freeze = useMutation({
    mutationFn: () => {
      const revisions = Object.fromEntries(
        Object.entries(held).map(([key, row]) => {
          if (row.revision == null)
            throw new ApiError('revision_required', friendlyMessage('revision_required', ''));
          return [key, row.revision];
        }),
      );
      return service.freeze(id, Object.keys(held), revisions);
    },
    onError: (error) => {
      reloadChanged(error);
      if (
        error instanceof ApiError &&
        !isRevisionConflict(error) &&
        error.code !== 'needs_review'
      ) {
        const key = error.details[0];
        if (key && Object.hasOwn(held, key)) {
          setRefusal({ key, message: error.message });
          setFreezeConfirm(false);
        }
      }
    },
    onSuccess: () => {
      setFreezeConfirm(false);
      refresh();
    },
  });
  const busy = paused || send.isPending || freeze.isPending || records.isFetching;
  const canSend =
    picked?.revision != null &&
    !!picked.digest &&
    !picked.missing &&
    !picked.reserved &&
    !picked.closed &&
    !listed &&
    !busy;
  const event = send.data?.provenance.at(-1);
  const needsFlag = send.error instanceof ApiError && send.error.code === 'human_review_required';
  const heldCount = Object.keys(held).length;
  const hasTrial = Object.values(held).some((row) => row.trial);
  const reset = () => {
    setRemoved('');
    send.reset();
    if (!freeze.isSuccess) freeze.reset();
    setFreezeConfirm(false);
  };
  const move = (cursor: string | undefined) => {
    setAfter(cursor);
    setSelection(undefined);
    reset();
  };
  const sourcePick = lineApi && lineOffered && (
    <>
      <span className="form-label" id={pickId + '-source'}>
        {lineOriginals.send.source}
      </span>
      <div className="form-control">
        <div className="row" role="radiogroup" aria-labelledby={pickId + '-source'}>
          {[false, true].map((line) => (
            <label className="radio-line" key={String(line)}>
              <input
                type="radio"
                name={pickId + '-source'}
                checked={fromLine === line}
                disabled={paused || send.isPending || freeze.isPending}
                onChange={() => {
                  setFromLine(line);
                  move(undefined);
                }}
              />{' '}
              {line ? lineOriginals.send.line : lineOriginals.send.inspection}
            </label>
          ))}
        </div>
      </div>
    </>
  );
  return (
    <details className="adv" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>
        {M.send.summary} <span className="muted small">— {M.send.note}</span>
      </summary>
      <div className="body stack">
        <p className="small muted">{M.send.lead}</p>
        {holdout && !freeze.data && (
          <p className="small">
            {M.compare.frozen(holdout.count)} · {M.send.fixed}
          </p>
        )}
        {notOffered(records.error) ? (
          <NotOffered error={records.error} />
        ) : records.error ? (
          <ErrorBlock message={records.error.message} onRetry={() => void records.refetch()} />
        ) : !records.data || records.isPlaceholderData ? (
          <p className="muted small" role="status">
            {common.loading}
          </p>
        ) : (
          <div className="form-rows">
            {sourcePick}
            <label className="form-label" htmlFor={pickId}>
              {M.send.photo}
            </label>
            <div className="form-control">
              {eligible.length ? (
                <select
                  id={pickId}
                  aria-describedby={picked ? pickId + '-choice' : undefined}
                  className="select field-picker"
                  disabled={busy}
                  value={picked?.decisionId ?? ''}
                  onChange={(e) => {
                    setSelection(eligible.find((r) => r.decisionId === e.target.value));
                    reset();
                  }}
                >
                  <option value="">{M.send.pick}</option>
                  {eligible.map((r) => (
                    <option key={r.decisionId} value={r.decisionId}>
                      {M.send.choice(r.verdict, r.trial, r.shortNumber, r.name)}
                      {r.closed && ' · ' + M.send.closedTag}
                      {r.reserved && ' · ' + M.send.reservedTag}
                      {r.training && ' · ' + M.send.trainingTag}
                      {r.missing && ' · ' + lineOriginals.send.noOriginal}
                      {r.unpinned && !holdout && ' · ' + lineOriginals.send.notForEvaluation}
                    </option>
                  ))}
                </select>
              ) : (
                <p className="muted small" id={pickId}>
                  {fromLine ? lineOriginals.send.lineNone : M.send.none}
                </p>
              )}
              {picked && (
                <p className="hint field-choice" id={pickId + '-choice'}>
                  {picked.number} · {M.send.option(picked.name, picked.verdict, picked.trial)}
                </p>
              )}
              {picked?.line && lineApi && !picked.missing && (
                <img
                  className="line-pick"
                  src={lineApi.photoUrl(id, picked.decisionId)}
                  alt={lineOriginals.photo.alt(picked.name)}
                />
              )}
              {(after || records.data.nextCursor) && (
                <div className="form-actions">
                  {after && (
                    <LinkButton disabled={busy} onClick={() => move(undefined)}>
                      {M.send.first}
                    </LinkButton>
                  )}
                  {records.data.nextCursor && (
                    <LinkButton
                      disabled={busy}
                      onClick={() => move(records.data?.nextCursor ?? undefined)}
                    >
                      {M.send.more}
                    </LinkButton>
                  )}
                </div>
              )}
              <div className="form-actions">
                <Button disabled={!canSend} onClick={() => send.mutate(false)}>
                  {M.send.toCandidate}
                </Button>
                <Button
                  disabled={
                    picked?.revision == null ||
                    !picked.digest ||
                    !!picked.missing ||
                    !!picked.unpinned ||
                    picked.reserved ||
                    picked.training ||
                    picked.closed ||
                    busy ||
                    picked.sorting ||
                    !!holdout ||
                    listed ||
                    heldCount >= 500 ||
                    freeze.isSuccess
                  }
                  onClick={() => {
                    if (picked) {
                      setHeld({ ...held, [selected]: picked });
                      setFreezeConfirm(false);
                    }
                  }}
                >
                  {M.send.toHoldout}
                </Button>
              </div>
              {picked?.missing && (
                <p className="hint">{lineOriginals.send.unavailable(picked.missing)}</p>
              )}
              {picked?.unpinned && !picked.missing && !holdout && (
                <p className="hint">{picked.unpinned}</p>
              )}
              {picked?.reserved && <p className="hint">{M.send.reserved}</p>}
              {picked && !picked.digest && <p className="hint">{M.send.unavailable}</p>}
              {listed && !refusal && <p className="hint">{M.send.listed}</p>}
              {picked?.training && !holdout && !listed && <p className="hint">{M.send.training}</p>}
              {picked?.closed ? (
                <p className="hint">{M.send.closed}</p>
              ) : (
                picked?.sorting && <p className="hint">{M.send.sorting}</p>
              )}
              {picked && picked.revision == null && (
                <FormError>{friendlyMessage('revision_required', '')}</FormError>
              )}
              {heldCount >= 500 && <p className="hint">{M.send.limit}</p>}
            </div>
          </div>
        )}
        {event && send.data && (
          <div className="form-ok" role="status">
            {event.trial !== false && (
              <Pill tone="warn">{event.trial ? M.summary.trial : M.summary.originUnknown}</Pill>
            )}{' '}
            {M.send.sent(
              fieldVerdict(event.decision, event.sorting ?? null),
              event.reviewer === 'process-token'
                ? M.send.lineUser
                : person(event.reviewer) || M.send.unknownWho,
              send.data.pendingReview,
            )}
            <div className="form-actions">
              {event.run === 'line' ? (
                <Link to={`/p/${id}/operate/records`}>{lineOriginals.send.records}</Link>
              ) : (
                <Link
                  to={`/p/${id}/operate/inspect/${encodeURIComponent(event.run)}`}
                  state={
                    picked?.source?.runId === event.run && picked.decisionId === event.decisionId
                      ? { review: true, photoId: picked.source.photoId }
                      : undefined
                  }
                >
                  {M.send.source}
                </Link>
              )}
              <Link to={`/p/${id}/data?photo=${encodeURIComponent(send.data.photoId)}`}>
                {M.send.destination(send.data.pendingReview)}
              </Link>
            </div>
          </div>
        )}
        {needsFlag && send.error && (
          <div role="alert">
            <WarningBox
              tone="warn"
              title={M.send.flagRequired}
              body={picked?.sorting ? M.send.flagSorting : send.error.message}
            >
              <Button disabled={!canSend} onClick={() => send.mutate(true)}>
                {M.send.flagged}
              </Button>
            </WarningBox>
          </div>
        )}
        {!holdout && !freeze.isSuccess && heldCount > 0 && (
          <div className="stack">
            <h3 className="h4">{M.send.held(heldCount)}</h3>
            <ul className="held-list">
              {Object.entries(held).map(([key, { name, verdict, trial, number }]) => (
                <li
                  key={key}
                  ref={refusal?.key === key ? refusedRow : null}
                  tabIndex={refusal?.key === key ? -1 : undefined}
                >
                  <div>
                    <span>
                      {number} · {M.send.option(name, verdict, trial)}
                    </span>
                    {refusal?.key === key && <FormError>{refusal.message}</FormError>}
                  </div>
                  <LinkButton
                    disabled={freeze.isPending}
                    aria-label={M.send.removeAria(number + ' · ' + name)}
                    onClick={() => {
                      const next = { ...held };
                      delete next[key];
                      setHeld(next);
                      if (refusal?.key === key) {
                        setRefusal(undefined);
                        freeze.reset();
                      }
                      setFreezeConfirm(false);
                    }}
                  >
                    {M.send.remove}
                  </LinkButton>
                </li>
              ))}
            </ul>
            {freezeConfirm ? (
              <WarningBox
                tone="warn"
                title={M.send.freezeTitle(heldCount)}
                body={hasTrial ? M.send.freezeBody + ' ' + M.send.trialHold : M.send.freezeBody}
              >
                <Button
                  variant="primary"
                  disabled={freeze.isPending || paused}
                  onClick={() => freeze.mutate()}
                >
                  {M.send.freezeConfirm}
                </Button>
                <Button onClick={() => setFreezeConfirm(false)}>{M.send.cancel}</Button>
              </WarningBox>
            ) : (
              <div>
                <Button disabled={paused || !!refusal} onClick={() => setFreezeConfirm(true)}>
                  {M.send.freeze}
                </Button>
              </div>
            )}
          </div>
        )}
        {freeze.data && (
          <p className="form-ok" role="status">
            {M.send.frozen(freeze.data.count)} {hasTrial && M.send.trialHold}
          </p>
        )}
        {removed && <p className="small">{M.send.changed(removed)}</p>}
        {send.error && !needsFlag && <FormError>{send.error.message}</FormError>}
        {!refusal && freeze.error && <FormError>{freeze.error.message}</FormError>}
      </div>
    </details>
  );
}

function CompareSection({
  id,
  holdout,
  activeModelId,
  refresh,
}: {
  id: string;
  activeModelId: string | null;
  holdout: FieldHoldout | null | undefined;
  refresh: () => void;
}) {
  const service = useApi().field!;
  const pickId = useId();
  const [model, setModel] = useState('');
  const [open, setOpen] = useState(false);
  const { hash } = useLocation();
  const fold = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    if (hash !== '#compare' || !fold.current) return;
    fold.current.open = true;
    const summary = fold.current.querySelector('summary');
    summary?.focus({ preventScroll: true });
    summary?.scrollIntoView({ block: 'center' });
  }, [hash]);
  const models = useModels(id, open && !!activeModelId && holdout !== null);
  const api = useApi();
  const [confirm, setConfirm] = useState(false);
  const release = useMutation({
    mutationFn: async (mid: string) => {
      await api.getDesignationPreview(id, mid);
      const result = await models.refetch({ throwOnError: true });
      return !!result.data?.items.some(
        (row) => row.id === mid && (row.metrics.test?.total ?? 0) > 0,
      );
    },
  });
  const project = useProject(id).data;
  const canDesignate = project && (!project.access || project.access.canDesignate);
  const [designating, setDesignating] = useState<string | null>(null);
  const [activated, setActivated] = useState(false);
  const [stage, setStage] = useState<EvaluationStage | null>(null);
  const compare = useMutation({
    mutationFn: () => service.compare(id, model, setStage),
    onError: (error) => {
      if (error instanceof ApiError && error.code === 'original_changed') refresh();
    },
    onSettled: () => setStage(null),
  });
  const unavailable = holdout?.unavailable ?? 0;
  const report = unavailable ? undefined : compare.data;
  const candidateMissed = !!(report && report.facts?.[report.candidateId]?.missed);
  const rows = models.data?.items ?? [];
  const current = rows.find((row) => row.id === activeModelId);
  const candidates = rows.filter(
    (m) => fieldCandidateStatus(m, activeModelId, holdout?.frozenAt) !== 'excluded',
  );
  const candidate = candidates.find((m) => m.id === model);
  const needsTest = candidate && unreportedTestCount(candidate) > 0;
  const busy = compare.isPending || release.isPending || models.isFetching;
  const frozenAt = holdout?.frozenAt && formatUnix(holdout.frozenAt);
  const back = <Link to={`/p/${id}/operate/model`}>{M.compare.models}</Link>;
  return (
    <details
      id="compare"
      ref={fold}
      className="adv"
      onToggle={(e) => setOpen(e.currentTarget.open)}
    >
      <summary>
        {M.compare.summary}{' '}
        <span className="muted small">
          — {holdout ? M.compare.frozen(holdout.count) : M.compare.note}
        </span>
      </summary>
      <div className="body stack">
        <p className="small muted">{M.compare.lead}</p>
        {holdout && (
          <div className="row">
            {frozenAt && <span className="muted small">{M.compare.fixedAt(frozenAt)}</span>}
            {['OK', 'NG'].map((key) => (
              <span key={key}>
                {fieldVerdict(key)} {M.summary.count(holdout.byDecision[key] ?? 0)}
              </span>
            ))}
            {holdout.trial > 0 && <Pill tone="warn">{M.compare.trial(holdout.trial)}</Pill>}
          </div>
        )}
        {!!holdout?.changedSinceFreeze && (
          <p className="small">{M.compare.changed(holdout.changedSinceFreeze)}</p>
        )}
        {holdout === null ? (
          <p>{M.compare.notFrozen}</p>
        ) : unavailable ? (
          <div>
            <FormError>{M.compare.unavailable(unavailable)}</FormError>
            <Button
              onClick={() => {
                compare.reset();
                refresh();
              }}
            >
              {M.compare.checkAgain}
            </Button>
          </div>
        ) : holdout && (holdout.unverified > 0 || !holdout.frozenAt) ? (
          <>
            {!!holdout.waiting?.length && <WaitingTruths id={id} photos={holdout.waiting} />}
            {(holdout.unverified > (holdout.waiting?.length ?? 0) || !holdout.frozenAt) && (
              <FormError>{M.compare.noRecord}</FormError>
            )}
          </>
        ) : !activeModelId ? (
          <p>
            {M.compare.noActive} {back}
          </p>
        ) : models.error ? (
          <ErrorBlock message={models.error.message} onRetry={() => void models.refetch()} />
        ) : !models.data ? (
          <p className="muted small" role="status">
            {common.loading}
          </p>
        ) : current?.legacyModel || current?.manifestDigest === null ? (
          <p>
            {M.compare.noManifest} {back}
          </p>
        ) : candidates.length ? (
          <div className="form-rows">
            <label className="form-label" htmlFor={pickId}>
              {M.compare.model}
            </label>
            <div className="form-control">
              <div className="form-actions">
                <select
                  id={pickId}
                  className="select fit"
                  value={model}
                  disabled={busy}
                  onChange={(e) => {
                    setModel(e.target.value);
                    compare.reset();
                    release.reset();
                    setActivated(false);
                  }}
                >
                  <option value="">{M.compare.pick}</option>
                  {candidates.map((m) => (
                    <option key={m.id} value={m.id}>
                      {`${numberedModelTitle(m)}${unreportedTestCount(m) ? ' · ' + M.compare.testOption : ''}`}
                    </option>
                  ))}
                </select>
                {needsTest ? (
                  <Button disabled={busy || !canDesignate} onClick={() => setConfirm(true)}>
                    {release.isPending ? M.compare.testing : M.compare.test}
                  </Button>
                ) : (
                  <Button disabled={!candidate || busy} onClick={() => compare.mutate()}>
                    {compare.isPending ? M.compare.running : M.compare.run}
                  </Button>
                )}
              </div>
              <div>
                {compare.isPending && stage && (
                  <p className="hint" role="status">
                    {recordMessages.compare[stage]}
                  </p>
                )}
                {needsTest && <p className="hint">{M.compare.needsTest}</p>}
                {needsTest && !canDesignate && <p className="hint">{M.compare.owner}</p>}
                {!compare.isPending &&
                  !report &&
                  release.isSuccess &&
                  (release.data ? (
                    <p className="form-ok" role="status">
                      {M.compare.tested}
                    </p>
                  ) : (
                    <FormError>{M.compare.unreported}</FormError>
                  ))}
                {release.error && <FormError>{release.error.message}</FormError>}
                {candidate && needsTest && (
                  <ConfirmDialog
                    open={confirm}
                    title={T.holdout.title}
                    body={
                      M.compare.testBody(
                        numberedModelTitle(candidate),
                        unreportedTestCount(candidate),
                      ) +
                      ' ' +
                      T.holdout.caution
                    }
                    keepLabel={T.holdout.cancel}
                    confirmLabel={M.compare.testConfirm}
                    onOpenChange={setConfirm}
                    onConfirm={() => release.mutate(candidate.id)}
                  />
                )}
              </div>
            </div>
          </div>
        ) : rows.some((m) => m.id !== activeModelId && m.createdAt > (holdout?.frozenAt ?? 0)) ? (
          <p>
            {M.compare.noEligible} {back}
          </p>
        ) : (
          <p>
            {M.compare.none} <Link to={`/p/${id}/train`}>{M.compare.train}</Link>
          </p>
        )}
        {report && report.activeModelId === activeModelId && (
          <div className="stack">
            <FieldComparisonResult id={id} report={report} />
            {candidateMissed && <p className="small candidate-risk">{M.compare.missedAdvice}</p>}
            <div>
              <Button
                disabled={activated || !canDesignate || !comparisonComplete(report)}
                onClick={() => setDesignating(report.candidateId)}
              >
                {M.compare.activate}
              </Button>
              {!canDesignate && (
                <p>운영 권한이 있는 프로젝트 소유자 또는 관리자만 지정할 수 있습니다.</p>
              )}
            </div>
          </div>
        )}
        {activated && (
          <p className="form-ok" role="status">
            {M.compare.activated}
          </p>
        )}
        {!unavailable && compare.error && <FormError>{compare.error.message}</FormError>}
        <DesignateDialog
          projectId={id}
          modelId={designating}
          onClose={() => setDesignating(null)}
          onDone={() => {
            setActivated(true);
            refresh();
          }}
        />
      </div>
    </details>
  );
}
