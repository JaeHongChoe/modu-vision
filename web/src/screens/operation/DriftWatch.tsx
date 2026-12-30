import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useApi, type Project } from '../../api';
import { useRelease } from '../../api/release';
import type { DriftWatch, WatchSettings } from '../../api/generated';
import { periodicRead } from '../../api/siteRefresh';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { Fold } from '../../components/Fold';
import { Segmented } from '../../components/Segmented';
import { Pill } from '../../components/Tag';
import { formatDateTime } from '../../domain/format';
import {
  chartBars,
  conclusion,
  earningSentences,
  inputLabel,
  judgement,
  measureDetail,
  needsDays,
  nextAction,
  rejectedDay,
  stateTone,
} from '../../domain/driftWatch';
import { summarizeWindow } from '../../domain/drift';
import { driftWatch as M } from '../../messages.drift';
import { drift as DAILY } from '../../messages.field';
import { helpPath } from '../help/manual';
import { ReadFailure } from '../StorageReadNotice';
import { operatePath } from './paths';
import { useSameModel } from './useSameModel';
import { WithdrawalWarnings } from '../inspection/WithdrawalWarnings';

/**
 * 운영 현황의 변화 감지: 상태 하나(정상 · 주의 · 자동 합격 보류), 무엇이 언제부터 몇 장에서 바뀌었는지,
 * 평가 사진과 견준 작은 막대그림, 다음 할 일 하나. 항목별 수치·보류 시점·기록은 자세히에 접어 둔다.
 */
export function DriftWatchCard({ project }: { project: Project }) {
  const field = useApi().field;
  const headingId = useId();
  const query = useQuery({
    queryKey: ['driftWatch', project.id],
    queryFn: () => field!.watch(project.id),
    enabled: !!field,
    refetchInterval: 30_000,
  });
  // 변화 감지 화면과 같은 자료와 같은 문장을 쓴다. 두 화면이 서로 다른 결론을 말하지 않게 한다.
  const days = useQuery({
    queryKey: ['drift', project.id, 7],
    queryFn: () => field!.drift(project.id, 7),
    enabled: !!field,
    ...periodicRead,
  });
  const w = query.data;
  const same = useSameModel(project.id, [
    project.activeModelId,
    w?.modelId,
    days.data?.activeModelId,
  ]);
  if (!field) return null;
  /** 상태를 보일 수 있다. 아니면 취소의 경고를 단추 옆이 아니라 제목 아래에 둔다. */
  const body = !query.isError && !!w && same && (!!days.data || days.isError || !needsDays(w));
  const daily = days.data && summarizeWindow(days.data.days, days.data.thresholds);
  const out = [...(daily?.rates ?? []), ...(daily?.inputs ?? [])]
    .filter((m) => m.state === 'out')
    .map((m) => DAILY.metric[m.metric]);
  return (
    <Card
      pad
      className="stack"
      role="region"
      aria-labelledby={headingId}
      data-help={helpPath('drift-watch')}
    >
      <div className="row between">
        <div>
          <h2 id={headingId} className="h3">
            {M.title}
          </h2>
        </div>
        <span className="row">
          <Link className="link" to={helpPath('drift-watch')} target="_blank">
            {M.manual}
          </Link>
          <Link className="btn" to={operatePath(project.id, 'drift')}>
            {M.daily}
          </Link>
        </span>
      </div>
      {!body && <WithdrawalWarnings projectId={project.id} drift />}
      {query.isError ? (
        <ReadFailure error={query.error} message={M.failed} onRetry={() => void query.refetch()} />
      ) : !w ? (
        <p className="small muted" role="status">
          {M.loading}
        </p>
      ) : !body ? (
        <p className="small muted" role="status">
          {same ? M.loading : M.changed}
        </p>
      ) : (
        <WatchBody
          project={project}
          w={w}
          out={out}
          unread={
            days.isError && (
              <ReadFailure
                error={days.error}
                message={M.dailyFailed}
                onRetry={() => void days.refetch()}
              />
            )
          }
        />
      )}
    </Card>
  );
}

