import { usePersonName } from '../TeamSession';
import { useState } from 'react';
import {
  ApiError,
  useCreateInferenceKey,
  useInferenceKeys,
  useModels,
  useProject,
  useRevokeInferenceKey,
} from '../../api';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { ConfirmDialog } from '../../components/Dialogs';
import { WarningBox } from '../../components/Warning';
import { formatStamp } from '../../domain/format';
import { modelName } from '../../domain/modelNames';
import { line as L } from '../../messages.line';
import { ProjectPicker, useProjectPick } from './ProjectPicker';
import { Webhook } from './WebhookPanel';

/** 단일 사진 판정용 API 키. 발급할 때 키를 한 번만 보이고, 서버의 키 목록(마지막 사용·회수 여부)에서 회수한다. */
export function LineKeysPanel() {
  const { projects, loaded, projectId, setProjectId } = useProjectPick();
  return (
    <div className="stack">
      <p className="lead">{L.keys.lead}</p>
      {loaded && projects.length === 0 && <p className="muted">{L.keys.noProjects}</p>}
      {projects.length > 0 && (
        <ProjectPicker
          label={L.keys.projectPick}
          projects={projects}
          value={projectId}
          onChange={setProjectId}
        />
      )}
      {projectId && (
        <Keys
          key={projectId}
          projectId={projectId}
          projectName={projects.find((p) => p.id === projectId)?.name ?? ''}
        />
      )}
    </div>
  );
}

function Keys({ projectId, projectName }: { projectId: string; projectName: string }) {
  const person = usePersonName();
  const create = useCreateInferenceKey(projectId);
  const revoke = useRevokeInferenceKey(projectId);
  const [shown, setShown] = useState<{ id: string; key: string } | null>(null);
  const list = useInferenceKeys(projectId);
  const [confirm, setConfirm] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [copied, setCopied] = useState<'copied' | 'failed' | null>(null);

  const issue = () => {
    setMessage(null);
    setCopied(null);
    create.mutate(undefined, {
      onSuccess: (k) => setShown(k),
    });
  };
  const doRevoke = (id: string) =>
    revoke.mutate(id, {
      onSuccess: () => {
        setMessage(L.keys.revoked);
        if (shown?.id === id) setShown(null);
      },
    });
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(shown?.key ?? '');
      setCopied('copied');
    } catch {
      setCopied('failed');
    }
  };
  const err = create.error ?? revoke.error;
  const revokeError =
    revoke.error instanceof ApiError && revoke.error.code === 'not_found'
      ? L.keys.revokeNotFound
      : revoke.error instanceof ApiError
        ? revoke.error.message
        : L.keys.revokeFailed;

  return (
    <>
      <Card pad className="stack">
        <div className="row between">
          <h2 className="h3">{L.keys.title}</h2>
          <Button variant="primary" size="sm" disabled={create.isPending} onClick={issue}>
            {create.isPending ? L.keys.creating : L.keys.create}
          </Button>
        </div>
        {create.isError && (
          <p role="alert">
            {create.error instanceof ApiError ? create.error.message : L.keys.createFailed}
          </p>
        )}
        {shown && (
          <div role="alert">
            <WarningBox tone="warn" title={L.keys.shownOnceTitle} body={L.keys.shownOnceBody}>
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
                  <Button
                    size="sm"
                    onClick={() => {
                      setShown(null);
                      setCopied(null);
                    }}
                  >
                    {L.keys.dismiss}
                  </Button>
                  <span className="small" role="status">
                    {copied === 'copied'
                      ? L.keys.copied
                      : copied === 'failed'
                        ? L.keys.copyFailed
                        : ''}
                  </span>
                </div>
              </div>
            </WarningBox>
          </div>
        )}
        <h3 className="h4">{L.keys.scopeTitle}</h3>
        <p className="small">{L.keys.scope(projectName)}</p>
      </Card>

      <Card pad className="stack">
        <h2 className="h3">{L.keys.issuedTitle}</h2>
        <p className="small muted">{L.keys.issuedNote}</p>
        {list.isPending && <p role="status">{L.keys.listLoading}</p>}
        {list.isError && <p role="alert">{L.keys.listFailed}</p>}
        {list.data && list.data.length === 0 && <p className="muted">{L.keys.issuedNone}</p>}
        {list.data && list.data.length > 0 && (
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">{L.keys.idLabel}</th>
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
                  <th scope="row" className="mono">
                    {k.id}
                  </th>
                  <td>
                    {formatStamp(k.createdAt) ?? L.keys.unknown}
                    {k.createdBy && <span className="small muted"> · {person(k.createdBy)}</span>}
                  </td>
                  <td>{formatStamp(k.lastUsedAt) ?? L.keys.neverUsed}</td>
                  <td>{L.keys.useCount(k.useCount)}</td>
                  <td>{k.revoked ? L.keys.stateRevoked : L.keys.stateActive}</td>
                  <td>
                    <Button
                      size="sm"
                      variant="danger"
                      disabled={k.revoked || revoke.isPending}
                      onClick={() => setConfirm(k.id)}
                    >
                      {L.keys.revoke}
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <p className="small muted">{L.keys.scopeColumn}</p>
        <p className="small" role="status">
          {message}
        </p>
        {err && revoke.isError && <p role="alert">{revokeError}</p>}
      </Card>

      {shown || list.data?.some((k) => !k.revoked) ? (
        <Examples projectId={projectId} />
      ) : (
        <p className="small muted">{L.keys.examplesAfterIssue}</p>
      )}

      <Webhook projectId={projectId} />

      <ConfirmDialog
        open={confirm !== null}
        onOpenChange={(o) => !o && setConfirm(null)}
        title={L.keys.revokeTitle}
        body={L.keys.revokeBody}
        keepLabel={L.keys.revokeKeep}
        confirmLabel={L.keys.revokeYes}
        onConfirm={() => confirm && doRevoke(confirm)}
      />
    </>
  );
}

function Examples({ projectId }: { projectId: string }) {
  const server = typeof window === 'undefined' ? 'https://서버' : window.location.origin;
  const project = useProject(projectId).data;
  const models = useModels(projectId).data;
  const model = models?.activeModelId ?? project?.latestModelId ?? models?.items[0]?.id ?? '';
  const used = models?.items.find((i) => i.id === model);
  const label = used?.displayName
    ? used.displayName
    : used
      ? `${modelName(used.model).primary} · ${formatStamp(new Date(used.createdAt * 1000).toISOString())}`
      : model;
  return (
    <Card pad className="stack">
      <h2 className="h3">{L.keys.examplesTitle}</h2>
      <p className="small">{L.keys.examplesLead}</p>
      <pre className="code-block" tabIndex={0} aria-label={L.keys.examplesTitle}>
        {L.examples.python(server, projectId, model)}
      </pre>
      <p className="small muted">{model ? L.keys.modelNote(label) : L.keys.modelNone}</p>
      <p className="small">{L.keys.failClosed}</p>
      <p className="small muted">{L.keys.limits}</p>
    </Card>
  );
}
