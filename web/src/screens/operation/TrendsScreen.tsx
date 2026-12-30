import { PartialTrends, PendingNotice } from './PartialTrends';
import { HeldRecords } from './HeldRecords';
import { useId, useState, useRef } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import type { HoldComparison, MissEvidence, OperationTrends } from '../../api/generated';
import { useOperationTrends } from '../../api/trendsHooks';
import type { Project } from '../../api';
import { useApi } from '../../api/context';
import { Button, LinkButton } from '../../components/Button';
import { Card } from '../../components/Card';
import { Fold } from '../../components/Fold';
import { PageHead } from '../../components/PageHeading';
import { ParetoChart, type ParetoBar } from '../../components/ParetoChart';
import { Segmented } from '../../components/Segmented';
import { LoadingBlock } from '../../components/StateMessage';
import { ReadFailure } from '../StorageReadNotice';
import { TrendAxisChart, type AxisSeries } from '../../components/TrendAxisChart';
import { TrendSwatch } from '../../components/TrendChart';
import { VerdictShape } from '../../components/icons';
import {
  OTHER,
  PERIODS,
  countText,
  daysWithoutMiss,
  dayName,
  grainFor,
  holdState,
  paretoRows,
  pendingShare,
  pointName,
  rateText,
  noYieldDrawn,
  yieldText,
  rateTick,
  recordsQuery,
  trendPoints,
  vitalFew,
  weekTick,
  type ParetoRow,
  type TrendPoint,
} from '../../domain/trends';
import { area as A } from '../../messages.operation';
import { countScope } from '../../messages.counts';
import { designatedModel } from '../../messages.designated';
import { trends as T, search as S } from '../../messages.trends';
import { usePageTitle } from '../../usePageTitle';
import { operatePath } from './paths';
import { yieldBasis } from './TrendsSummary';
import { useOperatingModel } from './useOperatingModel';

const VOLUME: AxisSeries[] = [
  { key: 'passed', label: T.series.passed, tone: 'pass' },
  { key: 'pending', label: T.series.pending, tone: 'review' },
  { key: 'failed', label: T.series.failed, tone: 'fail' },
];

// 도우미가 조회한 기간도 같은 일수로 연다. 기본 선택지는 바꾸지 않는다.
const periodOf = (text: string | null) =>
  text && /^[1-9]\d{0,2}$/.test(text) && Number(text) <= 366 ? Number(text) : 30;
const periodName = (days: number) => T.periods[days] ?? `${days}일`;

/**
 * 운영 → 현황 → 운영 추이. 결정 기록을 날마다(1년은 주마다) 묶은 수율·재검률, 불량 종류 Pareto,
 * 자동 합격 보류 기간의 모델 판단 대조를 본다. 점·막대·사진에서 그 조건의 결정 기록으로 간다.
 */
export function TrendsScreen({ project }: { project: Project }) {
  usePageTitle(T.title, project.name);
  const [params, setParams] = useSearchParams();
  const [fullScale, setFullScale] = useState(false);
  const period = periodOf(params.get('days'));
  const periods = [...new Set<number>([...PERIODS, period])].sort((a, b) => a - b);
  const setPeriod = (p: number) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        next.set('days', String(p));
        return next;
      },
      { replace: true },
    );
  const available = Boolean(useApi().trends);
  const q = useOperationTrends(project.id, period);
  const head = (
    <PageHead
      back={{ to: operatePath(project.id), label: T.back }}
      above={A.eyebrow(project.name)}
      title={T.title}
    />
  );
  const picker = (
    <div className="seg-fit">
      <Segmented<string>
        label={T.period}
        value={String(period)}
        onChange={(v) => setPeriod(periodOf(v))}
        options={periods.map((p) => ({ value: String(p), label: periodName(p) }))}
      />
    </div>
  );
  if (!available)
    return (
      <section className="screen">
        {head}
        <p className="muted">{T.unavailable}</p>
      </section>
    );
  const data = q.data;
  const ready = !q.error && data && !data.preparing ? data : undefined;
  return (
    <section className="screen">
      <div className="drift-head">
        {head}
        {picker}
      </div>
      <div className="stack">
        {ready && (
          <p className="small muted">
            {ready.start} ~ {ready.end} · {T.zone(ready.timeZone)}
          </p>
        )}
        <RecordSearch key={project.id} projectId={project.id} data={ready} />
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
        ) : data.preparing ? (
          <Preparing data={data} />
        ) : (
          <Body project={project} data={data} period={period} scale={{ fullScale, setFullScale }} />
        )}
      </div>
    </section>
  );
}

