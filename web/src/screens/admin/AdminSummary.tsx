import { useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useGpus } from '../../api';
import { useQueryClient } from '@tanstack/react-query';
import { setupKeys, SummaryListChanged, useAdminSummary } from '../../api/setupHooks';
import type { AdminSummary as Summary } from '../../api/setup';
import { Card } from '../../components/Card';
import { Button, LinkButton } from '../../components/Button';
import { LoadingBlock, RetryNotice } from '../../components/StateMessage';
import { ReadFailure } from '../StorageReadNotice';
import { Pill } from '../../components/Tag';
import { trainingGpus } from '../../domain/trainingGpus';
import { formatEventTime } from '../../domain/format';
import { siteZoneNote } from '../../messages.sitetime';
import { diskCapacity } from '../../messages.lifecycle';
import { backups as B, summary as M } from '../../messages.adminSetup';
import { operatePath } from '../operation/paths';
import { CertificateNotice } from './CertificateNotice';
import { restoreFacts } from './restoreFacts';
import { AlertProjects } from './AlertProjects';
import { helpPath } from '../help/manual';
import { alertLinks, type SummaryLine } from './summaryLinks';

type Tone = 'ok' | 'warn' | 'info';

interface Tile {
  key: string;
  title: string;
  tone: Tone;
  value: SummaryLine;
  details: SummaryLine[];
  to?: string;
  openLabel?: string;
  affected?: Summary['alerts']['affectedProjects'];
  unavailable?: Summary['alerts']['unavailableProjects'];
}

