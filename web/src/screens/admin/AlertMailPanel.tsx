import { useEffect, useState } from 'react';
import type { AlertMailState, MailAttempt } from '../../api/alertMail';
import { useAlertMail, useSetAlertMail, useTestAlertMail } from '../../api/alertMailHooks';
import { DeliveryProblem } from './DeliveryProblem';
import { Button } from '../../components/Button';
import { ConfirmDialog } from '../../components/Dialogs';
import { canKeepDraft, useReviewedRevision } from './useReviewedRevision';
import { Fold } from '../../components/Fold';
import { Card } from '../../components/Card';
import { useSettingsAnchor } from './useSettingsAnchor';
import { ReadFailure } from '../StorageReadNotice';
import { WarningBox } from '../../components/Warning';
import { formatEventTime } from '../../domain/format';
import { siteZone } from '../../domain/siteTime';
import { attemptTime, hasNewRound, useTestReceipt } from './useTestReceipt';
import { coverageLines, deliveryHistory, mail as M } from '../../messages.notify';
import { line } from '../../messages.line';
import { usePersonName } from '../TeamSession';
import { CardHelpLink, cardHelpProps } from '../help/CardHelp';

const split = (text: string) =>
  text
    .split(/[\n,;]+/)
    .map((v) => v.trim())
    .filter(Boolean);

