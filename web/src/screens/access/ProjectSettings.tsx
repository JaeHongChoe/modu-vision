import { useEffect, useId, useState, type ReactNode } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  useApi,
  useCapabilities,
  useFieldSettings,
  usePassTargets,
  useProject,
  useSaveFieldSettings,
  type Project,
} from '../../api';
import type { FieldSettings } from '../../api/types';
import { evidence as E } from '../../messages.evidence';
import { AutoPassRelease } from '../result/PassEvidence';
import { percentText } from '../../domain/passEvidence';
import type { Assignment } from '../../api/generated';
import {
  CLAIM_MINUTES,
  type Member,
  type ProjectAccessApi,
  type QueueItem,
  type Snapshot,
} from '../../api/projectAccess';
import { Pill } from '../../components/Tag';
import { useAccount, usePersonName } from '../TeamSession';
import { target } from './TodayQueue';
import { Button, LinkButton } from '../../components/Button';
import { Card } from '../../components/Card';
import { FormError } from '../../components/FormError';
import { PageHeading } from '../../components/PageHeading';
import { LoadingBlock, ErrorBlock } from '../../components/StateMessage';
import { WarningBox } from '../../components/Warning';
import { formatDateTime, formatTimeOfDay } from '../../domain/format';
import { assignable, queue as Q, roles, settings as M, type RoleKey } from '../../messages.access';
import { common } from '../../messages';
import { usePageTitle } from '../../usePageTitle';

const PAGE = 10;
const now = () => formatTimeOfDay(new Date().toISOString()) ?? '';

/** 사람의 역할 열쇠: 관리자·팀원·지정 역할·역할 없음. 팀 전체 접근에서 역할이 없으면 팀원이다. */
function roleOf(u: Member, mode: Snapshot['mode']): RoleKey {
  return u.role ?? (mode === 'team' ? 'team' : 'none');
}

export function ProjectSettings() {
  const { projectId: id = '' } = useParams();
  const api = useApi().projectAccess;
  const project = useProject(id);
  usePageTitle(M.title, project.data?.name);
  const access = project.data?.access;
  const manage = !!access?.actions.includes('manage');
  // 사람·권한·연동은 팀 서버에만 있다. 팀 서버가 아니어도 담당자는 자동 합격 기준을 정할 수 있다.
  const teamSettings = useCapabilities().teamSettings;
  const team = !!api && !!teamSettings;
  const enabled = team && manage;
  const members = useQuery({ queryKey: ['access', id], queryFn: () => api!.members(id), enabled });
  // 결과 화면의 "자동 합격 기준"에서 왔으면 그 화면으로 돌아가는 길을 둔다.
  const from = (useLocation().state as { from?: string } | null)?.from;
  const backTo = from && from.startsWith(`/p/${id}/`) ? from : null;

  const head = (
    <div className="page-head">
      <Link className="crumb" to={backTo ?? '/'}>
        {backTo ? M.backToResult : M.back}
      </Link>
      <p className="eyebrow">{project.data?.name}</p>
      <PageHeading>{M.title}</PageHeading>
      <p className="lead">{M.lead}</p>
    </div>
  );
  if (project.isPending) return <LoadingBlock />;
  if (project.error)
    return <ErrorBlock message={project.error.message} onRetry={() => void project.refetch()} />;
  if (!manage)
    return (
      <section className="screen page-md">
        {head}
        <Card pad className="notice" role="alert">
          <h2 className="h3">{M.refused.title}</h2>
          <p>{M.refused.body(roles[(access?.role ?? 'none') as RoleKey].name)}</p>
          <div className="acts">
            <Link className="btn" to="/">
              {M.refused.back}
            </Link>
          </div>
        </Card>
      </section>
    );
  return (
    <section className="screen page-md">
      {head}
      {/* 서버가 목표 미검률·표본 비율을 읽는 네 작업 (검출·분할도 같은 기준 카드) */}
      {project.data &&
        (['goodbad', 'anomaly', 'location', 'segmentation'] as const).some(
          (t) => t === project.data?.task,
        ) && <PassTargets project={project.data} backTo={backTo} />}
      {enabled &&
        api &&
        (members.error ? (
          <ErrorBlock message={members.error.message} onRetry={() => void members.refetch()} />
        ) : !members.data ? (
          <LoadingBlock />
        ) : (
          <>
            <AccessCard id={id} api={api} snapshot={members.data} />
            <PeopleCard id={id} api={api} snapshot={members.data} />
            <Claims id={id} api={api} />
            <SecondCheck id={id} api={api} />
            <Connections id={id} api={api} admin={access?.role === 'admin'} />
          </>
        ))}
    </section>
  );
}

