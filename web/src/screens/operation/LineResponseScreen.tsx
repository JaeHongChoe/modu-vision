import { useId, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ApiError, useApi, useRelease, type Project } from '../../api';
import {
  useLineResponse,
  type LineResponse,
  type LineResponseCounts,
  type LineResponseQuery,
  type LineResponseKey,
} from '../../api/lineResponse';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { LineNote } from '../../components/ReleaseNote';
import { PageHead } from '../../components/PageHeading';
import { Segmented } from '../../components/Segmented';
import { LoadingBlock } from '../../components/StateMessage';
import { useToast } from '../../components/Toast';
import { exportFileName, saveBlob } from '../../domain/download';
import {
  assumedOf,
  complete,
  cycleText,
  durationMs,
  gapsByReason,
  mainMiss,
  overLimit,
  paceText,
} from '../../domain/lineResponse';
import { operationStamp } from '../../domain/operationTime';
import { rateText } from '../../domain/trends';
import { lineResponse as T } from '../../messages.lineResponse';
import { area as A } from '../../messages.operation';
import { usePageTitle } from '../../usePageTitle';
import { helpPath } from '../help/manual';
import { ReadFailure } from '../StorageReadNotice';
import { operatePath } from './paths';

const PERIODS = [1, 24, 168, 720];
const GAPS_SHOWN = 3;
const RESULTS = ['judged', 'late', 'busy', 'timeout', 'limited', 'failed', 'resent'] as const;

export function LineResponseLink({ projectId }: { projectId: string }) {
  const offered = useRelease().line;
  return useApi().lineResponse && offered ? (
    <Link className="link" to={operatePath(projectId, 'line-response')}>
      {T.open}
    </Link>
  ) : null;
}

/**
 * 운영 → 현황 → 라인 응답 시간. 라인 요청을 제시간에 판정한 것과 판정하지 않고 답한 것(바쁨, 기한 초과, 재전송, 거절)으로
 * 나누고, 시간은 판정한 요청만으로 보인다. 분모는 늘 전체 요청 하나다.
 * 기록이 빠졌을 수 있는 기간에는 언제 왜인지 적고, 비율도 전체 수도 전부 제시간이라는 말도 적지 않는다.
 */
export function LineResponseScreen({ project }: { project: Project }) {
  usePageTitle(T.title, project.name);
  if (useRelease().line) return <OfferedLineResponse project={project} />;
  return (
    <section className="screen">
      <PageHead
        back={{ to: operatePath(project.id), label: T.back }}
        above={A.eyebrow(project.name)}
        title={T.title}
      />
      <LineNote />
    </section>
  );
}

function OfferedLineResponse({ project }: { project: Project }) {
  const [params, setParams] = useSearchParams();
  const available = Boolean(useApi().lineResponse);
  const asked = Number(params.get('hours'));
  const hours = PERIODS.includes(asked) ? asked : 24;
  const assumed = assumedOf(params.get('assumed') ?? '') ?? undefined;
  const query = { hours, ...(assumed === undefined ? {} : { assumedSeconds: assumed }) };
  const q = useLineResponse(project.id, query);
  const set = (name: string, value: string | undefined) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (value === undefined) next.delete(name);
        else next.set(name, value);
        return next;
      },
      { replace: true },
    );
  const head = (
    <PageHead
      back={{ to: operatePath(project.id), label: T.back }}
      above={A.eyebrow(project.name)}
      title={T.title}
      lead={
        <>
          {T.lead}{' '}
          <Link className="link" to={helpPath('line-response')} target="_blank">
            {T.manual}
          </Link>
        </>
      }
    />
  );
  if (!available)
    return (
      <section className="screen">
        {head}
        <p className="muted">{T.unavailable}</p>
      </section>
    );
  const data = q.error ? undefined : q.data;
  return (
    <section className="screen">
      <div className="drift-head">
        {head}
        <div className="seg-fit">
          <Segmented<string>
            label={T.period}
            value={String(hours)}
            onChange={(v) => set('hours', v)}
            options={PERIODS.map((p) => ({ value: String(p), label: T.periods[p]! }))}
          />
        </div>
      </div>
      <div className="stack">
        {q.error ? (
          <ReadFailure
            block
            standalone
            error={q.error}
            projectId={project.id}
            message={q.error.message}
            onRetry={() => void q.refetch()}
          />
        ) : !data ? (
          <LoadingBlock text={T.loading} />
        ) : (
          <LineResponseView
            data={data}
            assume={
              data.withoutDeadline > 0 && (
                <AssumedForm
                  key={assumed ?? ''}
                  value={assumed}
                  data={data}
                  onApply={(v) => set('assumed', v === undefined ? undefined : String(v))}
                />
              )
            }
            footer={<Download project={project} query={query} data={data} />}
          />
        )}
      </div>
    </section>
  );
}