function Preparing({ data }: { data: OperationTrends }) {
  const p = data.preparing!;
  return (
    <Card pad className="notice" role="status" aria-labelledby="trends-preparing">
      <h2 id="trends-preparing" className="h3">
        {T.preparing.title}
      </h2>
      <p>{T.preparing.body(p.counted, p.total)}</p>
      <progress max={p.total} value={p.counted} className="trends-progress" />
    </Card>
  );
}

type ChartScale = { fullScale: boolean; setFullScale: (checked: boolean) => void };

function Body({
  project,
  data,
  period,
  scale,
}: {
  scale: ChartScale;
  project: Project;
  data: OperationTrends;
  period: number;
}) {
  const navigate = useNavigate();
  const grain = grainFor(period);
  const points = trendPoints(data.days, grain);
  const t = data.totals;
  const periodText = periodName(period);
  const open = (query: Parameters<typeof recordsQuery>[0]) =>
    navigate(operatePath(project.id, 'records') + '?' + recordsQuery(query));
  const openPoint = (i: number) => {
    const p = points[i];
    if (p) open({ from: p.from, to: p.to });
  };
  return (
    <div className="stack">
      <PartialTrends data={data}>
        {t.total === 0 ? (
          <Card pad className="notice" aria-labelledby="trends-empty">
            <h2 id="trends-empty" className="h3">
              {T.empty.title}
            </h2>
            <p>{T.empty.body}</p>
          </Card>
        ) : (
          <>
            <div className="stat-row trends-kpis" role="list">
              <Kpi label={T.kpi.total} value={countText(t.total)} />
              <Kpi
                label={T.kpi.yield}
                value={yieldText(t)}
                sub={yieldBasis(t)}
                more={
                  t.yieldRate !== null && t.pending > 0
                    ? T.pendingShare(rateText(pendingShare(t)))
                    : undefined
                }
              />
              <Kpi
                label={T.kpi.review}
                value={rateText(t.reviewRate)}
                sub={T.routed(t.routed, t.total)}
              />
              <Kpi label={T.kpi.failed} value={countText(t.failed)} />
              <Kpi
                label={T.kpi.pending}
                value={countText(t.pending)}
                note={countScope.trendsPending}
              />
            </div>
            <PendingNotice data={data} />
            <Daily
              scale={scale}
              points={points}
              grain={grain}
              periodText={periodText}
              t={t}
              onOpen={openPoint}
            />
          </>
        )}
        <Hold
          timeZone={data.timeZone}
          partial={!!data.uncertainRecords}
          project={project}
          hold={data.hold}
          activeModelId={data.activeModelId}
          periodText={periodText}
          start={data.start}
          end={data.end}
          open={(held, day) =>
            open({
              from: day ?? data.start,
              to: day ?? data.end,
              held: true,
              ...(held ? { verdict: '불합격' } : {}),
            })
          }
        />
        {t.total > 0 && (
          <Pareto
            key={period}
            data={data}
            onOpen={(type) => open({ from: data.start, to: data.end, type, verdict: '불합격' })}
          />
        )}
      </PartialTrends>
    </div>
  );
}

const SEARCH_LIMIT = 128;