/**
 * 자동 합격 기준 (담당자): 목표 미검률, 현장 표본 비율과 이상 영역의 확인할 양품 비율. 검출·영역 분할도 같은 목표와 표본을 쓴다. 목표를 바꾸면 서버는 허용 여부만 다시 판단한다.
 * 결과 화면의 "목표 미검률 바꾸기"가 #pass-targets로 이곳을 연다.
 */
function PassTargets({ project, backTo }: { project: Project; backTo: string | null }) {
  const save = usePassTargets(project.id);
  const missId = useId();
  const shareId = useId();
  const target = project.missRateTarget ?? 0.05;
  const shareNow = project.targetReviewShare ?? 0.1;
  const [miss, setMiss] = useState(() => trimPercent(target));
  const [share, setShare] = useState(() => trimPercent(shareNow));
  const [done, setDone] = useState('');
  const missValue = Number(miss);
  const missValid =
    miss !== '' && Number.isFinite(missValue) && missValue >= 0.1 && missValue <= 50;
  const shareValue = Number(share);
  const shareValid =
    share !== '' && Number.isFinite(shareValue) && shareValue >= 0 && shareValue <= 100;
  const anomaly = project.task === 'anomaly';
  useEffect(() => {
    if (window.location.hash === '#pass-targets')
      document.getElementById('pass-targets')?.scrollIntoView({ block: 'start' });
  }, []);
  return (
    <Card
      pad
      className="stack"
      id="pass-targets"
      role="region"
      aria-labelledby="pass-targets-title"
    >
      <div className="card-head">
        <h2 id="pass-targets-title" className="h3">
          {E.settings.title}
        </h2>
        <span className="pill">{E.settings.current(percentText(target))}</span>
      </div>
      <p className="small muted">{E.settings.lead}</p>
      <form
        className="form-rows"
        onSubmit={(e) => {
          e.preventDefault();
          if (!missValid) return;
          setDone('');
          save.mutate(
            { missRateTarget: Math.round(missValue * 10) / 1000 },
            { onSuccess: () => setDone(E.settings.saved) },
          );
        }}
      >
        <label className="form-label" htmlFor={missId}>
          {E.settings.missLabel}
        </label>
        <div className="form-control">
          <div className="form-actions">
            <span className="unit-input">
              <input
                id={missId}
                className="input num"
                type="number"
                inputMode="decimal"
                min="0.1"
                max="50"
                step="0.1"
                required
                value={miss}
                aria-invalid={miss !== '' && !missValid}
                aria-describedby={`${missId}-hint ${missId}-effect`}
                onChange={(e) => {
                  setMiss(e.target.value);
                  setDone('');
                  save.reset();
                }}
              />
              <span>%</span>
            </span>
            <Button type="submit" disabled={save.isPending || !missValid}>
              {E.settings.save}
            </Button>
          </div>
          <p className="hint" id={missId + '-hint'}>
            {missValid ? E.settings.missHint(trimPercent(missValue / 100)) : E.settings.missRange}
          </p>
          <p className="hint" id={missId + '-effect'}>
            {E.settings.missEffect}
          </p>
        </div>
      </form>
      {anomaly && (
        <form
          className="form-rows"
          onSubmit={(e) => {
            e.preventDefault();
            if (!shareValid) return;
            setDone('');
            save.mutate(
              { targetReviewShare: Math.round(shareValue * 10) / 1000 },
              { onSuccess: () => setDone(E.settings.savedShare) },
            );
          }}
        >
          <label className="form-label" htmlFor={shareId}>
            {E.settings.shareLabel}
          </label>
          <div className="form-control">
            <div className="form-actions">
              <span className="unit-input">
                <input
                  id={shareId}
                  className="input num"
                  type="number"
                  inputMode="decimal"
                  min="0"
                  max="100"
                  step="1"
                  required
                  value={share}
                  aria-invalid={share !== '' && !shareValid}
                  aria-describedby={shareId + '-hint'}
                  onChange={(e) => {
                    setShare(e.target.value);
                    setDone('');
                    save.reset();
                  }}
                />
                <span>%</span>
              </span>
              <Button type="submit" disabled={save.isPending || !shareValid}>
                {E.settings.save}
              </Button>
            </div>
            <p className="hint" id={shareId + '-hint'}>
              {shareValid
                ? E.settings.shareHint(trimPercent(shareValue / 100))
                : E.settings.shareRange}
            </p>
          </div>
        </form>
      )}
      {(save.isPending || save.error || done) && (
        <SaveLine pending={save.isPending} error={save.error} done={done} />
      )}
      {done && backTo && (
        <p className="small">
          <Link className="link" to={backTo}>
            {M.backToResultAfterSave}
          </Link>
        </p>
      )}
      <FieldEvidenceSettings project={project} />
      <AutoPassRelease project={project} />
    </Card>
  );
}