/** 관리 구역의 첫 화면: 항목마다 상태 한 줄과 해당 관리 화면으로 가는 길. 확인이 필요한 항목을 먼저 둔다. */
export function AdminSummary({ team }: { team: boolean }) {
  const client = useQueryClient();
  const data = useAdminSummary();
  const changed = data.error instanceof SummaryListChanged;
  const gpus = useGpus();
  // 추가 확인 뒤 상태가 바뀌면 알림이 첫 줄에서 화면 밖으로 이동할 수 있다.
  const requested = useRef(false);
  function checkNext() {
    requested.current = true;
    void data.fetchNextPage();
  }
  useEffect(() => {
    if (!requested.current || data.isFetching) return;
    requested.current = false;
    const title = document.getElementById('summary-alerts');
    if (!title || document.activeElement !== document.body) return;
    title.focus({ preventScroll: true });
    title.scrollIntoView({ block: 'center' });
  }, [data.isFetching, data.data, data.isError]);
  const failed = data.isError && !data.isFetchNextPageError && !changed;
  const tiles = data.data && !failed ? buildTiles(data.data, gpuTile(gpus), team, changed) : [];
  let alertAction: ReactNode;
  if (changed || data.data?.alerts.unreadableFolders) {
    alertAction = (
      <div className="row">
        <span className="small" role="alert">
          {changed ? M.alerts.noTotal : M.alerts.checkFolder}
        </span>
        <Button
          size="sm"
          disabled={data.isFetching}
          onClick={() => {
            requested.current = true;
            void client.resetQueries({ queryKey: setupKeys.summary });
          }}
        >
          {M.alerts.restart}
        </Button>
      </div>
    );
  } else if (data.hasNextPage) {
    alertAction = data.isFetchNextPageError ? (
      <RetryNotice message={M.alerts.retry} onRetry={checkNext} />
    ) : (
      <div>
        <Button size="sm" disabled={data.isFetching} onClick={checkNext}>
          {data.isFetchingNextPage ? M.alerts.reading : M.alerts.next}
        </Button>
      </div>
    );
  }
  const order: Record<Tone, number> = { warn: 0, ok: 1, info: 2 };
  tiles.sort((a, b) => order[a.tone] - order[b.tone]);
  return (
    <div className="stack">
      <p className="lead">{M.lead}</p>
      {team && <CertificateNotice />}
      {team && <RunningVersion />}
      {data.isPending && <LoadingBlock text={M.loading} />}
      {failed && (
        <ReadFailure
          block
          error={data.error}
          message={M.failed}
          onRetry={() => void data.refetch()}
        />
      )}
      {tiles.length > 0 && (
        <ul className="admin-summary" aria-label={M.title}>
          {tiles.map((t) => (
            <li key={t.key}>
              <SummaryTile tile={t}>{t.key === 'alerts' && alertAction}</SummaryTile>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function SummaryTile({ tile, children }: { tile: Tile; children: ReactNode }): ReactNode {
  const id = `summary-${tile.key}`;
  return (
    <Card pad className="stack summary-tile" aria-labelledby={id} data-tone={tile.tone}>
      <div className="row between">
        <h2 id={id} tabIndex={tile.key === 'alerts' ? -1 : undefined} className="h3">
          {tile.title}
        </h2>
        {tile.tone === 'info' ? (
          <Pill>{M.tone.info}</Pill>
        ) : (
          <Pill tone={tile.tone}>{M.tone[tile.tone]}</Pill>
        )}
      </div>
      <p className="summary-value">
        <Line line={tile.value} />
      </p>
      {tile.details.map((d) => (
        <p key={typeof d === 'string' ? d : d.text} className="small muted">
          <Line line={d} />
        </p>
      ))}
      {tile.unavailable?.length ? (
        <details open={tile.unavailable.length === 1}>
          <summary>{M.alerts.unavailable(tile.unavailable.length)}</summary>
          <p className="small muted">{M.alerts.missing}</p>
          <ul>
            {tile.unavailable.map((project) => (
              <li key={project.id}>
                <Link className="link" to={operatePath(project.id)}>
                  {M.alerts.open(project.name)}
                </Link>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
      {tile.affected?.length ? (
        <details data-affected open={tile.affected.length === 1}>
          <summary>{M.alerts.projects(tile.affected.length)}</summary>
          <ul>
            {tile.affected.map((project) => (
              <li key={project.id}>
                <Link className="link" to={operatePath(project.id)}>
                  {M.alerts.open(project.name)}
                </Link>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
      {children}
      {tile.to && (
        <div className="summary-open">
          <Link
            className="btn sm"
            to={tile.to}
            aria-label={tile.openLabel ?? `${tile.title} ${M.open}`}
          >
            {tile.openLabel ?? M.open}
          </Link>
        </div>
      )}
    </Card>
  );
}

/** 한 줄: 할 일이면 그 일을 하는 칸으로 가는 링크, 프로젝트를 골라야 하면 같은 타일의 목록을 여는 단추 */
function Line({ line }: { line: SummaryLine }) {
  if (typeof line === 'string') return line;
  if ('targets' in line && line.targets)
    return <AlertProjects text={line.text} targets={line.targets} />;
  if ('to' in line)
    return (
      <Link className="link" to={line.to}>
        {line.text}
      </Link>
    );
  return (
    <LinkButton
      onClick={(e) => {
        const list = e.currentTarget
          .closest('.summary-tile')
          ?.querySelector<HTMLDetailsElement>('details[data-affected]');
        if (!list) return;
        list.open = true;
        list.querySelector('summary')?.focus();
      }}
    >
      {line.text}
    </LinkButton>
  );
}

function gpuTile(gpus: ReturnType<typeof useGpus>): Tile {
  const base = { key: 'gpu', title: M.gpu.title, to: '/admin/gpus' };
  // 학습에 쓸 GPU를 고르는 일이면 장치 목록 아래의 설정 칸으로 바로 간다.
  const choose = { ...base, to: '/admin/gpus#gpu-settings' };
  if (gpus.isError) return { ...base, tone: 'warn', value: M.gpu.failed, details: [] };
  const inv = gpus.data;
  if (!inv) return { ...base, tone: 'info', value: '…', details: [] };
  const state = inv.training?.state;
  const reported = inv.devices.length;
  const visible = inv.devices.filter((d) => d.logicalIndex != null);
  const permitted = inv.settings.allowedGpuIndices;
  const allowed = visible.filter((d) => permitted === null || permitted.includes(d.index)).length;
  const usable = trainingGpus(inv.devices, inv.training, inv.settings.allowedGpuIndices).length;
  if (state === 'unavailable' || state === 'unchecked')
    return {
      ...base,
      tone: 'warn',
      value: state === 'unchecked' ? M.gpu.unchecked : M.gpu.problem,
      details: [
        ...(inv.training?.action ? [inv.training.action] : []),
        ...(permitted && !allowed ? [M.gpu.stopped] : []),
      ],
    };
  if (state === 'cpu') return { ...base, tone: 'info', value: M.gpu.cpu, details: [] };
  if (reported === 0) return { ...base, tone: 'info', value: M.gpu.none, details: [] };
  if (!visible.length) return { ...base, tone: 'info', value: M.gpu.hidden(reported), details: [] };
  if (!allowed)
    return { ...choose, tone: 'warn', value: M.gpu.stopped, details: [M.gpu.paused, M.gpu.resume] };
  if (!usable)
    return { ...choose, tone: 'warn', value: M.gpu.paused, details: [M.gpu.checkSelection] };
  return {
    ...base,
    tone: 'ok',
    value: M.gpu.usable(usable, reported),
    details: [M.gpu.limit(Math.min(inv.settings.maxConcurrentJobs, usable))],
  };
}

function backupTile(b: Summary['backup']): Tile {
  const base = { key: 'backup', title: M.backup.title, to: '/admin/storage#backup-title' };
  if (!b.teamInstall) return { ...base, tone: 'info', value: M.backup.single, details: [] };
  const details = (b.issues ?? []).map((i) => M.alerts.storage[i] ?? i);
  for (const item of b.lastWarnings ?? []) {
    details.push(B.linePhotosMissing(item.project, item.count, item.decisions));
  }
  if (b.files?.nextFits === false) details.push(M.backup.lowSpace);
  if (b.historyIncomplete) details.push(M.backup.damaged);
  if (b.restoreIncomplete) details.push(M.backup.restoreDamaged);
  // 백업 기록은 최신순이다. 앞선 성공 이후의 실패와 완료 미확인을 별도로 대조한다.
  const seen = new Set<string>();
  for (const attempt of b.history ?? []) {
    if (attempt.result === 'succeeded') break;
    if (seen.has(attempt.result)) continue;
    seen.add(attempt.result);
    details.push(
      attempt.result === 'unconfirmed'
        ? M.backup.unfinished(formatEventTime(attempt.startedAt))
        : M.backup.latestFailed(formatEventTime(attempt.finishedAt)),
    );
  }
  const last = formatEventTime(b.lastSuccessAt);
  const next = formatEventTime(b.nextRunAt);
  let warn = details.length > 0 || b.schedule !== 'active' || !next || !last;
  details.push(
    b.schedule === 'active'
      ? M.backup.next(next)
      : b.schedule === 'inactive'
        ? M.backup.off
        : b.schedule === 'missing'
          ? M.backup.missing
          : b.schedule === 'other'
            ? M.backup.other
            : M.backup.unknown,
  );
  const receipt = b.lastRestore;
  if (receipt) {
    const restored = formatEventTime(receipt.finishedAt);
    if (restored) details.push(M.backup.restored(restored));
    const facts = restoreFacts(receipt);
    if (!facts.knownPeriod || facts.warnings.length > 0) warn = true;
    details.push(B.snapshot(facts.snapshot), ...facts.warnings);
    if (!receipt.verified || receipt.modelFiles == null) {
      warn = true;
      details.push(M.backup.legacy);
    } else {
      details.push(receipt.modelFiles === 0 ? B.noModels : B.verified);
      if (receipt.photos > 0) {
        if (!receipt.photosVerified) warn = true;
        details.push(receipt.photosVerified ? B.photosVerified : M.backup.comparePhotos);
      }
      if (facts.checked && receipt.decisions > 0) details.push(B.decisionsVerified);
    }
    if (receipt.resetItems == null) {
      warn = true;
      details.push(B.resetUnknown);
    } else if (receipt.resetItems.length) {
      details.push(M.backup.resetCount(receipt.resetItems.length));
    }
  }
  if (last || next || receipt || seen.size) details.push(siteZoneNote.short());
  return {
    ...base,
    tone: warn ? 'warn' : 'ok',
    value: b.historyIncomplete && !last ? M.backup.lastUnknown : M.backup.last(last),
    details,
  };
}

function buildTiles(s: Summary, gpu: Tile, team: boolean, changed: boolean): Tile[] {
  const tiles: Tile[] = [];
  // 사용자
  if (s.users)
    tiles.push({
      key: 'users',
      title: M.users.title,
      tone:
        s.users.approvalPending ||
        s.users.enabledApprovalPending ||
        s.users.withoutLogin ||
        s.users.proxyClientAddressMissing
          ? 'warn'
          : s.users.passwordChangeRequired > 0
            ? 'info'
            : 'ok',
      value:
        s.users.withoutLogin || s.users.enabledApprovalPending
          ? M.users.enabled(s.users.active, s.users.administrators)
          : M.users.value(s.users.active, s.users.administrators),
      details: [
        ...(s.users.proxyClientAddressMissing ? [M.users.proxyAddress] : []),
        ...(s.users.approvalPending ? [M.users.approval(s.users.approvalPending)] : []),
        ...(s.users.enabledApprovalPending
          ? [M.users.enabledApproval(s.users.enabledApprovalPending)]
          : []),
        ...(s.users.withoutLogin ? [M.users.withoutLogin(s.users.withoutLogin)] : []),
        ...(s.users.disabled > (s.users.approvalPending ?? 0)
          ? [M.users.disabled(s.users.disabled - (s.users.approvalPending ?? 0))]
          : []),
        ...(s.users.passwordChangeRequired
          ? [M.users.pending(s.users.passwordChangeRequired)]
          : []),
      ],
      ...(team ? { to: '/admin/users' } : {}),
    });
  else
    tiles.push({
      key: 'users',
      title: M.users.title,
      tone: 'info',
      value: M.users.single,
      details: [],
    });
  // 저장 공간
  const st = diskCapacity(s.storage);
  const storageUnknown =
    st.ratio === null || st.lowSpace === null || st.lowSpace !== s.storage.lowSpace;
  const questions = s.storage.copyQuestions ?? [];
  const waiting = (changed ? null : s.alerts.copiesWaiting) ?? [];
  const restriction = team ? (s.writeRestriction ?? 'unknown') : 'applied';
  const remedy =
    restriction === 'applied'
      ? null
      : {
          text: M.storage.remedy[restriction === 'unknown' ? 'unknown' : 'server'],
          to: helpPath('administrator', '서비스-쓰기-제한'),
        };
  const storageWarns = storageUnknown || st.lowSpace || questions.length > 0 || waiting.length > 0;
  tiles.push({
    key: 'storage',
    title: M.storage.title,
    tone: restriction !== 'applied' || storageWarns ? 'warn' : 'ok',
    value: M.storage.value(st.free, st.total),
    details: [
      ...(team ? [M.storage.restriction[restriction]] : []),
      // 단추가 설명서로 가면 이 줄은 글로만 둔다: 같은 곳으로 가는 링크를 둘 두지 않는다.
      ...(remedy ? [storageWarns ? remedy : remedy.text] : []),
      ...questions.map((q) => M.storage.question(q.name, q.count, q.total)),
      ...waiting.map((w) => M.storage.waiting(w.name, w.cause, w.count)),
      ...(storageUnknown ? [M.storage.incomplete] : []),
      ...(st.lowSpace
        ? [M.storage.low(st.minimum)]
        : storageUnknown
          ? []
          : [M.storage.ok(st.minimum)]),
    ],
    ...(questions.length
      ? { to: '/admin/storage#copy-reports-title', openLabel: M.storage.answer }
      : remedy && !storageWarns
        ? // 저장 공간 화면에는 쓰기 제한이 없다. 그것만 확인할 일이면 순서가 있는 설명서로 간다.
          { to: remedy.to, openLabel: M.storage.remedyOpen }
        : { to: '/admin/storage' }),
  });
  tiles.push(backupTile(s.backup));
  tiles.push(gpu);
  // 알림
  const a: Summary['alerts'] = changed
    ? { storageIssues: s.alerts.storageIssues, incomplete: true }
    : s.alerts;
  const { lastRestore, restoreIncomplete } = s.backup;
  const exclusionsUnknown =
    restoreIncomplete || (lastRestore != null && lastRestore.resetItems == null);
  const checkDelivery = exclusionsUnknown || lastRestore?.resetItems?.includes('webhook');
  const go = alertLinks(a);
  const alertLines: SummaryLine[] = [
    ...(changed ? [M.alerts.changed] : []),
    ...(a.unreadableFolders ? [M.alerts.folders(a.unreadableFolders)] : []),
    ...(a.storageIssues ?? []).map((i) => go.storage(i, M.alerts.storage[i] ?? i)),
    ...(a.stoppedProjects
      ? [go.notices(M.alerts.stoppedProjects(a.stoppedProjects), 'stoppedProjects')]
      : []),
    ...(a.copyFolders?.length ? [go.folders(M.alerts.copyFolders(a.copyFolders.length))] : []),
    ...(a.copyNotices ? [go.notices(M.alerts.copyNotices(a.copyNotices), 'copyNotices')] : []),
    ...(a.suspendedRejectProjects
      ? [go.notices(M.alerts.suspended(a.suspendedRejectProjects), 'suspendedRejectProjects')]
      : []),
    ...(a.failedAlerts ? [go.notices(M.alerts.failed(a.failedAlerts), 'failedAlerts')] : []),
    ...(a.blockedMailProjects ? [go.mail(M.alerts.blockedMail(a.blockedMailProjects))] : []),
    ...(a.heldAlerts ? [go.webhook(M.alerts.held(a.heldAlerts))] : []),
    ...(a.heldNotices ? [go.notices(M.alerts.heldNotices(a.heldNotices), 'heldNotices')] : []),
    ...(a.retryingAlerts
      ? [go.notices(M.alerts.retrying(a.retryingAlerts), 'retryingAlerts')]
      : []),
    ...(a.stoppedInputs ? [go.inputs(M.alerts.stopped(a.stoppedInputs))] : []),
  ];
  // 다른 알림이 있으면 단추는 라인 연동 화면을 열고, 수신 확인은 이 줄이 통보 주소 칸을 연다.
  const checkLine = (text: string): SummaryLine =>
    alertLines.length ? { text, to: '/admin/line-keys#webhook-title' } : text;
  tiles.push({
    key: 'alerts',
    // 복원 뒤 수신 확인만 남았으면 시험 전송이 있는 통보 주소 칸으로 바로 간다.
    to: checkDelivery && !alertLines.length ? '/admin/line-keys#webhook-title' : '/admin/line-keys',
    openLabel: M.alerts.openSettings,
    title: M.alerts.title,
    tone:
      alertLines.length || a.projectsWithIssues || a.incomplete
        ? 'warn'
        : a.projectsChecked && !checkDelivery
          ? 'ok'
          : 'info',
    affected: a.affectedProjects,
    unavailable: a.unavailableProjects,
    value:
      alertLines[0] ??
      (a.projectsWithIssues
        ? M.alerts.checkProjects
        : checkDelivery
          ? M.alerts.verifyDelivery
          : M.alerts.none(a.projectsChecked ?? 0)),
    details: [
      ...alertLines.slice(1),
      ...(checkDelivery
        ? [checkLine(exclusionsUnknown ? M.alerts.restoreUnknown : M.alerts.restored)]
        : []),
      ...(!changed && (alertLines.length || a.projectsWithIssues)
        ? [M.alerts.checked(a.projectsChecked ?? 0)]
        : !changed && checkDelivery
          ? [M.alerts.none(a.projectsChecked ?? 0)]
          : []),
      ...(a.nextOffset != null
        ? [M.alerts.more]
        : a.incomplete && !changed && !a.unreadableFolders && !a.unavailableProjects?.length
          ? [M.alerts.incomplete]
          : []),
      ...(a.projectsWithIssues && !a.affectedProjects?.length
        ? [M.alerts.projects(a.projectsWithIssues)]
        : []),
    ],
  });
  // 사전 학습 파일
  const p = s.pretrained;
  const complete = p.approved >= p.total;
  tiles.push({
    key: 'pretrained',
    title: M.pretrained.title,
    tone: !p.enabled || !complete ? 'warn' : 'ok',
    value: M.pretrained.value(p.approved, p.total),
    details: [
      !p.enabled ? M.pretrained.disabled : complete ? M.pretrained.ready : M.pretrained.missing,
    ],
    to: '/admin/pretrained',
  });
  return tiles;
}

/** 실행 중인 버전. 모든 화면이 같은 이름으로 보인다. */
export function useRunningVersion() {
  const [version, setVersion] = useState('');
  useEffect(() => {
    const request = new AbortController();
    void fetch('/health', { signal: request.signal })
      .then(async (response) => (response.ok ? response.json() : null))
      .then((health) => {
        if (health?.version) {
          setVersion(
            health.revision
              ? `${health.version} (${health.revision.slice(0, 12)})`
              : health.version,
          );
        }
      })
      .catch(() => {});
    return () => request.abort();
  }, []);
  return version;
}

function RunningVersion() {
  const version = useRunningVersion();
  return version ? <p className="small muted">{M.version(version)}</p> : null;
}