function RecordSearch({ projectId, data }: { projectId: string; data?: OperationTrends }) {
  const navigate = useNavigate();
  const errorId = useId();
  const [query, setQuery] = useState('');
  const [expanded, setExpanded] = useState(false);
  if (!data && !expanded && !query) return null;
  const q = query.trim();
  // 서버가 세는 유니코드 코드 포인트 기준이다. 긴 이름을 붙여 넣어도 앞부분만 검색하지 않는다.
  const tooLong = q.length > SEARCH_LIMIT * 2 || Array.from(q).length > SEARCH_LIMIT;
  const canSearch = !!data && !!q && !tooLong;
  return (
    <details className="adv" onToggle={(event) => setExpanded(event.currentTarget.open)}>
      <summary>{S.title}</summary>
      <div className="body stack">
        {!!data?.uncertainRecords && <p className="small warn">{T.partial.search}</p>}
        {!data && (
          <p className="small muted" role="status">
            {S.waitForPeriod}
          </p>
        )}
        <form
          className="row decision-search"
          role="search"
          aria-label={S.title}
          onSubmit={(event) => {
            event.preventDefault();
            if (!data || !canSearch) return;
            const params = recordsQuery({ from: data.start, to: data.end, q });
            navigate(operatePath(projectId, 'records') + '?' + params);
          }}
        >
          <label className="row">
            <span className="small">{S.label}</span>
            <input
              type="search"
              className="input search-input"
              placeholder={S.placeholder}
              aria-invalid={tooLong}
              aria-describedby={tooLong ? errorId : undefined}
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </label>
          <Button type="submit" disabled={!canSearch}>
            {S.submit}
          </Button>
        </form>
        {tooLong && (
          <p className="form-error" id={errorId} role="alert">
            {S.tooLong(SEARCH_LIMIT)}
          </p>
        )}
        <p className="small muted">
          {S.note} {T.table.recordsScope} {T.table.exportScope}
        </p>
      </div>
    </details>
  );
}

function Kpi({
  label,
  value,
  note,
  sub,
  more,
}: {
  label: string;
  value: string;
  note?: string;
  /** 값 아래의 작은 보조 줄: 무엇 중 몇 장인지 */
  sub?: string;
  /** 그 아래 한 줄 더: 수율에서 빠진 확인 대기의 몫 */
  more?: string;
}) {
  return (
    <div role="listitem" title={note}>
      <b>{value}</b>
      <span>{label}</span>
      {sub && <small className="muted">{sub}</small>}
      {more && <small className="muted">{more}</small>}
    </div>
  );
}

