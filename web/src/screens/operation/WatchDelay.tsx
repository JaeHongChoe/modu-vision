import { Fragment, useId, useState, type FormEvent, type ReactNode } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useMutation, useQuery } from '../../api/cacheWrite';
import { statusQuery } from '../../api/statusReads';
import { Link, useLocation } from 'react-router-dom';
import { ApiError, isInterruptedWatch, useApi, type InspectionRun, type Project } from '../../api';
import { useHomeSummary } from '../../api/homeHooks';
import type { InspectionStatus, UncopiedPhotos, WatchProgress } from '../../api/generated';
import { Button } from '../../components/Button';
import { Fold } from '../../components/Fold';
import { formatDateTime, formatStampSeconds } from '../../domain/format';
import {
  behindSentences,
  behindText,
  elapsed,
  limitSeconds,
  waitedSeconds,
  waitingPhotos,
} from '../../domain/watchProgress';
import { line as L } from '../../messages.line';
import { limitText, watchProgress as M } from '../../messages.watchProgress';
import { operatePath } from './paths';

/** 감시가 뒤처졌다는 알림. 닫을 수 없고, 따라잡으면 서버의 답과 함께 없어진다. */
function BehindNotice({
  progress,
  name,
  children,
}: {
  progress: WatchProgress;
  name?: string;
  children?: ReactNode;
}) {
  const sentences = behindSentences(progress, Date.now());
  if (!sentences) return null;
  return (
    <div className="warn" data-watch-behind="">
      <b role="alert">{name ? `${M.behindTitle} · ${name}` : M.behindTitle}</b>
      <p>{sentences.join(' ')}</p>
      {children && <div className="acts">{children}</div>}
    </div>
  );
}

/** 멈춘 감시는 새 사진을 확인하지 않지만 가지고 있던 사진은 그대로 기다린다. 다시 시작할 때까지 없어지지 않는 알림이다. */
function StoppedNotice({
  progress,
  name,
  children,
}: {
  progress: WatchProgress;
  name?: string;
  children?: ReactNode;
}) {
  const waiting = waitingPhotos(progress);
  if (!waiting) return null;
  return (
    <div className="warn" data-watch-stopped="">
      <b role="alert">{name ? `${M.stoppedTitle} · ${name}` : M.stoppedTitle}</b>
      <p>
        {M.stoppedWaiting(waiting)} {M.hold}
      </p>
      {children && <div className="acts">{children}</div>}
    </div>
  );
}

function Lost({ progress, children }: { progress: WatchProgress; children?: ReactNode }) {
  const unknown = progress.lostUnknown ?? 0;
  if (!progress.lost && !unknown) return null;
  return (
    <div className="warn" data-watch-lost="">
      {progress.lost > 0 && <p>{M.lost(progress.lost)}</p>}
      {unknown > 0 && <p data-watch-unknown="">{M.lostUnknown(unknown)}</p>}
      {children && progress.lost > 0 && <div className="acts">{children}</div>}
    </div>
  );
}

function KeptCopies({ progress }: { progress: WatchProgress }) {
  if (!progress.keptCopies) return null;
  return (
    <div className="warn" data-watch-kept="">
      <p>{M.keptCopies(progress.keptCopies)}</p>
    </div>
  );
}

/** 판정했으나 결과 폴더에 넣지 못한 사진. 폴더만 보는 사람은 그 사진이 빠진 것을 알 수 없으므로 이름과 결과로 가는 길을 둔다. */
function Uncopied({ missing, to }: { missing: UncopiedPhotos; to?: string }) {
  const here = useLocation().pathname;
  return (
    <div className="warn" data-watch-uncopied="">
      <p>{M.uncopied(missing.count)}</p>
      <details className="small">
        <summary>{M.uncopiedNames(missing.recent.length, missing.count)}</summary>
        <ul className="keylist">
          {missing.recent.map((photo) => (
            <li key={photo.id} dir="auto">
              <Link
                className="link"
                to={to ?? here}
                state={{ review: true, photoId: String(photo.id) }}
              >
                {photo.name}
              </Link>
              {photo.message && <> {photo.message}</>}
            </li>
          ))}
        </ul>
      </details>
    </div>
  );
}

