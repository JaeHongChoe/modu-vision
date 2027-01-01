import { useEffect, useState } from 'react';
import { useSetWebhook, useTestWebhook, useWebhook, type DeliveryAttempt } from '../../api';
import { DeliveryProblem } from './DeliveryProblem';
import { Button } from '../../components/Button';
import { ConfirmDialog } from '../../components/Dialogs';
import { canKeepDraft, useReviewedRevision } from './useReviewedRevision';
import { Fold } from '../../components/Fold';
import { Card } from '../../components/Card';
import { useSettingsAnchor } from './useSettingsAnchor';
import { ReadFailure } from '../StorageReadNotice';
import { WarningBox } from '../../components/Warning';
import { accepted, attemptTime, hasNewRound, useTestReceipt } from './useTestReceipt';
import { deliveryHistory } from '../../messages.notify';
import { line as L, webhookRefusal as refusal } from '../../messages.line';
import { siteZone } from '../../domain/siteTime';
import { AlertMail } from './AlertMailPanel';
import { CardHelpLink, cardHelpProps } from '../help/CardHelp';

/** 판정 통보(webhook)와 메일 알림. 라인 연동 화면에서 API 키 다음에 둔다. */
interface WebhookProps {
  projectId: string;
  projectName: string;
}
export function Webhook(props: WebhookProps) {
  return (
    <>
      <WebhookCard {...props} />
      <AlertMail {...props} />
    </>
  );
}

