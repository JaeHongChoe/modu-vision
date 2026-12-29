import { useEffect, useState } from 'react';
import { useBackupAction, useBackupControls, useBackups } from '../../api/setupHooks';
import type { BackupControls } from '../../api/setup';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { FormError } from '../../components/FormError';
import { formatEventTime, formatGiB } from '../../domain/format';
import { ApiError } from '../../api';
import { backups as B } from '../../messages.adminSetup';
import { care as C, drill as D, keep as K, startBackup as S } from '../../messages.serverCare';
import { afterConflict, editSetting, type SettingDraft } from './settingDraft';
import { CareForm, wholeNumber } from './CareForm';

/**
 * 백업 카드 아래의 작업: 지금 백업, 보관 개수, 복원 점검.
 * 백업하는 동안 서버 연결이 끊어지므로, 시작했다는 안내는 읽기 실패와 관계없이 남긴다.
 */
export function BackupActions() {
  const backups = useBackups();
  // 시작하기 직전의 최신 기록. 이 기록보다 새 기록이 끝나면 결과를 알린다.
  const [waiting, setWaiting] = useState<{
    before: string | null;
    failure: string | null;
  } | null>(null);
  const [outcome, setOutcome] = useState<'succeeded' | 'failed' | null>(null);
  const controls = useBackupControls(waiting !== null);
  const newest = backups.data?.history?.[0];
  const { refetch } = backups;
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(() => void refetch(), 3000);
    return () => clearInterval(timer);
  }, [waiting, refetch]);
  const ended =
    waiting &&
    backups.isSuccess &&
    newest &&
    newest.result !== 'unconfirmed' &&
    (newest.startedAt ?? null) !== waiting.before
      ? newest.result
      : null;
  // 디스크 부족처럼 백업 기록을 남기기 전에 멈춘 시작도 끝난 것으로 본다.
  const refused =
    waiting &&
    backups.isSuccess &&
    !backups.data.running &&
    (backups.data.scheduledFailureAt ?? null) !== waiting.failure &&
    backups.data.scheduledFailureAt
      ? 'failed'
      : null;
  const result = ended ?? refused;
  useEffect(() => {
    if (!result) return;
    setOutcome(result === 'succeeded' ? 'succeeded' : 'failed');
    setWaiting(null);
  }, [result]);
  const data = controls.data;
  if (!data || data.start.blockedBy === 'no_team') return null;
  return (
    <>
      {waiting && (
        <p role="status" className="prelabel-note">
          {S.started}
        </p>
      )}
      {!waiting && outcome && (
        <p role="status" className={`prelabel-note ${outcome === 'failed' ? 'warn' : ''}`}>
          {S.done[outcome]}
        </p>
      )}
      {!waiting && (
        <StartCard
          start={data.start}
          onStarted={() => {
            setOutcome(null);
            setWaiting({
              before: newest?.startedAt ?? null,
              failure: backups.data?.scheduledFailureAt ?? null,
            });
          }}
        />
      )}
      <KeepCard
        setting={data.keep}
        files={backups.isSuccess ? backups.data.files?.count : undefined}
        bytes={data.start.expectedBytes ?? null}
        upgrades={backups.data?.upgradeKeep}
      />
      <DrillCard drill={data.drill ?? null} />
    </>
  );
}

export function StartCard({
  start,
  onStarted,
}: {
  start: BackupControls['start'];
  onStarted: () => void;
}) {
  const action = useBackupAction();
  const [accepted, setAccepted] = useState(false);
  const work = start.runningWork;
  const total = (work.training ?? 0) + (work.inspections ?? 0) + (work.other ?? 0);
  const interrupts = Boolean(work.training || work.other);
  return (
    <Card pad className="stack" aria-labelledby="backup-start-title">
      <h3 id="backup-start-title" className="h4">
        {S.title}
      </h3>
      <p className="small muted">{S.lead}</p>
      {start.blockedBy ? (
        <p className="prelabel-note warn">{S.blocked[start.blockedBy]}</p>
      ) : (
        <CareForm
          label={S.title}
          submit={S.submit}
          danger
          busy={action.isPending}
          disabled={interrupts && !accepted}
          error={action.error}
          onSubmit={(password) =>
            action.mutate({ kind: 'start', password, accept: accepted }, { onSuccess: onStarted })
          }
        >
          <p className="small">
            {S.effect(
              start.expectedSeconds == null ? null : B.seconds(start.expectedSeconds),
              start.expectedBytes == null ? null : formatGiB(start.expectedBytes),
            )}
          </p>
          <p className="small">{S.line}</p>
          {total > 0 && <p className="small">{S.work(work)}</p>}
          {interrupts && (
            <label className="check">
              <input
                type="checkbox"
                checked={accepted}
                onChange={(event) => setAccepted(event.target.checked)}
              />
              <span>{S.accept(work)}</span>
            </label>
          )}
        </CareForm>
      )}
    </Card>
  );
}