/** 메일 알림. 라인 연동 화면에서 통보 주소(웹훅) 다음에 둔다. 담당자와 서버 관리자가 바꾼다. */
export function AlertMail({ projectId, projectName }: { projectId: string; projectName: string }) {
  const person = usePersonName();
  const state = useAlertMail(projectId);
  useSettingsAnchor('alert-mail-title', !state.isPending);
  const save = useSetAlertMail(projectId);
  const test = useTestAlertMail(projectId);
  const [text, setText] = useState<string | null>(null);
  const [done, setDone] = useState('');
  const current = state.data;
  const revision = current ? (current.updatedAt ?? 'none') : undefined;
  const { stale, accept } = useReviewedRevision(revision, 'stale_mail', save.error, test.error);
  const [confirm, setConfirm] = useState<{
    recipients: string[];
    pending: number;
    failed: number;
    queueRevision?: string;
  } | null>(null);
  const saving = save.isPending && !save.isError;
  const changed = stale && !saving;
  const blocked = state.isError || changed || save.isPending || test.isPending;
  const keepDraft = canKeepDraft(state.error);
  const usable = Boolean(current?.server.configured);
  const relayLost = !usable && !!confirm?.recipients.length;
  useEffect(() => {
    if (state.isError || changed || relayLost) setConfirm(null);
  }, [state.isError, changed, relayLost]);
  const delivery = test.data?.deliveryId;
  const { result, outside, unmatched } = useTestReceipt(
    projectId,
    revision,
    delivery,
    current?.attempts,
  );
  const sent = result?.result === 'sent';
  const reload = async () => {
    const next = await state.refetch();
    if (next.isError || !next.data) return;
    setText(next.data.recipients.join('\n'));
    setDone('');
    save.reset();
    test.reset();
    accept(next.data.updatedAt ?? 'none');
  };
  const unsaved = text !== null && split(text).join('\n') !== current?.recipients.join('\n');
  // 처음 읽은 주소를 입력란에 채운다. 사용자가 고치기 시작한 뒤에는 덮어쓰지 않는다.
  useEffect(() => {
    if (current && text === null) setText(current.recipients.join('\n'));
  }, [current, text]);
  const review = (recipients: string[]) => {
    if (current && !blocked)
      setConfirm({
        recipients,
        pending: current.pendingCount,
        failed: current.failed.length,
        queueRevision: current.queueRevision,
      });
  };
  const send = (recipients: string[], queueRevision?: string) => {
    if (blocked || !revision || (!usable && recipients.length > 0)) return;
    test.reset();
    save.mutate(
      { recipients, revision, queueRevision },
      {
        onSuccess: (next) => {
          accept(next.updatedAt ?? 'none');
          setText(next.recipients.join('\n'));
          setDone(next.enabled ? M.saved(next.recipients.length) : M.savedOff);
        },
        onError: () => setDone(''),
      },
    );
  };
  return (
    <Card pad className="stack" aria-labelledby="alert-mail-title" {...cardHelpProps('mail')}>
      <div className="row between">
        <h2 id="alert-mail-title" className="h3" tabIndex={-1}>
          {M.title}
        </h2>
        <CardHelpLink card="mail" />
      </div>
      <p className="small muted">{line.keys.context(projectName)}</p>
      <p className="small">{M.lead}</p>
      <p className="small muted">{M.kinds}</p>
      {state.isPending && <p role="status">{M.statusLoading}</p>}
      {state.isError && (
        <ReadFailure
          standalone
          error={state.error}
          projectId={projectId}
          message={M.statusFailed}
          onRetry={() => void state.refetch()}
        />
      )}
      {state.isSuccess && <Server state={state.data} />}
      {changed && (
        <div className="warn stack" role="alert">
          <p>{M.stale}</p>
          <div>
            <Button size="sm" disabled={state.isFetching} onClick={() => void reload()}>
              {M.reload}
            </Button>
          </div>
        </div>
      )}
      {current && keepDraft && (
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            const list = split(text ?? '');
            if (!usable || list.length === 0 || list.length > 20) {
              setDone('');
              return;
            }
            if (unsaved && (current.pendingCount > 0 || current.failed.length > 0)) review(list);
            else send(list, current.queueRevision);
          }}
        >
          <div className="field">
            <label htmlFor="alert-mail-recipients">{M.recipients}</label>
            <textarea
              id="alert-mail-recipients"
              className="input mono"
              rows={3}
              spellCheck={false}
              autoComplete="off"
              placeholder={M.recipientsPlaceholder}
              value={text ?? ''}
              disabled={blocked || (!usable && !current.enabled)}
              readOnly={!usable}
              aria-describedby="alert-mail-hint"
              onChange={(e) => {
                setText(e.target.value);
                setDone('');
                test.reset();
                if (save.isError) save.reset();
              }}
            />
            <span id="alert-mail-hint" className="hint">
              {!usable && current.enabled ? M.retained : M.recipientsHint}
              {state.isSuccess && unsaved && <> {M.addressDraft}</>}
            </span>
            {state.isError && unsaved && (
              <span className="small warn-text">{deliveryHistory.draft}</span>
            )}
          </div>
          {state.isSuccess && unsaved && current.recipients.length > 0 && (
            <details>
              <summary className="link small">
                {M.savedAddresses(current.recipients.length)}
              </summary>
              {current.recipients.map((address) => (
                <div key={address} className="mono small" style={{ overflowWrap: 'anywhere' }}>
                  {address}
                </div>
              ))}
            </details>
          )}
          {split(text ?? '').length > 20 && (
            <p role="alert" className="form-error">
              {M.tooMany}
            </p>
          )}
          <div className="row">
            <Button
              type="submit"
              size="sm"
              variant="primary"
              disabled={
                blocked ||
                !usable ||
                split(text ?? '').length === 0 ||
                split(text ?? '').length > 20
              }
            >
              {saving ? M.saving : M.save}
            </Button>
            <Button size="sm" disabled={blocked || !current.enabled} onClick={() => review([])}>
              {M.off}
            </Button>
          </div>
          {save.isError && !changed && (
            <p role="alert" className="form-error">
              <DeliveryProblem error={save.error} projectId={projectId} fallback={M.failed} />
            </p>
          )}
          {done && !save.isError && !changed && !state.isError && (
            <p role="status" className="form-ok">
              {done}
            </p>
          )}
        </form>
      )}
      {state.isSuccess && current && (
        <>
          <p className="small muted">{M.rules}</p>
          <h3 className="h4">{M.statusTitle}</h3>
          <dl className="facts-list">
            <dt>{M.stateLabel}</dt>
            <dd>
              {!current.enabled ? (
                M.stateOff
              ) : usable ? (
                M.stateOn
              ) : (
                <strong className="warn-text">{M.unavailable}</strong>
              )}
            </dd>
            {current.enabled && current.configuredBy && current.updatedAt && (
              <>
                <dt>{M.changedLabel}</dt>
                <dd>
                  {M.changedBy(
                    person(current.configuredBy),
                    formatEventTime(current.updatedAt, true) ?? current.updatedAt,
                  )}
                </dd>
              </>
            )}
            <dt>{M.pending}</dt>
            <dd>{M.pendingCount(current.pendingCount)}</dd>
          </dl>
          {current.enabled && current.pendingCount > 0 && <p className="small">{M.pendingNote}</p>}
          <div className="row">
            <Button
              size="sm"
              disabled={!current.enabled || !usable || unsaved || blocked || !revision}
              onClick={() => revision && test.mutate(revision)}
            >
              {test.isPending ? M.testing : M.test}
            </Button>
            {!changed &&
              (usable ? (
                <span className="small muted">{unsaved ? M.unsaved : M.testNote}</span>
              ) : (
                current.enabled && <span className="small warn-text">{M.relayRequired}</span>
              ))}
          </div>
          {test.isError && !changed && (
            <p role="alert" className="form-error">
              <DeliveryProblem
                error={test.error}
                projectId={projectId}
                fallback={M.testFailed}
                test
              />
            </p>
          )}
          {delivery !== undefined && !changed && (
            <p
              role={outside || (result && !sent) ? 'alert' : 'status'}
              className={!result && !outside ? 'small' : sent ? 'form-ok' : 'warn'}
            >
              {M.testNumber(delivery)} ·{' '}
              {!result
                ? outside
                  ? M.testUnknown
                  : M.testQueued
                : sent
                  ? M.testSent
                  : result.result === 'partial'
                    ? M.testPartial
                    : M.result(result.result, result.error, result.reply)}
              {unmatched && ' ' + deliveryHistory.unknownTest}
              {result?.coverage && <span> · {M.coverage(result.coverage)}</span>}
            </p>
          )}
          <Attempts attempts={current.attempts} recipients={current.recipients} />
        </>
      )}
      {state.isError && keepDraft && current && current.attempts.length > 0 && (
        <Fold summary={deliveryHistory.title}>
          <p className="small muted">{deliveryHistory.note}</p>
          <Attempts attempts={current.attempts} />
        </Fold>
      )}
      <ConfirmDialog
        {...cardHelpProps('mail')}
        open={!!confirm && !blocked && !relayLost}
        onOpenChange={(open) => {
          if (!open) setConfirm(null);
        }}
        title={confirm?.recipients.length ? M.confirmChange : M.confirmOff}
        body={
          confirm?.recipients.length
            ? M.confirmRecipients(projectName, confirm.pending, confirm.failed, confirm.recipients)
            : M.confirmNote(projectName, confirm?.pending ?? 0, confirm?.failed ?? 0)
        }
        keepLabel={M.keep}
        confirmLabel={confirm?.recipients.length ? M.save : M.off}
        onConfirm={() => {
          if (confirm) send(confirm.recipients, confirm.queueRevision);
        }}
      />
    </Card>
  );
}

