import { Link } from 'react-router-dom';
import { ApiError } from '../../api';
import type { BackupOverview } from '../../api/setup';
import { Card } from '../../components/Card';
import { useSettingsAnchor } from './useSettingsAnchor';
import { restoreFacts } from './restoreFacts';
import { RestoredAccess } from './RestoredAccess';
import { LoadingBlock } from '../../components/StateMessage';
import { ReadFailure } from '../StorageReadNotice';
import { CardHelpLink, cardHelpProps } from '../help/CardHelp';
import { formatEventTime, formatGiB } from '../../domain/format';
import { backups as M } from '../../messages.adminSetup';
import { siteZoneNote } from '../../messages.sitetime';
import { schedule as S } from '../../messages.serverCare';
import { BackupActions } from './BackupActions';
import { Command } from './CareForm';
import { useBackupControls, useBackups } from '../../api/setupHooks';
import { Fold } from '../../components/Fold';

/** 이전 형식의 기록에 경로가 섞여 있어도 관리자에게 파일 이름만 표시한다. */
function ArchiveName({ archive }: { archive: string }) {
  const name = archive.split(/[\\/]/).pop();
  if (!name || name === '.' || name === '..') return null;
  return (
    <details className="backup-file">
      <summary>{M.archive}</summary>
      <bdi className="mono">{name}</bdi>
    </details>
  );
}

