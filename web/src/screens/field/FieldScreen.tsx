import { usePersonName } from '../TeamSession';
import { ApiError } from '../../api/types';
import { CandidateReview } from './CandidateReview';
import { useId, useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useApi } from '../../api/context';
import { useModels, useProject, useSetActiveModel } from '../../api/hooks';
import { useDecisions } from '../../api/lineHooks';
import { Button, LinkButton } from '../../components/Button';
import { Card } from '../../components/Card';
import { FormError } from '../../components/FormError';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { PageHeading } from '../../components/PageHeading';
import { WarningBox } from '../../components/Warning';
import { VerdictBadge } from '../../components/VerdictBadge';
import { formatUnix } from '../../domain/format';
import type { Verdict } from '../../api/types';
import { common } from '../../messages';
import { field as M } from '../../messages.field';
import { usePageTitle } from '../../usePageTitle';

const TONE: Record<string, Verdict> = { OK: 'ok', NG: 'bad', REVIEW: 'recheck' };

export function FieldEntry({ id }: { id: string }) {
  const field = useApi().field;
  const q = useDecisions(field ? id : undefined, { limit: 1 });
  return field && !q.isPlaceholderData && q.data?.items.length ? (
    <Link className="btn sm" to={`/p/${id}/result/field`}>
      {M.entry}
    </Link>
  ) : null;
}