function WatchBody({
  project,
  w,
  out,
  unread,
}: {
  project: Project;
  w: DriftWatch;
  out: string[];
  /** 날짜별 판정 변화를 읽지 못했다는 안내. 벗어난 날이 있는지 모르는 채로 정상만 말하지 않는다. */
  unread: ReactNode;
}) {
  const action = nextAction(w, out.length > 0);
  const rejected = rejectedDay(w);
  const said = conclusion(w, out);
  const { automaticPass } = useRelease();
  const earning = earningSentences(w);
  const tone = stateTone(said.state);
  return (
    <>
      <div className="drift-watch-state" data-state={said.state}>
        <Pill {...(tone ? { tone } : {})}>{M.states[said.state] ?? said.state}</Pill>
        <p>{said.sentence}</p>
      </div>
      {said.also && <p className="small">{said.also}</p>}
      {unread}
      {!rejected && w.dailyRejections && <p className="small form-error">{w.dailyRejections}</p>}
      {w.issues?.map((issue) => (
        <p key={issue} className="small form-error" role="alert">
          {issue === 'unscored' ? M.issues.unscored(w.unscored ?? null) : M.issues[issue]}
        </p>
      ))}
      {earning.map((line) => (
        <p key={line} className="small">
          {line}
        </p>
      ))}
      {/* 열지 않는 버전의 문장은 이 화면의 상태나 자동 합격 기준 칸이 이미 말했다. 여기서는 상태의 표시만 둔다. */}
      {automaticPass && earning.length > 0 && <p className="small">{M.earning.people}</p>}
      {w.hold?.cause === 'number' && <p className="small">{M.numberLost}</p>}
      {(w.hold?.inputs ?? []).length > 0 ? (
        <p className="small">
          {M.inputs.cause(w.hold!.inputs!.map((i) => inputLabel(i.key, i.name)).join(', '))}
        </p>
      ) : (
        // 입력이 올린 사진 하나뿐이거나 위의 문장이 입력마다의 장수를 이미 말했으면 새로 아는 것이 없다.
        w.input &&
        (w.input !== 'run' || ((w.inputs?.length ?? 0) > 1 && !earning.length)) && (
          <p className="small muted">{M.inputs.shown(inputLabel(w.input, w.inputName))}</p>
        )
      )}
      {w.input && w.unscored !== 0 && !w.issues?.includes('unscored') && (
        <p className="small muted">{M.inputs.unscored(w.unscored ?? null)}</p>
      )}
      {(w.state === 'caution' || w.state === 'held') && (
        <p className="small">
          {w.hold
            ? M.heldSince(formatDateTime(w.hold.placedAt) ?? '', w.hold.photos ?? null)
            : w.changedAt
              ? M.since(formatDateTime(w.changedAt) ?? '')
              : null}{' '}
          {w.windowFrom && w.windowTo && (
            <span className="muted">
              {M.window(formatDateTime(w.windowFrom) ?? '', formatDateTime(w.windowTo) ?? '')}
            </span>
          )}
        </p>
      )}
      {w.chart && (w.state === 'caution' || w.state === 'held' || w.state === 'normal') && (
        <Chart chart={w.chart} />
      )}
      <NextStep project={project} w={w} action={action} unread={!!unread} />
      <Details project={project} w={w} />
    </>
  );
}

function Chart({ chart }: { chart: NonNullable<DriftWatch['chart']> }) {
  const bars = chartBars(chart);
  const name = M.measure.names[chart.key];
  const title = M.chart.title(name);
  const width = 24 * bars.length;
  return (
    <figure className="drift-chart">
      <figcaption className="small">
        <b>{title}</b>
        <span className="drift-legend">
          <span className="drift-key recent" aria-hidden="true" /> {M.chart.recent}
          <span className="drift-key reference" aria-hidden="true" /> {M.chart.reference}
        </span>
      </figcaption>
      <svg
        viewBox={`0 0 ${width} 64`}
        role="img"
        aria-label={`${title}: ${bars
          .map(
            (b) =>
              `${Math.round(b.recent * 100)}% (${M.chart.reference} ${Math.round(b.reference * 100)}%)`,
          )
          .join(', ')}`}
        preserveAspectRatio="none"
      >
        {bars.map((b, i) => (
          <g key={i}>
            <rect
              className="drift-bar"
              x={i * 24 + 4}
              y={60 - b.recentHeight * 56}
              width={16}
              height={b.recentHeight * 56}
            />
            <line
              className="drift-ref"
              x1={i * 24 + 1}
              x2={i * 24 + 23}
              y1={60 - b.referenceHeight * 56}
              y2={60 - b.referenceHeight * 56}
            />
          </g>
        ))}
        <line className="drift-axis" x1={0} x2={width} y1={60} y2={60} />
      </svg>
      <div className="drift-ends small muted" aria-hidden="true">
        <span>{M.chart.low}</span>
        <span>{M.chart.high}</span>
      </div>
      <p className="small muted">{M.chart.caption}</p>
    </figure>
  );
}