export function KeepCard({
  setting,
  bytes,
  upgrades,
  files,
}: {
  files?: number | undefined;
  setting: BackupControls['keep'];
  bytes: number | null;
  upgrades?: number;
}) {
  const [draft, setDraft] = useState<SettingDraft>(null);
  const action = useBackupAction((current) => setDraft((d) => afterConflict(d, current)));
  const seen = { value: setting.count ?? null, source: setting.source };
  const shown = draft?.text ?? (setting.count == null ? '' : String(setting.count));
  const count = wholeNumber(shown, 1, 9999);
  const changed = count !== null && (count !== setting.count || setting.source === 'environment');
  return (
    <Card pad className="stack" aria-labelledby="backup-keep-title">
      <h3 id="backup-keep-title" className="h4">
        {K.title}
      </h3>
      <p className="small muted">{K.lead(upgrades)}</p>
      {setting.count != null && (
        <p>
          <strong>{K.current(setting.count)}</strong>{' '}
          <span className="small muted">
            {setting.source === 'saved'
              ? K.saved(C.by(setting.savedBy, formatEventTime(setting.savedAt)))
              : K.environment}
          </span>
        </p>
      )}
      <p className="small muted">{K.precedence(setting.environmentCount)}</p>
      {setting.error && setting.count == null && (
        <p role="alert" className="prelabel-note warn">
          {K.broken} {setting.error}
        </p>
      )}
      {setting.changeable ? (
        <CareForm
          label={K.title}
          submit={K.submit}
          busy={action.isPending}
          disabled={!changed}
          error={action.error}
          extra={
            setting.source === 'saved'
              ? {
                  label: K.clear,
                  disabled: setting.environmentCount == null,
                  onSubmit: (password) =>
                    action.mutate(
                      { kind: 'keep', password, seen, count: null },
                      { onSuccess: () => setDraft(null) },
                    ),
                }
              : undefined
          }
          onSubmit={(password) =>
            action.mutate(
              { kind: 'keep', password, seen: draft?.seen ?? seen, count },
              { onSuccess: () => setDraft(null) },
            )
          }
        >
          <div className="field">
            <label htmlFor="backup-keep-count">{K.label}</label>
            <input
              id="backup-keep-count"
              disabled={action.isPending}
              className="input care-number"
              inputMode="numeric"
              autoComplete="off"
              value={shown}
              aria-invalid={count === null}
              onChange={(event) => {
                action.reset();
                setDraft(editSetting(draft, event.target.value, seen));
              }}
            />
          </div>
          {count === null && <FormError>{K.invalid}</FormError>}
          {count !== null && bytes !== null && (
            <p className="small muted">{K.size(count, formatGiB(bytes * count))}</p>
          )}
          {count !== null && setting.count != null && count < setting.count && (
            <p className="prelabel-note warn">{K.fewer(files, count)}</p>
          )}
          {action.isSuccess && (
            <p className="small form-ok" role="status">
              {K.done}
            </p>
          )}
        </CareForm>
      ) : (
        <p className="small muted">{K.locked}</p>
      )}
    </Card>
  );
}

export function DrillCard({ drill }: { drill: BackupControls['drill'] | null }) {
  const action = useBackupAction();
  const running = drill?.state === 'running';
  const note = drill && D.note[drill.state];
  return (
    <Card pad className="stack backup-facts" aria-labelledby="backup-drill-title">
      <h3 id="backup-drill-title" className="h4">
        {D.title}
      </h3>
      <p className="small muted">{D.lead}</p>
      <p className="small muted">{D.scope}</p>
      {!drill && <p className="small">{D.none}</p>}
      {drill && (
        <table className="data-table">
          <tbody>
            <tr>
              <th scope="row">{D.last}</th>
              <td>
                <strong>{D.state[drill.state]}</strong>{' '}
                <span className="small muted">
                  {C.by(drill.by, formatEventTime(drill.finishedAt ?? drill.startedAt))}
                </span>
              </td>
            </tr>
            <tr>
              <th scope="row">{D.archive}</th>
              <td>
                {formatEventTime(drill.backupAt) ?? ''}{' '}
                <bdi className="mono small">{drill.archive}</bdi>
              </td>
            </tr>
            {drill.photos != null && (
              <tr>
                <th scope="row">{D.result}</th>
                <td>{D.counts(drill)}</td>
              </tr>
            )}
            {drill.durationSeconds != null && (
              <tr>
                <th scope="row">{D.took}</th>
                <td>{B.seconds(drill.durationSeconds)}</td>
              </tr>
            )}
            {drill.error && (
              <tr>
                <th scope="row">{D.reason}</th>
                <td>{drill.error}</td>
              </tr>
            )}
          </tbody>
        </table>
      )}
      {note && (
        <p role={drill.state === 'failed' ? 'alert' : undefined} className="prelabel-note warn">
          {note}
        </p>
      )}
      {drill && drill.latest === false && <p className="prelabel-note warn">{D.notLatest}</p>}
      {drill?.leftover && <p className="prelabel-note warn">{D.leftover}</p>}
      {running ? (
        <div className="row">
          <span role="status">{D.running}</span>
          <Button
            size="sm"
            disabled={action.isPending}
            onClick={() => action.mutate({ kind: 'cancelDrill' })}
          >
            {D.cancel}
          </Button>
          {action.error && (
            <FormError>
              {action.error instanceof ApiError ? action.error.message : C.failed}
            </FormError>
          )}
        </div>
      ) : (
        <CareForm
          label={D.title}
          submit={D.submit}
          busy={action.isPending}
          error={action.error}
          onSubmit={(password) => action.mutate({ kind: 'drill', password })}
        />
      )}
    </Card>
  );
}
