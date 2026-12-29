import { lineMail } from '../../messages.notify';
import { useAccount, usePersonName } from '../TeamSession';
import { useEffect, useId, useRef, useState } from 'react';
import { Link, useLocation, useSearchParams } from 'react-router-dom';
import { useConfigureInferenceKey } from '../../api/lineHooks';
import {
  ApiError,
  useCanAdminister,
  useCreateInferenceKey,
  useInferenceKeys,
  useModels,
  useProjects,
  useRelease,
  useRevokeInferenceKey,
} from '../../api';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { ConfirmDialog } from '../../components/Dialogs';
import { WarningBox } from '../../components/Warning';
import { formatStamp } from '../../domain/format';
import { lineKeyNumbers } from '../../domain/lineKeyNumbers';
import { readableText, unsafeNameBreak } from '../../domain/readableText';
import { modelTitle } from '../../domain/modelNames';
import { trends } from '../../messages.trends';
import { lengthWarning } from '../../messages.input';
import { line as L } from '../../messages.line';
import { lineExample } from '../../messages.sfAdmin';
import { Fold } from '../../components/Fold';
import { ProjectPicker, useFirstProject } from './ProjectPicker';
import { LoadingBlock } from '../../components/StateMessage';
import { useSettingsAnchor } from './useSettingsAnchor';
import { ActionMessage, ReadFailure } from '../StorageReadNotice';
import { storageWarning } from '../../api/storageWarning';
import { lineChangeUnconfirmed, type KeySummary } from '../../api/line';
import { LeftLineKeys } from './LeftLineKeys';
import { Webhook } from './WebhookPanel';
import { CardHelpLink, cardHelpProps } from '../help/CardHelp';
import { helpPath } from '../help/manual';

/** 단일 사진 판정용 API 키. 발급할 때 키를 한 번만 보이고, 서버의 키 목록(마지막 사용·회수 여부)에서 회수한다. */
export function LineKeysPanel() {
  const offered = useRelease().line;
  const query = useProjects();
  const [params, setParams] = useSearchParams();
  const [first, setFirst] = useState('');
  const projects = query.data ?? [];
  const listed = useFirstProject(projects, !first && !params.get('project'));
  // A refresh can reorder projects. Never redirect a form to the new first row.
  useEffect(() => {
    if (!first && listed) setFirst(listed);
  }, [first, listed]);
  const selected = params.get('project') ?? (first || listed);
  const project = projects.find((p) => p.id === selected);
  return (
    <div className="stack">
      <p className="lead">
        {offered ? `${L.keys.intro} ${lineMail}` : L.keys.introNotices}
      </p>
      {query.isPending && <LoadingBlock text={L.keys.loading} />}
      {query.isError && (
        <ReadFailure
          error={query.error}
          message={L.keys.failed}
          onRetry={() => void query.refetch()}
        />
      )}
      {query.isSuccess && (
        <>
          {projects.length === 0 && !selected && <p className="muted">{L.keys.noProjects}</p>}
          {!project && selected && (
            <p className="warn" role="alert">
              {L.keys.missing}
            </p>
          )}
          {projects.length > 0 && (
            <ProjectPicker
              label={L.keys.projectPick}
              projects={project ? projects : [{ id: '', name: L.keys.choose }, ...projects]}
              value={project?.id ?? ''}
              onChange={(id) => {
                if (id) {
                  const next = new URLSearchParams(params);
                  next.set('project', id);
                  setParams(next, { replace: true });
                }
              }}
            />
          )}
          {project && (
            <ProjectLineKeys key={project.id} projectId={project.id} projectName={project.name} />
          )}
        </>
      )}
    </div>
  );
}

function nameIssue(value: string) {
  if (unsafeNameBreak(value)) return L.keys.nameLine;
  if (value && !readableText(value)) return L.keys.nameUnreadable;
  return lengthWarning(value.trim(), 100);
}

type KeyReview = Pick<KeySummary, 'id' | 'revision'> & { name: string; monitor: boolean };
const canReview = (key: KeySummary) =>
  typeof key.revision === 'string' && /^[a-f0-9]{64}$/.test(key.revision);