function Server({ state }: { state: AlertMailState }) {
  const s = state.server;
  if (!s.configured)
    return (
      <WarningBox
        tone="warn"
        title={s.problem ? M.serverProblem : M.serverTitle}
        body={s.problem ?? M.serverMissing}
      />
    );
  return (
    <div className="stack">
      <dl className="facts-list" aria-label={M.serverTitle}>
        <dt>{M.host}</dt>
        <dd className="mono">
          {s.host}:{s.port}
        </dd>
        <dt>{M.security}</dt>
        <dd>{s.security ? M.securityText[s.security] : '-'}</dd>
        <dt>{M.sender}</dt>
        <dd className="mono">{s.sender}</dd>
        <dt>{M.authentication}</dt>
        <dd>{s.authenticated ? M.authenticated : M.anonymous}</dd>
      </dl>
      {s.security === 'none' && <p className="small warn-text">{M.insecure}</p>}
      <p className="small muted">{M.serverNote}</p>
    </div>
  );
}

/** 실패한 주소는 내려받은 시도의 설정과 현재 저장된 목록이 일치할 때만 연결한다. */
function Refusals({ attempt, recipients }: { attempt: MailAttempt; recipients?: string[] }) {
  const coverage = attempt.coverage;
  if (!recipients || !coverage?.refused) return null;
  const positions = coverage.refusedPositions;
  if (
    !positions ||
    coverage.total !== recipients.length ||
    positions.length !== coverage.refused ||
    !positions.every((i) => Number.isInteger(i) && i >= 1 && i <= recipients.length) ||
    new Set(positions).size !== positions.length
  )
    return <p className="small muted">{M.routeChanged}</p>;
  return (
    <details>
      <summary className="link">{M.reviewRefused(positions.length)}</summary>
      <p className="small muted">{M.storedAddresses}</p>
      {positions.map((i) => (
        <div className="mono" key={i} style={{ overflowWrap: 'anywhere' }}>
          {recipients[i - 1]}
        </div>
      ))}
    </details>
  );
}

function Attempts({ attempts, recipients }: { attempts: MailAttempt[]; recipients?: string[] }) {
  if (attempts.length === 0) return <p className="small muted">{M.noAttempts}</p>;
  return (
    <>
      {/* h4는 기본 여백이 초기화되지 않아 카드의 간격(stack)과 겹치므로 여기서 지운다 */}
      <h4 className="h4" style={{ margin: 0 }}>
        {M.attemptsTitle}
      </h4>
      {hasNewRound(attempts) && <p className="small muted">{deliveryHistory.nextRound}</p>}
      {recipients && attempts.some((a) => a.coverage?.refused && !a.coverage.refusedPositions) && (
        <p className="small muted">{M.receiptLookup}</p>
      )}
      <div className="table-scroll">
        <table className="data-table delivery-history">
          <thead>
            <tr>
              <th scope="col">{M.attemptTime(siteZone())}</th>
              <th scope="col">{M.attemptKind}</th>
              <th scope="col">{M.attemptNo}</th>
              <th scope="col">{M.attemptResult}</th>
            </tr>
          </thead>
          <tbody>
            {attempts.map((a) => {
              const warn = a.result === 'partial' || a.result === 'failed';
              return (
                <tr key={`${a.deliveryId}-${a.attempt}-${a.attemptedAt}`}>
                  <td className="mono">{attemptTime(a.attemptedAt)}</td>
                  <td>{Object.hasOwn(M.types, a.type) ? M.types[a.type] : M.failures.unknown}</td>
                  <td>{M.attemptLabel(a.deliveryId, a.attempt)}</td>
                  <td className={warn ? 'warn-text' : undefined}>
                    {M.result(a.result, a.error, a.reply)}
                    {coverageLines(a.coverage).map((line) => (
                      <p className="small" key={line}>
                        {line}
                      </p>
                    ))}
                    <Refusals attempt={a} recipients={recipients} />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}