export function FieldScreen({ id }: { id: string }) {
  usePageTitle(M.title);
  const service = useApi().field!;
  const task = useProject(id).data?.task;
  const classification = task === 'goodbad' || task === 'kinds';
  const [reviewOpen, setReviewOpen] = useState(false);
  const q = useQuery({ queryKey: ['field', id], queryFn: () => service.summary(id) });
  const head = (
    <div className="page-head">
      <Link className="crumb" to={`/p/${id}/result`}>
        {M.back}
      </Link>
      <PageHeading>{M.title}</PageHeading>
      <p className="lead">{M.lead}</p>
    </div>
  );
  if (q.error)
    return (
      <section className="screen page-md">
        {head}
        <ErrorBlock message={q.error.message} onRetry={() => void q.refetch()} />
      </section>
    );
  if (!q.data)
    return (
      <section className="screen page-md">
        {head}
        <LoadingBlock />
      </section>
    );
  const s = q.data;
  const since = formatUnix(s.since);
  const decisions = Object.entries(s.byDecision).filter(([, count]) => count > 0);
  return (
    <section className="screen page-md">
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
        {s.confirmed === 0 && decisions.length === 0 ? (
          <p className="muted">{M.summary.empty}</p>
        ) : (
          <>
            <div className="stat-row">
              <div>
                <b>{M.summary.count(s.confirmed)}</b>
                <span>{M.summary.confirmed}</span>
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
                  {decisions.map(([k, count]) => (
                    <li key={k}>
                      <VerdictBadge tone={TONE[k] ?? 'kind'}>
                        {`${M.verdicts[k] ?? k} ${M.summary.count(count)}`}
                      </VerdictBadge>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {(s.byAgreement.unknown ?? 0) > 0 && (
              <p className="small muted">{M.summary.unknown(s.byAgreement.unknown ?? 0)}</p>
            )}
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
        <Link className="btn" to={`/p/${id}/result/drift`}>
          {M.driftCard.open}
        </Link>
      </div>
      <SendSection id={id} />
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
        onActivated={() => void q.refetch()}
      />
    </section>
  );
}

function SendSection({ id }: { id: string }) {
  const person = usePersonName();
  const service = useApi().field!;
  const qc = useQueryClient();
  const pickId = useId();
  const [after, setAfter] = useState<string>();
  const [selected, setSelected] = useState('');
  const [held, setHeld] = useState<Record<string, string>>({});
  const [freezeConfirm, setFreezeConfirm] = useState(false);
  const records = useDecisions(id, { limit: 20, ...(after ? { after } : {}) });
  const send = useMutation({
    mutationFn: (flagged: boolean) => service.send(id, selected, flagged),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['field', id] });
      void qc.invalidateQueries({ queryKey: ['dataset', id] });
      void qc.invalidateQueries({ queryKey: ['fieldPending', id] });
    },
  });
  const freeze = useMutation({
    mutationFn: () => service.freeze(id, Object.keys(held)),
    onSuccess: () => setFreezeConfirm(false),
  });
  const eligible =
    records.data?.items.filter((r) => r.source !== 'api' && r.overrideHistory.at(-1)?.decision) ??
    [];
  const event = send.data?.provenance.at(-1);
  const heldCount = Object.keys(held).length;
  const reset = () => {
    send.reset();
    if (!freeze.isSuccess) freeze.reset();
    setFreezeConfirm(false);
  };
  const move = (cursor: string | undefined) => {
    setAfter(cursor);
    setSelected('');
    reset();
  };
  return (
    <details className="adv">
      <summary>
        {M.send.summary} <span className="muted small">— {M.send.note}</span>
      </summary>
      <div className="body stack">
        <p className="small muted">{M.send.lead}</p>
        {records.error ? (
          <FormError>{records.error.message}</FormError>
        ) : !records.data ? (
          <p className="muted small" role="status">
            {common.loading}
          </p>
        ) : (
          <div className="form-rows">
            <label className="form-label" htmlFor={pickId}>
              {M.send.photo}
            </label>
            <div className="form-control">
              {eligible.length ? (
                <select
                  id={pickId}
                  className="select wide"
                  disabled={send.isPending || freeze.isPending || records.isFetching}
                  value={selected}
                  onChange={(e) => {
                    setSelected(e.target.value);
                    reset();
                  }}
                >
                  <option value="">{M.send.pick}</option>
                  {eligible.map((r) => (
                    <option key={r.decisionId} value={r.decisionId}>
                      {M.send.option(r.name, r.verdict)}
                    </option>
                  ))}
                </select>
              ) : (
                <p className="muted small" id={pickId}>
                  {M.send.none}
                </p>
              )}
              {(after || records.data.nextCursor) && (
                <div className="form-actions">
                  {after && <LinkButton onClick={() => move(undefined)}>{M.send.first}</LinkButton>}
                  {records.data.nextCursor && (
                    <LinkButton onClick={() => move(records.data?.nextCursor ?? undefined)}>
                      {M.send.more}
                    </LinkButton>
                  )}
                </div>
              )}
              <div className="form-actions">
                <Button
                  disabled={!selected || send.isPending || freeze.isPending}
                  onClick={() => send.mutate(false)}
                >
                  {M.send.toCandidate}
                </Button>
                <Button
                  disabled={!selected || !!held[selected] || heldCount >= 500 || freeze.isSuccess}
                  onClick={() =>
                    setHeld({
                      ...held,
                      [selected]: eligible.find((r) => r.decisionId === selected)?.name ?? selected,
                    })
                  }
                >
                  {M.send.toHoldout}
                </Button>
              </div>
              {heldCount >= 500 && <p className="hint">{M.send.limit}</p>}
            </div>
          </div>
        )}
        {event && send.data && (
          <p className="form-ok" role="status">
            {M.send.sent(
              M.verdicts[event.decision ?? 'unknown'] ?? event.decision ?? '',
              event.reviewer === 'process-token'
                ? M.send.lineUser
                : person(event.reviewer) || M.send.unknownWho,
            )}{' '}
            <Link to={`/p/${id}/result/inspect/${encodeURIComponent(event.run)}`}>
              {M.send.source}
            </Link>{' '}
            ·{' '}
            <Link to={`/p/${id}/data?show=${encodeURIComponent(send.data.photoId)}`}>
              {M.send.review}
            </Link>
          </p>
        )}
        {send.error instanceof ApiError && send.error.code === 'human_review_required' && (
          <div>
            <Button onClick={() => send.mutate(true)}>{M.send.flagged}</Button>
          </div>
        )}
        {!freeze.isSuccess && heldCount > 0 && (
          <div className="stack">
            <h3 className="h4">{M.send.held(heldCount)}</h3>
            <ul className="held-list">
              {Object.entries(held).map(([key, name]) => (
                <li key={key}>
                  <span>{name}</span>
                  <LinkButton
                    disabled={freeze.isPending}
                    aria-label={M.send.removeAria(name)}
                    onClick={() => {
                      const next = { ...held };
                      delete next[key];
                      setHeld(next);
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
                body={M.send.freezeBody}
              >
                <Button
                  variant="primary"
                  disabled={freeze.isPending}
                  onClick={() => freeze.mutate()}
                >
                  {M.send.freezeConfirm}
                </Button>
                <Button onClick={() => setFreezeConfirm(false)}>{M.send.cancel}</Button>
              </WarningBox>
            ) : (
              <div>
                <Button onClick={() => setFreezeConfirm(true)}>{M.send.freeze}</Button>
              </div>
            )}
          </div>
        )}
        {freeze.data && (
          <p className="form-ok" role="status">
            {M.send.frozen(freeze.data.count)}
          </p>
        )}
        {(send.error || freeze.error) && (
          <FormError>{(send.error ?? freeze.error)?.message}</FormError>
        )}
      </div>
    </details>
  );
}

function CompareSection({
  id,
  activeModelId,
  onActivated,
}: {
  id: string;
  activeModelId: string | null;
  onActivated: () => void;
}) {
  const service = useApi().field!;
  const pickId = useId();
  const [model, setModel] = useState('');
  const [open, setOpen] = useState(false);
  const models = useModels(id, open);
  const activate = useSetActiveModel(id);
  const compare = useMutation({ mutationFn: () => service.compare(id, model) });
  const report = compare.data;
  const candidates =
    models.data?.items.filter((m) => m.id !== activeModelId && !m.validationOnly) ?? [];
  return (
    <details className="adv" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>
        {M.compare.summary} <span className="muted small">— {M.compare.note}</span>
      </summary>
      <div className="body stack">
        <p className="small muted">{M.compare.lead}</p>
        {models.error ? (
          <FormError>{models.error.message}</FormError>
        ) : !models.data ? (
          <p className="muted small" role="status">
            {common.loading}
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
                  disabled={compare.isPending || activate.isPending}
                  onChange={(e) => {
                    setModel(e.target.value);
                    compare.reset();
                    activate.reset();
                  }}
                >
                  <option value="">{M.compare.pick}</option>
                  {candidates.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name ?? m.displayName ?? formatUnix(m.createdAt)}
                    </option>
                  ))}
                </select>
                <Button disabled={!model || compare.isPending} onClick={() => compare.mutate()}>
                  {compare.isPending ? M.compare.running : M.compare.run}
                </Button>
              </div>
            </div>
          </div>
        ) : (
          <p className="muted">{M.compare.none}</p>
        )}
        {report && report.activeModelId === activeModelId && (
          <div className="stack">
            <p>
              {M.compare.result(
                report.items.length,
                report.correct[report.activeModelId] ?? 0,
                report.correct[report.candidateId] ?? 0,
              )}
            </p>
            <div>
              <Button
                variant="primary"
                disabled={activate.isPending || activate.isSuccess}
                onClick={() => activate.mutate(report.candidateId, { onSuccess: onActivated })}
              >
                {M.compare.activate}
              </Button>
            </div>
          </div>
        )}
        {activate.isSuccess && (
          <p className="form-ok" role="status">
            {M.compare.activated}
          </p>
        )}
        {(compare.error || activate.error) && (
          <FormError>{(compare.error ?? activate.error)?.message}</FormError>
        )}
      </div>
    </details>
  );
}