function review(key: KeySummary): KeyReview {
  return {
    id: key.id,
    name: key.name ?? '',
    monitor: key.monitor ?? false,
    revision: key.revision,
  };
}
function changed(error: unknown) {
  return error instanceof ApiError && error.code === 'line_key_changed';
}

function KeyProblem({
  error,
  message,
  admin,
  project,
}: {
  error: unknown;
  message: string;
  admin: boolean;
  project: string;
}) {
  const storage = storageWarning(error);
  return (
    <>
      {message}
      {storage && (
        <>
          {' '}
          <ActionMessage problem={{ storage }} admin={admin} project={project} />
        </>
      )}
    </>
  );
}

type Target = { projectId: string; projectName: string };

/** 라인 키와 통보(웹훅, 메일). 라인 연동을 제공하지 않는 버전에서는 키를 발급하거나 설정하지 않는다. */
export function ProjectLineKeys(target: Target) {
  const offered = useRelease().line;
  const { search } = useLocation();
  return (
    <>
      <nav className="row small" aria-label={offered ? L.keys.jumps : L.keys.jumpsNotices}>
        <Link className="link" to={{ search, hash: '#line-key-title' }}>
          {L.keys.title}
        </Link>
        <Link className="link" to={{ search, hash: '#webhook-title' }}>
          {L.keys.webhook}
        </Link>
        <Link className="link" to={{ search, hash: '#alert-mail-title' }}>
          {L.keys.mail}
        </Link>
      </nav>
      {offered ? <OfferedLineKeys {...target} /> : <LeftLineKeys {...target} />}
      <Webhook {...target} />
    </>
  );
}

