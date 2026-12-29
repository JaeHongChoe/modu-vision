import { useEffect, useId, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { useApi } from '../../api/context';
import { isRevisionConflict } from '../../api/errors';
import type { DriftAlert, Thresholds } from '../../api/generated';
import { periodicRead } from '../../api/siteRefresh';
import { useOperationDay } from '../../api/operationDay';
import { useProject } from '../../api/hooks';
import { BeforeDesignation } from '../operation/BeforeDesignation';
import { useProjectManager } from '../../api/lifecycleHooks';
import { ApiError } from '../../api/types';
import { Button, LinkButton } from '../../components/Button';
import { Card } from '../../components/Card';
import { Fold } from '../../components/Fold';
import { FormError } from '../../components/FormError';
import { PageHead } from '../../components/PageHeading';
import { Segmented } from '../../components/Segmented';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { TrendChart, TrendSwatch, type TrendSeries } from '../../components/TrendChart';
import { VerdictShape } from '../../components/icons';
import {
  DEFAULT_THRESHOLDS,
  classifiedCount,
  comparedPercent,
  dayLabel,
  limitPercent,
  shiftLimit,
  summarizeWindow,
  verdictMix,
  type Metric,
  type MetricState,
  type MetricSummary,
  type WindowSummary,
} from '../../domain/drift';
import { formatTimeOfDay } from '../../domain/format';
import { dayText } from '../../domain/siteTime';
import { drift as M } from '../../messages.field';
import { trends as TR } from '../../messages.trends';
import { usePageTitle } from '../../usePageTitle';

const SERIES = [
  { key: 'category', label: M.verdict.category, tone: 'category' },
  { key: 'pass', label: M.verdict.pass, tone: 'pass' },
  { key: 'review', label: M.verdict.review, tone: 'review' },
  { key: 'fail', label: M.verdict.fail, tone: 'fail' },
  { key: 'other', label: M.volume.other, tone: 'other' },
] as const satisfies readonly TrendSeries[];
type Period = '7' | '30';
const ALERTS_SHOWN = 5;
const PHOTOS = 8;

export function DriftScreen({ id }: { id: string }) {
  usePageTitle(M.title);
  const service = useApi().field!;
  const canManage = useProjectManager(id);
  const [period, setPeriod] = useState<Period>('7');
  // 현장에서 배운 것은 작업하는 역할만 연다. 보기 전용·검사자는 운영 현황으로 돌아간다.
  const project = useProject(id).data;
  const actions = project?.access?.actions;
  const operate = !actions || actions.includes('operate');
  const calendar = useOperationDay(id);
  const q = useQuery({
    queryKey: ['drift', id, 30],
    queryFn: () => service.drift(id, 30),
    ...periodicRead,
  });
  const day = calendar.data?.legacy ? undefined : calendar.data?.day;
  const last = q.data?.days.at(-1)?.day;
  const previous = Boolean(day && last && day !== last);
  const { refetch } = q;
  useEffect(() => {
    if (previous) void refetch();
  }, [day, previous, refetch]);
  const stale = previous || !!q.error || !!calendar.error || q.isPaused;
  const denied =
    q.error instanceof ApiError &&
    ['forbidden', 'unauthorized', 'not_found', 'http-401', 'http-403', 'http-404'].includes(
      q.error.code,
    );
  const head = (
    <PageHead
      back={
        operate
          ? { to: `/p/${id}/operate/model/field`, label: M.back }
          : { to: `/p/${id}/operate`, label: M.backResult }
      }
      title={M.title}
    >
      <p className="lead">
        {M.lead(q.data?.since ? dayText(q.data.since, { month: 'long', day: 'numeric' }) : null)}{' '}
        <Link className="link" to={`/p/${id}/operate/trends`}>
          {TR.overview.open}
        </Link>
      </p>
      {q.data && stale && !denied && (
        <p className="form-error" role="alert">
          {M.through(q.data.generatedAt, q.data.timeZone, last)}
          {q.error && M.settings.stale}
        </p>
      )}
    </PageHead>
  );
  if (q.error && (!q.data || denied))
    return (
      <section className="screen">
        {head}
        <ErrorBlock message={q.error.message} onRetry={() => void q.refetch()} />
      </section>
    );
  if (!q.data)
    return (
      <section className="screen">
        {head}
        <LoadingBlock />
      </section>
    );
  const report = q.data;
  const t = report.thresholds;
  const days = period === '7' ? report.days.slice(-7) : report.days;
  const s = summarizeWindow(days, t);
  const limits = (
    <ThresholdForm
      key={id}
      thresholds={t}
      canManage={canManage}
      save={(v) => service.save(id, v)}
      refreshError={q.error}
      refresh={() => void q.refetch()}
    />
  );
  const unread = s.unreadable > 0 && (
    <p className="small warn" role="status">
      {M.volume.unreadable(s.unreadable)}
    </p>
  );
  if (!report.activeModelId || !report.days.some((d) => d.volume > 0)) {
    const empty = report.activeModelId ? M.empty.noRecords : M.empty.noModel;
    return (
      <section className="screen">
        {head}
        {unread}
        <Card pad className="notice" aria-labelledby="drift-empty">
          <h2 id="drift-empty" className="h3">
            {empty.title}
          </h2>
          {report.activeModelId ? (
            <p>{empty.body}</p>
          ) : project ? (
            <BeforeDesignation project={project}>
              <p>{empty.body}</p>
              <div className="acts">
                <Link className="btn" to={`/p/${id}/result`}>
                  {M.empty.noModel.action}
                </Link>
              </div>
            </BeforeDesignation>
          ) : (
            <LoadingBlock />
          )}
        </Card>
        {limits}
      </section>
    );
  }
  return (
    <section className="screen">
      <div className="drift-head">
        {head}
        <div className="seg-fit">
          <Segmented<Period>
            label={M.period}
            value={period}
            onChange={setPeriod}
            options={[
              { value: '7', label: M.periods[7]! },
              { value: '30', label: M.periods[30]! },
            ]}
          />
        </div>
      </div>
      {unread}
      <Overview stale={stale} s={s} period={Number(period)} zone={report.timeZone || 'UTC'} />
      <Alerts s={s} period={Number(period)} />
      {limits}
    </section>
  );
}

function StateMark({ state }: { state: MetricState }) {
  return (
    <span className={'state-mark ' + state} aria-hidden="true">
      {state === 'unknown' ? (
        <svg className="shape" viewBox="0 0 16 16" width="14" height="14">
          <path d="M4 8h8" stroke="currentColor" strokeWidth="2.25" strokeLinecap="round" />
        </svg>
      ) : (
        <VerdictShape tone={state === 'out' ? 'recheck' : 'ok'} />
      )}
    </span>
  );
}

/** 값은 있지만 자동 합격을 보류한 날뿐이라 허용 범위와 비교하지 않는 항목 */
const closed = (m: MetricSummary) => m.closedDays > 0 && m.closedDays === m.knownDays;

/** 정상 범위 · 벗어남 · 아직 알 수 없음. 판정색을 쓰지 않고 모양과 굵기로 구별한다. */
function StateBadge({ m }: { m: MetricSummary }) {
  if (m.state === 'out')
    return (
      <span className="pill out">
        <VerdictShape tone="recheck" />
        {M.state.out(m.outDays)}
      </span>
    );
  if (m.state === 'ok')
    return (
      <span className="pill">
        <VerdictShape tone="ok" />
        {M.state.ok}
      </span>
    );
  return <span className="pill quiet">{closed(m) ? M.state.closed : M.state.unknown}</span>;
}

function Overview({
  s,
  period,
  zone,
  stale,
}: {
  stale: boolean;
  s: WindowSummary;
  period: number;
  zone: string;
}) {
  const labels = s.days.map((d) => dayLabel(d.day));
  const start = s.days[0]!.day;
  const sortingOnly = s.volume > 0 && s.volume === s.sortingCount;
  const totals = { ...s.mix, category: s.classified, other: s.otherModels ?? 0 };
  const series = SERIES.filter(({ key }) => {
    if (key === 'category') return s.sortingCount > 0;
    if (key === 'other') return totals.other > 0;
    return !sortingOnly || key === 'review' || totals[key] > 0;
  });
  const values = s.days.map((d) => {
    const counts = { ...verdictMix(d), category: classifiedCount(d), other: d.otherModels ?? 0 };
    return series.map(({ key }) => counts[key]);
  });
  const busiest = s.days.reduce((a, b) => (b.volume > a.volume ? b : a), s.days[0]!);
  const share = (n: number) => M.volume.share(n, s.volume);
  return (
    <Card pad className="stack" aria-labelledby="drift-state">
      <div className="drift-state">
        <StateMark state={s.state} />
        <div>
          <h2 id="drift-state" className="h3">
            {s.state === 'out' ? M.headline.out(s.outCount) : M.headline[s.state]}
          </h2>
          {M.headlineNote[s.state] && <p className="small muted">{M.headlineNote[s.state]}</p>}
        </div>
      </div>
      <MetricTable
        rows={sortingOnly ? s.rates.filter((m) => m.metric !== 'passToFailRate') : s.rates}
        labels={labels}
        period={period}
      />
      <div className="drift-grid">
        <div>
          <h3 className="h4">{M.volume.title}</h3>
          <TrendChart
            kind="bars"
            labels={labels}
            series={series}
            values={values}
            unit="장"
            summary={M.volume.summary(
              period,
              s.volume,
              series.map(({ key, label }) => M.volume.part(label, totals[key])),
            )}
          />
          <div className="trend-axis" aria-hidden="true">
            <span>{dayLabel(s.days[0]!.day, 'short')}</span>
            <span>{dayLabel(s.days.at(-1)!.day, 'short')}</span>
          </div>
        </div>
        <div className="drift-facts">
          <span className="big">{M.volume.total(s.volume)}</span>
          <div className="drift-volume-line small muted">
            <span>{M.volume.perDay(s.volume / Math.max(1, s.days.length))}</span>
            {busiest.volume > 0 && (
              <span>{M.volume.busiest(dayLabel(busiest.day), busiest.volume)}</span>
            )}
          </div>
          <ul className="trend-legend">
            {series.map(({ key, label, tone }) => (
              <li key={key}>
                <TrendSwatch tone={tone} />
                <span className="lbl">
                  {key !== 'category' && key !== 'other' && (
                    <VerdictShape
                      tone={key === 'pass' ? 'ok' : key === 'fail' ? 'bad' : 'recheck'}
                    />
                  )}{' '}
                  {label}
                </span>
                <span className="n">
                  {key === 'other' ? M.volume.count(totals.other) : share(totals[key])}
                </span>
              </li>
            ))}
          </ul>
          {s.categories.length > 0 && (
            <details className="drift-categories small">
              <summary>{M.volume.categories(s.categories.length)}</summary>
              <ul className="trend-legend">
                {s.categories.map(([label, count]) => (
                  <li key={label}>
                    <TrendSwatch tone="category" />
                    <bdi>{label}</bdi>
                    <span className="n">{share(count)}</span>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      </div>
      {s.sortingCount > 0 && (
        <p className="small muted">
          {M.volume.classified(s.sortingCount, s.sortedByPerson)} {M.volume.noPass}
        </p>
      )}
      {!sortingOnly && (
        <p className="small muted">
          {M.overturned(s.reviewed, s.overturned)}
          {s.overturned > 0 && ` ${M.directions(s.passToFail, s.failToPass)}`}
        </p>
      )}
      <details className="adv">
        <summary>
          {M.inputs} <span className="muted small">— {M.inputsNote}</span>
        </summary>
        <div className="body">
          <MetricTable rows={s.inputs} labels={labels} period={period} />
        </div>
      </details>
      <Fold summary={M.method}>
        {!stale && <p className="small">{M.volume.start(start, zone)}</p>}
        {totals.other > 0 && <p className="small">{M.volume.otherNote}</p>}
        <p className="small">{M.closedNote}</p>
        {!sortingOnly && <p className="small">{M.overturnedNote}</p>}
      </Fold>
    </Card>
  );
}

function why(metric: Metric): string {
  return metric === 'reviewRate' || metric === 'passToFailRate'
    ? M.unknownWhy[metric]
    : M.unknownWhy.input;
}

function MetricTable({
  rows,
  labels,
  period,
}: {
  rows: MetricSummary[];
  labels: string[];
  period: number;
}) {
  return (
    <div className="table-scroll">
      <table className="data-table metric-table">
        <caption className="sr">{M.table.caption}</caption>
        <thead>
          <tr>
            <th scope="col">{M.table.metric}</th>
            <th scope="col">{M.table.trend}</th>
            <th scope="col">{M.table.value}</th>
            <th scope="col">{M.table.limit}</th>
            <th scope="col">{M.table.state}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((m) => {
            const value = m.overall ?? m.peak?.value ?? null;
            const text = value == null ? M.noValue : comparedPercent(value, m.limit);
            const scope =
              m.overall != null ? M.overall : m.peak ? M.peak(dayLabel(m.peak.day)) : null;
            const count = m.count && M.fraction(m.count.part, m.count.total);
            return (
              <tr key={m.metric}>
                <th scope="row">
                  {M.metric[m.metric]}
                  <span className="help">{M.help[m.metric]}</span>
                </th>
                <td>
                  <TrendChart
                    kind="rate"
                    labels={labels}
                    values={m.daily}
                    limit={m.limit}
                    format={(v) => comparedPercent(v, m.limit)}
                    summary={M.rateSummary(
                      M.metric[m.metric],
                      period,
                      [scope, text, count].filter(Boolean).join(', '),
                      limitPercent(m.limit),
                    )}
                  />
                </td>
                <td className="val">
                  {text}
                  {count && <small>{count}</small>}
                  {scope && <small>{scope}</small>}
                </td>
                <td className="val">{M.limit(limitPercent(m.limit))}</td>
                <td>
                  <StateBadge m={m} />
                  {m.state === 'unknown' && !closed(m) && (
                    <span className="why">{why(m.metric)}</span>
                  )}
                  {m.closedDays > 0 && (
                    <span className="why">{M.closed(m.closedDays, closed(m))}</span>
                  )}
                  {m.missingDays > 0 && m.knownDays > 0 && (
                    <span className="why">{M.missing(m.missingDays)}</span>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function Alerts({ s, period }: { s: WindowSummary; period: number }) {
  const [all, setAll] = useState(false);
  const shown = all ? s.alerts : s.alerts.slice(0, ALERTS_SHOWN);
  return (
    <Card pad className="stack" aria-labelledby="drift-alerts">
      <div className="card-head">
        <div>
          <h2 id="drift-alerts" className="h3">
            {M.alerts.title}
          </h2>
        </div>
      </div>
      {s.alerts.length === 0 ? (
        <p className="muted">{M.alerts.empty(period)}</p>
      ) : (
        <>
          <ul className="alert-list">
            {shown.map(({ day, alert }) => (
              <AlertItem key={day + alert.metric} day={day} alert={alert} />
            ))}
          </ul>
          {s.alerts.length > ALERTS_SHOWN && (
            <div>
              <LinkButton onClick={() => setAll(!all)}>
                {all ? M.alerts.showFewer : M.alerts.showAll(s.alerts.length)}
              </LinkButton>
            </div>
          )}
        </>
      )}
    </Card>
  );
}

function AlertItem({ day, alert }: { day: string; alert: DriftAlert }) {
  const [offset, setOffset] = useState(0);
  const name = M.metric[alert.metric as Metric] ?? alert.metric;
  const total = alert.evidence.length;
  return (
    <li>
      <div className="alert-head">
        <span className="day">{dayLabel(day)}</span>
        <strong>
          {M.alerts.line(
            name,
            comparedPercent(alert.value, alert.threshold),
            limitPercent(alert.threshold),
          )}
        </strong>
        <span className="small muted">{total ? M.alerts.photos(total) : M.alerts.noPhotos}</span>
      </div>
      {total > 0 && (
        <ul className="evidence">
          {alert.evidence.slice(offset, offset + PHOTOS).map((e, i) => (
            <li key={e.decisionId}>
              {e.imageUrl ? (
                <a href={e.imageUrl} target="_blank" rel="noreferrer">
                  <img
                    loading="lazy"
                    src={e.imageUrl}
                    alt={M.alerts.alt(offset + i + 1)}
                    width={88}
                    height={66}
                  />
                </a>
              ) : (
                <span className="missing">{M.alerts.notKept}</span>
              )}
            </li>
          ))}
        </ul>
      )}
      {total > PHOTOS && (
        <div className="pager">
          <Button size="sm" disabled={offset === 0} onClick={() => setOffset(offset - PHOTOS)}>
            {M.alerts.prev}
          </Button>
          <span>{M.alerts.range(offset + 1, Math.min(offset + PHOTOS, total), total)}</span>
          <Button
            size="sm"
            disabled={offset + PHOTOS >= total}
            onClick={() => setOffset(offset + PHOTOS)}
          >
            {M.alerts.next}
          </Button>
        </div>
      )}
    </li>
  );
}

const FIELDS = ['reviewRate', 'passToFailRate', 'inputRelativeChange'] as const;
type LimitKey = (typeof FIELDS)[number];
type Draft = { revision: number; fields: Partial<Record<LimitKey, string>> };

function ThresholdForm({
  thresholds,
  canManage,
  save,
  refresh,
  refreshError,
}: {
  thresholds: Thresholds;
  canManage: boolean;
  save: (v: Thresholds) => Promise<Thresholds>;
  refresh: () => void;
  refreshError: Error | null;
}) {
  const uid = useId();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [receipt, setReceipt] = useState<{ limits: Thresholds; time: string } | null>(null);
  const mutation = useMutation({
    mutationFn: save,
    onSuccess: (limits) => {
      setReceipt({ limits, time: formatTimeOfDay(new Date().toISOString()) ?? '' });
      setDraft(null);
      refresh();
    },
    onError: (error) => {
      if (isRevisionConflict(error)) refresh();
    },
  });
  const t =
    receipt && (receipt.limits.revision ?? 0) > (thresholds.revision ?? 0)
      ? receipt.limits
      : thresholds;
  const revision = t.revision ?? 0;
  const changed = draft !== null && draft.revision !== revision;
  const conflict = changed || isRevisionConflict(mutation.error);
  const disabled = mutation.isPending || conflict || !!refreshError || !draft;
  const value = (k: LimitKey) => t[k] ?? DEFAULT_THRESHOLDS[k];
  const note = M.settings.note(
    limitPercent(value('reviewRate')),
    limitPercent(value('passToFailRate')),
    limitPercent(value('inputRelativeChange')),
  );
  const saved = !draft && receipt?.limits.revision === revision && M.settings.saved(receipt.time);
  const status = mutation.isPending ? M.settings.saving : draft ? M.settings.dirty : saved;
  function edit(k: LimitKey, input: string) {
    if (!conflict) mutation.reset();
    const fields = { ...draft?.fields, [k]: input };
    if (!conflict && input === String(shiftLimit(value(k), 2))) delete fields[k];
    setDraft(Object.keys(fields).length ? { revision: draft?.revision ?? revision, fields } : null);
  }
  return (
    <details className="adv">
      <summary>
        {M.settings.summary} <span className="muted small">— {note}</span>
        {draft && <span className="small drift-closed"> · {status}</span>}
      </summary>
      <div className="body stack">
        <p className="small muted">{M.settings.lead}</p>
        {refreshError && <ErrorBlock message={refreshError.message} onRetry={refresh} />}
        {canManage ? (
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault();
              if (!draft || disabled) return;
              const update: Thresholds = { revision: draft.revision };
              for (const k of FIELDS) {
                const input = draft.fields[k];
                if (input !== undefined) update[k] = shiftLimit(Number(input), -2);
              }
              mutation.mutate(update);
            }}
          >
            <div className="form-rows">
              {FIELDS.map((k) => (
                <FieldRow
                  key={k}
                  id={uid + k}
                  k={k}
                  value={draft?.fields[k] ?? String(shiftLimit(value(k), 2))}
                  onEdit={(input) => edit(k, input)}
                  readOnly={mutation.isPending}
                />
              ))}
            </div>
            {draft && conflict && !refreshError && (
              <div className="stack">
                {changed ? (
                  <>
                    <FormError>{M.settings.conflict}</FormError>
                    <p>
                      {M.settings.latest} · {note}
                    </p>
                    <div className="acts">
                      <Button
                        variant="primary"
                        onClick={() => {
                          setDraft({ ...draft, revision });
                          mutation.reset();
                        }}
                      >
                        {M.settings.compare}
                      </Button>
                    </div>
                  </>
                ) : (
                  <p role="status">{M.settings.refreshing}</p>
                )}
              </div>
            )}
            <div className="form-actions">
              <Button type="submit" variant={disabled ? 'default' : 'primary'} disabled={disabled}>
                {M.settings.save}
              </Button>
              {draft && !mutation.isPending && (
                <Button
                  onClick={() => {
                    setDraft(null);
                    setReceipt(null);
                    mutation.reset();
                    refresh();
                  }}
                >
                  {M.settings.discard}
                </Button>
              )}
              {mutation.error && !conflict ? (
                <FormError>{mutation.error.message}</FormError>
              ) : (
                status && (
                  <span
                    className={'save-line small ' + (saved ? 'form-ok' : 'muted')}
                    role="status"
                  >
                    {status}
                  </span>
                )
              )}
            </div>
          </form>
        ) : (
          <p className="small">{M.settings.readOnly}</p>
        )}
      </div>
    </details>
  );
}

function FieldRow({
  id,
  k,
  value,
  onEdit,
  readOnly,
}: {
  id: string;
  k: LimitKey;
  value: string;
  onEdit: (value: string) => void;
  readOnly: boolean;
}) {
  return (
    <>
      <label className="form-label" htmlFor={id}>
        {M.settings.fields[k]}
      </label>
      <div className="form-control">
        <span className="unit-input">
          <input
            id={id}
            name={k}
            className="input num"
            type="number"
            min="0"
            max={k === 'inputRelativeChange' ? undefined : 100}
            step="any"
            required
            readOnly={readOnly}
            value={value}
            onChange={(event) => onEdit(event.target.value)}
            aria-describedby={id + '-hint'}
          />
          <span>%</span>
        </span>
        <p className="hint" id={id + '-hint'}>
          {M.settings.hints[k]}
        </p>
      </div>
    </>
  );
}