/** 자동 합격을 처음 열기까지 놓친 불량 없이 확인해야 하는 불량 수 (검증 불량 0개에서 시작, 서버 needed와 같은 식) */
const zeroStartNeeded = (target: number) => Math.ceil(Math.log(0.05) / Math.log1p(-target));

/**
 * 현장 근거 설정 (담당자): 연 뒤의 표본 비율과, 이상 영역에서 양품만으로 학습한 모델의 시작 방식.
 * 서버가 이 설정을 제공하지 않으면 그리지 않는다.
 */
function FieldEvidenceSettings({ project }: { project: Project }) {
  const current = useFieldSettings(project.id);
  const save = useSaveFieldSettings(project.id);
  const api = useApi();
  const second = useQuery({
    queryKey: ['access', project.id, 'second-check'],
    queryFn: () => api.projectAccess!.checkSettings!(project.id),
    enabled: Boolean(api.projectAccess?.checkSettings),
  });
  const percentId = useId();
  const modeName = useId();
  const [percent, setPercent] = useState('');
  const [mode, setMode] = useState<FieldSettings['goodOnlyStartingMode'] | ''>('');
  const [done, setDone] = useState('');
  const data = current.data;
  useEffect(() => {
    if (!data) return;
    setPercent((p) => (p === '' ? String(data.fieldAuditPercent) : p));
    setMode((m) => (m === '' ? data.goodOnlyStartingMode : m));
  }, [data]);
  if (!api.getFieldSettings || current.isError) return null;
  if (!data) return null;
  const value = Number(percent);
  const valid = percent !== '' && Number.isInteger(value) && value >= 1 && value <= 100;
  const anomaly = project.task === 'anomaly';
  const target = project.missRateTarget ?? 0.05;
  const secondPercent = second.data?.secondCheckPercent ?? 0;
  const chosen = mode || data.goodOnlyStartingMode;
  const changed =
    valid && (value !== data.fieldAuditPercent || chosen !== data.goodOnlyStartingMode);
  return (
    <form
      className="form-rows field-settings"
      aria-label={E.settings.auditLabel}
      onSubmit={(e) => {
        e.preventDefault();
        if (!valid) return;
        setDone('');
        save.mutate(
          { fieldAuditPercent: value, goodOnlyStartingMode: chosen },
          { onSuccess: () => setDone(E.settings.fieldSaved) },
        );
      }}
    >
      <label className="form-label" htmlFor={percentId}>
        {E.settings.auditLabel}
      </label>
      <div className="form-control">
        <div className="form-actions">
          <span className="unit-input">
            <input
              id={percentId}
              className="input num"
              type="number"
              inputMode="numeric"
              min="1"
              max="100"
              step="1"
              required
              value={percent}
              aria-invalid={percent !== '' && !valid}
              aria-describedby={`${percentId}-hint ${percentId}-caveat`}
              onChange={(e) => {
                setPercent(e.target.value);
                setDone('');
                save.reset();
              }}
            />
            <span>%</span>
          </span>
          {!anomaly && (
            <Button type="submit" disabled={save.isPending || !changed}>
              {E.settings.fieldSave}
            </Button>
          )}
        </div>
        <p className="hint" id={percentId + '-hint'}>
          {valid ? E.settings.auditHint : E.settings.auditRange}
          {valid && secondPercent > value ? ` ${E.settings.auditSecond(secondPercent)}` : ''}
        </p>
        <p className="hint" id={percentId + '-caveat'}>
          {E.settings.auditCaveat}
        </p>
      </div>
      {anomaly && (
        <>
          <span className="form-label" id={modeName + '-label'}>
            {E.settings.modeLabel}
          </span>
          <div className="form-control" role="radiogroup" aria-labelledby={modeName + '-label'}>
            {(['pass_while_unverified', 'hold_until_verified'] as const).map((m) => (
              <label key={m} className="radio-line">
                <input
                  type="radio"
                  name={modeName}
                  value={m}
                  checked={chosen === m}
                  aria-describedby={`${modeName}-${m}`}
                  onChange={() => {
                    setMode(m);
                    setDone('');
                    save.reset();
                  }}
                />{' '}
                {E.settings.mode[m].label}
                <span className="hint block" id={`${modeName}-${m}`}>
                  {E.settings.mode[m].cost(zeroStartNeeded(target), percentText(target))}
                </span>
              </label>
            ))}
            <div>
              <Button type="submit" disabled={save.isPending || !changed}>
                {E.settings.fieldSave}
              </Button>
            </div>
          </div>
        </>
      )}
      {(save.isPending || save.error || done) && (
        <div className="field-settings-save">
          <SaveLine pending={save.isPending} error={save.error} done={done} />
        </div>
      )}
    </form>
  );
}

