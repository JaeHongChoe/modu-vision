import { useEffect, useId, useRef, useState } from 'react';
import { ApiError, useCanAdminister, useInferenceKeys, useRevokeInferenceKey } from '../../api';
import { lineChangeUnconfirmed, type KeySummary } from '../../api/line';
import { storageWarning } from '../../api/storageWarning';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { ConfirmDialog } from '../../components/Dialogs';
import { LineNote } from '../../components/ReleaseNote';
import { formatStamp } from '../../domain/format';
import { line as L } from '../../messages.line';
import { cardHelpProps, CardHelpLink } from '../help/CardHelp';
import { ActionMessage, ReadFailure } from '../StorageReadNotice';
import { usePersonName } from '../TeamSession';
import { useSettingsAnchor } from './useSettingsAnchor';

const canRevoke = (key: KeySummary) =>
  typeof key.revision === 'string' && /^[a-f0-9]{64}$/.test(key.revision);

/** 라인 연동을 제공하지 않는 버전의 라인 키 카드: 문장 하나. 이전 버전의 키가 남아 있으면 목록과 회수만 더 보인다. */
export function LeftLineKeys({
  projectId,
  projectName,
}: {
  projectId: string;
  projectName: string;
}) {
  const person = usePersonName(true);
  const admin = useCanAdminister();
  const list = useInferenceKeys(projectId);
  const revoke = useRevokeInferenceKey(projectId);
  const [confirm, setConfirm] = useState<KeySummary | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const problem = useRef<HTMLDivElement>(null);
  const id = useId();
  useSettingsAnchor('line-key-title', !list.isPending);
  useEffect(() => {
    if (revoke.isError) problem.current?.focus();
  }, [revoke.isError]);
  const keys = list.data ?? [];
  const named = (key: Pick<KeySummary, 'id' | 'name'>) =>
    L.keys.target(projectName, key.name || L.keys.unnamed, key.id);
  const unknown = lineChangeUnconfirmed(revoke.error);
  const why = unknown
    ? L.keys.revokeUnknown
    : revoke.error instanceof ApiError
      ? revoke.error.code === 'line_key_changed'
        ? L.keys.leftNotRevoked
        : revoke.error.code === 'not_found'
          ? L.keys.revokeNotFound
          : revoke.error.message
      : L.keys.revokeFailed;
  const storage = storageWarning(revoke.error);
  return (
    <Card pad className="stack" {...cardHelpProps('lineKeys')}>
      <div className="row between">
        <h2 id="line-key-title" tabIndex={-1} className="h3" ref={heading}>
          {L.keys.title}
        </h2>
        <CardHelpLink card="lineKeys" />
      </div>
      <LineNote />
      {list.isError && (
        <ReadFailure
          standalone
          error={list.error}
          projectId={projectId}
          message={L.keys.listFailed}
          onRetry={() => void list.refetch()}
        />
      )}
      {(done || revoke.isPending) && (
        <p className="small" role="status">
          {revoke.isPending ? L.keys.revoking : `${done} ${L.keys.revoked}`}
        </p>
      )}
      {revoke.isError && (
        <div role="alert" tabIndex={-1} ref={problem}>
          {revoke.variables && <span>{named(revoke.variables)} </span>}
          {why}{' '}
          {storage && <ActionMessage problem={{ storage }} admin={admin} project={projectId} />}
        </div>
      )}
      {list.isSuccess && keys.length > 0 && (
        <table className="data-table line-keys" aria-label={L.keys.issuedTitle}>
          <thead>
            <tr>
              <th scope="col">{L.keys.name}</th>
              <th scope="col">{L.keys.colCreated}</th>
              <th scope="col">{L.keys.colLastUsed}</th>
              <th scope="col">{L.keys.colState}</th>
              <th scope="col" />
            </tr>
          </thead>
          <tbody>
            {keys.map((key) => (
              <tr key={key.id} data-revoked={key.revoked}>
                <th scope="row" className="line-key-label">
                  <div id={id + key.id}>
                    <bdi>{key.name || L.keys.unnamed}</bdi>
                    <div className="small muted">
                      {L.keys.idLabel} <span className="mono">{key.id}</span>
                    </div>
                  </div>
                </th>
                <td>
                  {formatStamp(key.createdAt) ?? L.keys.unknown}
                  {key.createdBy && <span className="small muted"> · {person(key.createdBy)}</span>}
                </td>
                <td>{formatStamp(key.lastUsedAt) ?? L.keys.neverUsed}</td>
                <td>{key.revoked ? L.keys.stateRevoked : L.keys.stateLeft}</td>
                <td>
                  {!key.revoked && (
                    <Button
                      size="sm"
                      variant="danger"
                      aria-describedby={id + key.id}
                      disabled={revoke.isPending || list.isFetching || !canRevoke(key)}
                      onClick={() => {
                        setDone(null);
                        revoke.reset();
                        setConfirm(key);
                      }}
                    >
                      {L.keys.revoke}
                    </Button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <ConfirmDialog
        {...cardHelpProps('lineKeys')}
        open={confirm !== null}
        onOpenChange={(open) => !open && setConfirm(null)}
        title={L.keys.revokeTitle}
        body={confirm ? `${named(confirm)}. ${L.keys.revokeLeft}` : L.keys.revokeLeft}
        keepLabel={L.keys.revokeKeep}
        confirmLabel={L.keys.revokeYes}
        onConfirm={() => {
          if (!confirm) return;
          const key = confirm;
          revoke.mutate(
            { id: key.id, revision: key.revision, name: key.name },
            {
              onSuccess: () => {
                setDone(named(key));
                heading.current?.focus();
              },
            },
          );
        }}
      />
    </Card>
  );
}