function WebhookCard({ projectId, projectName }: WebhookProps) {
  const save = useSetWebhook(projectId);
  const state = useWebhook(projectId);
  useSettingsAnchor('webhook-title', !state.isPending);
  const test = useTestWebhook(projectId);
  const [draft, setDraft] = useState<string | null>(null);
  const reentry = state.data?.reentryRequired ?? false;
  const [saved, setSaved] = useState<{ url: string | null }>();
  const saving = save.isPending && !save.isError;
  const reply = saving ? saved : undefined;
  const url = reply ? (reply.url ?? '') : (draft ?? state.data?.url ?? '');
  const unsaved = url.trim() !== (state.data?.url ?? '');
  const [secret, setSecret] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<{
    url: string | null;
    pending: number;
    failed: number | null;
    queueRevision?: string;
  } | null>(null);
  const revision = state.data?.revision;
  const { stale, accept } = useReviewedRevision(
    saving ? undefined : revision,
    'stale_webhook',
    save.error,
    test.error,
  );
  const changed = stale && !saving;
  const blocked = state.isError || !state.data || changed || save.isPending || test.isPending;
  const keepDraft = canKeepDraft(state.error);
  const refused = save.isError && !changed ? save.variables?.url : null;
  const review = (target: string | null) => {
    if (state.data && !blocked)
      setConfirm({
        url: target,
        pending: state.data.pendingCount,
        failed: state.data.failedCount === null ? null : (state.data.failedCount ?? 0),
        queueRevision: state.data.queueRevision,
      });
  };
  useEffect(() => {
    if (state.isError || changed) setConfirm(null);
  }, [state.isError, changed]);
  const delivery = test.data?.deliveryId;
  const { result, outside, unmatched } = useTestReceipt(
    projectId,
    revision,
    delivery,
    state.data?.attempts,
  );
  const received = result && accepted(result);
  const reload = async () => {
    const next = await state.refetch();
    if (next.isError || !next.data) return;
    setSecret(null);
    setDraft(null);
    test.reset();
    save.reset();
    accept(next.data.revision);
  };
  const send = (target: string | null, queueRevision?: string) => {
    if (blocked) return;
    test.reset();
    setSaved(undefined);
    save.mutate(
      { url: target, revision, queueRevision },
      {
        onSuccess: (r) => {
          setSaved({ url: target });
          accept(undefined);
          setDraft(null);
          setSecret(r.secret ?? null);
        },
      },
    );
  };
  return (
    <Card pad className="stack" aria-labelledby="webhook-title" {...cardHelpProps('webhook')}>
      <div className="row between">
        <h2 id="webhook-title" className="h3" tabIndex={-1}>
          {L.webhook.title}
        </h2>
        <CardHelpLink card="webhook" />
      </div>
      <p className="small muted">{L.keys.context(projectName)}</p>
      <p className="small">{L.webhook.lead}</p>
      {changed && (
        <div className="warn stack" role="alert">
          <p>{L.webhook.stale}</p>
          <div>
            <Button size="sm" disabled={state.isFetching} onClick={() => void reload()}>
              {L.webhook.reload}
            </Button>
          </div>
        </div>
      )}
      {state.isSuccess && !changed && (reply ? !reply.url : !state.data.enabled) && (
        <>
          {(reply ? !reply.url : save.data?.enabled === false) && draft === null && (
            <p role="status" className="form-ok">
              {L.webhook.savedOff}
            </p>
          )}
          {reentry ? (
            <WarningBox
              tone="warn"
              title={L.webhook.reentryTitle}
              body={L.webhook.reentryBody(state.data.pendingCount)}
            />
          ) : (
            state.data.pendingCount > 0 && (
              <p className="small warn-text">{L.webhook.held(state.data.pendingCount)}</p>
            )
          )}
        </>
      )}
      {keepDraft && (
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            if (blocked || !url.trim() || state.data?.failedCount === null) return;
            if (!state.data) return;
            if (
              state.data.enabled ||
              reentry ||
              state.data.pendingCount > 0 ||
              (state.data.failedCount ?? 0) > 0
            )
              review(url.trim());
            else send(url.trim(), state.data.queueRevision);
          }}
        >
          <div className="field">
            <label htmlFor="webhook-url">{L.webhook.url}</label>
            <input
              id="webhook-url"
              aria-invalid={refused ? true : undefined}
              aria-describedby={refused ? 'webhook-error' : undefined}
              className="input mono"
              type="url"
              inputMode="url"
              placeholder="https://"
              value={url}
              disabled={blocked}
              onChange={(e) => {
                setDraft(e.target.value);
                test.reset();
                if (save.isError) save.reset();
              }}
            />
            {refused && (
              <div id="webhook-error" role="alert" className="form-error">
                <b>{refusal.head(refused)}</b>
                <p>
                  <DeliveryProblem
                    error={save.error}
                    projectId={projectId}
                    fallback={L.webhook.failed}
                  />
                </p>
              </div>
            )}
            <span className="hint">{L.webhook.urlHint}</span>
            {state.isError && unsaved && (
              <span className="small warn-text">{deliveryHistory.draft}</span>
            )}
          </div>
          <div className="row">
            <Button
              type="submit"
              size="sm"
              variant="primary"
              disabled={!url.trim() || blocked || state.data?.failedCount === null}
            >
              {saving && !saved ? L.webhook.saving : L.webhook.save}
            </Button>
            <Button
              size="sm"
              disabled={blocked || !(state.data?.enabled || reentry)}
              onClick={() => review(null)}
            >
              {reentry ? L.webhook.end : L.webhook.off}
            </Button>
            {state.data?.enabled && unsaved && (
              <Button
                size="sm"
                disabled={blocked}
                onClick={() => {
                  setDraft(null);
                  save.reset();
                  test.reset();
                }}
              >
                {L.webhook.undo}
              </Button>
            )}
          </div>
        </form>
      )}
      {keepDraft && save.isError && !changed && !refused && (
        <div role="alert" className="stack">
          <p>
            <DeliveryProblem error={save.error} projectId={projectId} fallback={L.webhook.failed} />
          </p>
        </div>
      )}
      {keepDraft && secret && !changed && (
        <div role="alert">
          <WarningBox tone="warn" title={L.webhook.secretTitle} body={L.webhook.secretBody}>
            <label className="field">
              <span>{L.webhook.secret}</span>
              <input
                className="input mono"
                readOnly
                value={secret}
                onFocus={(e) => e.currentTarget.select()}
              />
            </label>
            <div>
              <Button size="sm" onClick={() => setSecret(null)}>
                {L.webhook.closeSecret}
              </Button>
            </div>
          </WarningBox>
        </div>
      )}
      <p className="small muted">{L.webhook.changeNote}</p>
      <p className="small muted">{L.webhook.retryNote}</p>
      <Fold summary={L.webhook.retryGuide}>
        <p>{L.webhook.signature}</p>
        <p>{L.webhook.duplicate}</p>
        <p>{L.webhook.originalSignature}</p>
        <p>{L.webhook.decisionRetry}</p>
        <p>{L.webhook.alertRetry}</p>
      </Fold>
      <h3 className="h4">{L.webhook.statusTitle}</h3>
      {state.isPending && <p role="status">{L.webhook.statusLoading}</p>}
      {state.isError && (
        <ReadFailure
          standalone
          error={state.error}
          projectId={projectId}
          message={L.webhook.statusFailed}
          onRetry={() => void state.refetch()}
        />
      )}
      {state.isSuccess && (
        <>
          <dl className="facts-list">
            <dt>{L.webhook.stateLabel}</dt>
            <dd>
              {state.data.enabled
                ? L.webhook.stateOn
                : reentry
                  ? L.webhook.stateReentry
                  : L.webhook.stateOff}
            </dd>
            {state.data.url && (
              <>
                <dt>{L.webhook.url}</dt>
                <dd className="mono">{state.data.url}</dd>
              </>
            )}
            <dt>{L.webhook.pending}</dt>
            <dd>{L.webhook.pendingCount(state.data.pendingCount)}</dd>
          </dl>
          {state.data.failedCount === null && (
            <p className="small warn-text">
              운영 알림 전송 실패 건수를 확인하지 못해 수신 주소를 저장할 수 없습니다.
              {state.data.enabled && ' 통보는 해제할 수 있습니다.'}
            </p>
          )}
          {(state.data.failedCount ?? 0) > 0 && (
            <p className="small warn-text">{L.webhook.failures(state.data.failedCount ?? 0)}</p>
          )}
          {state.data.enabled && state.data.pendingCount > 0 && (
            <p className="small">{L.webhook.pendingNote}</p>
          )}
          <div className="row">
            <Button
              size="sm"
              disabled={!state.data.enabled || unsaved || blocked}
              onClick={() => test.mutate(revision)}
            >
              {test.isPending ? L.webhook.testing : L.webhook.test}
            </Button>
            {!changed && (
              <span className="small muted">
                {unsaved ? L.webhook.unsaved : L.webhook.testNote}
              </span>
            )}
          </div>
          {test.isError && !changed && (
            <p role="alert">
              <DeliveryProblem
                error={test.error}
                projectId={projectId}
                fallback={L.webhook.testFailed}
                test
              />
            </p>
          )}
          {delivery !== undefined && !changed && (
            <p
              role={outside || (result && !received) ? 'alert' : 'status'}
              className={!result && !outside ? 'small' : received ? 'form-ok' : 'warn'}
            >
              {L.webhook.testNumber(delivery)} ·{' '}
              {!result
                ? outside
                  ? L.webhook.testUnknown
                  : L.webhook.testQueued
                : received
                  ? L.webhook.testReceived
                  : L.webhook.testRefused}
              {unmatched && ' ' + deliveryHistory.unknownTest}
            </p>
          )}
          <Attempts attempts={state.data.attempts} />
        </>
      )}
      {state.isError && keepDraft && state.data && state.data.attempts.length > 0 && (
        <Fold summary={deliveryHistory.title}>
          <p className="small muted">{deliveryHistory.note}</p>
          <Attempts attempts={state.data.attempts} />
        </Fold>
      )}
      <ConfirmDialog
        {...cardHelpProps('webhook')}
        open={confirm !== null && !blocked}
        onOpenChange={(open) => !open && setConfirm(null)}
        title={
          confirm?.url === null
            ? reentry
              ? L.webhook.confirmEnd
              : L.webhook.confirmOff
            : reentry
              ? L.webhook.confirmReentry
              : !state.data?.enabled
                ? L.webhook.confirmResume
                : unsaved
                  ? L.webhook.confirmChange
                  : L.webhook.confirmSame
        }
        body={
          !confirm
            ? ''
            : reentry
              ? confirm.url === null
                ? L.webhook.confirmEndNote(projectName, confirm.pending)
                : L.webhook.confirmReentryNote(projectName, confirm.pending, confirm.url)
              : confirm.failed === null
                ? `‘${projectName}’ 프로젝트의 통보를 해제합니다. 전송 대기는 ${confirm.pending}건입니다. 운영 알림 전송 실패 건수는 확인하지 못했습니다. 전송 대기 중인 판정 통보는 새 주소로 보내지 않습니다.`
                : L.webhook.confirmNote(
                    projectName,
                    confirm.pending,
                    confirm.failed,
                    state.data?.url ?? null,
                    confirm.url,
                  )
        }
        keepLabel={L.webhook.keep}
        confirmLabel={
          confirm?.url === null
            ? reentry
              ? L.webhook.end
              : L.webhook.off
            : state.data?.enabled
              ? L.webhook.replace
              : L.webhook.save
        }
        onConfirm={() => {
          if (confirm) send(confirm.url, confirm.queueRevision);
        }}
      />
    </Card>
  );
}