/** 0.05 → "5", 0.025 → "2.5" (입력 칸에 넣는 백분율 숫자) */
const trimPercent = (v: number) => String(Math.round(v * 1000) / 10);

/** 저장 상태 한 줄: 저장 중 · 저장됨 · 실패 이유 (높이가 고정이라 카드가 움직이지 않는다) */
function SaveLine({
  pending,
  error,
  done,
}: {
  pending: boolean;
  error: Error | null;
  done: string;
}) {
  if (error) return <FormError>{error.message}</FormError>;
  return (
    <p className={'save-line small ' + (pending ? 'muted' : 'form-ok')} role="status">
      {pending ? M.saving : done}
    </p>
  );
}

function AccessCard({
  id,
  api,
  snapshot: s,
}: {
  id: string;
  api: ProjectAccessApi;
  snapshot: Snapshot;
}) {
  const person = usePersonName();
  const cache = useQueryClient();
  const name = useId();
  const [pick, setPick] = useState<Snapshot['mode'] | null>(null);
  const [done, setDone] = useState('');
  const save = useMutation({
    mutationFn: (mode: Snapshot['mode']) =>
      api.change(id, { mode, losingAccess: mode === 'assigned' ? s.losingAccess : [] }),
    onSuccess: async (_r, mode) => {
      setPick(null);
      setDone(M.access.saved(M.access[mode].label, now()));
      await cache.invalidateQueries();
    },
  });
  const shown = pick ?? s.mode;
  const losing = s.users
    .filter((u) => s.losingAccess.includes(u.userId))
    .map((u) => person(u.username));
  return (
    <Card pad className="stack" aria-labelledby="access-title">
      <div className="card-head">
        <h2 id="access-title" className="h3">
          {M.access.title}
        </h2>
      </div>
      <fieldset className="choice-cards" disabled={save.isPending}>
        <legend className="sr">{M.access.legend}</legend>
        {(['team', 'assigned'] as const).map((mode) => (
          <label key={mode} className="choice">
            <input
              type="radio"
              name={name}
              value={mode}
              checked={shown === mode}
              onChange={() => {
                save.reset();
                setPick(mode === s.mode ? null : mode);
              }}
            />
            <span className="t">
              {M.access[mode].label}
              {s.mode === mode && <span className="pill">{M.access.current}</span>}
            </span>
            <span className="d">{M.access[mode].body}</span>
            <span className="e">{M.access[mode].effect}</span>
          </label>
        ))}
      </fieldset>
      {pick && (
        <div role="status">
          <WarningBox
            tone={pick === 'assigned' && losing.length ? 'warn' : 'info'}
            title={M.access.previewTitle}
            body={
              pick === 'team'
                ? M.access.widening
                : losing.length
                  ? `${M.access.losing(losing.length)} ${losing.join(', ')}. ${M.access.losingHint}`
                  : M.access.losingNone
            }
          >
            <Button variant="primary" disabled={save.isPending} onClick={() => save.mutate(pick)}>
              {pick === 'assigned' ? M.access.confirmAssigned : M.access.confirmTeam}
            </Button>
            <Button disabled={save.isPending} onClick={() => setPick(null)}>
              {M.access.cancel}
            </Button>
          </WarningBox>
        </div>
      )}
      {(save.isPending || save.error || done) && (
        <SaveLine pending={save.isPending} error={save.error} done={done} />
      )}
    </Card>
  );
}