/** 기한을 보내지 않은 요청이 있을 때만 보인다. 기한을 보낸 요청에는 쓰이지 않는 가정이다. */
function AssumedForm({
  value,
  data,
  onApply,
}: {
  value: number | undefined;
  data: LineResponse;
  onApply: (v: number | undefined) => void;
}) {
  const id = useId();
  const [text, setText] = useState(value === undefined ? '' : String(value));
  const [invalid, setInvalid] = useState(false);
  return (
    <form
      className="line-limit"
      onSubmit={(event) => {
        event.preventDefault();
        const next = assumedOf(text);
        setInvalid(next === null);
        if (next !== null) onApply(next);
      }}
    >
      <div className="row">
        <label className="row">
          <span className="small">{T.assumed.label}</span>
          <input
            className="input"
            inputMode="decimal"
            autoComplete="off"
            placeholder={String(data.assumedSeconds)}
            value={text}
            aria-invalid={invalid}
            aria-describedby={id}
            onChange={(event) => setText(event.target.value)}
          />
        </label>
        <Button type="submit" size="sm">
          {T.assumed.apply}
        </Button>
      </div>
      <p
        id={id}
        className={invalid ? 'form-error' : 'small muted'}
        role={invalid ? 'alert' : undefined}
      >
        {invalid ? T.assumed.invalid : T.assumed.help(data.withoutDeadline)}
      </p>
    </form>
  );
}

function Download({
  project,
  query,
  data,
}: {
  project: Project;
  query: LineResponseQuery;
  data: LineResponse;
}) {
  const api = useApi().lineResponse;
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  if (!data.totals && !data.commissioning && (complete(data) || data.state === 'none')) return null;
  return (
    <div className="row">
      <Button
        size="sm"
        disabled={busy}
        aria-busy={busy}
        onClick={async () => {
          setBusy(true);
          try {
            saveBlob(
              await api!.csv(project.id, query),
              exportFileName(project.name, T.fileKind, 'csv'),
            );
          } catch (error) {
            toast(error instanceof ApiError ? error.message : T.downloadFailed);
          } finally {
            setBusy(false);
          }
        }}
      >
        {T.download}
      </Button>
    </div>
  );
}

export function LineResponseView({
  data,
  assume,
  footer,
}: {
  data: LineResponse;
  assume?: React.ReactNode;
  footer?: React.ReactNode;
}) {
  const stamp = (at: string) => operationStamp(at, data.timeZone) ?? at;
  const t = data.totals;
  // 기록을 시작한 적이 없는 프로젝트에는 빠진 것이 없다.
  const unused = data.state === 'none' && data.incomplete.every((gap) => gap.reason === 'start');
  const empty = unused ? T.empty.none : complete(data) ? T.empty.period : T.empty.lost;
  return (
    <>
      <div className="small muted">
        <div>{T.range(stamp(data.start), stamp(data.end), data.timeZone)}</div>
        {data.commissioning > 0 && <div>{T.commissioning(data.commissioning)}</div>}
      </div>
      {!complete(data) && !unused && (
        <div role="alert" className="prelabel-note warn line-gaps">
          <p>{T.incomplete.title}</p>
          <ul>
            {gapsByReason(data.incomplete).map(([reason, gaps]) => (
              <li key={reason}>
                <b>
                  {gaps
                    .slice(0, GAPS_SHOWN)
                    .map((gap) => T.incomplete.range(stamp(gap.start), stamp(gap.end)))
                    .join(', ')}
                  {gaps.length > GAPS_SHOWN && ` ${T.incomplete.more(gaps.length - GAPS_SHOWN)}`}
                </b>{' '}
                {T.incomplete.reasons[reason]}
              </li>
            ))}
          </ul>
        </div>
      )}
      {data.lines
        .filter((line) => overLimit(line.cycleMs, data.keyLimitPerMinute))
        .map((line) => (
          <p key={line.keyId} role="alert" className="prelabel-note warn">
            {T.overLimit(
              lineName(line),
              cycleText(line.cycleMs!),
              paceText(line.cycleMs!),
              data.keyLimitPerMinute,
              durationMs(60_000 / data.keyLimitPerMinute),
            )}
          </p>
        ))}
      {!t ? (
        <Card pad className="notice" aria-labelledby="line-empty">
          <h2 id="line-empty" className="h3">
            {empty.title}
          </h2>
          <p>{empty.body}</p>
        </Card>
      ) : (
        <>
          {assume}
          <Summary t={t} data={data} />
          <Times t={t} data={data} />
          {data.lines.length > 1 && <Lines data={data} />}
        </>
      )}
      <p className="small muted">{T.retention(data.retentionDays, data.retentionRows)}</p>
      {footer}
    </>
  );
}

const lineName = (line: LineResponseKey) => line.keyName ?? T.lines.unnamed(line.keyId.slice(0, 8));