/** 보내지 않고 내린 결정 통보. 전송 실패가 아니다. */
const WITHHELD = [
  'superseded',
  'record_missing',
  'notice_rewritten',
  'notice_unreadable',
  'restored_pass_held',
];
const withheld = (a: DeliveryAttempt) => WITHHELD.includes(a.error ?? '');

function Attempts({ attempts }: { attempts: DeliveryAttempt[] }) {
  if (attempts.length === 0) return <p className="small muted">{L.webhook.noAttempts}</p>;
  return (
    <>
      <h4 className="h4" style={{ margin: 0 }}>
        {L.webhook.attemptsTitle}
      </h4>
      {hasNewRound(attempts) && <p className="small muted">{deliveryHistory.nextRound}</p>}
      <div className="table-scroll">
        <table className="data-table delivery-history">
          <thead>
            <tr>
              <th scope="col">{L.webhook.attemptTime(siteZone())}</th>
              <th scope="col">{L.webhook.attemptKind}</th>
              <th scope="col">{L.webhook.attemptNo}</th>
              <th scope="col">{L.webhook.attemptResult}</th>
            </tr>
          </thead>
          <tbody>
            {attempts.map((a) => (
              <tr key={`${a.deliveryId}-${a.attempt}-${a.attemptedAt}`}>
                <td className="mono">{attemptTime(a.attemptedAt)}</td>
                <td>{L.webhook.attemptName(a.type)}</td>
                <td>{L.webhook.attemptLabel(a.deliveryId, a.attempt)}</td>
                <td className={accepted(a) || withheld(a) ? undefined : 'warn-text'}>
                  {L.webhook.attemptText(a.status, a.error)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