function NextStep({
  project,
  w,
  action,
  unread,
}: {
  project: Project;
  w: DriftWatch;
  action: ReturnType<typeof nextAction>;
  unread: boolean;
}) {
  const field = useApi().field!;
  const qc = useQueryClient();
  const build = useMutation({
    mutationFn: () => field.buildReference(project.id),
    onSuccess: (data) => qc.setQueryData(['driftWatch', project.id], data),
  });
  const [released, setReleased] = useState(false);
  const result = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    if (released) result.current?.focus();
  }, [released, w.hold]);
  // 조치할 수 없는 사람에게는 따를 수 없는 지시를 하지 않는다.
  const actions = project.access?.actions;
  const tell = !!actions && !actions.includes('operate') && action !== 'wait' && action !== 'none';
  const text = tell ? M.next.tell : unread && action === 'none' ? M.next.unread : M.next[action];
  const link = tell
    ? null
    : action === 'evidence'
      ? { to: operatePath(project.id, 'drift'), label: M.next.evidenceLink, external: false }
      : action === 'camera'
        ? { to: helpPath('capture-guide'), label: M.next.cameraLink, external: true }
        : action === 'collect'
          ? {
              to: operatePath(project.id, 'model/field'),
              label: M.next.collectLink,
              external: false,
            }
          : action === 'retrain'
            ? { to: `/p/${project.id}/train`, label: M.next.retrainLink, external: false }
            : null;
  return (
    <div className="drift-next" aria-label={M.next.label} role="group">
      <p>
        <b>{M.next.label}</b> {text}{' '}
        {link && (
          <Link className="link" to={link.to} {...(link.external ? { target: '_blank' } : {})}>
            {link.label}
          </Link>
        )}
      </p>
      {action === 'reference' && w.canManage && (
        <div>
          <Button onClick={() => build.mutate()} disabled={build.isPending}>
            {M.build.button}
          </Button>
          {build.isError && (
            <p className="form-error small" role="alert">
              {build.error.message}
            </p>
          )}
        </div>
      )}
      <WithdrawalWarnings projectId={project.id} drift />
      {w.hold && <EarlierPasses key={'passes-' + w.hold.holdId} project={project} w={w} />}
      {w.hold && (
        <Release key={w.hold.holdId} project={project} w={w} onReleased={() => setReleased(true)} />
      )}
      {released && !w.hold && (
        <p className="small" role="status" tabIndex={-1} ref={result}>
          {M.release.done}
        </p>
      )}
    </div>
  );
}

