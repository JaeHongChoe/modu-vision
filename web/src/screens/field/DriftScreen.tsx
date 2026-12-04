import { useId, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { useApi } from '../../api/context';
import type { DriftAlert, Thresholds } from '../../api/generated';
import { useProject } from '../../api/hooks';
import { useProjectManager } from '../../api/lifecycleHooks';
import { Button, LinkButton } from '../../components/Button';
import { Card } from '../../components/Card';
import { FormError } from '../../components/FormError';
import { PageHeading } from '../../components/PageHeading';
import { Segmented } from '../../components/Segmented';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { TrendChart, TrendSwatch, type TrendSeries } from '../../components/TrendChart';
import { VerdictShape } from '../../components/icons';
import {
  DEFAULT_THRESHOLDS,
  dayLabel,
  percent,
  summarizeWindow,
  verdictMix,
  type Metric,
  type MetricState,
  type MetricSummary,
  type WindowSummary,
} from '../../domain/drift';
import { formatTimeOfDay } from '../../domain/format';
import { drift as M } from '../../messages.field';
import { usePageTitle } from '../../usePageTitle';

const SERIES: TrendSeries[] = [
  { key: 'pass', label: M.verdict.pass, tone: 'pass' },
  { key: 'review', label: M.verdict.review, tone: 'review' },
  { key: 'fail', label: M.verdict.fail, tone: 'fail' },
];
type Period = '7' | '30';
const ALERTS_SHOWN = 5;
const PHOTOS = 8;

export function DriftScreen({ id }: { id: string }) {
  usePageTitle(M.title);
  const service = useApi().field!;
  const canManage = useProjectManager(id);
  const [period, setPeriod] = useState<Period>('7');
  // 현장에서 배운 것은 작업하는 역할만 연다. 보기 전용·검사자는 확인하고 쓰기로 돌아간다.
  const actions = useProject(id).data?.access?.actions;
  const operate = !actions || actions.includes('operate');
  const q = useQuery({ queryKey: ['drift', id, 30], queryFn: () => service.drift(id, 30) });
  const head = (
    <div className="page-head">
      <Link className="crumb" to={operate ? `/p/${id}/result/field` : `/p/${id}/result`}>
        {operate ? M.back : M.backResult}
      </Link>
      <PageHeading>{M.title}</PageHeading>
      <p className="lead">{M.lead}</p>
    </div>
  );
  if (q.error)
    return (
      <section className="screen page-md">
        {head}
        <ErrorBlock message={q.error.message} onRetry={() => void q.refetch()} />
      </section>
    );
  if (!q.data)
    return (
      <section className="screen page-md">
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
      thresholds={t}
      canManage={canManage}
      save={(v) => service.save(id, v)}
      onSaved={() => void q.refetch()}
    />
  );
  if (!report.activeModelId || !report.days.some((d) => d.volume > 0)) {
    const empty = report.activeModelId ? M.empty.noRecords : M.empty.noModel;
    return (
      <section className="screen page-md">
        {head}
        <Card pad className="notice" aria-labelledby="drift-empty">
          <h2 id="drift-empty" className="h3">
            {empty.title}
          </h2>
          <p>{empty.body}</p>
          {!report.activeModelId && (
            <div className="acts">
              <Link className="btn" to={`/p/${id}/result`}>
                {M.empty.noModel.action}
              </Link>
            </div>
          )}
        </Card>
        {limits}
      </section>
    );
  }
  return (
    <section className="screen page-md">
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
      <Overview s={s} period={Number(period)} />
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
  return <span className="pill quiet">{M.state.unknown}</span>;
}

function Overview({ s, period }: { s: WindowSummary; period: number }) {
  const labels = s.days.map((d) => dayLabel(d.day));
  const values = s.days.map((d) => {
    const m = verdictMix(d);
    return [m.pass, m.review, m.fail];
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
          <p className="small muted">{M.headlineNote[s.state]}</p>
        </div>
      </div>
      <div className="drift-grid">
        <div>
          <h3 className="h4">{M.volume.title}</h3>
          <TrendChart
            kind="bars"
            labels={labels}
            series={SERIES}
            values={values}
            unit="장"
            summary={M.volume.summary(period, s.volume, s.mix.pass, s.mix.review, s.mix.fail)}
          />
          <div className="trend-axis" aria-hidden="true">
            <span>{dayLabel(s.days[0]!.day, 'short')}</span>
            <span>{dayLabel(s.days.at(-1)!.day, 'short')}</span>
          </div>
        </div>
        <div className="drift-facts">
          <span className="big">{M.volume.total(s.volume)}</span>
          <span className="small muted">
            {M.volume.perDay(s.volume / Math.max(1, s.days.length))}
            {busiest.volume > 0 && ` · ${M.volume.busiest(dayLabel(busiest.day), busiest.volume)}`}
          </span>
          <ul className="trend-legend">
            <li>
              <TrendSwatch tone="pass" />
              <span className="lbl">
                <VerdictShape tone="ok" /> {M.verdict.pass}
              </span>
              <span className="n">{share(s.mix.pass)}</span>
            </li>
            <li>
              <TrendSwatch tone="review" />
              <span className="lbl">
                <VerdictShape tone="recheck" /> {M.verdict.review}
              </span>
              <span className="n">{share(s.mix.review)}</span>
            </li>
            <li>
              <TrendSwatch tone="fail" />
              <span className="lbl">
                <VerdictShape tone="bad" /> {M.verdict.fail}
              </span>
              <span className="n">{share(s.mix.fail)}</span>
            </li>
          </ul>
        </div>
      </div>
      <MetricTable rows={s.rates} labels={labels} period={period} />
      <p className="small muted">
        {M.overturned(s.reviewed, s.overturned)}
        {s.reviewed > 0 && ` ${M.directions(s.passToFail, s.failToPass)}`}
      </p>
      <details className="adv">
        <summary>
          {M.inputs} <span className="muted small">— {M.inputsNote}</span>
        </summary>
        <div className="body">
          <MetricTable rows={s.inputs} labels={labels} period={period} />
        </div>
      </details>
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
            const text = value == null ? M.noValue : percent(value);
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
                    format={percent}
                    summary={M.rateSummary(M.metric[m.metric], period, text, percent(m.limit))}
                  />
                </td>
                <td className="val">
                  {text}
                  {value != null && (
                    <small>{m.overall != null ? M.overall : M.peak(dayLabel(m.peak!.day))}</small>
                  )}
                </td>
                <td className="val">{M.limit(percent(m.limit))}</td>
                <td>
                  <StateBadge m={m} />
                  {m.state === 'unknown' && <span className="why">{why(m.metric)}</span>}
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
          <p className="small muted">{M.alerts.lead}</p>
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
        <strong>{M.alerts.line(name, percent(alert.value), percent(alert.threshold))}</strong>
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
const asPercent = (v: number) => Math.round(v * 10000) / 100;

function ThresholdForm({
  thresholds: t,
  canManage,
  save,
  onSaved,
}: {
  thresholds: Thresholds;
  canManage: boolean;
  save: (v: Thresholds) => Promise<unknown>;
  onSaved: () => void;
}) {
  const uid = useId();
  const [done, setDone] = useState('');
  const mutation = useMutation({
    mutationFn: save,
    onSuccess: () => {
      setDone(M.settings.saved(formatTimeOfDay(new Date().toISOString()) ?? ''));
      onSaved();
    },
  });
  const value = (k: (typeof FIELDS)[number]) => t[k] ?? DEFAULT_THRESHOLDS[k];
  return (
    <details className="adv">
      <summary>
        {M.settings.summary}{' '}
        <span className="muted small">
          —{' '}
          {M.settings.note(
            percent(value('reviewRate')),
            percent(value('passToFailRate')),
            percent(value('inputRelativeChange')),
          )}
        </span>
      </summary>
      <div className="body stack">
        <p className="small muted">{M.settings.lead}</p>
        {canManage ? (
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault();
              const form = new FormData(e.currentTarget);
              mutation.mutate(
                Object.fromEntries(FIELDS.map((k) => [k, Number(form.get(k)) / 100])) as Thresholds,
              );
            }}
          >
            <div className="form-rows">
              {FIELDS.map((k) => (
                <FieldRow key={k} id={uid + k} k={k} value={asPercent(value(k))} />
              ))}
            </div>
            <div className="form-actions">
              <Button type="submit" disabled={mutation.isPending}>
                {M.settings.save}
              </Button>
              {mutation.error ? (
                <FormError>{mutation.error.message}</FormError>
              ) : (
                (mutation.isPending || done) && (
                  <span
                    className={'save-line small ' + (mutation.isPending ? 'muted' : 'form-ok')}
                    role="status"
                  >
                    {mutation.isPending ? M.settings.saving : done}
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

function FieldRow({ id, k, value }: { id: string; k: (typeof FIELDS)[number]; value: number }) {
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
            defaultValue={value}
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