/** 사람이 서버에서 찾아야 하는 백업 파일. 이름은 데이터 폴더 아래의 위치로 적는다. */
function BackupList({
  files = [],
  lead,
}: {
  files?: NonNullable<BackupOverview['files']>['damaged'];
  lead: (count: number) => string;
}) {
  if (files.length === 0) return null;
  return (
    <div role="status" className="prelabel-note warn stack-sm">
      <p>{lead(files.length)}</p>
      <ul className="care-findings small">
        {files.map((file) => (
          <li key={file.folder + file.name}>
            <bdi className="mono small">{`${file.folder}/${file.name}`}</bdi> ·{' '}
            {formatGiB(file.bytes)}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** 저장 공간 화면의 백업: 마지막 성공, 예약과 다음 실행, 최근 수동·예약·업그레이드 전 백업 기록. */
export function BackupCard() {
  const backups = useBackups();
  const b = backups.isSuccess ? backups.data : null;
  const receipt = b?.lastRestore;
  const facts = receipt && restoreFacts(receipt);
  const history = b?.history ?? [];
  const commands = useBackupControls(false).data?.scheduleCommands ?? [];
  useSettingsAnchor('backup-title', !backups.isPending, 'nearest');
  return (
    <section aria-labelledby="backup-title" className="stack" {...cardHelpProps('backup')}>
      <div className="row between">
        <h2 id="backup-title" className="h3" tabIndex={-1}>
          {M.title}
        </h2>
        <CardHelpLink card="backup" />
      </div>
      {backups.isPending && <LoadingBlock text={M.loading} />}
      {backups.isError && (
        <ReadFailure
          block
          standalone
          error={backups.error}
          message={backups.error instanceof ApiError ? backups.error.message : M.failed}
          onRetry={() => void backups.refetch()}
        />
      )}
      {b && !b.teamInstall && (
        <Card pad>
          <p className="small muted">{M.single}</p>
        </Card>
      )}
      {b?.teamInstall && (
        <Card pad className="stack backup-facts">
          <p className="small muted">{siteZoneNote.short()}</p>
          <table className="data-table">
            <tbody>
              <tr>
                <th scope="row">{M.lastSuccess}</th>
                <td>
                  {formatEventTime(b.lastSuccessAt) ??
                    (b.historyIncomplete ? M.unknownTime : M.none)}
                </td>
              </tr>
              <tr>
                <th scope="row">{M.schedule}</th>
                <td>{M.scheduleState(b.schedule, formatEventTime(b.nextRunAt))}</td>
              </tr>
              {(b.intervalSeconds != null ||
                b.schedule === 'active' ||
                b.schedule === 'inactive') && (
                <tr>
                  <th scope="row">{S.interval}</th>
                  <td>{S.every(b.intervalSeconds)}</td>
                </tr>
              )}
              <tr>
                <th scope="row">{S.alert}</th>
                <td>{S.alertAfter(b.alertAfterSeconds)}</td>
              </tr>
              {b.scheduledFailureAt && (
                <>
                  <tr>
                    <th scope="row">{M.scheduledFailure}</th>
                    <td>{formatEventTime(b.scheduledFailureAt)}</td>
                  </tr>
                  <tr>
                    <th scope="row">{S.reason}</th>
                    <td>{b.scheduledFailureReason ?? S.noReason}</td>
                  </tr>
                </>
              )}
              <tr>
                <th scope="row">{M.files}</th>
                <td>
                  {b.files ? M.filesTotal(b.files.count, formatGiB(b.files.bytes)) : M.unknownTime}
                </td>
              </tr>
              <tr>
                <th scope="row">{M.place}</th>
                <td>{M.placeState(b.sameFileSystem)}</td>
              </tr>
            </tbody>
          </table>
          {b.files ? (
            <p className="small muted">
              {b.files.keptCount > 0 &&
                M.filesKept(b.files.keptCount, formatGiB(b.files.keptBytes))}{' '}
              {M.filesScope}
            </p>
          ) : (
            <p role="status" className="prelabel-note warn">
              {M.filesUnknown}
            </p>
          )}
          {b.files?.upgradesToRemove && b.files.upgradesToRemove.length > 0 && (
            <p className="prelabel-note warn">{M.upgradesToRemove(b.files.upgradesToRemove)}</p>
          )}
          <BackupList files={b.files?.withoutRecord} lead={M.withoutRecord} />
          <BackupList files={b.files?.damaged} lead={M.damagedFiles} />
          <p className={b.sameFileSystem === false ? 'small muted' : 'prelabel-note warn'}>
            {M.sameDisk}
          </p>
          {b.lastArchiveSha256 && (
            <details className="backup-file small">
              <summary>{M.lastDigest}</summary>
              <p>{M.lastDigestHint}</p>
              <bdi className="mono">{b.lastArchiveSha256}</bdi> <bdi>{b.lastArchive}</bdi>
            </details>
          )}
          {b.files && b.files.nextFits == null && <p className="small muted">{M.firstSize}</p>}
          {b.files?.nextFits === false && (
            <p role="alert" className="prelabel-note warn">
              {M.lowSpace}
            </p>
          )}
          {b.running && (
            <p role="status" className="prelabel-note">
              {S.running}
            </p>
          )}
          {b.schedule !== 'active' && (
            <>
              <p role="status" className="prelabel-note warn">
                {S[b.schedule]}
              </p>
            </>
          )}
          {!!b.intervalSeconds &&
            !!b.alertAfterSeconds &&
            b.alertAfterSeconds <= b.intervalSeconds && (
              <p role="status" className="prelabel-note warn">
                {S.alertShort}
              </p>
            )}
          {b.lastSuccessAhead && (
            <p role="alert" className="prelabel-note warn">
              {S.ahead}
            </p>
          )}
          {b.scheduledCutAt && (
            <p role="alert" className="prelabel-note warn">
              {S.cut(formatEventTime(b.scheduledCutAt))}
            </p>
          )}
          {(b.issues ?? []).map((issue) => (
            <p key={issue} role="alert" className="prelabel-note warn">
              {M.issue[issue] ?? issue}
            </p>
          ))}
          {b.restoreIncomplete && (
            <p role="alert" className="prelabel-note warn">
              {M.restoreFailed}
            </p>
          )}
          {receipt && facts && (
            <>
              <h3 className="h4">
                {M.restoreTitle} · {formatEventTime(receipt.finishedAt)}
              </h3>
              <div className="stack-sm restore-times">
                <p>
                  <strong>{M.snapshot(facts.snapshot)}</strong>
                </p>
                {facts.latest ? (
                  <p>
                    {M.latestDecision(facts.latest)}{' '}
                    <span className="small muted">{M.decisionScope}</span>
                  </p>
                ) : (
                  receipt.decisions === 0 && <p>{M.noDecisions}</p>
                )}
                {facts.digest && (
                  <details className="backup-file small">
                    <summary>{M.archiveDigest}</summary>
                    <p>{M.checkDigest}</p>
                    <bdi className="mono">{facts.digest}</bdi>
                  </details>
                )}
              </div>
              {facts.warnings.length > 0 && (
                <div role="status" className="prelabel-note warn stack-sm">
                  {facts.warnings.map((note) => (
                    <p key={note}>{note}</p>
                  ))}
                </div>
              )}
              {receipt.verified && receipt.modelFiles != null ? (
                <p>
                  {receipt.modelFiles === 0
                    ? M.noModels
                    : `${M.verified} · ${M.modelFiles(receipt.modelFiles)}`}
                </p>
              ) : (
                <p className="prelabel-note warn" role="status">
                  {M.legacy}
                </p>
              )}
              {receipt.verified &&
                receipt.photos > 0 &&
                (receipt.photosVerified ? (
                  <p>{M.photosVerified}</p>
                ) : (
                  <p className="prelabel-note warn" role="status">
                    {M.photosUnknown}
                  </p>
                ))}
              {facts.checked && receipt.decisions > 0 && <p>{M.decisionsVerified}</p>}
              {receipt.verified && receipt.storesVerified !== false && (
                <p className={receipt.storesVerified ? undefined : 'small muted'}>
                  {receipt.storesVerified ? M.storesVerified : M.storesUnknown}
                </p>
              )}
              <p className="small">
                {M.restoreCounts(
                  receipt.projects,
                  receipt.photos,
                  receipt.models,
                  receipt.decisions,
                )}
              </p>
              <RestoredAccess access={receipt.access} />
              {receipt.resetItems == null ? (
                <p role="status" className="prelabel-note warn">
                  {M.resetUnknown}
                </p>
              ) : (
                receipt.resetItems.length > 0 && (
                  <div role="status" className="prelabel-note warn stack-sm">
                    <strong>{M.resetTitle}</strong>
                    <p className="small">{M.resetLead}</p>
                    <ul className="small">
                      {receipt.resetItems.map((kind) => (
                        <li key={kind}>{M.resetItems[kind]}</li>
                      ))}
                    </ul>
                  </div>
                )
              )}
              <p className="small">
                {facts.knownPeriod ? M.comparePeriod : M.compareAll} {M.shipmentHold}{' '}
                {receipt.decisions > 0 && (
                  <Link to="/admin/decisions" className="link restore-records">
                    {M.compareRecords}
                  </Link>
                )}
              </p>
              <p className="small muted">{M.afterRestore}</p>
            </>
          )}
          <h3 className="h4">{M.historyTitle}</h3>
          {b.historyIncomplete && (
            <p role="alert" className="prelabel-note warn">
              {M.historyIncomplete}
            </p>
          )}
          {history.some((row) => row.result === 'unconfirmed') && (
            <p className="prelabel-note warn" role="status">
              {M.interrupted}
            </p>
          )}
          {history[0]?.result === 'failed' && (
            <p className="prelabel-note warn" role="status">
              {M.nextStep}
            </p>
          )}
          {history.length === 0 ? (
            !b.historyIncomplete && (
              <p className="small muted">
                {b.lastSuccessAt ? M.noDetails : receipt ? M.restoredEmpty : M.empty}
              </p>
            )
          ) : (
            <div className="table-scroll">
              <table className="data-table backup-history min-wide">
                <thead>
                  <tr>
                    {M.cols.map((c) => (
                      <th key={c} scope="col">
                        {c}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {history.map((row) => (
                    <tr key={`${row.startedAt ?? row.finishedAt}-${row.kind}`}>
                      <td>
                        {row.finishedAt ? (
                          formatEventTime(row.finishedAt)
                        ) : (
                          <>
                            {M.started} {formatEventTime(row.startedAt)}
                          </>
                        )}
                      </td>
                      <td>
                        {M.kind[row.kind]}
                        {row.requestedBy && (
                          <span className="small muted"> · {S.requestedBy(row.requestedBy)}</span>
                        )}
                      </td>
                      <td title={row.error ?? undefined}>
                        <strong>{M.result[row.result]}</strong>
                        {row.result === 'succeeded' && row.archive && (
                          <ArchiveName archive={row.archive} />
                        )}
                        {row.error ? <span className="small muted"> · {row.error}</span> : null}
                        {(row.warnings ?? []).map((item) => (
                          <p key={item.project} className="small warn">
                            {M.linePhotosMissing(item.project, item.count, item.decisions)}
                          </p>
                        ))}
                        {!!row.skippedFiles && (
                          <div className="small muted">{M.skipped(row.skippedFiles)}</div>
                        )}
                        {row.result === 'failed' && row.photoProjectId && (
                          <div>
                            <Link
                              className="link"
                              to={
                                '/admin/storage?project=' +
                                encodeURIComponent(row.photoProjectId) +
                                '#originals-title'
                              }
                            >
                              {M.originals}
                            </Link>
                          </div>
                        )}
                      </td>
                      <td className="num">
                        {row.sizeBytes == null ? '—' : formatGiB(row.sizeBytes)}
                      </td>
                      <td className="num">{M.count(row.projects, '개')}</td>
                      <td className="num">{M.count(row.photos, '장')}</td>
                      <td className="num">{M.count(row.models, '개')}</td>
                      <td className="num">{M.count(row.decisions, '건')}</td>
                      <td className="num">{M.seconds(row.durationSeconds)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}
      {b?.teamInstall && <BackupActions />}
      {b?.teamInstall && (
        <Fold summary={S.installer}>
          <div className="stack-sm">
            {b.schedule !== 'active' && commands.length > 0 && (
              <>
                <p className="small">{b.schedule === 'missing' ? S.missingNote : S.scheduleNote}</p>
                <Command text={commands.join('\n')} label={M.schedule} />
              </>
            )}
            <p className="small">{S.alertSetting}</p>
          </div>
        </Fold>
      )}
    </section>
  );
}