function Daily({
  scale: { fullScale, setFullScale },
  points,
  grain,
  periodText,
  t,
  onOpen,
}: {
  points: TrendPoint[];
  grain: 'day' | 'week';
  periodText: string;
  scale: ChartScale;
  t: OperationTrends['totals'];
  onOpen: (i: number) => void;
}) {
  const showYear =
    grain === 'week' || points[0]?.from.slice(0, 4) !== points.at(-1)?.to.slice(0, 4);
  const labelStyle = showYear ? 'year' : 'long';
  const labels = points.map((p) => pointName(p, labelStyle));
  const ticks = points.map((p) => (grain === 'week' ? weekTick(p.from) : pointName(p, 'short')));
  const detail = (i: number) => {
    const p = points[i]!;
    return p.total ? T.tip.routed(p.routed) : T.tip.none;
  };
  const hint = grain === 'week' ? T.openWeek : T.openDay;
  const lowest = points
    .filter((p) => p.yieldRate != null)
    .reduce<TrendPoint | null>((a, p) => (!a || p.yieldRate! < a.yieldRate! ? p : a), null);
  return (
    <Card pad className="stack" aria-labelledby="trends-daily">
      <div className="card-head">
        <div>
          <h2 id="trends-daily" className="h3">
            {T.volume.title}
          </h2>
          <ul className="trend-legend inline">
            <li>
              <TrendSwatch tone="pass" />
              <span className="lbl">
                <VerdictShape tone="ok" /> {T.series.passed}
              </span>
            </li>
            <li>
              <TrendSwatch tone="review" />
              <span className="lbl">
                <VerdictShape tone="recheck" /> {T.series.pending}
              </span>
            </li>
            <li>
              <TrendSwatch tone="fail" />
              <span className="lbl">
                <VerdictShape tone="bad" /> {T.series.failed}
              </span>
            </li>
          </ul>
        </div>
      </div>
      <TrendAxisChart
        kind="stacked"
        title={T.volume.title}
        summary={T.volume.summary(periodText, t.total, t.passed, t.pending, t.failed)}
        labels={labels}
        ticks={ticks}
        series={VOLUME}
        values={points.map((p) => [p.passed, p.pending, p.failed])}
        format={(v) => countText(Math.round(v))}
        yLabel={T.volume.y}
        xLabel={T.x[grain]}
        detail={detail}
        onSelect={onOpen}
        selectHint={hint}
        height={200}
      />
      <div className="row">
        <label className="row small">
          <input
            type="checkbox"
            checked={fullScale}
            onChange={(event) => setFullScale(event.target.checked)}
          />
          {T.fixScale}
        </label>
      </div>
      <div className="trends-pair">
        <div>
          <h3 className="h4">
            {T.yieldChart.title}
            {noYieldDrawn(t, points) && (
              <small className="small muted"> · {T.yieldChart.unavailable}</small>
            )}
          </h3>
          <TrendAxisChart
            kind="line"
            domain={fullScale ? 'full' : 'rate'}
            zoomLabel={T.zoomLabel}
            title={T.yieldChart.title}
            summary={T.yieldChart.summary(
              periodText,
              t.yieldRate == null ? null : yieldText(t),
              lowest ? `${pointName(lowest, labelStyle)} ${yieldText(lowest)}` : null,
            )}
            labels={labels}
            ticks={ticks}
            series={[{ key: 'yield', label: T.yieldChart.title, tone: 'line' }]}
            values={points.map((p) => [p.yieldRate])}
            format={rateText}
            formatTick={rateTick}
            yLabel={T.yieldChart.y}
            xLabel={T.x[grain]}
            detail={(i) => {
              const p = points[i]!;
              return p.total
                ? [
                    p.yieldHigh !== p.yieldRate && yieldText(p),
                    `${T.series.passed} ${p.passed}`,
                    `${T.series.failed} ${p.failed}`,
                  ]
                    .filter(Boolean)
                    .join(' · ')
                : null;
            }}
            onSelect={onOpen}
            selectHint={hint}
            height={200}
          />
        </div>
        <div>
          <h3 className="h4">{T.reviewChart.title}</h3>
          <TrendAxisChart
            kind="line"
            domain={fullScale ? 'full' : 'zero'}
            zoomLabel={T.zoomLabel}
            title={T.reviewChart.title}
            summary={T.reviewChart.summary(periodText, rateText(t.reviewRate))}
            labels={labels}
            ticks={ticks}
            series={[{ key: 'review', label: T.reviewChart.title, tone: 'line' }]}
            values={points.map((p) => [p.reviewRate])}
            format={rateText}
            formatTick={rateTick}
            yLabel={T.reviewChart.y}
            xLabel={T.x[grain]}
            detail={detail}
            onSelect={onOpen}
            selectHint={hint}
            height={200}
          />
        </div>
      </div>
      <Fold summary={T.method}>
        {[...T.methodLines, T.grain[grain], T.table.recordsScope].map((line) => (
          <p key={line} className="small">
            {line}
          </p>
        ))}
      </Fold>
      <details className="adv">
        <summary>{T.table.show}</summary>
        <div className="body table-scroll">
          <table className="data-table trends-table">
            <caption className="sr">{T.table.caption}</caption>
            <thead>
              <tr>
                <th scope="col">{grain === 'week' ? T.table.week : T.table.when}</th>
                <th scope="col" className="num">
                  {T.table.total}
                </th>
                <th scope="col" className="num">
                  {T.table.passed}
                </th>
                <th scope="col" className="num">
                  {T.table.failed}
                </th>
                <th scope="col" className="num">
                  {T.table.pending}
                </th>
                <th scope="col" className="num">
                  {T.table.routed}
                </th>
                <th scope="col" className="num">
                  {T.table.yield}
                </th>
                <th scope="col" className="num">
                  {T.table.review}
                </th>
                <th scope="col">
                  <span className="sr">{T.table.open}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {[...points].reverse().map((p, k) => (
                <tr key={p.from}>
                  <th scope="row">{labels[points.length - 1 - k]}</th>
                  <td className="num">{p.total.toLocaleString('ko-KR')}</td>
                  <td className="num">{p.passed.toLocaleString('ko-KR')}</td>
                  <td className="num">{p.failed.toLocaleString('ko-KR')}</td>
                  <td className="num">{p.pending.toLocaleString('ko-KR')}</td>
                  <td className="num">{p.routed.toLocaleString('ko-KR')}</td>
                  <td className="num">{yieldText(p)}</td>
                  <td className="num">{rateText(p.reviewRate)}</td>
                  <td>
                    {p.total > 0 && (
                      <LinkButton onClick={() => onOpen(points.length - 1 - k)}>
                        {T.table.openRow}
                      </LinkButton>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </Card>
  );
}

function typeName(row: ParetoRow): string {
  if (row.type === OTHER) return T.pareto.other(row.folded);
  return row.type ?? T.pareto.untyped;
}

function Pareto({ data, onOpen }: { data: OperationTrends; onOpen: (type: string) => void }) {
  const [expanded, setExpanded] = useState(false);
  const toggle = useRef<HTMLButtonElement>(null);
  const rows = paretoRows(data.pareto);
  const folded = rows.at(-1)?.folded ?? 0;
  // 기타는 그림 한 칸의 합계일 뿐, 하나의 불량 종류로 순위나 80% 지점을 계산하지 않는다.
  const ranked = folded ? paretoRows(data.pareto, data.pareto.length) : rows;
  const start = ranked.length - folded;
  const vital = vitalFew(ranked);
  const row = (r: ParetoRow, i: number) => (
    <tr key={i} className={i < vital ? 'vital' : undefined}>
      <th scope="row">{typeName(r)}</th>
      <td className="num">{countText(r.count)}</td>
      <td className="num">{rateText(r.share)}</td>
      <td className="num">{rateText(r.cumulative)}</td>
      <td>
        <LinkButton onClick={() => onOpen(r.type ?? '')}>{T.table.openRow}</LinkButton>
      </td>
    </tr>
  );
  const bars: ParetoBar[] = rows.map((r) => ({
    label: typeName(r),
    full: typeName(r),
    count: r.count,
    share: r.share,
    cumulative: r.cumulative,
  }));
  const openRow = (i: number) => {
    const r = rows[i];
    if (!r) return;
    if (!r.folded) return onOpen(r.type ?? '');
    setExpanded(true);
    toggle.current?.focus({ preventScroll: true });
    requestAnimationFrame(() => toggle.current?.scrollIntoView({ block: 'center' }));
  };
  const top = rows[0];
  return (
    <Card pad className="stack" aria-labelledby="trends-pareto">
      <div className="card-head">
        <div>
          <h2 id="trends-pareto" className="h3">
            {T.pareto.title}
          </h2>
          <p className="small muted">
            {T.pareto.lead} {T.pareto.photos(data.failedPhotos)}
          </p>
        </div>
      </div>
      {!top ? (
        <p className="muted">{T.pareto.empty}</p>
      ) : (
        <>
          <ParetoChart
            title={T.pareto.chart}
            summary={T.pareto.summary(
              typeName(top),
              rateText(top.share),
              vital,
              rateText(ranked[vital - 1]?.cumulative ?? 1),
            )}
            bars={bars}
            vital={Math.min(start, vital)}
            countText={(v) => v.toLocaleString('ko-KR')}
            rateText={(v) => `${Math.round(v * 100)}%`}
            yLabel={T.pareto.y}
            y2Label={T.pareto.y2}
            lines={(b) => T.pareto.tip(b.count, rateText(b.share), rateText(b.cumulative))}
            onSelect={openRow}
            selectHint={T.pareto.open}
          />
          <p className="small muted">
            {(vital > start ? T.pareto.foldedVital : T.pareto.vital)(
              vital,
              rateText(ranked[vital - 1]?.cumulative ?? 1),
            )}
            {folded > 0 && ` ${T.pareto.folded}`}
            {ranked.some((r) => r.type === null) && ` ${T.pareto.untypedNote}`}{' '}
            {T.table.recordsScope}
          </p>
          <div className="table-scroll">
            <table className="data-table trends-table pareto-table">
              <caption className="sr">{T.pareto.table.caption}</caption>
              <thead>
                <tr>
                  <th scope="col">{T.pareto.table.type}</th>
                  <th scope="col" className="num">
                    {T.pareto.table.count}
                  </th>
                  <th scope="col" className="num">
                    {T.pareto.table.share}
                  </th>
                  <th scope="col" className="num">
                    {T.pareto.table.cumulative}
                  </th>
                  <th scope="col">
                    <span className="sr">{T.table.open}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {ranked.slice(0, start).map(row)}
                {folded > 0 && (
                  <tr>
                    <th scope="row" colSpan={5}>
                      <Button
                        ref={toggle}
                        size="sm"
                        aria-expanded={expanded}
                        onClick={() => setExpanded(!expanded)}
                      >
                        {expanded ? T.pareto.collapse(folded) : T.pareto.expand(folded)}
                      </Button>
                    </th>
                  </tr>
                )}
                {expanded && ranked.slice(start).map((r, i) => row(r, start + i))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </Card>
  );
}

function Hold({
  timeZone,
  partial,
  project,
  hold,
  activeModelId,
  periodText,
  start,
  end,
  open,
}: {
  partial: boolean;
  project: Project;
  hold: HoldComparison | null;
  activeModelId: string | null;
  periodText: string;
  start: string;
  end: string;
  timeZone: string;
  open: (missesOnly: boolean, day?: string) => void;
}) {
  const state = holdState(hold);
  const H = T.hold;
  const operating = useOperatingModel(project.id, activeModelId);
  const earlier = hold?.earlier;
  const since =
    !partial && hold && activeModelId && (hold.lastMissDay || state !== 'none') ? (
      <Since
        timeZone={timeZone}
        projectId={project.id}
        hold={hold}
        start={start}
        end={end}
        open={open}
      />
    ) : null;
  // 견줄 확정이 생기기 전에는 0뿐인 표를 보이지 않는다. 놓쳤을 불량이나 알릴 일, 근거를 모르는 기록이 있으면 언제나 보인다.
  if (
    !partial &&
    (state === 'none' || state === 'open') &&
    !hold?.lastMissDay &&
    !hold?.deletedOpen &&
    !hold?.basisUnknown &&
    !earlier?.confirmedFail &&
    (!hold || !activeModelId || hold.modelId === activeModelId)
  )
    return null;
  return (
    <Card pad className="stack" aria-labelledby="trends-hold">
      <div className="card-head">
        <div>
          <h2 id="trends-hold" className="h3">
            {H.title}
          </h2>
          <p className="small muted">{H.lead}</p>
        </div>
      </div>
      <p className="hold-policy">
        {H.policy}{' '}
        <Link className="link" to={operatePath(project.id) + '#op-pass-criterion'}>
          {H.policyLink}
        </Link>
      </p>
      {earlier && (
        <p className={earlier.confirmedFail > 0 ? 'small hold-line miss' : 'small hold-line'}>
          {designatedModel.earlier(earlier)}
        </p>
      )}
      {!activeModelId || !hold ? (
        <p className="muted">{H.noOperating}</p>
      ) : hold.modelId !== activeModelId ? (
        <p role="alert" className="warn">
          {H.changed}
        </p>
      ) : state === 'none' ? (
        <>
          <p className="muted">
            {partial
              ? T.partial.hold
              : hold.basisUnknown > 0
                ? H.noBasis
                : H.none(periodText, operating)}
          </p>
          {since}
        </>
      ) : (
        <>
          <div className={'hold-head ' + (partial && state !== 'missed' ? 'open' : state)}>
            <span className="state-mark" aria-hidden="true">
              <VerdictShape
                tone={
                  state === 'missed'
                    ? 'bad'
                    : state === 'agreed' && !partial && !hold.open && !hold.basisUnknown
                      ? 'ok'
                      : 'recheck'
                }
              />
            </span>
            <div>
              <p className="hold-headline">
                {state === 'missed'
                  ? H.headline.missed(hold.confirmedFail)
                  : partial
                    ? T.partial.agreed(hold.confirmedPass)
                    : state === 'agreed'
                      ? H.headline.agreed(hold.confirmedPass)
                      : H.headline.open}
              </p>
              <p className="small muted">
                {partial && state !== 'missed' ? T.partial.hold : H.headlineNote[state]}
              </p>
            </div>
          </div>
          <dl className="hold-figures">
            <div className={hold.confirmedFail > 0 ? 'miss' : undefined}>
              <dt>{H.confirmedFail}</dt>
              <dd>{H.count(hold.confirmedFail)}</dd>
            </div>
            <div>
              <dt>{H.confirmedPass}</dt>
              <dd>{H.count(hold.confirmedPass)}</dd>
            </div>
            <div>
              <dt>{H.open}</dt>
              <dd>{H.count(hold.open)}</dd>
            </div>
            <div>
              <dt>{H.held}</dt>
              <dd>{H.count(hold.held)}</dd>
            </div>
          </dl>
          {!!hold.deletedOpen && (
            <p className="small trends-caution">{T.deletedPending(hold.deletedOpen)}</p>
          )}
          {since}
          {hold.misses.length > 0 && (
            <div className="stack">
              <h3 className="h4">{H.misses}</h3>
              <ul className="evidence">
                {hold.misses.map((m) => (
                  <li key={m.decisionId}>
                    <EvidencePhoto photo={m} />
                  </li>
                ))}
              </ul>
            </div>
          )}
          <HeldRecords
            timeZone={timeZone}
            projectId={project.id}
            modelId={hold.modelId}
            start={start}
            end={end}
            hasMisses={hold.confirmedFail > 0}
          />
          <p className="small muted">
            {H.allModels} {T.table.exportScope}
          </p>
          <div className="row">
            {hold.confirmedFail > 0 && (
              <Button size="sm" onClick={() => open(true)}>
                {H.openMisses}
              </Button>
            )}
            <Button size="sm" onClick={() => open(false)}>
              {H.openHeld}
            </Button>
          </div>
        </>
      )}
      {hold && hold.basisUnknown > 0 && (
        <p className="small muted">{H.unknown(hold.basisUnknown)}</p>
      )}
    </Card>
  );
}

function EvidencePhoto({ photo }: { photo: MissEvidence }) {
  const [failed, setFailed] = useState(false);
  const H = T.hold;
  if (photo.inspectionDeleted)
    return (
      <div className="evidence-removed small">
        <strong>{H.deleted}</strong>
        <bdi>{photo.name}</bdi>
      </div>
    );
  if (!photo.imageUrl)
    return (
      <span className="missing" title={photo.name}>
        {H.notKept}
      </span>
    );
  if (failed)
    return (
      <div className="stack">
        <p className="small" role="status">
          {H.photoFailed} {photo.name}
        </p>
        <Button size="sm" onClick={() => setFailed(false)}>
          {H.retryPhoto}
        </Button>
      </div>
    );
  return (
    <a href={photo.imageUrl} target="_blank" rel="noreferrer" title={photo.name}>
      <img
        loading="lazy"
        src={photo.imageUrl}
        alt={H.missAlt(photo.name)}
        width={88}
        height={66}
        onError={() => setFailed(true)}
      />
    </a>
  );
}

function Since({
  timeZone,
  projectId,
  hold,
  start,
  end,
  open,
}: {
  projectId: string;
  hold: HoldComparison;
  start: string;
  end: string;
  timeZone: string;
  open: (missesOnly: boolean, day?: string) => void;
}) {
  const day = hold.lastMissDay ?? hold.firstHeldDay;
  if (!day) return null;
  const days = daysWithoutMiss(hold, end);
  const H = T.hold;
  if (days == null)
    return (
      <p role="alert" className="small warn">
        {H.checkDate}
      </p>
    );
  if (hold.lastMissDay) {
    const before = day < start;
    return (
      <>
        <p className={before ? 'small trends-caution' : 'small'}>
          {before && <strong>{H.before} · </strong>}
          {H.sinceMiss(dayName(day, 'full'), days)}
        </p>
        {before && (
          <HeldRecords
            timeZone={timeZone}
            projectId={projectId}
            modelId={hold.modelId}
            start={day}
            end={day}
            hasMisses
            openDay={() => open(true, day)}
          />
        )}
      </>
    );
  }
  return <p className="small">{H.sinceStart(dayName(day, 'full'), days)}</p>;
}