function Summary({ t, data }: { t: LineResponseCounts; data: LineResponse }) {
  const cause = mainMiss(t);
  const R = T.results;
  // 빠진 요청이 있을 수 있으면 분모가 없다. 비율 대신 기록된 건수만 보인다.
  const all = complete(data) ? t.requests : null;
  const headline = (name: 'judged' | 'busy', label: string) => (
    <p className="line-rate" data-testid={name === 'judged' ? 'line-on-time' : 'line-busy'}>
      <b>{all === null ? T.count(t[name]) : rateText(t[name] / all)}</b>
      <span>
        {label} · {all === null ? T.recorded(t[name]) : T.of(t[name], all)}
      </span>
    </p>
  );
  return (
    <Card pad className="stack" role="region" aria-labelledby="line-summary">
      <div className="row between">
        <h2 id="line-summary" className="h3">
          {cause ? T.headline.some : all === null ? T.headline.unknown : T.headline.all}
        </h2>
        <span className="small muted">
          {data.withoutDeadline
            ? T.headline.basisAssumed(data.withoutDeadline, data.assumedSeconds)
            : T.headline.basisOwn}
        </span>
      </div>
      {headline('judged', T.headline.onTime)}
      {headline('busy', R.names.busy)}
      {cause && (
        <p>
          {all === null && T.recordedOnly}
          {T.next[cause]}
        </p>
      )}
      <div className="table-scroll">
        <table className="data-table trends-table line-results">
          <caption className="sr">{R.title}</caption>
          <thead>
            <tr>
              <th scope="col">{R.kind}</th>
              <th scope="col" className="num">
                {R.amount}
              </th>
              {all !== null && (
                <th scope="col" className="num">
                  {R.share}
                </th>
              )}
              <th scope="col">{R.meaning}</th>
            </tr>
          </thead>
          <tbody>
            {RESULTS.map((name) => (
              <tr key={name}>
                <th scope="row">{R.names[name]}</th>
                <td className="num">{T.count(t[name])}</td>
                {all !== null && <td className="num">{rateText(t[name] / all)}</td>}
                <td className="small">{R.notes[name]}</td>
              </tr>
            ))}
            {all !== null && (
              <tr className="total">
                <th scope="row">{R.total}</th>
                <td className="num">{T.count(all)}</td>
                <td className="num">{rateText(1)}</td>
                <td />
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {all !== null && <p className="small muted">{R.rounding}</p>}
    </Card>
  );
}

function Times({ t, data }: { t: LineResponseCounts; data: LineResponse }) {
  const M = T.times;
  const cell = (label: string, value: number | null, need: number) => (
    <div role="listitem">
      <b>{value !== null ? durationMs(value) : t.timed ? M.few : M.none}</b>
      <span>{label}</span>
      {value === null && <small className="muted">{M.need(need, t.timed)}</small>}
    </div>
  );
  return (
    <Card pad className="stack" role="region" aria-labelledby="line-times">
      <div>
        <h2 id="line-times" className="h3">
          {M.title}
        </h2>
        <p className="small muted">{M.basis(t.timed)}</p>
      </div>
      <div className="stat-row line-times" role="list">
        {cell(M.median, t.medianMs, data.minimumMedian)}
        {cell(M.p95, t.p95Ms, data.minimumP95)}
        {cell(M.max, t.maxMs, 1)}
        <div role="listitem">
          <b>{t.spacingMs === null ? M.few : durationMs(t.spacingMs)}</b>
          <span>{M.spacing}</span>
          <small className="muted">{t.spacingMs === null ? M.spacingFew : M.spacingNote}</small>
        </div>
      </div>
    </Card>
  );
}

function Lines({ data }: { data: LineResponse }) {
  const L = T.lines;
  const R = T.results.names;
  const whole = complete(data);
  const ms = (v: number | null) => (v === null ? T.times.few : durationMs(v));
  return (
    <Card pad className="stack" role="region" aria-labelledby="line-each">
      <h2 id="line-each" className="h3">
        {L.title}
      </h2>
      <div className="table-scroll">
        <table className="data-table trends-table min-wide line-each">
          <caption className="sr">{L.title}</caption>
          <thead>
            <tr>
              <th scope="col">{L.name}</th>
              {[
                ...(whole ? [L.requests] : []),
                ...RESULTS.map((name) => R[name]),
                L.cycle,
                T.times.median,
                T.times.p95,
                T.times.max,
              ].map((label) => (
                <th key={label} scope="col" className="num">
                  {label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.lines.map((row) => (
              <tr key={row.keyId}>
                <th scope="row">{lineName(row)}</th>
                {row.requests !== null && whole && <td className="num">{T.count(row.requests)}</td>}
                {RESULTS.map((name) => (
                  <td key={name} className="num">
                    {T.count(row[name])}
                    {name === 'judged' &&
                      row.requests !== null &&
                      whole &&
                      ` (${rateText(row.judged / row.requests)})`}
                  </td>
                ))}
                <td className="num">
                  {row.cycleMs === null ? T.times.few : cycleText(row.cycleMs)}
                </td>
                <td className="num">{ms(row.medianMs)}</td>
                <td className="num">{ms(row.p95Ms)}</td>
                <td className="num">{row.maxMs === null ? T.times.none : durationMs(row.maxMs)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!whole && <p className="small muted">{L.lost}</p>}
    </Card>
  );
}