function PeopleCard({
  id,
  api,
  snapshot: s,
}: {
  id: string;
  api: ProjectAccessApi;
  snapshot: Snapshot;
}) {
  const person = usePersonName();
  const cache = useQueryClient();
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(0);
  const [done, setDone] = useState('');
  const save = useMutation({
    mutationFn: (v: { user: Member; role: Assignment['role'] }) =>
      api.assign(id, { userId: v.user.userId, role: v.role }),
    onSuccess: async (_r, v) => {
      const key: RoleKey = v.role ?? (s.mode === 'team' ? 'team' : 'none');
      setDone(M.people.saved(person(v.user.username), roles[key].name, now()));
      await cache.invalidateQueries();
    },
  });
  const q = search.trim();
  const matches = q ? s.users.filter((u) => person(u.username).includes(q)) : s.users;
  const pages = Math.max(1, Math.ceil(matches.length / PAGE));
  const at = Math.min(page, pages - 1);
  const shown = matches.slice(at * PAGE, at * PAGE + PAGE);
  return (
    <Card pad className="stack" aria-labelledby="people-title">
      <div className="card-head">
        <div>
          <h2 id="people-title" className="h3">
            {M.people.title}
          </h2>
          <p className="small muted">
            {s.mode === 'team' ? M.people.teamNote : M.people.assignedNote}
          </p>
        </div>
        {s.users.length > PAGE && (
          <label className="field-inline small">
            {M.people.search}
            <input
              type="search"
              className="input fit"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(0);
              }}
            />
          </label>
        )}
      </div>
      {s.users.length === 0 ? (
        <p className="muted">{M.people.empty}</p>
      ) : matches.length === 0 ? (
        <p className="muted">{M.people.noMatch(q)}</p>
      ) : (
        <div className="table-scroll">
          <table className="data-table people-table">
            <thead>
              <tr>
                <th scope="col">{M.people.name}</th>
                <th scope="col">{M.people.role}</th>
                <th scope="col" className="can">
                  {M.people.can}
                </th>
              </tr>
            </thead>
            <tbody>
              {shown.map((u) => {
                const key = roleOf(u, s.mode);
                return (
                  <tr key={u.userId}>
                    <th scope="row">{person(u.username)}</th>
                    <td>
                      {key === 'admin' ? (
                        M.people.adminFixed
                      ) : (
                        <select
                          className="select"
                          aria-label={M.people.roleLabel(person(u.username))}
                          disabled={save.isPending}
                          value={key === 'team' || key === 'none' ? '' : key}
                          onChange={(e) =>
                            save.mutate({
                              user: u,
                              role: (e.target.value || null) as Assignment['role'],
                            })
                          }
                        >
                          <option value="">
                            {s.mode === 'team' ? M.people.noneTeam : M.people.noneAssigned}
                          </option>
                          {assignable.map((r) => (
                            <option key={r} value={r}>
                              {roles[r].name}
                            </option>
                          ))}
                        </select>
                      )}
                    </td>
                    <td className="can">{roles[key].can}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {(matches.length > PAGE || save.isPending || save.error || done) && (
        <div className="table-tools">
          {save.isPending || save.error || done ? (
            <SaveLine pending={save.isPending} error={save.error} done={done} />
          ) : (
            <span />
          )}
          {matches.length > PAGE && (
            <div className="pager">
              <Button size="sm" disabled={at === 0} onClick={() => setPage(at - 1)}>
                {M.people.prev}
              </Button>
              <span>
                {M.people.range(
                  at * PAGE + 1,
                  Math.min(matches.length, at * PAGE + PAGE),
                  matches.length,
                )}
              </span>
              <Button size="sm" disabled={at + 1 >= pages} onClick={() => setPage(at + 1)}>
                {M.people.next}
              </Button>
            </div>
          )}
        </div>
      )}
    </Card>
  );
}

function SecondCheck({ id, api }: { id: string; api: ProjectAccessApi }) {
  const person = usePersonName();
  const [percent, setPercent] = useState('');
  const [done, setDone] = useState('');
  const [open, setOpen] = useState(false);
  const field = useId();
  const cache = useQueryClient();
  // 지금 적용된 비율 (서버가 읽기를 주면). 접어 둔 동안에도 제목 줄에 보이도록 바로 읽는다.
  const current = useQuery({
    queryKey: ['access', id, 'second-check'],
    queryFn: () => api.checkSettings!(id),
    enabled: Boolean(api.checkSettings),
  });
  const applied = current.data?.secondCheckPercent;
  useEffect(() => {
    if (applied !== undefined) setPercent((p) => (p === '' ? String(applied) : p));
  }, [applied]);
  const disputes = useQuery({
    queryKey: ['access', id, 'disagreements'],
    queryFn: () => api.disagreements(id),
    enabled: open,
  });
  const save = useMutation({
    mutationFn: (p: number) => api.secondCheck(id, { secondCheckPercent: p }),
    onSuccess: (_r, p) => {
      setDone(M.second.saved(p, now()));
      cache.setQueryData(['access', id, 'second-check'], { secondCheckPercent: p });
    },
  });
  const value = Number(percent);
  const valid = percent !== '' && Number.isInteger(value) && value >= 0 && value <= 100;
  return (
    <details className="adv" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>
        {M.second.summary}{' '}
        <span className="muted small">
          — {M.second.note}
          {applied !== undefined ? ` · ${M.second.now(applied)}` : ''}
        </span>
      </summary>
      <div className="body stack">
        <p className="small muted">{M.second.lead}</p>
        <form
          className="form-rows"
          onSubmit={(e) => {
            e.preventDefault();
            if (valid) save.mutate(value);
          }}
        >
          <label className="form-label" htmlFor={field}>
            {M.second.percent}
          </label>
          <div className="form-control">
            <div className="form-actions">
              <span className="unit-input">
                <input
                  id={field}
                  className="input num"
                  type="number"
                  inputMode="numeric"
                  min="0"
                  max="100"
                  step="1"
                  required
                  value={percent}
                  aria-describedby={field + '-hint'}
                  onChange={(e) => {
                    setPercent(e.target.value);
                    save.reset();
                  }}
                />
                <span>%</span>
              </span>
              <Button type="submit" disabled={save.isPending || !valid}>
                {M.second.apply}
              </Button>
            </div>
            <p className="hint" id={field + '-hint'}>
              {M.second.hint}{' '}
              {applied !== undefined
                ? M.second.nowHint(applied)
                : api.checkSettings
                  ? ''
                  : M.second.current}
            </p>
            {(save.isPending || save.error || done) && (
              <SaveLine pending={save.isPending} error={save.error} done={done} />
            )}
          </div>
        </form>
        <h3 className="h4">{M.second.disagreements}</h3>
        {disputes.error ? (
          <FormError>{disputes.error.message}</FormError>
        ) : !disputes.data ? (
          <p className="muted small" role="status">
            {common.loading}
          </p>
        ) : disputes.data.items.length ? (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">{M.second.when}</th>
                  <th scope="col">{M.second.first}</th>
                  <th scope="col">{M.second.second}</th>
                  <th scope="col">{M.second.comment}</th>
                </tr>
              </thead>
              <tbody>
                {disputes.data.items.map((d, i) => (
                  <tr key={i}>
                    <td>{formatDateTime(d.at) ?? ''}</td>
                    <td>{person(d.firstReviewer)}</td>
                    <td>{person(d.who)}</td>
                    <td>{d.note || <span className="muted">{M.second.noComment}</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="muted small">{M.second.empty}</p>
        )}
      </div>
    </details>
  );
}

function Connections({ id, api, admin }: { id: string; api: ProjectAccessApi; admin: boolean }) {
  const person = usePersonName();
  const [open, setOpen] = useState(false);
  const q = useQuery({
    queryKey: ['access', id, 'connections'],
    queryFn: () => api.connections(id),
    enabled: open,
  });
  const keys = q.data?.[0].items.filter((k) => !k.revoked) ?? [];
  const hook = q.data?.[1];
  const whoKeys = [...new Set(keys.map((k) => person(k.createdBy)).filter(Boolean))].join(', ');
  return (
    <details className="adv" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>
        {M.connections.summary} <span className="muted small">— {M.connections.note}</span>
      </summary>
      <div className="body stack">
        <p className="small muted">{M.connections.lead}</p>
        {q.error ? (
          <FormError>{q.error.message}</FormError>
        ) : !q.data ? (
          <p className="muted small" role="status">
            {common.loading}
          </p>
        ) : (
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">{M.connections.what}</th>
                <th scope="col">{M.connections.state}</th>
                <th scope="col">{M.connections.who}</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <th scope="row">{M.connections.keys}</th>
                <td>{keys.length ? M.connections.keysOn(keys.length) : M.connections.off}</td>
                <td>{keys.length ? whoKeys || M.connections.whoUnknown : '—'}</td>
              </tr>
              <tr>
                <th scope="row">{M.connections.hook}</th>
                <td>{hook?.enabled ? M.connections.on : M.connections.off}</td>
                <td>
                  {hook?.enabled ? person(hook.configuredBy) || M.connections.whoUnknown : '—'}
                </td>
              </tr>
            </tbody>
          </table>
        )}
        {admin && (
          <div>
            <Link className="btn sm" to="/admin/line-keys">
              {M.connections.manage}
            </Link>
          </div>
        )}
      </div>
    </details>
  );
}

/**
 * 맡은 확인: 누가 어느 항목을 언제부터 맡았는지. 맡은 지 30분이 지나면 서버가 풀고, 담당자·관리자는 넘겨받을 수 있다.
 * 접어 두면 서버에 묻지 않는다 (다른 사람이 맡은 항목까지 읽는 includeClaimed는 담당자·관리자만).
 */
function Claims({ id, api }: { id: string; api: ProjectAccessApi }) {
  const person = usePersonName();
  const me = useAccount()?.username ?? '나';
  const navigate = useNavigate();
  const cache = useQueryClient();
  const [open, setOpen] = useState(false);
  const [picked, setPicked] = useState<string | null>(null);
  const [note, setNote] = useState('');
  const [done, setDone] = useState<{ text: string; item: QueueItem } | null>(null);
  const noteId = useId();
  const q = useQuery({
    queryKey: ['review-queue', id, 'claimed'],
    queryFn: () => api.queue(id, { includeClaimed: true }),
    enabled: open,
    refetchInterval: open ? 30000 : false,
  });
  const take = useMutation({
    mutationFn: (item: QueueItem) =>
      api.act(id, {
        item: item.id,
        action: 'takeover',
        ...(note.trim() ? { note: note.trim() } : {}),
      }),
    onSuccess: async (_r, item) => {
      setDone({ text: M.claims.taken(person(item.claimedBy), Q.kinds[item.kind], now()), item });
      setPicked(null);
      setNote('');
      await cache.invalidateQueries({ queryKey: ['review-queue'] });
    },
  });
  // 담당자는 다른 사람의 맡음을 풀 수 있다 (action=release). 담당자가 아니면 서버가 claim_release_forbidden으로 거절한다.
  const free = useMutation({
    mutationFn: (item: QueueItem) => api.act(id, { item: item.id, action: 'release' }),
    onSuccess: async (_r, item) => {
      setDone({ text: M.claims.freed(person(item.claimedBy), Q.kinds[item.kind], now()), item });
      await cache.invalidateQueries({ queryKey: ['review-queue'] });
    },
  });
  const held = (q.data?.items ?? []).filter((i) => i.claimedBy);
  const clock = Date.now();
  return (
    <details className="adv" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>
        {M.claims.summary}{' '}
        <span className="muted small">
          — {q.data ? M.claims.noteCount(held.length) : M.claims.note}
        </span>
      </summary>
      <div className="body stack">
        <p className="small muted">{M.claims.lead}</p>
        {free.error && <FormError>{free.error.message}</FormError>}
        {q.error ? (
          <FormError>{M.claims.failed}</FormError>
        ) : !q.data ? (
          <p className="muted small" role="status">
            {common.loading}
          </p>
        ) : held.length === 0 ? (
          <p className="muted small">{M.claims.empty}</p>
        ) : (
          <div className="table-scroll">
            <table className="data-table claims-table">
              <thead>
                <tr>
                  <th scope="col">{M.claims.what}</th>
                  <th scope="col">{M.claims.who}</th>
                  <th scope="col">{M.claims.since}</th>
                  <th scope="col">{M.claims.until}</th>
                  <th scope="col">
                    <span className="sr">{M.claims.take}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {held.map((item) => {
                  const at = item.claimedAt ? new Date(item.claimedAt) : null;
                  const minutes = at ? Math.floor((clock - at.getTime()) / 60000) : null;
                  // 서버가 정한 자동 해제 시각을 쓴다. 주지 않는 이전 서버만 맡은 시각 + 30분으로 계산한다.
                  const until = item.claimExpiresAt
                    ? formatTimeOfDay(item.claimExpiresAt)
                    : at
                      ? formatTimeOfDay(
                          new Date(at.getTime() + CLAIM_MINUTES * 60000).toISOString(),
                        )
                      : null;
                  const mine = item.claimedBy === me;
                  const kind = Q.kinds[item.kind];
                  return (
                    <ClaimRow
                      key={item.id}
                      kind={kind}
                      detail={
                        item.run
                          ? item.runDisplayName
                            ? M.claims.runNamed(item.runDisplayName, item.photoName ?? null)
                            : M.claims.run(item.run.slice(-6))
                          : item.photoId
                            ? item.photoName
                              ? M.claims.photoNamed(item.photoName)
                              : M.claims.photo(item.photoId.slice(-6))
                            : ''
                      }
                      who={person(item.claimedBy)}
                      since={
                        at && minutes !== null
                          ? M.claims.sinceValue(formatTimeOfDay(item.claimedAt) ?? '', minutes)
                          : '—'
                      }
                      until={until ?? '—'}
                      canTake={!mine}
                      expanded={picked === item.id}
                      onPick={() => {
                        take.reset();
                        setPicked(picked === item.id ? null : item.id);
                      }}
                      form={
                        <form
                          className="takeover-form"
                          onSubmit={(e) => {
                            e.preventDefault();
                            take.mutate(item);
                          }}
                        >
                          <div className="field">
                            <label className="flabel" htmlFor={noteId}>
                              {M.claims.noteLabel}
                            </label>
                            <input
                              id={noteId}
                              className="input"
                              value={note}
                              maxLength={1000}
                              aria-describedby={noteId + '-hint'}
                              onChange={(e) => setNote(e.target.value)}
                            />
                            <span className="hint" id={noteId + '-hint'}>
                              {M.claims.noteHint}
                            </span>
                          </div>
                          <div className="row">
                            <Button type="submit" variant="primary" disabled={take.isPending}>
                              {M.claims.confirm}
                            </Button>
                            <Button disabled={take.isPending} onClick={() => setPicked(null)}>
                              {M.claims.cancel}
                            </Button>
                          </div>
                          {take.error && <FormError>{take.error.message}</FormError>}
                        </form>
                      }
                      takeAria={M.claims.takeAria(kind, person(item.claimedBy))}
                      release={
                        mine ? null : (
                          <LinkButton
                            disabled={free.isPending}
                            aria-label={M.claims.freeAria(kind, person(item.claimedBy))}
                            onClick={() => free.mutate(item)}
                          >
                            {M.claims.free}
                          </LinkButton>
                        )
                      }
                    />
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        {done && (
          <p className="save-line small form-ok" role="status">
            {done.text}{' '}
            {target(id, done.item) && (
              <button
                type="button"
                className="link"
                onClick={() => {
                  const t = target(id, { ...done.item, claimedBy: me });
                  if (t) navigate(t.path, { state: t.state });
                }}
              >
                {M.claims.open}
              </button>
            )}
          </p>
        )}
      </div>
    </details>
  );
}

function ClaimRow({
  kind,
  detail,
  who,
  since,
  until,
  canTake,
  expanded,
  onPick,
  form,
  takeAria,
  release,
}: {
  /** 담당자의 맡기 해제 (내가 맡은 줄에는 없다) */
  release: ReactNode;
  kind: string;
  detail: string;
  who: string;
  since: string;
  until: string;
  canTake: boolean;
  expanded: boolean;
  onPick: () => void;
  form: ReactNode;
  takeAria: string;
}) {
  return (
    <>
      <tr>
        <td>
          <Pill>{kind}</Pill> {detail && <span className="small muted mono">{detail}</span>}
        </td>
        <td>{who}</td>
        <td>{since}</td>
        <td>{until}</td>
        <td>
          {release}{' '}
          {canTake && (
            <Button size="sm" aria-expanded={expanded} aria-label={takeAria} onClick={onPick}>
              {M.claims.take}
            </Button>
          )}
        </td>
      </tr>
      {expanded && (
        <tr className="takeover-row">
          <td colSpan={5}>{form}</td>
        </tr>
      )}
    </>
  );
}