function OfferedLineKeys({ projectId, projectName }: Target) {
  const person = usePersonName(true);
  const team = useAccount() !== null;
  useSettingsAnchor('line-key-title', true);
  const create = useCreateInferenceKey(projectId);
  const configure = useConfigureInferenceKey(projectId);
  const [name, setName] = useState('');
  const admin = useCanAdminister();
  const [editing, setEditing] = useState<(KeyReview & { previousName: string }) | null>(null);
  const revoke = useRevokeInferenceKey(projectId);
  const [shown, setShown] = useState<{ id: string; key: string } | null>(null);
  const list = useInferenceKeys(projectId);
  useSettingsAnchor('issued-keys-title', !list.isPending);
  const [confirm, setConfirm] = useState<KeyReview | null>(null);
  const numbers = lineKeyNumbers(list.data ?? []);
  const groupId = useId();
  const opener = useRef<HTMLButtonElement | null>(null);
  const listHeading = useRef<HTMLHeadingElement>(null);
  const nameInput = useRef<HTMLTextAreaElement>(null);
  const editInput = useRef<HTMLTextAreaElement>(null);
  const active = editing && list.data?.find((k) => k.id === editing.id && !k.revoked);
  const editingId = editing?.id;
  const stale =
    active && editing && (active.revision !== editing.revision || changed(configure.error));
  const checkIssue = lineChangeUnconfirmed(create.error);
  const checkSettings = lineChangeUnconfirmed(configure.error);
  const saving = configure.isPending && !configure.isError;
  const checkRevoke = lineChangeUnconfirmed(revoke.error);
  const checkingRevoke = revoke.isPending || (checkRevoke && list.isFetching);
  const issueNotice = nameIssue(name);
  const editNotice = nameIssue(editing?.name ?? '');
  const savingDisabled =
    !!editNotice ||
    !editing?.name.trim() ||
    configure.isPending ||
    !list.isSuccess ||
    !active ||
    !canReview(active) ||
    !!stale;
  const startEditing = (key: KeySummary) => {
    setMessage(null);
    revoke.reset();
    configure.reset();
    setEditing({ ...review(key), previousName: key.name || L.keys.unnamed });
  };
  const reload = () => {
    if (active && canReview(active)) {
      startEditing(active);
      editInput.current?.focus();
    }
  };
  useEffect(() => {
    if (editingId) {
      editInput.current?.focus({ preventScroll: true });
      editInput.current?.form?.scrollIntoView({ block: 'center' });
    } else if (!confirm && opener.current) {
      const button = opener.current;
      opener.current = null;
      if (button.isConnected && !button.disabled) button.focus();
      else listHeading.current?.focus();
    }
  }, [editingId, confirm]);
  const [message, setMessage] = useState<{ id: string; name: string; text: string } | null>(null);
  const revokeProblem = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    if (revoke.isError) revokeProblem.current?.focus();
  }, [revoke.isError]);
  const [copied, setCopied] = useState<{ id: string; ok: boolean } | null>(null);
  const revokedOnServer = shown !== null && list.data?.some((k) => k.id === shown.id && k.revoked);
  const resetIssued = create.reset;
  useEffect(() => {
    if (revokedOnServer) {
      setShown(null);
      setCopied(null);
      resetIssued();
    }
  }, [revokedOnServer, resetIssued]);
  const dismiss = () => {
    create.reset();
    setShown(null);
    setCopied(null);
    nameInput.current?.focus();
  };

  const issue = () => {
    if (shown || checkIssue || !list.isSuccess || create.isPending || !name.trim() || issueNotice)
      return;
    setMessage(null);
    revoke.reset();
    setCopied(null);
    create.mutate(
      { name: name.trim(), monitor: false },
      {
        onSuccess: (k) => {
          setShown(k);
          setName('');
        },
      },
    );
  };
  const doRevoke = (key: KeyReview) =>
    revoke.mutate(key, {
      onSuccess: () => {
        setMessage({ id: key.id, name: key.name || L.keys.unnamed, text: L.keys.revoked });
        if (shown?.id === key.id) dismiss();
      },
    });
  const copy = async () => {
    if (!shown) return;
    try {
      await navigator.clipboard.writeText(shown.key);
      setCopied({ id: shown.id, ok: true });
    } catch {
      setCopied({ id: shown.id, ok: false });
    }
  };
  const revokeError = checkRevoke
    ? L.keys.revokeUnknown
    : changed(revoke.error)
      ? L.keys.notRevoked
      : revoke.error instanceof ApiError && revoke.error.code === 'not_found'
        ? L.keys.revokeNotFound
        : revoke.error instanceof ApiError
          ? revoke.error.message
          : L.keys.revokeFailed;

  return (
    <>
      <Card pad className="stack" {...cardHelpProps('lineKeys')}>
        <div className="row between">
          <h2 id="line-key-title" tabIndex={-1} className="h3">
            {L.keys.title}
          </h2>
          <CardHelpLink card="lineKeys" />
        </div>
        <p className="small">{L.keys.lead}</p>
        {!team && <p className="warn small">{L.keys.teamRequired}</p>}
        <div className="row">
          <div className="field-inline line-key-name">
            <label className="field-inline" htmlFor={groupId + '-new-key'}>
              {L.keys.name}
            </label>
            <textarea
              id={groupId + '-new-key'}
              rows={1}
              wrap={issueNotice ? 'soft' : 'off'}
              className="input admin-evidence line-key-input"
              ref={nameInput}
              value={name}
              disabled={create.isPending}
              aria-invalid={issueNotice ? true : undefined}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.nativeEvent.isComposing) e.preventDefault();
              }}
              placeholder={L.keys.namePlaceholder}
              aria-describedby={
                issueNotice
                  ? groupId + '-issue'
                  : checkIssue
                    ? groupId + '-unknown'
                    : shown
                      ? 'line-key-close-needed'
                      : list.isError
                        ? 'line-key-read-needed'
                        : name.trim()
                          ? undefined
                          : 'line-key-name-needed'
              }
              onChange={(e) => setName(e.target.value)}
            />
          </div>
          <Button
            variant={editing ? 'default' : 'primary'}
            size="sm"
            disabled={
              !!issueNotice ||
              !name.trim() ||
              create.isPending ||
              checkIssue ||
              shown !== null ||
              !list.isSuccess
            }
            onClick={issue}
          >
            {create.isPending ? L.keys.creating : L.keys.create}
          </Button>
        </div>
        {issueNotice && (
          <p className="form-error" role="alert" id={groupId + '-issue'}>
            {issueNotice}
          </p>
        )}
        {!shown &&
          (list.isError ? (
            <p id="line-key-read-needed" className="small muted">
              {L.keys.issueAfterRead}
            </p>
          ) : (
            !issueNotice &&
            !name.trim() && (
              <p id="line-key-name-needed" className="small muted">
                {L.keys.nameNeeded}
              </p>
            )
          ))}
        {create.isError && (
          <div className="row warn" role="alert" id={groupId + '-unknown'}>
            <span>
              <KeyProblem
                error={create.error}
                message={
                  checkIssue
                    ? L.keys.createUnknown
                    : create.error instanceof ApiError
                      ? create.error.message
                      : L.keys.createFailed
                }
                admin={admin}
                project={projectId}
              />
            </span>
            {checkIssue && (
              <Button
                size="sm"
                onClick={() => {
                  listHeading.current?.focus({ preventScroll: true });
                  listHeading.current?.scrollIntoView({ block: 'center' });
                }}
              >
                {L.keys.checkIssued}
              </Button>
            )}
          </div>
        )}
        {shown &&
          !revokedOnServer &&
          !(
            revoke.variables?.id === shown.id &&
            (checkingRevoke || (checkRevoke && !list.isSuccess))
          ) && (
            <div role="alert">
              <WarningBox
                tone="warn"
                title={L.keys.shownOnceTitle}
                body={team ? L.keys.shownOnceBody : L.keys.soloKey}
              >
                <div className="stack">
                  <label className="field">
                    <span>{L.keys.keyLabel}</span>
                    <input
                      className="input mono"
                      readOnly
                      value={shown.key}
                      onFocus={(e) => e.currentTarget.select()}
                    />
                  </label>
                  <p className="small muted">
                    {L.keys.idLabel} <span className="mono">{shown.id}</span>
                  </p>
                  <div className="row">
                    <Button size="sm" onClick={() => void copy()}>
                      {L.keys.copy}
                    </Button>
                    <Button size="sm" onClick={dismiss}>
                      {L.keys.dismiss}
                    </Button>
                    <span className="small" role="status">
                      {copied?.id === shown.id && (copied.ok ? L.keys.copied : L.keys.copyFailed)}
                    </span>
                  </div>
                  <p id="line-key-close-needed" className="small">
                    {L.keys.issueAfterClose}
                  </p>
                </div>
              </WarningBox>
            </div>
          )}
        <h3 className="h4">{L.keys.scopeTitle}</h3>
        <p className="small">{L.keys.scope(projectName)}</p>
      </Card>

      <Card pad className="stack" {...cardHelpProps('lineKeys')}>
        <div className="row between">
          <h2 id="issued-keys-title" className="h3" ref={listHeading} tabIndex={-1}>
            {L.keys.issuedTitle}
          </h2>
          {list.isSuccess && (
            <Button
              size="sm"
              disabled={
                list.isFetching || create.isPending || configure.isPending || revoke.isPending
              }
              onClick={() => {
                setMessage(null);
                revoke.reset();
                void list.refetch();
              }}
            >
              {L.keys.reload}
            </Button>
          )}
        </div>
        <p className="small muted">{L.keys.issuedNote}</p>
        {checkIssue && create.variables && (
          <div className="row">
            <span id={groupId + '-review-issued'} className="small">
              {L.keys.reviewIssued(create.variables.name)}
            </span>
            <Button
              size="sm"
              aria-describedby={groupId + '-review-issued'}
              disabled={
                !list.isSuccess || list.isFetching || revoke.isPending || configure.isPending
              }
              onClick={dismiss}
            >
              {L.keys.issuedChecked}
            </Button>
          </div>
        )}
        {(message || revoke.isPending) && (
          <p className="small" role="status">
            {message && (
              <>
                <span>{L.keys.target(projectName, message.name, message.id)}</span>{' '}
                <span>{message.text}</span>
              </>
            )}
            {revoke.isPending && L.keys.revoking}
          </p>
        )}
        {revoke.isError && (
          <p role="alert" tabIndex={-1} ref={revokeProblem}>
            {revoke.variables && (
              <span>
                {L.keys.target(
                  projectName,
                  revoke.variables.name || L.keys.unnamed,
                  revoke.variables.id,
                )}{' '}
              </span>
            )}
            <KeyProblem
              error={revoke.error}
              message={revokeError}
              admin={admin}
              project={projectId}
            />
          </p>
        )}
        {list.isPending && <p role="status">{L.keys.listLoading}</p>}
        {list.isError && (
          <ReadFailure
            standalone
            error={list.error}
            projectId={projectId}
            message={L.keys.listFailed}
            onRetry={() => void list.refetch()}
          />
        )}
        {list.isSuccess && list.data.some((k) => !k.revoked && !canReview(k)) && (
          <p role="alert">{L.keys.versionMissing}</p>
        )}
        {list.isSuccess && list.data.length === 0 && <p className="muted">{L.keys.issuedNone}</p>}
        {list.isSuccess && list.data.length > 0 && (
          <table className="data-table line-keys">
            <thead>
              <tr>
                <th scope="col">{L.keys.name}</th>
                <th scope="col">{L.keys.colCreated}</th>
                <th scope="col">{L.keys.colLastUsed}</th>
                <th scope="col">{L.keys.colCount}</th>
                <th scope="col">{L.keys.colState}</th>
                <th scope="col" />
              </tr>
            </thead>
            <tbody>
              {list.data.map((k) => (
                <tr key={k.id} data-revoked={k.revoked}>
                  <th scope="row" className="line-key-label">
                    <div id={groupId + k.id}>
                      <bdi>{k.name || L.keys.unnamed}</bdi>
                      <div className="small muted">
                        {L.keys.idLabel} <span className="mono">{numbers(k.id)}</span>
                      </div>
                    </div>
                    {numbers(k.id) !== k.id && (
                      <details>
                        <summary className="link small">{L.keys.fullId}</summary>
                        <span className="mono">{k.id}</span>
                      </details>
                    )}
                  </th>
                  <td>
                    {formatStamp(k.createdAt) ?? L.keys.unknown}
                    {k.createdBy && <span className="small muted"> · {person(k.createdBy)}</span>}
                  </td>
                  <td>{formatStamp(k.lastUsedAt) ?? L.keys.neverUsed}</td>
                  <td>{L.keys.useCount(k.useCount)}</td>
                  <td>
                    {k.revoked ? (
                      L.keys.stateRevoked
                    ) : checkingRevoke && revoke.variables?.id === k.id ? (
                      L.keys.revoking
                    ) : (
                      <>
                        <span>{team ? L.keys.stateActive : L.keys.teamOnly}</span>
                        <div className="muted small">
                          {k.monitor ? L.keys.monitored : L.keys.unmonitored}
                        </div>
                      </>
                    )}
                  </td>
                  <td>
                    <div className="row">
                      {!k.revoked && (
                        <Button
                          size="sm"
                          aria-describedby={groupId + k.id}
                          disabled={editing !== null || checkingRevoke || !canReview(k)}
                          aria-disabled={configure.isPending || undefined}
                          onClick={(e) => {
                            if (configure.isPending) return;
                            opener.current = e.currentTarget;
                            startEditing(k);
                          }}
                        >
                          {L.keys.settings}
                        </Button>
                      )}
                      <Button
                        size="sm"
                        variant="danger"
                        aria-describedby={groupId + k.id}
                        disabled={
                          k.revoked || checkingRevoke || editing !== null || saving || !canReview(k)
                        }
                        onClick={(e) => {
                          opener.current = e.currentTarget;
                          setMessage(null);
                          revoke.reset();
                          setConfirm(review(k));
                        }}
                      >
                        {L.keys.revoke}
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {editing && (
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault();
              if (savingDisabled) return;
              configure.mutate(
                {
                  id: editing.id,
                  revision: editing.revision,
                  settings: { name: editing.name.trim(), monitor: editing.monitor },
                },
                {
                  onSuccess: () => {
                    setEditing(null);
                    setMessage({
                      id: editing.id,
                      name: editing.name.trim(),
                      text: L.keys.settingsSaved,
                    });
                  },
                },
              );
            }}
          >
            <p className="small" id={groupId + '-target'}>
              {L.keys.target(projectName, editing.previousName, editing.id)}
            </p>
            {list.isSuccess && !active && <p role="alert">{L.keys.revokedElsewhere}</p>}
            {list.isSuccess && active && (stale || checkSettings) && !saving && (
              <div className="stack warn" role="alert">
                {checkSettings ? (
                  <span>
                    <KeyProblem
                      error={configure.error}
                      message={L.keys.settingsUnknown}
                      admin={admin}
                      project={projectId}
                    />
                  </span>
                ) : (
                  <b>{L.keys.changed}</b>
                )}
                <p className="small">
                  {L.keys.reviewed(active.name || L.keys.unnamed, active.monitor ?? false)}
                </p>
                <div className="row">
                  <Button
                    type="button"
                    size="sm"
                    onClick={reload}
                    disabled={!canReview(active) || list.isFetching}
                    aria-describedby={groupId + '-load'}
                  >
                    {L.keys.loadCurrent}
                  </Button>
                  <span id={groupId + '-load'} className="small muted">
                    {L.keys.replaceDraft}
                  </span>
                </div>
              </div>
            )}
            <div className="field">
              <label htmlFor={groupId + '-edit-key'}>{L.keys.rename}</label>
              <textarea
                id={groupId + '-edit-key'}
                ref={editInput}
                rows={1}
                wrap={editNotice ? 'soft' : 'off'}
                aria-invalid={editNotice ? true : undefined}
                aria-describedby={
                  editNotice ? groupId + '-edit ' + groupId + '-target' : groupId + '-target'
                }
                disabled={configure.isPending}
                className="input admin-evidence line-key-input"
                onKeyDown={(e) => {
                  if (e.key !== 'Enter' || e.nativeEvent.isComposing) return;
                  e.preventDefault();
                  if (!e.shiftKey) e.currentTarget.form?.requestSubmit();
                }}
                value={editing.name}
                onChange={(e) => setEditing({ ...editing, name: e.target.value })}
              />
            </div>
            {editNotice && (
              <p className="form-error" role="alert" id={groupId + '-edit'}>
                {editNotice}
              </p>
            )}
            <label className="row">
              <input
                type="checkbox"
                disabled={configure.isPending}
                aria-describedby={groupId + '-monitor'}
                checked={editing.monitor}
                onChange={(e) => setEditing({ ...editing, monitor: e.target.checked })}
              />
              {L.keys.monitor}
            </label>
            <p id={groupId + '-monitor'} className={team ? 'small muted' : 'small warn'}>
              {team ? L.keys.monitorHint : L.keys.soloMonitor}
            </p>
            <div className="row">
              <Button type="submit" variant="primary" disabled={savingDisabled}>
                {L.keys.saveSettings}
              </Button>
              <Button type="button" disabled={configure.isPending} onClick={() => setEditing(null)}>
                {L.keys.cancelSettings}
              </Button>
            </div>
            {configure.error &&
              !changed(configure.error) &&
              !(checkSettings && list.isSuccess && active) && (
                <p role="alert">
                  <KeyProblem
                    error={configure.error}
                    message={
                      checkSettings
                        ? L.keys.settingsUnknown
                        : configure.error instanceof ApiError
                          ? configure.error.message
                          : L.keys.settingsFailed
                    }
                    admin={admin}
                    project={projectId}
                  />
                </p>
              )}
          </form>
        )}
        <p className="small muted">{L.keys.scopeColumn}</p>
      </Card>

      {shown || (list.isSuccess && list.data.some((k) => !k.revoked)) ? (
        <Examples projectId={projectId} />
      ) : (
        list.isSuccess && <p className="small muted">{L.keys.examplesAfterIssue}</p>
      )}

      <ConfirmDialog
        {...cardHelpProps('lineKeys')}
        open={confirm !== null}
        onOpenChange={(o) => !o && setConfirm(null)}
        title={L.keys.revokeTitle}
        body={
          confirm
            ? L.keys.target(projectName, confirm.name || L.keys.unnamed, confirm.id) +
              ' · ' +
              (confirm.monitor ? L.keys.monitored : L.keys.unmonitored) +
              '. ' +
              L.keys.revokeBody
            : L.keys.revokeBody
        }
        keepLabel={L.keys.revokeKeep}
        confirmLabel={L.keys.revokeYes}
        onConfirm={() => confirm && doRevoke(confirm)}
      />
    </>
  );
}

function Examples({ projectId }: { projectId: string }) {
  const id = useId();
  const example = useRef<HTMLPreElement>(null);
  const [expanded, setExpanded] = useState(false);
  function selectCode() {
    const block = example.current;
    const selection = window.getSelection();
    if (!block || !selection) return;
    block.focus({ preventScroll: true });
    selection.selectAllChildren(block);
  }
  const team = useAccount() !== null;
  const server =
    team && typeof window !== 'undefined' && window.location.protocol === 'https:'
      ? window.location.origin
      : '';
  const query = useModels(projectId);
  const models = query.isSuccess ? query.data : undefined;
  const current = models?.items.find((i) => i.id === models.activeModelId);
  const unavailable = query.isError || (!!models?.activeModelId && !current);
  return (
    <Card pad className="stack" {...cardHelpProps('lineKeys')}>
      <h2 className="h3">{L.keys.examplesTitle}</h2>
      {query.isPending ? (
        <p role="status" className="small muted">
          {L.keys.modelLoading}
        </p>
      ) : unavailable ? (
        <ReadFailure
          standalone
          error={query.error}
          projectId={projectId}
          message={L.keys.modelFailed}
          onRetry={() => void query.refetch()}
        />
      ) : current ? (
        <p className="small">{L.keys.modelNote(modelTitle(current))}</p>
      ) : (
        <div className="row">
          <p className="small warn">
            {models?.items.length ? L.keys.modelUndesignated : L.keys.modelNone}
          </p>
          <Link className="link small" to={`/p/${projectId}/operate`}>
            {trends.back}
          </Link>
        </div>
      )}
      <Fold summary={lineExample.fold}>
        <div className="stack">
          {!server && <p className="warn small">{L.keys.exampleAddress}</p>}
          <div className="small">
            <p>{L.keys.examplesLead}</p>
            <ul>
              <li>{L.keys.requestId}</li>
              <li>{L.keys.partId}</li>
            </ul>
          </div>
          <p className="small">
            {L.keys.failClosed}{' '}
            <a
              className="link"
              href={helpPath('administrator', '라인-판정-재전송')}
              target="_blank"
              rel="noopener noreferrer"
            >
              {L.keys.retryGuide}
            </a>
          </p>
          <div className="row">
            <Button
              size="sm"
              aria-expanded={expanded}
              aria-controls={id}
              onClick={() => setExpanded(!expanded)}
            >
              {expanded ? L.keys.fold : L.keys.expand}
            </Button>
            <Button size="sm" aria-controls={id} onClick={selectCode}>
              {L.keys.select}
            </Button>
          </div>
          <pre
            id={id}
            ref={example}
            className="code-block line-example"
            data-expanded={expanded}
            tabIndex={0}
            aria-label={L.keys.examplesTitle}
          >
            {L.examples.python(server, projectId, current?.id || 'operating')}
          </pre>
          <p className="small">{L.keys.connectionAdvice}</p>
          <p className="small muted">{L.keys.limits}</p>
        </div>
      </Fold>
    </Card>
  );
}