/** 보류하기 전에 나간 자동 합격: 언제부터 몇 장인지 알리고, 담당자가 한 번에 재검으로 보낸다. 저절로 보내지 않는다. */
function EarlierPasses({ project, w }: { project: Project; w: DriftWatch }) {
  const field = useApi().field!;
  const qc = useQueryClient();
  const hold = w.hold!;
  const [open, setOpen] = useState(false);
  const [listed, setListed] = useState(false);
  const count = hold.passes?.photos ?? 0;
  const list = useQuery({
    queryKey: ['driftWatch', project.id, 'passes', hold.holdId, count],
    queryFn: () => field.earlierPasses(project.id),
    enabled: listed && count > 0,
  });
  const send = useMutation({
    mutationFn: () => field.recheckPasses(project.id, hold.holdId),
    onSuccess: (data) => {
      qc.setQueryData(['driftWatch', project.id], data);
      void qc.invalidateQueries({ queryKey: ['operations-status', project.id] });
      setOpen(false);
    },
  });
  const P = M.passes;
  return (
    <div className="stack" role="group" aria-label={P.title}>
      <b>{P.title}</b>
      {!hold.passes && <p className="small">{P.unknown}</p>}
      {(hold.inputs ?? []).map(
        (i) =>
          i.startedAt && (
            <p key={i.key} className="small">
              {P.since(
                inputLabel(i.key, i.name),
                formatDateTime(i.startedAt) ?? '',
                i.estimated ?? false,
              )}
            </p>
          ),
      )}
      {hold.passes && <p className="small">{count ? P.count(count) : P.none}</p>}
      {(hold.passes?.unavailable ?? 0) > 0 && (
        <p className="small">{P.unavailable(hold.passes!.unavailable!)}</p>
      )}
      {hold.recheck && (
        <p className="small" role="status">
          {P.sent(hold.recheck.photos, hold.recheck.actor, formatDateTime(hold.recheck.at) ?? '')}
        </p>
      )}
      {count > 0 && (
        <Fold summary={P.list(count)} onToggle={setListed}>
          {list.isError ? (
            <ReadFailure
              error={list.error}
              message={P.failed}
              onRetry={() => void list.refetch()}
            />
          ) : !list.data ? (
            <p className="small muted">{P.loading}</p>
          ) : (
            <>
              {list.data.total > list.data.photos.length && (
                <p className="small muted">{P.listed(list.data.photos.length, list.data.total)}</p>
              )}
              <table className="data-table compact">
                <caption className="small">{P.title}</caption>
                <thead>
                  <tr>
                    <th scope="col">{P.photo}</th>
                    <th scope="col">{P.input}</th>
                    <th scope="col">{P.part}</th>
                    <th scope="col">{P.at}</th>
                  </tr>
                </thead>
                <tbody>
                  {list.data.photos.map((p) => (
                    <tr key={p.decisionId}>
                      <th scope="row">{p.name}</th>
                      <td>{inputLabel(p.input, p.inputName)}</td>
                      <td>{p.partId}</td>
                      <td>{formatDateTime(p.time)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </Fold>
      )}
      {count > 0 &&
        w.canManage &&
        (open ? (
          <div className="stack">
            <p className="small">{P.body(count)}</p>
            <div className="row">
              <Button variant="primary" onClick={() => send.mutate()} disabled={send.isPending}>
                {P.confirm}
              </Button>
              <Button onClick={() => setOpen(false)}>{P.cancel}</Button>
            </div>
          </div>
        ) : (
          <div>
            <Button onClick={() => setOpen(true)}>{P.open}</Button>
          </div>
        ))}
      {send.isError && (
        <p className="form-error small" role="alert">
          {send.error.message}
        </p>
      )}
    </div>
  );
}

function Release({
  project,
  w,
  onReleased,
}: {
  project: Project;
  w: DriftWatch;
  onReleased: () => void;
}) {
  const field = useApi().field!;
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState('');
  const noteId = useId();
  const trigger = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(false);
  useEffect(() => {
    if (wasOpen.current && !open) trigger.current?.focus();
    wasOpen.current = open;
  }, [open]);
  const release = useMutation({
    mutationFn: () => field.releaseHold(project.id, note.trim(), w.hold!.holdId),
    onSuccess: (data) => {
      qc.setQueryData(['driftWatch', project.id], data);
      void qc.invalidateQueries({ queryKey: ['operations-status', project.id] });
      setOpen(false);
      setNote('');
      onReleased();
    },
  });
  if (!w.canManage) return <p className="small muted">{M.release.manager}</p>;
  if (!open)
    return (
      <div>
        <Button ref={trigger} onClick={() => setOpen(true)}>
          {M.release.open}
        </Button>
      </div>
    );
  return (
    <form
      className="stack drift-release"
      aria-label={M.release.title}
      onSubmit={(e) => {
        e.preventDefault();
        if (note.trim() && !release.isPending) release.mutate();
      }}
    >
      <b>{M.release.title}</b>
      <p className="small">{M.release.body}</p>
      {(w.hold?.passes?.photos ?? 0) > 0 && (
        <p className="small form-error">{M.passes.unsent(w.hold!.passes!.photos)}</p>
      )}
      <label className="field" htmlFor={noteId}>
        <span className="flabel">{M.release.note}</span>
        <textarea
          id={noteId}
          className="input"
          required
          maxLength={500}
          placeholder={M.release.placeholder}
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
      </label>
      {release.isError && (
        <p className="form-error small" role="alert">
          {release.error.message}
        </p>
      )}
      <div className="row">
        <Button type="submit" variant="primary" disabled={!note.trim() || release.isPending}>
          {M.release.confirm}
        </Button>
        <Button onClick={() => setOpen(false)}>{M.release.cancel}</Button>
      </div>
    </form>
  );
}

function Details({ project, w }: { project: Project; w: DriftWatch }) {
  if (w.state === 'no_model') return null;
  const D = M.details;
  return (
    <Fold summary={D.summary} className="drift-details">
      {w.measures.length > 0 && (
        <table className="data-table compact">
          <caption className="small">{D.table}</caption>
          <thead>
            <tr>
              <th scope="col">{D.measure}</th>
              <th scope="col">{D.recent}</th>
              <th scope="col">{D.judgement}</th>
            </tr>
          </thead>
          <tbody>
            {w.measures.map((m) => (
              <tr key={m.key} data-level={m.level ?? 'none'}>
                <th scope="row">{M.measure.names[m.key]}</th>
                <td>
                  {measureDetail(m, w.required)}
                  {m.level != null && m.n != null && M.details.measured(m.n)}
                </td>
                <td>{judgement(m)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <InputTable w={w} />
      <p className="small muted">{D.method}</p>
      {w.reference?.orientationNote && <p className="small">{w.reference.orientationNote}</p>}
      {w.reference && (
        <p className="small muted">
          {D.referenceInfo(
            formatDateTime(w.reference.builtAt) ?? '',
            w.reference.scorePhotos,
            w.reference.inputPhotos,
            w.reference.inputSource === 'training',
          )}
        </p>
      )}
      {w.history.length > 0 && (
        <>
          <b className="small">{D.history}</b>
          <ul className="small">
            {w.history.map((e, i) => (
              <li key={i}>
                {formatDateTime(e.at)}{' '}
                {e.event === 'placed'
                  ? D.events.placed(e.level ?? 2)
                  : e.event === 'released'
                    ? D.events.released(e.actor ?? '', e.note ?? '', e.photos ?? 0)
                    : e.event === 'rechecked'
                      ? D.events.rechecked(
                          e.actor ?? '',
                          e.photos ?? 0,
                          e.unsent ?? 0,
                          e.interrupted ?? false,
                        )
                      : e.event === 'restarted'
                        ? D.events.restarted(e.cause ?? null, formatDateTime(e.backupAt) ?? '')
                        : D.events.designation_cleared()}
              </li>
            ))}
          </ul>
        </>
      )}
      <HoldSettings key={w.settings.revision} project={project} w={w} />
    </Fold>
  );
}

/** 입력마다의 상태와 사진 수. 보류는 운영 모델 전체에 걸린다. */
function InputTable({ w }: { w: DriftWatch }) {
  const I = M.inputs;
  if (!w.inputs?.length) return null;
  return (
    <table className="data-table compact">
      <caption className="small">{I.table}</caption>
      <thead>
        <tr>
          <th scope="col">{I.input}</th>
          <th scope="col">{I.state}</th>
          <th scope="col">{I.photos}</th>
          <th scope="col">{I.pass}</th>
          <th scope="col">{I.last}</th>
        </tr>
      </thead>
      <tbody>
        {w.inputs.map((i) => (
          <tr key={i.key} data-level={i.level ?? 'none'}>
            <th scope="row">{inputLabel(i.key, i.name)}</th>
            <td>{I.states[i.state]}</td>
            <td>
              {I.count(i.photos)}
              {i.unscored > 0 && ` · ${I.unscored(i.unscored)}`}
            </td>
            <td>{i.cleared ? I.cleared : I.clearing(i.photos, w.window)}</td>
            <td>{i.windowTo && formatDateTime(i.windowTo)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function HoldSettings({ project, w }: { project: Project; w: DriftWatch }) {
  const field = useApi().field!;
  const qc = useQueryClient();
  const [value, setValue] = useState<WatchSettings['holdAt']>(w.settings.holdAt);
  const save = useMutation({
    mutationFn: () =>
      field.saveWatch(project.id, { holdAt: value, revision: w.settings.revision ?? 0 }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['driftWatch', project.id] }),
  });
  const S = M.settings;
  if (!w.canManage) return null;
  return (
    <div className="stack">
      <b className="small">{S.title}</b>
      <Segmented
        label={S.title}
        value={value}
        onChange={setValue}
        options={[
          { value: 'severe', label: S.severe },
          { value: 'caution', label: S.caution },
          { value: 'off', label: S.off },
        ]}
      />
      <p className="small muted">{S.note[w.settings.holdAt]}</p>
      <div className="row">
        <Button
          onClick={() => save.mutate()}
          disabled={value === w.settings.holdAt || save.isPending}
        >
          {S.save}
        </Button>
        {save.isSuccess && (
          <span className="small" role="status">
            {S.saved}
          </span>
        )}
        {save.isError && (
          <span className="small form-error" role="alert">
            {save.error.message}
          </span>
        )}
      </div>
    </div>
  );
}
