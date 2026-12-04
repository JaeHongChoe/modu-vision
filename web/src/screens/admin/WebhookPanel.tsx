import { useState } from 'react';
import {
  ApiError,
  useSetWebhook,
  useTestWebhook,
  useWebhook,
  type DeliveryAttempt,
} from '../../api';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { WarningBox } from '../../components/Warning';
import { formatStamp } from '../../domain/format';
import { line as L, webhookRefusal as refusal } from '../../messages.line';

/** 판정 통보(webhook). 라인 연동 화면에서 API 키 다음에 둔다. */
export function Webhook({ projectId }: { projectId: string }) {
  const save = useSetWebhook(projectId);
  const state = useWebhook(projectId);
  const test = useTestWebhook(projectId);
  const [url, setUrl] = useState('');
  const [last, setLast] = useState<{ enabled: boolean; url: string; secret?: string } | null>(null);
  const send = (target: string | null) =>
    save.mutate(target, {
      onSuccess: (r) =>
        setLast({
          enabled: r.enabled,
          url: target ?? '',
          ...(r.secret ? { secret: r.secret } : {}),
        }),
    });
  return (
    <Card pad className="stack" aria-labelledby="webhook-title">
      <h2 id="webhook-title" className="h3">
        {L.webhook.title}
      </h2>
      <p className="small">{L.webhook.lead}</p>
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          if (url.trim()) send(url.trim());
        }}
      >
        <div className="field">
          <label htmlFor="webhook-url">{L.webhook.url}</label>
          <input
            id="webhook-url"
            className="input mono"
            type="url"
            inputMode="url"
            placeholder="https://"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
          />
          <span className="hint">{L.webhook.urlHint}</span>
        </div>
        <div className="row">
          <Button
            type="submit"
            size="sm"
            variant="primary"
            disabled={!url.trim() || save.isPending}
          >
            {save.isPending ? L.webhook.saving : L.webhook.save}
          </Button>
          <Button size="sm" disabled={save.isPending} onClick={() => send(null)}>
            {L.webhook.off}
          </Button>
        </div>
      </form>
      {save.isError && (
        <div role="alert" className="stack">
          {save.variables && <b>{refusal.head(save.variables)}</b>}
          <p>{save.error instanceof ApiError ? save.error.message : L.webhook.failed}</p>
        </div>
      )}
      {last?.secret && (
        <div role="alert">
          <WarningBox tone="warn" title={L.webhook.secretTitle} body={L.webhook.secretBody}>
            <label className="field">
              <span>{L.webhook.secret}</span>
              <input
                className="input mono"
                readOnly
                value={last.secret}
                onFocus={(e) => e.currentTarget.select()}
              />
            </label>
          </WarningBox>
        </div>
      )}
      <p className="small muted">{L.webhook.changeNote}</p>
      <p className="small muted">{L.webhook.retryNote}</p>
      <h3 className="h4">{L.webhook.statusTitle}</h3>
      {state.isPending && <p role="status">{L.webhook.statusLoading}</p>}
      {state.isError && <p role="alert">{L.webhook.statusFailed}</p>}
      {state.data && (
        <>
          <dl className="facts-list">
            <div>
              <dt>{L.webhook.stateLabel}</dt>
              <dd>{state.data.enabled ? L.webhook.stateOn : L.webhook.stateOff}</dd>
            </div>
            {state.data.url && (
              <div>
                <dt>{L.webhook.url}</dt>
                <dd className="mono">{state.data.url}</dd>
              </div>
            )}
            <div>
              <dt>{L.webhook.pending}</dt>
              <dd>{L.webhook.pendingCount(state.data.pendingCount)}</dd>
            </div>
          </dl>
          {state.data.enabled && state.data.pendingCount > 0 && (
            <p className="small">{L.webhook.pendingNote}</p>
          )}
          <div className="row">
            <Button
              size="sm"
              disabled={!state.data.enabled || test.isPending}
              onClick={() => test.mutate()}
            >
              {test.isPending ? L.webhook.testing : L.webhook.test}
            </Button>
            <span className="small muted">{L.webhook.testNote}</span>
          </div>
          {test.isError && (
            <p role="alert">
              {test.error instanceof ApiError ? test.error.message : L.webhook.testFailed}
            </p>
          )}
          {test.isSuccess && <p role="status">{L.webhook.testQueued}</p>}
          <Attempts attempts={state.data.attempts} />
        </>
      )}
    </Card>
  );
}

function Attempts({ attempts }: { attempts: DeliveryAttempt[] }) {
  if (attempts.length === 0) return <p className="small muted">{L.webhook.noAttempts}</p>;
  return (
    <>
      <h4 className="h4">{L.webhook.attemptsTitle}</h4>
      <table className="data-table">
        <thead>
          <tr>
            <th scope="col">{L.webhook.attemptTime}</th>
            <th scope="col">{L.webhook.attemptNo}</th>
            <th scope="col">{L.webhook.attemptResult}</th>
          </tr>
        </thead>
        <tbody>
          {attempts.map((a) => (
            <tr key={`${a.deliveryId}-${a.attempt}-${a.attemptedAt}`}>
              <td className="mono">{formatStamp(a.attemptedAt) ?? a.attemptedAt}</td>
              <td>{L.webhook.attemptLabel(a.deliveryId, a.attempt)}</td>
              <td>{L.webhook.attemptText(a.status, a.error)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}