/** 서버가 아는 값만 적는다. 모르는 값은 모른다고 적고 다른 수로 채우지 않는다. */
function Figures({ progress: p }: { progress: WatchProgress }) {
  const at = formatDateTime(p.oldestWaitingAt);
  const rows: [string, string][] = [
    [M.unsecured, M.photos(p.unsecured)],
    [M.unjudged, M.photos(p.unjudged)],
    [M.oldestLabel, at ? M.since(at, waitedSeconds(p, Date.now())) : M.none],
    [M.lastLook, formatStampSeconds(p.lastLookAt) ?? M.notLooked],
    [M.paceLabel, M.paceValue(p.receivedPerMinute ?? null, p.finishedPerMinute ?? null)],
    [M.lostLabel, M.lostValue(p.lost, p.lostUnknown ?? 0)],
    [M.seen, p.seen == null ? M.seenUnknown : M.photos(p.seen)],
  ];
  return (
    <dl className="facts-list" aria-label={M.figures}>
      {rows.map(([label, value]) => (
        <div key={label} className="contents">
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

const ACTIVE = ['running', 'paused', 'stopping'];

/** 검사 화면: 이 검사가 지켜보는 폴더의 진행. 끝난 검사와 폴더를 지켜보지 않는 검사에는 없다. */
export function RunWatchProgress({
  run,
}: {
  run: InspectionRun & Pick<InspectionStatus, 'watchProgress'>;
}) {
  const progress = run.watchProgress;
  if (!progress) return null;
  const names = run.replacedPhotos?.recent ?? [];
  const stopped = isInterruptedWatch(run);
  const active = ACTIVE.includes(run.state) || (stopped && waitingPhotos(progress) > 0);
  if (
    !active &&
    !progress.lost &&
    !progress.lostUnknown &&
    !progress.keptCopies &&
    !progress.uncopied
  )
    return null;
  return (
    <div className="stack" style={{ marginBlock: 'var(--s-3)' }}>
      <BehindNotice progress={progress} />
      {stopped && <StoppedNotice progress={progress} />}
      <Lost progress={progress}>
        {names.length > 0 && (
          <details className="small">
            <summary>{M.lostNames(names.length)}</summary>
            <ul className="keylist">
              {names.map((photo, i) => (
                <li key={i} dir="auto">
                  {L.live.replacedLine(
                    photo.name,
                    formatStampSeconds(photo.receivedAt),
                    formatStampSeconds(photo.replacedAt),
                    photo.removed,
                    photo.cause ? (L.live.replacedCause[photo.cause] ?? null) : null,
                  )}
                </li>
              ))}
            </ul>
          </details>
        )}
      </Lost>
      <KeptCopies progress={progress} />
      {progress.uncopied && <Uncopied missing={progress.uncopied} />}
      {active && (
        <Fold
          summary={M.summary(
            progress.unsecured,
            progress.unjudged,
            stopped ? waitingPhotos(progress) : 0,
          )}
          open={progress.behind || undefined}
        >
          <Figures progress={progress} />
          <p className="small muted">
            {M.limitLabel} · {limitText(progress.behindLimitSeconds)}
          </p>
        </Fold>
      )}
    </div>
  );
}

/** 오늘: 뒤처진 감시가 있는 프로젝트마다 하나. 요약을 읽은 값만 쓰고 프로젝트마다 따로 묻지 않는다. */
export function WatchBehindToday() {
  // 먼저 조회하는 칸에 따라 준비 중 재시도가 달라지지 않도록 같은 설정을 쓴다.
  const summary = useHomeSummary();
  const items = summary.data?.items ?? [];
  return items.map(({ projectId, name, watchBehind: late }) =>
    late ? (
      <div key={projectId} className="warn" data-watch-behind="">
        <b role="alert">{`${M.behindTitle} · ${name}`}</b>
        <p>
          {[
            M.homeWhich(late.count, late.inputName ?? null),
            ...behindText({ ...late, seconds: elapsed(late.oldestWaitingAt, Date.now()) }),
          ]
            .filter(Boolean)
            .join(' ')}
        </p>
        <div className="acts">
          <Link className="btn sm" to={operatePath(projectId, `inspect/${late.inputId}`)}>
            {M.open}
          </Link>
          <Link className="link" to={operatePath(projectId)}>
            {M.openStatus}
          </Link>
        </div>
      </div>
    ) : null,
  );
}

/** 지연으로 알리는 기준. 바꿀 수 없는 사람에게는 값과 그 까닭을 보인다. */
export function WatchLimit({ project, seconds }: { project: Project; seconds: number }) {
  const api = useApi();
  const qc = useQueryClient();
  const hint = useId();
  const field = useId();
  const queryKey = ['operations-status', project.id];
  const manage = project.access?.actions.includes('manage') ?? true;
  const [draft, setDraft] = useState<string | null>(null);
  const [invalid, setInvalid] = useState(false);
  const save = useMutation({
    mutationFn: (next: number) =>
      api.saveWatchLimit(project.id, { seconds: next, expected: seconds }),
    onSuccess: () => setDraft(null),
    // 다른 사람이 바꾼 기준도 다시 읽어 지금 값을 보인다. 입력한 값은 남겨 두고 사람이 다시 저장하게 한다.
    onSettled: () => qc.invalidateQueries({ queryKey }),
  });
  const reading = useQuery({
    ...statusQuery(api, project.id),
  }).isFetching;
  const changed = save.error instanceof ApiError && save.error.code === 'watch_limit_changed';
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const next = limitSeconds(draft ?? String(seconds / 60));
    setInvalid(next === null);
    if (next !== null) save.mutate(next);
  };
  return (
    <div className="stack-sm" role="group" aria-label={M.limitLabel}>
      <p className="small">
        <b>{M.limitLabel}</b> · {M.limitValue(seconds)}
      </p>
      {manage ? (
        <form className="form-actions" onSubmit={submit}>
          <label htmlFor={field}>{M.limitInput}</label>
          <input
            id={field}
            className="input num"
            inputMode="decimal"
            value={draft ?? String(seconds / 60)}
            aria-describedby={hint}
            aria-invalid={invalid || undefined}
            onChange={(e) => {
              setDraft(e.target.value);
              setInvalid(false);
            }}
          />
          <Button size="sm" type="submit" disabled={save.isPending}>
            {M.limitSave}
          </Button>
          <span id={hint} className={invalid ? 'form-error small' : 'small muted'}>
            {M.limitRange}
          </span>
        </form>
      ) : (
        <p className="small muted">{M.limitOther}</p>
      )}
      {save.isSuccess && draft === null && (
        <p className="small" role="status">
          {M.limitSaved}
        </p>
      )}
      {save.isError && (
        <p className="form-error small" role="alert">
          {changed
            ? M.limitChanged(reading ? null : seconds)
            : save.error instanceof ApiError
              ? save.error.message
              : M.limitFailed}
        </p>
      )}
    </div>
  );
}

/** 운영 현황: 폴더를 지켜보는 검사마다 지연 알림과 진행, 그리고 지연으로 알리는 기준. 지켜보는 검사가 없으면 없다. */
export function WatchDelay({ project }: { project: Project }) {
  const api = useApi();
  const status = useQuery({
    ...statusQuery(api, project.id),
    refetchInterval: 15_000,
  });
  const watches = (status.data?.watches ?? []).flatMap((w) =>
    w.watchProgress ? [{ ...w, progress: w.watchProgress, stopped: w.state === 'stopped' }] : [],
  );
  if (!watches.length) return null;
  const sum = (of: 'unsecured' | 'unjudged') => watches.reduce((n, w) => n + w.progress[of], 0);
  const held = watches.reduce((n, w) => n + (w.stopped ? waitingPhotos(w.progress) : 0), 0);
  const limit = status.data?.watchBehindLimitSeconds ?? watches[0]!.progress.behindLimitSeconds;
  const to = (id: string) => operatePath(project.id, `inspect/${id}`);
  const name = (w: (typeof watches)[number]) => w.displayName ?? undefined;
  return (
    <section className="stack" aria-label={M.figures}>
      {watches.map((w) => (
        <Fragment key={w.id}>
          <BehindNotice progress={w.progress} name={name(w)}>
            <Link className="btn sm" to={to(w.id)}>
              {M.open}
            </Link>
          </BehindNotice>
          {w.stopped && (
            <StoppedNotice progress={w.progress} name={name(w)}>
              <Link className="btn sm" to={to(w.id)}>
                {M.open}
              </Link>
            </StoppedNotice>
          )}
          <Lost progress={w.progress}>
            <Link className="link" to={to(w.id)}>
              {M.lostLink}
            </Link>
          </Lost>
          <KeptCopies progress={w.progress} />
          {w.progress.uncopied && <Uncopied missing={w.progress.uncopied} to={to(w.id)} />}
        </Fragment>
      ))}
      <Fold summary={M.summary(sum('unsecured'), sum('unjudged'), held)}>
        <div className="stack">
          {watches.map((w) => (
            <div key={w.id} className="stack-sm">
              <b>
                {w.displayName ? L.live.folder(w.displayName) : M.unnamed}
                {w.stopped && ` · ${M.stopped}`}
              </b>
              <Figures progress={w.progress} />
            </div>
          ))}
          <WatchLimit project={project} seconds={limit} />
        </div>
      </Fold>
    </section>
  );
}
