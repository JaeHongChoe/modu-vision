import { periodicRead, useRefreshAtMidnight } from '../../api/siteRefresh';
import { retainedProject } from '../../api/projectFile';
import { useId, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { useMutation, useQuery } from '../../api/cacheWrite';
import { Fold } from '../../components/Fold';
import { useApi, useCapabilities, useProject } from '../../api';
import type { LabelQualityView, RejectReason } from '../../api/labelQuality';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { FormError } from '../../components/FormError';
import { PageHead } from '../../components/PageHeading';
import { Segmented } from '../../components/Segmented';
import { Pill } from '../../components/Tag';
import { ErrorBlock, LoadingBlock, PageState } from '../../components/StateMessage';
import { formatDateTime } from '../../domain/format';
import { scoreText, wholeImageLabel } from '../../domain/labelAgreement';
import { page as M, reasons as REASONS, stats as S } from '../../messages.labelQuality';
import { list as LR } from '../../messages.labelRequests';
import { extra as X, imported as IM } from '../../messages.secondlabel';
import { usePageTitle } from '../../usePageTitle';
import { usePersonName } from '../TeamSession';
import { className, DefectBook } from './DefectBook';
import { LabelRequestList } from './LabelRequestList';

type View = 'book' | 'requests' | 'agreement' | 'people';
const PERIODS = [7, 30, 90] as const;

/** 프로젝트 설정에서 이름표 품질 화면으로 가는 줄 */
export function LabelQualityEntry({ projectId }: { projectId: string }) {
  const team = useCapabilities().teamSettings;
  if (!useApi().labelQuality) return null;
  return (
    <div className="adv-entry">
      <div>
        <h2>{M.entryTitle}</h2>
        <p className="small muted">{team ? M.entryLead : M.singleLead}</p>
      </div>
      <Link className="btn" to={'/p/' + projectId + '/label-quality'}>
        {M.entryOpen}
      </Link>
    </div>
  );
}

/** 이름표 품질: 불량 정의서 · 종류별 일치 점수 · 사람별 작업량 */
export function LabelQualityScreen() {
  const { projectId: id = '' } = useParams();
  const project = useProject(id);
  const team = useCapabilities().teamSettings;
  const api = useApi().labelQuality;
  const [params, setParams] = useSearchParams();
  usePageTitle(M.title, project.data?.name);
  const manage = !!project.data?.access?.actions.includes('manage') || !project.data?.access;
  const asked = params.get('view');
  const requests = Boolean(useApi().labelRequests);
  const views = [
    'book' as const,
    ...(requests ? (['requests'] as const) : []),
    ...(manage ? (['agreement', 'people'] as const) : []),
  ];
  const view: View = views.find((v) => v === asked) ?? 'book';
  if (project.isPending) return <PageState title={M.title} />;
  if (project.error && !retainedProject(project))
    return (
      <PageState
        title={M.title}
        error={project.error.message}
        onRetry={() => void project.refetch()}
      />
    );
  return (
    <section className="screen">
      <PageHead
        back={
          manage ? { to: '/p/' + id + '/settings', label: M.back } : { to: '/', label: M.backHome }
        }
        above={project.data?.name}
        title={M.title}
        lead={team ? M.lead : M.singleLead}
      />
      {!api ? (
        <Card pad className="notice">
          <p>{M.unavailable}</p>
        </Card>
      ) : (
        <>
          {views.length > 1 && (
            <div className="seg-fit">
              <Segmented<View>
                label={M.tabsLabel}
                value={view}
                onChange={(v) =>
                  setParams(
                    (prev) => {
                      // 다른 주소 값(가짜 어댑터의 역할 등)은 그대로 둔다
                      const next = new URLSearchParams(prev);
                      if (v === 'book') next.delete('view');
                      else next.set('view', v);
                      return next;
                    },
                    { replace: true },
                  )
                }
                options={views.map((v) => ({
                  value: v,
                  label: v === 'requests' ? LR.tab : M.tabs[v],
                }))}
              />
            </div>
          )}
          {!manage && <p className="small muted">{M.managerOnly}</p>}
          {view === 'book' ? (
            <DefectBook projectId={id} editable={manage} />
          ) : view === 'requests' ? (
            <LabelRequestList projectId={id} />
          ) : (
            <Stats projectId={id} view={view} />
          )}
        </>
      )}
    </section>
  );
}

function Stats({ projectId, view }: { projectId: string; view: 'agreement' | 'people' }) {
  const api = useApi().labelQuality!;
  const [days, setDays] = useState<number>(7);
  const q = useQuery({
    queryKey: ['label-quality', projectId, days],
    queryFn: () => api.stats(projectId, days),
    ...(view === 'people' ? periodicRead : {}),
  });
  useRefreshAtMidnight(q.refetch, view === 'people');
  if (q.error) return <ErrorBlock message={q.error.message} onRetry={() => void q.refetch()} />;
  if (!q.data) return <LoadingBlock />;
  return view === 'agreement' ? (
    <Agreement projectId={projectId} data={q.data} />
  ) : (
    <People data={q.data} days={days} setDays={setDays} />
  );
}

function Agreement({ projectId, data }: { projectId: string; data: LabelQualityView }) {
  const person = usePersonName();
  const name = (cls: string) => className(data.task, cls);
  const team = useCapabilities().teamSettings;
  const label = wholeImageLabel(data.task);
  const reasons = Object.entries(data.reasons).sort((a, b) => b[1] - a[1]) as [
    RejectReason,
    number,
  ][];
  return (
    <div className="stack">
      {label ? (
        <Card pad className="stack">
          <p>{S.labelRule}</p>
          <Fold summary={S.averageThreshold}>
            <Threshold key={projectId} projectId={projectId} current={data.threshold} label />
          </Fold>
        </Card>
      ) : (
        <Threshold key={projectId} projectId={projectId} current={data.threshold} />
      )}
      <p className="small">{S.summary(data.comparisons, data.decided, data.rejected)}</p>
      {data.comparisons >= 5000 && <p className="small muted">{S.comparisonWindow}</p>}
      <Card pad className="stack" role="region" aria-labelledby="lq-classes">
        <h2 id="lq-classes" className="h3">
          {label ? S.labelTitle : S.classesTitle}
        </h2>
        <p className="small muted">{label ? S.labelLead : S.classesLead}</p>
        {data.classes.length === 0 ? (
          <p className="muted">{team ? S.noComparisons : S.noComparisonsSingle}</p>
        ) : (
          <div className="table-scroll">
            <table aria-labelledby="lq-classes" className="data-table">
              <thead>
                <tr>
                  <th scope="col">{label ? S.label : S.cls}</th>
                  <th scope="col" className="num">
                    {S.comparisons}
                  </th>
                  <th scope="col" className="num">
                    {S.mean}
                  </th>
                  <th scope="col" className="num">
                    {S.belowCount}
                  </th>
                  <th scope="col" className="num">
                    {label ? S.labelSecondOnly : S.missedByFirst}
                  </th>
                  <th scope="col" className="num">
                    {label ? S.labelFirstOnly : S.missedBySecond}
                  </th>
                </tr>
              </thead>
              <tbody>
                {data.classes.map((c) => (
                  <tr key={c.cls}>
                    <th scope="row">{name(c.cls)}</th>
                    <td className="num">{c.comparisons.toLocaleString('ko-KR')}</td>
                    <td className="num">
                      <ScoreBar score={c.meanScore} threshold={data.threshold} />
                    </td>
                    <td className="num">{c.below.toLocaleString('ko-KR')}</td>
                    <td className={c.missedByFirst ? 'num lq-miss' : 'num'}>
                      {c.missedByFirst.toLocaleString('ko-KR')}
                    </td>
                    <td className="num">{c.missedBySecond.toLocaleString('ko-KR')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      <Card pad className="stack" role="region" aria-labelledby="lq-reasons">
        <h2 id="lq-reasons" className="h3">
          {S.reasonsTitle}
        </h2>
        {reasons.length === 0 ? (
          <p className="muted small">{S.noReasons}</p>
        ) : (
          <ul className="lq-reason-bars">
            {reasons.map(([code, count]) => (
              <li key={code}>
                <span className="nm">{REASONS[code].name}</span>
                <span className="bar" aria-hidden="true">
                  <span style={{ width: `${(count / reasons[0]![1]) * 100}%` }} />
                </span>
                <span className="num">{count.toLocaleString('ko-KR')}</span>
              </li>
            ))}
          </ul>
        )}
      </Card>
      {data.recent.length > 0 && (
        <Card pad className="stack" role="region" aria-labelledby="lq-recent">
          <h2 id="lq-recent" className="h3">
            {S.recentTitle}
          </h2>
          {!label && (
            <p className="small muted">
              {S.thresholdsAtSubmission(scoreText(data.threshold, data.threshold))}
            </p>
          )}
          {data.recent.length < data.comparisons && (
            <p className="small muted">{S.recentWindow(data.recent.length, data.comparisons)}</p>
          )}
          <div className="table-scroll">
            <table aria-labelledby="lq-recent" className="data-table">
              <thead>
                <tr>
                  <th scope="col">{S.photo}</th>
                  <th scope="col">{S.firstBy}</th>
                  <th scope="col">{S.secondBy}</th>
                  <th scope="col" className="num">
                    {S.score}
                  </th>
                  {!label && (
                    <th scope="col" className="num">
                      {S.atSubmission}
                    </th>
                  )}
                  <th scope="col">{S.decision}</th>
                  <th scope="col">{S.when}</th>
                </tr>
              </thead>
              <tbody>
                {data.recent.map((r) => (
                  <tr key={r.item}>
                    <th scope="row" className="lq-file">
                      {r.photoAvailable === false ? (
                        (r.photoName ?? r.photoId)
                      ) : (
                        <Link
                          to={`/p/${encodeURIComponent(projectId)}/data?photo=${encodeURIComponent(r.photoId)}`}
                        >
                          {r.photoName ?? r.photoId}
                        </Link>
                      )}
                    </th>
                    <td>
                      {r.imported
                        ? IM.by(person(r.firstReviewer))
                        : person(r.firstReviewer) || S.none}
                    </td>
                    <td>{person(r.secondReviewer)}</td>
                    <td className="num">
                      <Pill tone={r.below ? 'bad' : 'ok'}>{scoreText(r.overall, r.threshold)}</Pill>
                    </td>
                    {!label && (
                      <td className="num">
                        {r.threshold == null ? S.none : scoreText(r.threshold, r.threshold)}
                      </td>
                    )}
                    <td>
                      {r.decision ? S.decisions[r.decision] : S.decisions.none}
                      {r.reasons?.length ? (
                        <span className="small muted">
                          {' '}
                          · {r.reasons.map((c) => REASONS[c].name).join(', ')}
                        </span>
                      ) : null}
                      {r.extraMarks && r.secondOnly ? (
                        <span className="lq-note small">
                          {X.recorded[r.extraMarks](r.secondOnly)}
                        </span>
                      ) : null}
                      {r.note ? <span className="lq-note small">{r.note}</span> : null}
                    </td>
                    <td>{formatDateTime(r.at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}

/** 점수 막대: 기준선을 함께 그린다 (색만으로 구분하지 않고 숫자도 쓴다) */
function ScoreBar({ score, threshold }: { score: number; threshold: number }) {
  return (
    <span className="lq-score">
      <span className="bar" aria-hidden="true">
        <span
          className={score < threshold ? 'fill bad' : 'fill'}
          style={{ width: `${score * 100}%` }}
        />
        <span className="mark" style={{ left: `${threshold * 100}%` }} />
      </span>
      <span>{scoreText(score, threshold)}</span>
    </span>
  );
}

function Threshold({
  projectId,
  current,
  label = false,
}: {
  projectId: string;
  current: number;
  label?: boolean;
}) {
  const api = useApi().labelQuality!;
  const cache = useQueryClient();
  const field = useId();
  const [draft, setDraft] = useState<{ text: string; before?: number } | null>(null);
  const value = draft?.text ?? String(Math.round(current * 100));
  const before = draft?.before ?? current;
  const save = useMutation({
    mutationFn: (v: number) => api.setThreshold(projectId, v / 100, before),
    onError: async () => {
      await cache.invalidateQueries({ queryKey: ['label-quality', projectId] });
      setDraft((typed) => typed && { text: typed.text });
    },
    onSuccess: async (_r, v) => {
      await cache.invalidateQueries({ queryKey: ['label-quality', projectId] });
      // A refresh for the previous save must never replace the next edit.
      setDraft((typed) =>
        !typed || Number(typed.text) === v ? null : { ...typed, before: v / 100 },
      );
    },
  });
  const v = Number(value);
  const valid = Number.isInteger(v) && v >= 30 && v <= 95;
  const done = save.isSuccess && draft === null && save.variables === v;
  return (
    <Card pad>
      <form
        className="form-rows"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          if (valid && !save.isPending) save.mutate(v);
        }}
      >
        <label className="form-label" htmlFor={field}>
          {S.threshold}
        </label>
        <div className="form-control">
          <div className="form-actions">
            <span className="unit-input">
              <input
                id={field}
                className="input num"
                type="number"
                min="30"
                max="95"
                step="1"
                aria-invalid={!valid}
                value={value}
                aria-describedby={field + '-hint'}
                onChange={(e) => setDraft({ text: e.target.value, before })}
              />
              <span>%</span>
            </span>
            <Button type="submit" disabled={!valid || save.isPending}>
              {S.thresholdSave}
            </Button>
          </div>
          <span className={valid ? 'hint' : 'form-error'} id={field + '-hint'}>
            {!valid ? S.thresholdInvalid : label ? S.labelThresholdHint : S.thresholdHint}
          </span>
          {done && (
            <span className="small" role="status">
              {S.thresholdSaved(v)}
            </span>
          )}
          {save.error && (
            <FormError>
              {save.error.message} 현재 기준은 {Number((current * 100).toFixed(4))}%입니다.
            </FormError>
          )}
        </div>
      </form>
    </Card>
  );
}

function People({
  data,
  days,
  setDays,
}: {
  data: LabelQualityView;
  days: number;
  setDays: (d: number) => void;
}) {
  const person = usePersonName();
  const num = (v: number) => v.toLocaleString('ko-KR');
  return (
    <div className="stack">
      <div className="seg-fit">
        <Segmented<string>
          label={S.period}
          value={String(days)}
          onChange={(v) => setDays(Number(v))}
          options={PERIODS.map((d) => ({ value: String(d), label: S.days(d) }))}
        />
      </div>
      <Card pad className="stack" role="region" aria-labelledby="lq-people">
        <h2 id="lq-people" className="h3">
          {S.peopleTitle}
        </h2>
        <p className="small muted">{S.peopleLead(days)}</p>
        {data.task === 'segmentation' && <p className="small muted">{S.paintedTypes}</p>}
        {data.people.length === 0 ? (
          <p className="muted">{S.noPeople}</p>
        ) : (
          <div className="table-scroll">
            <table aria-labelledby="lq-people" className="data-table lq-people">
              <thead>
                <tr>
                  <th scope="col">{S.person}</th>
                  <th scope="col" className="num">
                    {S.confirmed}
                  </th>
                  <th scope="col" className="num">
                    {S.recent}
                  </th>
                  <th scope="col" className="num">
                    {S.labelUnit(data.task)}
                  </th>
                  <th scope="col" className="num">
                    {S.secondChecks}
                  </th>
                  <th scope="col" className="num">
                    {S.rejectedByThem}
                  </th>
                  <th scope="col" className="num">
                    {S.checkedByOthers}
                  </th>
                  <th scope="col" className="num">
                    {S.rejectedReceived}
                  </th>
                  <th scope="col" className="num">
                    {S.meanAgreement}
                  </th>
                  <th scope="col">{S.lastAt}</th>
                </tr>
              </thead>
              <tbody>
                {data.people.map((p) => (
                  <tr key={p.person}>
                    <th scope="row">{person(p.person)}</th>
                    <td className="num">
                      {num(p.confirmed)}
                      {(p.imported ?? 0) > 0 && (
                        <div className="small muted">{IM.count(p.imported ?? 0)}</div>
                      )}
                    </td>
                    <td className="num">{num(p.confirmedRecent)}</td>
                    <td className="num">{num(p.labels)}</td>
                    <td className="num">{num(p.secondChecks)}</td>
                    <td className="num">{num(p.rejectedByThem)}</td>
                    <td className="num">{num(p.checkedByOthers)}</td>
                    <td className={p.rejectedReceived ? 'num lq-miss' : 'num'}>
                      {num(p.rejectedReceived)}
                    </td>
                    <td className="num">
                      {p.meanAgreement == null ? (
                        S.none
                      ) : (
                        <ScoreBar score={p.meanAgreement} threshold={data.threshold} />
                      )}
                    </td>
                    <td>{formatDateTime(p.lastAt) ?? S.none}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {data.comparisons > 0 && <p className="small muted">{S.peopleChecks}</p>}
        {data.comparisons >= 5000 && <p className="small muted">{S.comparisonWindow}</p>}
      </Card>
    </div>
  );
}
