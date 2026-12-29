import { periodicRead, useRefreshAtMidnight } from '../../api/siteRefresh';
import { retainedProject } from '../../api/projectFile';
import { PassSettings } from '../operation/PassSettings';
import { ProjectLineKeys } from '../admin/LineKeysPanel';
import { RegionCard } from '../data/RegionCard';
import { SmallestDefectCard } from './SmallestDefectCard';
import { fieldNeeded } from '../../domain/sequentialGate';
import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import { useIsMutating, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  useApi,
  useCapabilities,
  useFieldSettings,
  useInferenceKeys,
  useWebhook,
  usePassTargets,
  useReloadPassCriteria,
  useProject,
  useSaveFieldSettings,
  type Project,
} from '../../api';
import { ApiError } from '../../api/types';
import { useOperationDay } from '../../api/operationDay';
import { operationStamp } from '../../domain/operationTime';
import { storageWarning } from '../../api/storageWarning';
import { evidence as E } from '../../messages.evidence';
import { AutoPassRelease } from '../result/PassEvidence';
import {
  changedSinceEdit,
  criteriaSnapshot,
  criteriaValues,
  rateText,
  type Draft,
  type Input,
} from './criteriaDraft';
import type {
  Assignment,
  backend__api__v2__review_queue__Settings as CheckSettings,
} from '../../api/generated';
import {
  CLAIM_MINUTES,
  expectedClaim,
  forgetVerdicts,
  type Disagreement,
  type Member,
  type ProjectAccessApi,
  type QueueItem,
  type Snapshot,
} from '../../api/projectAccess';
import { operation as O, overview } from '../../messages.operation';
import { field } from '../../messages.field';
import { Pill } from '../../components/Tag';
import { useAccount, usePersonName } from '../TeamSession';
import { target } from './TodayQueue';
import { LabelQualityEntry } from './LabelQuality';
import { LabelChecksWaiting } from './LabelChecksWaiting';
import { Button, LinkButton } from '../../components/Button';
import { Card } from '../../components/Card';
import { VerdictBadge } from '../../components/VerdictBadge';
import { ConfirmDialog } from '../../components/Dialogs';
import { FormError } from '../../components/FormError';
import { PageHead } from '../../components/PageHeading';
import { LoadingBlock, PageState, ErrorBlock, RetryNotice } from '../../components/StateMessage';
import { lineReview as LR } from '../../messages.review';
import { formatDateTime, formatTimeOfDay, formatShortId } from '../../domain/format';
import {
  assignable,
  ownership as OWN,
  permission,
  queue as Q,
  roles,
  settings as M,
  type RoleKey,
} from '../../messages.access';
import type { CriteriaField } from '../../domain/nextStep';
import { common, inspection as I } from '../../messages';
import { roleChange as T } from '../../messages.sfAdmin';
import { usePageTitle } from '../../usePageTitle';
import { canUndo, changeResult, type RoleChange } from './roleChange';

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
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from;
  const backTo = from && from.startsWith(`/p/${id}/`) ? from : null;
  // 로그인 없이 쓰는 설치의 두 사람 확인은 설정을 읽은 뒤에 연다. 먼저 옮기면 늦게 나온 내용이 단추를 화면 밖으로 민다.
  const alone = useQuery({
    queryKey: ['access', id, 'second-check'],
    queryFn: () => api!.checkSettings!(id),
    enabled: !team && manage && !!api?.checkSettings && location.hash === '#second-check',
  });
  const ready =
    manage && (location.hash === '#pass-targets' || (team ? !!members.data : !alone.isPending));
  useEffect(() => {
    if (
      !ready ||
      !['#pass-targets', '#project-access', '#project-members', '#second-check'].includes(
        location.hash,
      )
    )
      return;
    const card = document.getElementById(location.hash.slice(1));
    const fold = card?.closest('details');
    if (fold) fold.open = true;
    card?.focus({ preventScroll: true });
    card?.scrollIntoView({ block: 'start' });
    const page = card?.closest('.screen');
    if (location.hash !== '#second-check' || !card || !page) return;
    // 위의 칸이 늦게 나와 이 자리를 밀어내면 다시 맞춘다. 사람이 움직이기 시작하면 멈춘다.
    const watch = new ResizeObserver(() => card.scrollIntoView({ block: 'start' }));
    const stop = () => watch.disconnect();
    const acts = ['wheel', 'pointerdown', 'keydown', 'touchstart'] as const;
    watch.observe(page);
    for (const act of acts) window.addEventListener(act, stop, { once: true, passive: true });
    return () => {
      stop();
      for (const act of acts) window.removeEventListener(act, stop);
    };
  }, [ready, location.hash, location.key]);

  // 자신의 역할을 낮추면 이 화면이 닫힌다. 무엇이 저장됐는지는 닫힌 화면에서도 알린다.
  const [own, setOwn] = useState({ id: '', message: '' });
  const ownResult = own.id === id && own.message && <OwnRoleResult message={own.message} />;

  const head = (
    <PageHead
      back={{ to: backTo ?? '/', label: backTo ? M.backToResult : M.back }}
      above={project.data?.name}
      title={M.title}
      lead={manage && (team ? M.teamLead : M.singleLead)}
    />
  );
  if (project.isPending) return <PageState title={M.title} />;
  if (project.error && !retainedProject(project))
    return (
      <>
        {ownResult}
        <PageState
          title={M.title}
          error={project.error.message}
          onRetry={() => void project.refetch()}
        />
      </>
    );
  if (!project.data) return <PageState title={M.title} />;
  if (!manage)
    return (
      <section className="screen">
        {head}
        {ownResult}
        <Card pad className="notice" role="alert">
          <h2 className="h3">{M.refused.title}</h2>
          <p>{M.refused.body(roles[(access?.role ?? 'none') as RoleKey].name)}</p>
          <div className="acts">
            <Button disabled={project.isFetching} onClick={() => void project.refetch()}>
              {M.refused.refresh}
            </Button>
            <Link className="btn" to="/">
              {M.refused.back}
            </Link>
          </div>
        </Card>
      </section>
    );
  return (
    <section className="screen">
      {head}
      {/* 종류 분류의 설정 바로가기는 저장한 기준부터 보여 준다. */}
      {project.data &&
        !(project.data.task === 'kinds' && location.hash === '#pass-targets') &&
        (['goodbad', 'kinds', 'anomaly', 'location', 'segmentation'] as const).some(
          (t) => t === project.data?.task,
        ) && (
          <PassSettings key={id} project={project.data} open={location.hash === '#pass-targets'}>
            <PassTargets project={project.data} backTo={backTo} />
          </PassSettings>
        )}
      {project.data &&
        location.hash === '#pass-targets' &&
        ['kinds', 'reading', 'enhancement'].includes(project.data.task) && (
          <Card
            pad
            className="stack"
            id="pass-targets"
            tabIndex={-1}
            role="region"
            aria-labelledby="pass-targets-title"
          >
            <p className="eyebrow">{project.data.name}</p>
            <h2 id="pass-targets-title" className="h3">
              {E.settings.title}
            </h2>
            {project.data.task === 'kinds' && project.data.missRateTarget !== undefined && (
              <>
                <p>
                  {E.settings.fieldName.miss} · {rateText(project.data.missRateTarget)}
                </p>
              </>
            )}
            {project.data.task === 'kinds' && project.data.targetReviewShare !== undefined && (
              <p className="small">
                {E.settings.reviewShare(rateText(project.data.targetReviewShare))}
              </p>
            )}
            <StoredSampling key={id} id={id} kinds={project.data.task === 'kinds'} />
            {project.data.task === 'kinds' && (
              <Link className="link" to={location.pathname}>
                {E.settings.editTargets}
              </Link>
            )}
          </Card>
        )}
      <LabelQualityEntry projectId={id} />
      <RegionCard projectId={id} />
      <SmallestDefectCard projectId={id} painted={project.data?.task === 'segmentation'} />
      {enabled &&
        api &&
        (members.error ? (
          <ErrorBlock message={members.error.message} onRetry={() => void members.refetch()} />
        ) : !members.data ? (
          <LoadingBlock />
        ) : (
          <>
            <AccessCard
              key={'access-' + id}
              id={id}
              projectName={project.data.name}
              api={api}
              snapshot={members.data}
              canSetDefault={!!access?.canSetTeamDefault}
            />
            <PeopleCard
              key={'people-' + id}
              projectName={project.data.name}
              id={id}
              api={api}
              snapshot={members.data}
              admin={access?.role === 'admin'}
              onOwnChange={(message) => setOwn({ id, message })}
            />
            {access?.role === 'admin' && api.transferOwnership && (
              <OwnershipCard
                key={'owner-' + id}
                projectName={project.data.name}
                id={id}
                snapshot={members.data}
                transfer={api.transferOwnership}
              />
            )}
            <Claims key={'claims-' + id} id={id} api={api} />
            <SecondCheck key={id} id={id} projectName={project.data.name} api={api} />
            {api.passCopyHistory && (
              <PassCopyHistory key={'copies-' + id} id={id} read={api.passCopyHistory} />
            )}
            <Connections
              id={id}
              name={project.data.name}
              api={api}
              admin={access?.role === 'admin'}
            />
          </>
        ))}
      {/* 로그인 없이 쓰는 설치: 켤 수 없는 까닭을 말하고, 이미 켜져 있으면 여기서 끈다. */}
      {!team && api?.checkSettings && (
        <SecondCheck key={id} id={id} projectName={project.data.name} api={api} />
      )}
    </section>
  );
}

/** 도우미의 설정 바로가기는 직접 편집하지 않는 검사 유형에도 저장된 비율과 기한을 표시한다. */
function StoredSampling({ id, kinds }: { id: string; kinds: boolean }) {
  const api = useApi();
  const current = useFieldSettings(id);
  const s = E.settings;
  const again = () => void current.refetch();
  if (!api.getFieldSettings) return <p role="alert">{s.storedUnavailable}</p>;
  if (current.isError)
    return (
      <RetryNotice
        message={
          storageWarning(current.error)
            ? s.readSpace
            : s.storedUnavailable + ' ' + current.error.message
        }
        onRetry={again}
      />
    );
  if (current.isPending) return <LoadingBlock />;
  const { fieldAuditPercent, fieldPendingHours, goodOnlyStartingMode } = current.data ?? {};
  if (
    !Number.isInteger(fieldAuditPercent) ||
    fieldAuditPercent < 1 ||
    fieldAuditPercent > 100 ||
    fieldPendingHours === undefined ||
    !Number.isInteger(fieldPendingHours) ||
    fieldPendingHours < 1 ||
    fieldPendingHours > 168 ||
    !Object.hasOwn(s.mode, goodOnlyStartingMode)
  )
    return <RetryNotice message={s.storedUnavailable} onRetry={again} />;
  return (
    <div className="stack-sm">
      <h3>{s.storedSamplingTitle}</h3>
      <p className="small muted">{kinds ? s.savedSampling : s.storedSampling}</p>
      <p>
        {s.fieldName.audit} · {fieldAuditPercent}%
      </p>
      <p>
        {s.fieldName.hours} · {fieldPendingHours}
        {s.hoursUnit}
      </p>
      <p>
        {s.modeLabel} · {s.mode[goodOnlyStartingMode].label}
      </p>
      <p className="small muted">{s.modelSampling}</p>
    </div>
  );
}

/**
 * 자동 합격 기준 (담당자): 목표 미검률, 현장 표본 비율과 이상 영역의 확인할 양품 비율. 검출·영역 분할도 같은 목표와 표본을 쓴다. 목표를 바꾸면 서버는 허용 여부만 다시 판단한다.
 * 결과 화면의 "목표 미검률 바꾸기"가 #pass-targets로 이곳을 연다.
 */
function PassTargets({ project, backTo }: { project: Project; backTo: string | null }) {
  const current = useFieldSettings(project.id);
  const saveField = useSaveFieldSettings(project.id);
  const api = useApi();
  const second = useQuery({
    queryKey: ['access', project.id, 'second-check'],
    queryFn: () => api.projectAccess!.checkSettings!(project.id),
    enabled: Boolean(api.projectAccess?.checkSettings),
  });
  const missId = useId();
  const shareId = useId();
  const percentId = useId();
  const hoursId = useId();
  const modeName = useId();
  const latest = criteriaSnapshot(project, current.data, second.data?.secondCheckPercent);
  const [draft, setDraft] = useState<Draft>();
  const initial = draft
    ? {
        ...draft.initial,
        field: draft.initial.field ?? latest.field,
        second: draft.initial.second ?? latest.second,
      }
    : latest;
  const field = initial.field;
  const target = latest.target;
  const anomaly = latest.anomaly;
  const saveTargets = usePassTargets(project.id, initial.revision);
  type Saved = { values: Draft['initial']; message: string; fieldOnly?: boolean };
  const [previousTarget, setPreviousTarget] = useState<Saved>();
  const [saveResult, setSaveResult] = useState<Saved>();
  const comparison = saveResult?.fieldOnly
    ? { ...latest, field: saveResult.values.field }
    : saveResult?.values;
  const done =
    saveResult && comparison && !changedSinceEdit(comparison, latest) ? saveResult.message : '';
  const [partial, setPartial] = useState('');
  const reload = useReloadPassCriteria(project.id);
  const refreshing = reload.isPending;
  const pending = saveTargets.isPending || saveField.isPending || refreshing;
  const error = saveTargets.error ?? saveField.error;
  const conflict =
    error instanceof ApiError &&
    [
      'policy_changed',
      'field_settings_changed',
      'revision_required',
      'policy_version_missing',
    ].includes(error.code);
  const stale = changedSinceEdit(initial, latest) || conflict;
  const readError = current.error ?? second.error;
  const space = storageWarning(current.error) ?? storageWarning(second.error);
  const reading =
    (!!api.getFieldSettings && current.isPending) ||
    (!!api.projectAccess?.checkSettings && second.isPending);
  const secondPercent = initial.second ?? 0;
  const passed = project.passesBeforeTightening ?? [];
  const input = draft?.input ?? {};
  const {
    miss,
    share,
    percent,
    hours,
    chosen,
    missValue,
    missRange,
    missValid,
    shareValue,
    shareRange,
    shareValid,
    auditValue,
    auditValid,
    hoursValue,
    hasHours,
    hoursValid,
    missRate,
    shareRate,
    changed,
    valid,
  } = criteriaValues(initial, input);
  const blocked =
    pending ||
    stale ||
    reading ||
    !!readError ||
    latest.revision === null ||
    changed.length === 0 ||
    !valid;

  const clear = () => {
    setSaveResult(undefined);
    setPartial('');
    saveTargets.reset();
    saveField.reset();
  };
  const edit = (update: Input) => {
    if (pending || stale) return;
    setDraft({ initial, input: { ...input, ...update } });
    clear();
  };
  const retryRead = () => {
    if (current.error) void current.refetch();
    if (second.error) void second.refetch();
  };
  const refresh = () => {
    reload.mutate(undefined, {
      onSuccess: () => {
        setDraft(undefined);
        setPreviousTarget(undefined);
        clear();
      },
    });
  };

  // 합격을 쉽게 하는 변경은 사유를 적고 한 번 더 누른다. 엄격하게 하는 변경은 바로 저장한다.
  const lowered =
    field !== undefined && changed.includes('audit') && auditValue < field.fieldAuditPercent;
  const [asking, setAsking] = useState(false);
  const [why, setWhy] = useState('');
  const submit = async (reason?: string) => {
    if (blocked) return;
    if (lowered && !reason) {
      setWhy('');
      setAsking(true);
      return;
    }
    setAsking(false);
    clear();
    const has = (k: CriteriaField) => changed.includes(k);
    const names = changed.map((k) => E.settings.fieldName[k]).join(', ');
    const targets = has('miss') || has('share');
    const fieldSettings =
      field && (has('audit') || has('hours') || has('mode'))
        ? {
            expected: field,
            fieldAuditPercent: auditValue,
            goodOnlyStartingMode: chosen,
            ...(hasHours ? { fieldPendingHours: hoursValue } : {}),
            ...(reason ? { reason } : {}),
          }
        : undefined;
    let values = initial;
    try {
      if (targets) {
        // 목표와 표본을 함께 편집했다면 한 요청에서 처음 본 두 값과 대조하고 함께 저장한다.
        const saved = await saveTargets.mutateAsync({
          ...(has('miss') ? { missRateTarget: missRate } : {}),
          ...(has('share') ? { targetReviewShare: shareRate } : {}),
          expectedRevision: initial.revision ?? undefined,
          fieldSettings,
        });
        values = criteriaSnapshot(saved, fieldSettings ?? field, initial.second);
        if (values.target !== missRate || values.share !== shareRate) {
          setPartial(E.settings.checkSaved(names));
          return;
        }
        setPreviousTarget({ values, message: E.settings.savedTargets(has('miss'), has('share')) });
      } else if (fieldSettings) {
        // 표본만 바꾸는 요청에는 목표를 싣지 않는다.
        const stored = await saveField.mutateAsync(fieldSettings);
        values = { ...values, field: stored };
      }
      setDraft(undefined);
      setSaveResult({ values, fieldOnly: !targets, message: E.settings.saved(names) });
    } catch {
      const prior =
        !targets && previousTarget && !changedSinceEdit(previousTarget.values, latest)
          ? previousTarget.message
          : '';
      setPartial([prior, E.settings.checkSaved(names)].filter(Boolean).join(' '));
    }
  };
  return (
    <Card
      pad
      className="stack"
      id="pass-targets"
      tabIndex={-1}
      role="region"
      aria-labelledby="pass-targets-title"
    >
      <div className="card-head">
        <div>
          <p className="eyebrow">{project.name}</p>
          <h2 id="pass-targets-title" className="h3">
            {E.settings.title}
          </h2>
        </div>
        <span className="pill">{E.settings.current(rateText(target))}</span>
      </div>
      <p className="small muted">{E.settings.lead}</p>
      {project.task === 'goodbad' && project.targetReviewShare !== undefined && (
        <p className="small">{E.settings.reviewShare(rateText(project.targetReviewShare))}</p>
      )}
      {reading && (
        <p role="status" className="small muted">
          {E.settings.reading}
        </p>
      )}
      {readError &&
        (current.isError && !space ? (
          <div className="row warn" role="alert">
            <span>{E.settings.failedField}</span>
            <Button size="sm" disabled={current.isFetching} onClick={retryRead}>
              {E.settings.retryField}
            </Button>
          </div>
        ) : (
          <RetryNotice
            message={space ? E.settings.readSpace : E.settings.readError(readError.message)}
            onRetry={retryRead}
          />
        ))}
      {(stale || latest.revision === null) && (
        <div className="row warn" role="alert">
          <span>
            {reload.isError
              ? E.settings.reloadFailed
              : latest.revision === null
                ? E.settings.noRevision
                : E.settings.criteriaChanged}
          </span>
          <Button size="sm" disabled={pending} onClick={refresh}>
            {refreshing ? E.settings.reloading : E.settings.reload}
          </Button>
        </div>
      )}
      <form
        className="form-rows"
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <label className="form-label" htmlFor={missId}>
          {E.settings.missLabel}
        </label>
        <div className="form-control">
          <span className="unit-input">
            <input
              disabled={pending || stale}
              id={missId}
              className="input num"
              type="number"
              inputMode="decimal"
              min="0.1"
              max="5"
              step={Number.isInteger(missValue * 10) ? '0.1' : 'any'}
              required
              value={miss}
              aria-invalid={miss !== '' && !missValid}
              aria-describedby={`${missId}-hint ${missId}-effect`}
              onChange={(e) => edit({ miss: e.target.value })}
            />
            <span>%</span>
          </span>
          <p className="hint" id={missId + '-hint'}>
            {missValid
              ? E.settings.missHint(missValue)
              : missRange
                ? E.settings.missStep
                : E.settings.missRange}
          </p>
          <p className="hint" id={missId + '-effect'}>
            {E.settings.missEffect}
          </p>
        </div>
        {anomaly && (
          <>
            <label className="form-label" htmlFor={shareId}>
              {E.settings.shareLabel}
            </label>
            <div className="form-control">
              <span className="unit-input">
                <input
                  disabled={pending || stale}
                  id={shareId}
                  className="input num"
                  type="number"
                  inputMode="decimal"
                  min="0"
                  max="100"
                  step={Number.isInteger(shareValue) ? '1' : 'any'}
                  required
                  value={share}
                  aria-invalid={share !== '' && !shareValid}
                  aria-describedby={shareId + '-hint'}
                  onChange={(e) => edit({ share: e.target.value })}
                />
                <span>%</span>
              </span>
              <p className="hint" id={shareId + '-hint'}>
                {shareValid
                  ? E.settings.shareHint(String(shareValue))
                  : shareRange
                    ? E.settings.shareStep
                    : E.settings.shareRange}
              </p>
            </div>
          </>
        )}
        {field && (
          <>
            <label className="form-label" htmlFor={percentId}>
              {E.settings.auditLabel}
            </label>
            <div className="form-control">
              <span className="unit-input">
                <input
                  disabled={pending || stale}
                  id={percentId}
                  className="input num"
                  type="number"
                  inputMode="numeric"
                  min="1"
                  max="100"
                  step="1"
                  required
                  value={percent}
                  aria-invalid={percent !== '' && !auditValid}
                  aria-describedby={`${percentId}-hint ${percentId}-caveat`}
                  onChange={(e) => edit({ audit: e.target.value })}
                />
                <span>%</span>
              </span>
              <p className="hint" id={percentId + '-hint'}>
                {auditValid ? E.settings.auditHint : E.settings.auditRange}
                {auditValid && secondPercent > auditValue
                  ? ` ${E.settings.auditSecond(secondPercent)}`
                  : ''}
              </p>
              <p className="hint" id={percentId + '-caveat'}>
                {E.settings.auditCaveat}
              </p>
            </div>
            {hasHours && (
              <>
                <label className="form-label" htmlFor={hoursId}>
                  {E.settings.pendingHoursLabel}
                </label>
                <div className="form-control">
                  <span className="unit-input">
                    <input
                      disabled={pending || stale}
                      id={hoursId}
                      className="input num"
                      type="number"
                      inputMode="numeric"
                      min="1"
                      max="168"
                      step="1"
                      required
                      value={hours}
                      aria-invalid={hours !== '' && !hoursValid}
                      aria-describedby={hoursId + '-hint'}
                      onChange={(e) => edit({ hours: e.target.value })}
                    />
                    <span>{E.settings.hoursUnit}</span>
                  </span>
                  <p className="hint" id={hoursId + '-hint'}>
                    {hoursValid ? E.settings.pendingHoursHint : E.settings.pendingHoursRange}
                  </p>
                </div>
              </>
            )}
            {anomaly && (
              <>
                <span className="form-label" id={modeName + '-label'}>
                  {E.settings.modeLabel}
                </span>
                <div
                  className="form-control field-settings"
                  role="radiogroup"
                  aria-labelledby={modeName + '-label'}
                >
                  {(['hold_until_verified'] as const).map((m) => (
                    <label key={m} className="pass-start-mode">
                      <input
                        disabled={pending || stale}
                        type="radio"
                        name={modeName}
                        value={m}
                        checked={chosen === m}
                        aria-labelledby={`${modeName}-${m}-label`}
                        aria-describedby={`${modeName}-${m}`}
                        onChange={() => edit({ mode: m })}
                      />
                      <span id={`${modeName}-${m}-label`}>{E.settings.mode[m].label}</span>
                      <span className="hint" id={`${modeName}-${m}`}>
                        {missValid
                          ? E.settings.mode[m].cost(fieldNeeded(0, 0, missRate), rateText(missRate))
                          : E.settings.mode[m].needTarget}
                      </span>
                    </label>
                  ))}
                  <p className="hint">{E.settings.modeFixed}</p>
                </div>
              </>
            )}
          </>
        )}
        <span className="form-label" />
        <div className="form-control">
          <Button type="submit" disabled={blocked}>
            {E.settings.save}
          </Button>
        </div>
      </form>
      {asking && lowered && !blocked && (
        <form
          className="stack-sm"
          aria-label={E.settings.lowerTitle(field.fieldAuditPercent, auditValue)}
          onSubmit={(e) => {
            e.preventDefault();
            if (why.trim().length >= 2) void submit(why.trim());
          }}
        >
          <p>
            <b>{E.settings.lowerTitle(field.fieldAuditPercent, auditValue)}</b>{' '}
            {E.settings.lowerEffect}
          </p>
          <label>
            <span className="small">{E.settings.lowerReason}</span>
            <textarea
              autoFocus
              className="input"
              rows={2}
              maxLength={500}
              value={why}
              onChange={(e) => setWhy(e.target.value)}
            />
          </label>
          <div className="row">
            <Button type="submit" size="sm" disabled={why.trim().length < 2}>
              {E.settings.lowerConfirm(auditValue)}
            </Button>
            <Button size="sm" onClick={() => setAsking(false)}>
              {E.settings.lowerKeep}
            </Button>
          </div>
        </form>
      )}
      {partial && !conflict && <p className="small">{partial}</p>}
      {!refreshing && !conflict && (pending || error || done) && (
        <SaveLine pending={pending} error={error} done={done} />
      )}
      {passed.length > 0 && (
        <div className="small" role="note">
          <p>{E.settings.passesBeforeTightening(passed.length)}</p>
          <details className="adv">
            <summary>{E.settings.passesBeforeTighteningList}</summary>
            <ul className="body mono">
              {passed.map((id) => (
                <li key={id}>{id}</li>
              ))}
            </ul>
          </details>
        </div>
      )}
      {done && backTo && (
        <p className="small">
          <Link className="link" to={backTo}>
            {M.backToResultAfterSave}
          </Link>
        </p>
      )}
      <AutoPassRelease project={project} />
    </Card>
  );
}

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

const changedMembership = (error: unknown) =>
  error instanceof ApiError && error.code === 'revision_changed';

function RoleImpact({ people, title }: { people: string[]; title: string }) {
  return (
    <div className="small">
      <b>{title}</b>
      {people.length > 3 ? (
        <details className="adv">
          <summary>{M.access.fullList}</summary>
          <p className="body">{people.join(', ')}</p>
        </details>
      ) : (
        people.length > 0 && <p>{people.join(', ')}</p>
      )}
    </div>
  );
}

/** 저장 직후 다시 읽은 명단에서 확인한 결과만 안내한다. 다른 카드에서 권한이 바뀌어도 지난 결과를 남기지 않는다. */
function useMembershipNotice(id: string, snapshot: Snapshot) {
  const cache = useQueryClient();
  const [notice, setNotice] = useState<{ list: Snapshot; message: string }>();
  const done = notice?.list === snapshot ? notice.message : '';
  const clear = () => setNotice(undefined);
  const confirm = async (message: string, matches: (current: Snapshot) => boolean) => {
    await cache.invalidateQueries();
    const list = cache.getQueryData<Snapshot>(['access', id]);
    if (!list || !matches(list)) throw new ApiError('revision_changed', permission.membersChanged);
    setNotice({ list, message });
  };
  return { done, clear, confirm };
}

// 세 카드가 같은 명단 버전으로 저장한다. 변경 결과를 다시 읽기 전에는 다음 저장을 받지 않는다.
function useMembershipUpdate(id: string) {
  const mutationKey = ['access', id];
  const pending = useIsMutating({ mutationKey }) > 0;
  return { mutationKey, pending };
}

type AccessDraft = {
  mode: Snapshot['mode'];
  defaultRole?: Snapshot['defaultRole'];
  revision: Snapshot['revision'];
};

function AccessCard({
  id,
  projectName,
  api,
  snapshot: s,
  canSetDefault,
}: {
  id: string;
  projectName: string;
  api: ProjectAccessApi;
  snapshot: Snapshot;
  canSetDefault: boolean;
}) {
  const person = usePersonName();
  const cache = useQueryClient();
  const name = useId();
  const field = useId();
  const [draft, setDraft] = useState<AccessDraft>();
  const { done, clear, confirm } = useMembershipNotice(id, s);
  const { mutationKey, pending } = useMembershipUpdate(id);
  const save = useMutation({
    mutationKey,
    mutationFn: ({ mode, defaultRole, revision }: AccessDraft) =>
      api.change(
        id,
        {
          mode,
          defaultRole,
          losingAccess: mode === 'assigned' ? s.losingAccess : [],
        },
        revision,
      ),
    onSuccess: async (_r, { mode, defaultRole }) => {
      setDraft(undefined);
      await confirm(
        defaultRole && mode === s.mode
          ? permission.defaultRoleSaved
          : M.access.saved(M.access[mode].label, now()),
        (list) => list.mode === mode && list.defaultRole === (defaultRole ?? s.defaultRole),
      );
    },
    onError: async (error) => {
      if (!changedMembership(error)) return;
      setDraft(undefined);
      await cache.invalidateQueries();
    },
  });
  const stale = !!draft && draft.revision !== s.revision;
  const shown = stale ? s.mode : (draft?.mode ?? s.mode);
  const switching = shown !== s.mode;
  const current = s.defaultRole ?? 'team';
  const proposed = stale ? current : (draft?.defaultRole ?? current);
  const edit = (mode: Snapshot['mode'], defaultRole?: Snapshot['defaultRole']) => {
    save.reset();
    clear();
    setDraft(
      mode === s.mode && (!defaultRole || current === defaultRole)
        ? undefined
        : { mode, defaultRole, revision: s.revision },
    );
  };
  const apply = () => {
    if (draft && !stale && !pending) save.mutate(draft);
  };
  const losses = new Set(s.losingAccess);
  const affected = s.users
    .filter((u) =>
      switching ? (shown === 'assigned' ? losses.has(u.userId) : u.role === null) : u.usesDefault,
    )
    .map((u) => person(u.username));
  return (
    <Card
      pad
      className="stack"
      role="region"
      id="project-access"
      tabIndex={-1}
      aria-labelledby="access-title"
    >
      <div className="card-head">
        <div>
          <p className="eyebrow">{projectName}</p>
          <h2 id="access-title" className="h3">
            {M.access.title}
          </h2>
        </div>
      </div>
      {pending && !save.isPending && <p className="small muted">{permission.savingMembers}</p>}
      <fieldset className="choice-cards" disabled={pending}>
        <legend className="sr">{M.access.legend}</legend>
        {(['team', 'assigned'] as const).map((mode) => (
          <label key={mode} className="choice">
            <input
              type="radio"
              name={name}
              value={mode}
              checked={shown === mode}
              onChange={() => edit(mode)}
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
      {shown === 'team' && (
        <div className="row">
          <label htmlFor={field}>{permission.defaultRole}</label>
          <select
            id={field}
            className="select fit"
            value={proposed}
            disabled={!canSetDefault || pending}
            onChange={(e) => edit(shown, e.target.value as Snapshot['defaultRole'])}
          >
            {(['team', 'labeller', 'inspector', 'viewer'] as const).map((r) => (
              <option key={r} value={r}>
                {roles[r].name}
              </option>
            ))}
          </select>
        </div>
      )}
      {draft && !stale && (
        <div className="stack warn" role="status">
          <b>{M.access.previewTitle}</b>
          {shown === 'assigned' ? (
            <>
              <RoleImpact
                people={affected}
                title={affected.length ? M.access.losing(affected.length) : M.access.losingNone}
              />
              {affected.length > 0 && <p>{M.access.losingHint}</p>}
            </>
          ) : (
            <>
              {switching && <p>{M.access.widening}</p>}
              <div>
                <strong>
                  {permission.defaultRole} ·{' '}
                  {current === proposed
                    ? roles[proposed].name
                    : M.access.change(roles[current].name, roles[proposed].name)}
                </strong>
                <p>{roles[proposed].can}</p>
              </div>
              <RoleImpact
                people={affected}
                title={
                  switching ? M.access.gaining(affected.length) : M.access.affected(affected.length)
                }
              />
              <p className="small">{M.access.keep}</p>
            </>
          )}
          {switching && (
            <div className="row">
              <Button variant="primary" disabled={pending} onClick={apply}>
                {shown === 'assigned' ? M.access.confirmAssigned : M.access.confirmTeam}
              </Button>
              <Button disabled={pending} onClick={() => edit(s.mode)}>
                {M.access.cancel}
              </Button>
            </div>
          )}
        </div>
      )}
      {s.mode === 'team' &&
        !switching &&
        (canSetDefault ? (
          <div className="row">
            <Button disabled={pending || proposed === current} onClick={apply}>
              {permission.saveDefaultRole}
            </Button>
            {proposed !== current && (
              <Button disabled={pending} onClick={() => edit(s.mode)}>
                {M.access.cancel}
              </Button>
            )}
          </div>
        ) : (
          <p className="small muted">{permission.defaultRoleRestricted}</p>
        ))}
      {stale && !save.isPending && <FormError>{permission.membersChanged}</FormError>}
      {(save.isPending || save.error || done) && (
        <SaveLine pending={save.isPending} error={save.error} done={done} />
      )}
    </Card>
  );
}

function OwnershipCard({
  id,
  projectName,
  snapshot,
  transfer,
}: {
  id: string;
  projectName: string;
  snapshot: Snapshot;
  transfer: NonNullable<ProjectAccessApi['transferOwnership']>;
}) {
  const person = usePersonName();
  const cache = useQueryClient();
  const [target, setTarget] = useState<{ id: string; revision?: string }>();
  const [confirm, setConfirm] = useState(false);
  const stale = !!target && target.revision !== snapshot.revision;
  const { mutationKey, pending } = useMembershipUpdate(id);
  const save = useMutation({
    mutationKey,
    mutationFn: (user: NonNullable<typeof target>) => transfer(id, user.id, user.revision),
    onSuccess: async () => {
      setTarget(undefined);
      await cache.invalidateQueries();
    },
    onError: async (error) => {
      if (!changedMembership(error)) return;
      setTarget(undefined);
      await cache.invalidateQueries();
    },
  });
  const member = !stale && snapshot.users.find((user) => user.userId === target?.id);
  const previous = snapshot.users.find((u) => u.username === snapshot.owner);
  const change = (u: Member, after: RoleKey) =>
    M.access.change(roles[roleOf(u, snapshot.mode)].name, roles[after].name);
  const oldGrant =
    previous?.role === 'admin'
      ? OWN.previousAdmin(person(previous.username))
      : previous
        ? OWN.previous(
            person(previous.username),
            change(previous, previous.roleAfterTransfer ?? 'none'),
          )
        : OWN.absent;
  return (
    <Card pad className="stack">
      <div>
        <p className="eyebrow">{projectName}</p>
        <h2 className="h3">{OWN.title}</h2>
      </div>
      {snapshot.owner && <p>{OWN.current(person(snapshot.owner))}</p>}
      {pending && !save.isPending && <p className="small muted">{permission.savingMembers}</p>}
      <label className="field">
        <span>{OWN.target}</span>
        <select
          className="select fit"
          disabled={pending}
          value={member ? member.userId : ''}
          onChange={(e) => {
            save.reset();
            setConfirm(false);
            setTarget(
              e.target.value ? { id: e.target.value, revision: snapshot.revision } : undefined,
            );
          }}
        >
          <option value="">{OWN.choose}</option>
          {snapshot.users
            .filter((user) => user.username !== snapshot.owner)
            .map((user) => (
              <option key={user.userId} value={user.userId}>
                {person(user.username)}
              </option>
            ))}
        </select>
      </label>
      <div>
        <Button disabled={!member || pending} onClick={() => setConfirm(true)}>
          {OWN.submit}
        </Button>
      </div>
      {stale && !save.isPending && <FormError>{permission.membersChanged}</FormError>}
      <SaveLine
        pending={save.isPending}
        error={save.error}
        done={save.isSuccess && previous?.userId === save.variables.id ? OWN.done : ''}
      />
      <ConfirmDialog
        open={confirm && !!member}
        onOpenChange={(open) => {
          setConfirm(open);
          if (!open) setTarget(undefined);
        }}
        title={OWN.confirmTitle}
        body={
          member
            ? OWN.confirmBody(
                projectName,
                person(member.username),
                change(member, member.role === 'admin' ? 'admin' : 'manager'),
                oldGrant,
              )
            : ''
        }
        keepLabel={common.cancel}
        confirmLabel={OWN.confirm}
        onConfirm={() => member && target && !pending && save.mutate(target)}
      />
    </Card>
  );
}

/** 자신의 역할을 낮춘 결과. 고르던 칸이 사라졌으므로 결과로 초점을 옮긴다. 되돌릴 권한이 없어 되돌리기는 두지 않는다. */
function OwnRoleResult({ message }: { message: string }) {
  const ref = useRef<HTMLParagraphElement>(null);
  useEffect(() => ref.current?.focus({ preventScroll: true }), []);
  return (
    <p ref={ref} tabIndex={-1} role="status" className="form-ok">
      {message}
    </p>
  );
}

function PeopleCard({
  id,
  projectName,
  api,
  snapshot: s,
  admin,
  onOwnChange,
}: {
  id: string;
  api: ProjectAccessApi;
  projectName: string;
  snapshot: Snapshot;
  admin: boolean;
  onOwnChange: (message: string) => void;
}) {
  const person = usePersonName();
  const me = useAccount()?.username;
  // 서버가 저장한 뒤 명단이 또 바뀌면 오류로 알리지만, 되돌리기가 거절된 것은 아니다.
  const [accepted, setAccepted] = useState(false);
  const cache = useQueryClient();
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(0);
  const { done, clear, confirm } = useMembershipNotice(id, s);
  const [restore, setRestore] = useState<{ user: Member; revision?: string }>();
  const stale = !!restore && restore.revision !== s.revision;
  const { mutationKey, pending } = useMembershipUpdate(id);
  const save = useMutation({
    mutationKey,
    onMutate: () => setAccepted(false),
    mutationFn: (v: RoleChange) =>
      api.assign(id, { userId: v.user.userId, role: v.role }, v.revision),
    onError: async (error) => {
      clear();
      if (changedMembership(error)) await cache.invalidateQueries();
    },
    onSuccess: async (_r, v) => {
      setAccepted(true);
      // 개별 역할을 지우면 무엇이 적용되는지 그대로 말한다 (팀 전체 기본 역할, 또는 역할 없음).
      const wasOwner = v.user.username === s.owner;
      const expected =
        v.role ?? (wasOwner ? 'manager' : s.mode === 'team' ? (s.defaultRole ?? 'team') : null);
      const message = changeResult(v, s, person(v.user.username), now());
      const own = v.user.username === me;
      if (own) onOwnChange(message);
      await confirm(message, (list) => {
        const saved = list.users.find((u) => u.userId === v.user.userId);
        return (
          saved?.role === expected &&
          list.owner === s.owner &&
          saved.usesDefault === (!wasOwner && !v.role)
        );
      });
      if (own) onOwnChange('');
    },
  });
  const last = save.variables;
  const failure =
    save.error && (last?.undo && !accepted ? T.undoFailed(save.error.message) : save.error.message);
  const result = (u?: Member) => {
    if (failure) return <FormError>{failure}</FormError>;
    const undo = u && done && !save.isPending && canUndo(last, s);
    return (
      <span className="role-result small">
        <span role="status" className={save.isPending ? 'muted' : 'form-ok'}>
          {save.isPending ? T.saving : done}
        </span>
        {undo && (
          <LinkButton
            aria-label={T.undoLabel(person(u.username))}
            disabled={pending}
            onClick={(e) => {
              // 되돌리기 단추는 곧 사라진다. 초점은 같은 사람의 역할 칸에 둔다.
              e.currentTarget.closest('td')?.querySelector('select')?.focus();
              save.mutate({
                user: u,
                revision: s.revision,
                role: last.before ?? null,
                undo: true,
              });
            }}
          >
            {T.undo}
          </LinkButton>
        )}
      </span>
    );
  };
  const q = search.trim();
  const matches = q ? s.users.filter((u) => person(u.username).includes(q)) : s.users;
  const pages = Math.max(1, Math.ceil(matches.length / PAGE));
  const at = Math.min(page, pages - 1);
  const shown = matches.slice(at * PAGE, at * PAGE + PAGE);
  const reported = save.isPending || !!failure || !!done;
  const inRow = (u: Member) => reported && last?.user.userId === u.userId;
  const below = reported && !shown.some(inRow);
  return (
    <Card
      pad
      className="stack"
      role="region"
      id="project-members"
      tabIndex={-1}
      aria-labelledby="people-title"
    >
      {stale && <FormError>{permission.membersChanged}</FormError>}
      <ConfirmDialog
        open={!!restore && !stale}
        onOpenChange={(open) => {
          if (!open) setRestore(undefined);
        }}
        title={OWN.clearTitle}
        body={
          restore
            ? OWN.clearBody(
                projectName,
                person(restore.user.username),
                roles[roleOf(restore.user, s.mode)].name,
              )
            : ''
        }
        keepLabel={common.cancel}
        confirmLabel={OWN.clear}
        onConfirm={() => {
          if (restore && !stale && admin && !pending) save.mutate({ ...restore, role: null });
        }}
      />
      <div className="card-head">
        <div>
          <p className="eyebrow">{projectName}</p>
          <h2 id="people-title" className="h3">
            {M.people.title}
          </h2>
          <p className="small muted">
            {pending && !save.isPending
              ? permission.savingMembers
              : s.mode === 'team'
                ? M.people.teamNote
                : M.people.assignedNote}
          </p>
        </div>
        {s.users.length > 0 && (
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
      <p className="small muted">{permission.viewerDownload}</p>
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
                const assigned = u.usesDefault || key === 'team' || key === 'none' ? '' : key;
                return (
                  <tr key={u.userId}>
                    <th scope="row">
                      {person(u.username)}
                      {u.username === s.owner && (
                        <span className="small muted"> · {OWN.owner}</span>
                      )}
                    </th>
                    <td>
                      {key === 'admin' ? (
                        M.people.adminFixed
                      ) : u.username === s.owner ? (
                        <div className="row">
                          <span>{roles[key].name}</span>
                          {admin && key !== 'manager' && (
                            <Button
                              size="sm"
                              disabled={pending}
                              onClick={() => {
                                save.reset();
                                clear();
                                setRestore({ user: u, revision: s.revision });
                              }}
                            >
                              {OWN.clear}
                            </Button>
                          )}
                        </div>
                      ) : (
                        <select
                          className="select"
                          aria-label={M.people.roleLabel(person(u.username))}
                          // 저장하는 동안에도 방금 쓴 칸의 초점을 잃지 않도록 이 칸만 disabled로 두지 않는다.
                          disabled={pending && !(save.isPending && inRow(u))}
                          aria-disabled={pending || undefined}
                          value={assigned}
                          onChange={(e) => {
                            if (pending) return;
                            save.mutate({
                              user: u,
                              revision: s.revision,
                              role: (e.target.value || null) as Assignment['role'],
                              before: (assigned || null) as Assignment['role'],
                            });
                          }}
                        >
                          <option value="">
                            {s.mode === 'team'
                              ? M.people.defaultOption(roles[s.defaultRole ?? 'team'].name)
                              : M.people.noneAssigned}
                          </option>
                          {assignable.map((r) => (
                            <option key={r} value={r}>
                              {roles[r].name}
                            </option>
                          ))}
                        </select>
                      )}
                      {inRow(u) && result(u)}
                    </td>
                    <td className="can">{roles[key].can}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {(matches.length > PAGE || below) && (
        <div className="table-tools">
          {below ? result() : <span />}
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

type CheckSwitch = 'secondCheckBlind' | 'partCheckAllowed';

function SecondCheck({
  id,
  api,
  projectName,
}: {
  id: string;
  api: ProjectAccessApi;
  projectName: string;
}) {
  const person = usePersonName();
  const [draft, setDraft] = useState<{ before: number; on: boolean }>();
  const [saved, setSaved] = useState<{ value: number; message: string }>();
  const [open, setOpen] = useState(false);
  const field = useId();
  const cache = useQueryClient();
  const key = ['access', id, 'second-check'];
  const current = useQuery({
    queryKey: key,
    queryFn: () => api.checkSettings!(id),
    enabled: Boolean(api.checkSettings),
  });
  const disputes = useQuery({
    queryKey: ['access', id, 'disagreements'],
    queryFn: () => api.disagreements(id),
    enabled: open && !current.data?.secondCheckUnavailable,
  });
  // 설정을 바꾼 뒤에도 폴더가 답하지 않아 옮기지 못한 사본이 있으면 이 자리에서 알린다.
  const site = useApi();
  const copies = useQuery({
    queryKey: ['access', id, 'copies-after-switch'],
    queryFn: () => site.listPassCopies(id, 0),
    enabled: false,
  });
  const applied = current.isSuccess ? current.data.secondCheckPercent : undefined;
  const stale = draft && applied !== undefined && draft.before !== applied;
  const done = saved && saved.value === applied ? saved.message : '';
  // 이 판의 두 사람 확인은 꺼짐(0) 또는 모든 합격(100)이다. 저장된 그 사이 값은 서버가 켜짐으로 읽는다.
  const on = draft ? draft.on : applied === undefined ? undefined : applied !== 0;
  // 로그인 없이 쓰는 설치에서는 켤 수 없다. 이미 켜져 있으면 끌 수 있어야 하므로 고르는 자리를 남긴다.
  const unavailable = current.data?.secondCheckUnavailable ?? null;
  const locked = unavailable !== null && applied === 0;
  const save = useMutation({
    mutationFn: async ({ before, value }: { before: number; value: number }) => {
      // 표본 확인 비율과 달리 이 경로는 저장 조건을 받지 않는다. 적용 직전에 서버 값을 다시 확인한다.
      const checked = await current.refetch();
      if (!checked.isSuccess || checked.data.secondCheckPercent !== before) return false;
      await api.secondCheck(id, { secondCheckPercent: value });
      return true;
    },
    onSuccess: (confirmed, { value }) => {
      if (!confirmed) return;
      setSaved({ value, message: M.second.saved(value, now()) });
      // 비율만 보냈으므로 서버는 가림 설정을 그대로 둔다. 캐시도 그 값을 남긴다.
      cache.setQueryData<CheckSettings>(key, (old) => ({ ...old, secondCheckPercent: value }));
      setDraft(undefined);
      void copies.refetch();
    },
    onError: async () => {
      await current.refetch();
    },
  });
  const reset = async () => {
    const checked = await current.refetch();
    if (checked.isSuccess) {
      setDraft(undefined);
      setSaved(undefined);
      save.reset();
    }
  };
  // 첫 확인자의 이름과 의견 표시 안 함. 서버는 처음에 켜 둔다. 저장 경로는 비율을 함께 받으므로 방금 읽은 비율을 그대로 보낸다.
  const blind = current.isSuccess ? current.data.secondCheckBlind !== false : undefined;
  const partCheck = current.isSuccess ? current.data.partCheckAllowed !== false : undefined;
  const [switchDone, setSwitchDone] = useState<{ name: CheckSwitch; message: string }>();
  const saveSwitch = useMutation({
    mutationFn: async ({
      name,
      before,
      on,
    }: {
      name: CheckSwitch;
      before: boolean;
      on: boolean;
    }) => {
      const checked = await current.refetch();
      if (!checked.isSuccess) throw checked.error ?? new Error(M.second.malformed);
      if ((checked.data[name] !== false) !== before) return false;
      await api.secondCheck(id, {
        secondCheckPercent: checked.data.secondCheckPercent,
        [name]: on,
      });
      return true;
    },
    onSuccess: (confirmed, { name, on }) => {
      if (!confirmed) {
        setSwitchDone({ name, message: M.second.blindChanged });
        return;
      }
      cache.setQueryData<CheckSettings>(key, (old) => (old ? { ...old, [name]: on } : old));
      setSwitchDone({
        name,
        message: (name === 'secondCheckBlind' ? M.second.blindSaved : M.second.partSaved)(
          on,
          now(),
        ),
      });
    },
    onError: async () => {
      await current.refetch();
    },
  });
  const value = on ? 100 : 0;
  const valid = on !== undefined;
  const disabled = applied === undefined || stale || save.isPending;
  // 켜면 이미 내린 합격도 두 번째 확인을 기다린다. 적용하기 전에 몇 건에 미치는지 서버에서 센다.
  // 끄면 기다리던 합격이 확정되어 합격 통보가 나간다. 두 방향 모두 통보 건수를 미리 보여 준다.
  const changing = valid && applied !== undefined && on !== (applied !== 0) && !disabled;
  const raise = useQuery({
    queryKey: ['access', id, 'second-check-raise', applied, value],
    queryFn: () => api.raisePreview!(id, value),
    enabled: changing && Boolean(api.raisePreview),
  });
  const canSave =
    !disabled &&
    valid &&
    applied !== undefined &&
    on !== (applied !== 0) &&
    !(changing && api.raisePreview && raise.isPending);
  return (
    <details className="adv" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary id="second-check">
        {M.second.summary}{' '}
        <span className="muted small">
          {M.second.note}
          {applied !== undefined
            ? ' · ' + M.second.now(applied)
            : api.checkSettings && current.isPending
              ? ' · ' + common.loading
              : ' · ' + M.second.unread}
        </span>
      </summary>
      <div className="body stack">
        <p className="eyebrow">{projectName}</p>
        <p className="small muted">{M.second.lead}</p>
        {unavailable === null && (
          <>
            <p className="small" data-testid="second-samples">
              {M.second.samples}
            </p>
            <LabelChecksWaiting
              id={id}
              on={applied === undefined ? undefined : applied !== 0}
              open={open}
            />
          </>
        )}
        {!api.checkSettings ? (
          <FormError>{M.second.current}</FormError>
        ) : current.error ? (
          <RetryNotice
            message={M.second.readError(current.error.message)}
            onRetry={() => void current.refetch()}
          />
        ) : current.isPending ? (
          <p role="status">{common.loading}</p>
        ) : stale && !save.isPending ? (
          <div className="row warn" role="alert">
            <span>{M.second.changed(draft.before, current.data.secondCheckPercent)}</span>
            <Button size="sm" disabled={current.isFetching} onClick={() => void reset()}>
              {M.second.readCurrent}
            </Button>
          </div>
        ) : null}
        <form
          className="form-rows"
          onSubmit={(e) => {
            e.preventDefault();
            if (canSave && draft) save.mutate({ before: draft.before, value });
          }}
        >
          <span className="form-label" id={field}>
            {M.second.percent}
          </span>
          <div className="form-control">
            {unavailable && <p className="small warn">{unavailable}</p>}
            {!locked && (
              <div className="form-actions">
                <div role="radiogroup" aria-labelledby={field} aria-describedby={field + '-hint'}>
                  {([false, true] as const).map((choice) => (
                    <label className="check" key={String(choice)}>
                      <input
                        type="radio"
                        name={field + '-choice'}
                        checked={on === choice}
                        disabled={disabled}
                        onChange={() => {
                          if (disabled || applied === undefined) return;
                          setDraft({ before: applied, on: choice });
                          setSaved(undefined);
                          save.reset();
                        }}
                      />
                      {choice ? M.second.on : M.second.off}
                    </label>
                  ))}
                </div>
                <Button type="submit" disabled={!canSave}>
                  {M.second.apply}
                </Button>
              </div>
            )}
            <p className="hint" id={field + '-hint'}>
              {!locked && M.second.hint} {applied !== undefined && M.second.nowHint(applied)}
            </p>
            {changing && draft && (
              <p className="small warn" role="status" data-testid="second-raise">
                {!api.raisePreview || raise.error
                  ? on
                    ? M.second.raiseUnknown
                    : M.second.lowerUnknown
                  : raise.isSuccess
                    ? on
                      ? M.second.raise(raise.data)
                      : M.second.lower(raise.data)
                    : on
                      ? M.second.raiseLoading
                      : M.second.lowerLoading}
              </p>
            )}
            {(save.isPending || save.error || done) && (
              <SaveLine pending={save.isPending} error={save.error} done={done} />
            )}
            {done && Boolean(copies.data?.waiting) && (
              <p className="small warn" role="status">
                {M.second.copiesWait(copies.data!.waiting)}{' '}
                <Link className="link" to={`/p/${encodeURIComponent(id)}/operate`}>
                  {M.second.copiesOpen}
                </Link>
              </p>
            )}
          </div>
        </form>
        {unavailable === null && (
          <>
            {(
              [
                ['secondCheckBlind', blind, M.second.blind, M.second.blindHint],
                ['partCheckAllowed', partCheck, M.second.part, M.second.partHint],
              ] as const
            ).map(([name, value, label, hint]) => {
              const saving = saveSwitch.variables?.name === name;
              const done = switchDone?.name === name ? switchDone.message : '';
              return (
                <div className="field" key={name}>
                  <label className="check">
                    <input
                      type="checkbox"
                      checked={value ?? true}
                      disabled={value === undefined || saveSwitch.isPending || save.isPending}
                      aria-describedby={field + '-' + name}
                      onChange={(e) => {
                        if (value === undefined) return;
                        setSwitchDone(undefined);
                        saveSwitch.mutate({ name, before: value, on: e.target.checked });
                      }}
                    />
                    {label}
                  </label>
                  <p className="hint" id={field + '-' + name}>
                    {hint}
                  </p>
                  {((saving && (saveSwitch.isPending || saveSwitch.error)) || done) && (
                    <SaveLine
                      pending={saving && saveSwitch.isPending}
                      error={saving ? saveSwitch.error : null}
                      done={done}
                    />
                  )}
                </div>
              );
            })}
            {open && api.reviewPace && <ReviewPace id={id} read={api.reviewPace} />}
            <h3 className="h4">{M.second.disagreements}</h3>
            {disputes.error ? (
              <RetryNotice
                message={disputes.error.message}
                onRetry={() => void disputes.refetch()}
              />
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
                      <th scope="col">{M.second.photo}</th>
                      <th scope="col">{M.second.first}</th>
                      <th scope="col">{M.second.second}</th>
                      <th scope="col">{M.second.photoState}</th>
                      <th scope="col">{M.second.comment}</th>
                      <th scope="col">{M.second.basis}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {disputes.data.items.map((d, i) => (
                      <tr key={i}>
                        <td className="when">{formatDateTime(d.at) ?? ''}</td>
                        <td>
                          <DisagreementPhoto id={id} item={d} />
                        </td>
                        <td>
                          {person(d.firstReviewer)}
                          <Opinion of={d.firstOpinion} />
                        </td>
                        <td>
                          {person(d.who)}
                          <Opinion of={d.laterOpinion} />
                        </td>
                        <td>
                          {d.source === 'photo' ? (
                            <span className="muted">{M.second.label}</span>
                          ) : d.settled ? (
                            <>
                              <b>{M.second.settled}</b>
                              <p className="small">
                                {M.second.settledWho(
                                  d.settled.rejectedBy.map((name) => person(name)),
                                  d.settled.by && person(d.settled.by),
                                )}
                              </p>
                            </>
                          ) : (
                            <>
                              <b>{M.second.toSettle}</b>
                              <p className="small">{M.second.toSettleWho}</p>
                            </>
                          )}
                        </td>
                        <td>{d.note || <span className="muted">{M.second.noComment}</span>}</td>
                        <td>
                          {d.source === 'photo' ? (
                            <span className="muted">{M.second.basisLabel}</span>
                          ) : (
                            I.secondOpinionBasis[
                              d.firstOpinionHidden === undefined
                                ? 'unknown'
                                : d.firstOpinionHidden
                                  ? 'hidden'
                                  : 'readable'
                            ]
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="muted small">{M.second.empty}</p>
            )}
          </>
        )}
      </div>
    </details>
  );
}

/** 그 사람의 판정. 서버가 의견을 주지 않은 기록에는 아무 말도 하지 않는다. */
function Opinion({ of }: { of?: string | null }) {
  if (of !== 'OK' && of !== 'NG') return null;
  return (
    <div>
      <VerdictBadge tone={of === 'OK' ? 'ok' : 'bad'}>{I.verdict[of]}</VerdictBadge>
    </div>
  );
}

/** 이견이 있는 사진의 이름. 검사 사진과 라인 기록은 정리할 수 있는 화면을 연다. */
function DisagreementPhoto({ id, item }: { id: string; item: Disagreement }) {
  const name = item.photoName ?? M.second.noName;
  const photo = item.photoId === undefined ? undefined : String(item.photoId);
  const base = `/p/${encodeURIComponent(id)}/operate/inspect/`;
  if (item.source === 'inspection' && item.run && photo)
    return (
      <>
        <Link
          className="link"
          to={base + encodeURIComponent(item.run)}
          state={{ review: true, photoId: photo }}
        >
          {name}
        </Link>
        <div className="small">
          <Link className="link" to={base + encodeURIComponent(item.run)}>
            {item.runDisplayName ?? M.claims.run(formatShortId(item.run))}
          </Link>
        </div>
      </>
    );
  if (item.source === 'line' && item.item)
    return (
      <Link className="link" to={`${base}line/${encodeURIComponent(item.item)}`}>
        {name}
      </Link>
    );
  return <>{name}</>;
}

const PACE_DAYS = [7, 30, 90] as const;

/** 사람별 1초 안의 판정과 측정하지 않은 판정 (담당자·관리자). 막지 않고 보여 주기만 한다. */
function ReviewPace({
  id,
  read,
}: {
  id: string;
  read: NonNullable<ProjectAccessApi['reviewPace']>;
}) {
  const person = usePersonName();
  const field = useId();
  const [days, setDays] = useState<(typeof PACE_DAYS)[number]>(7);
  const pace = useQuery({
    queryKey: ['access', id, 'review-pace', days],
    ...periodicRead,
    queryFn: () => {
      const end = new Date();
      const start = new Date(end.getTime() - days * 86_400_000);
      // 끝은 포함하지 않으므로 방금 내린 판정까지 들어가도록 1분 뒤로 둔다.
      return read(id, start.toISOString(), new Date(end.getTime() + 60_000).toISOString());
    },
  });
  useRefreshAtMidnight(pace.refetch);
  return (
    <section className="stack" aria-labelledby={field + '-title'}>
      <h3 className="h4" id={field + '-title'}>
        {M.pace.title}
      </h3>
      <p className="small muted">{M.pace.lead}</p>
      <div className="row">
        <label className="flabel" htmlFor={field}>
          {M.pace.period}
        </label>
        <select
          id={field}
          className="input"
          value={days}
          onChange={(e) => setDays(Number(e.target.value) as (typeof PACE_DAYS)[number])}
        >
          {PACE_DAYS.map((n) => (
            <option key={n} value={n}>
              {M.pace.days(n)}
            </option>
          ))}
        </select>
      </div>
      {!pace.error && !!pace.data?.unreadableRecords && (
        <p className="small warn" role="status">
          {M.pace.unreadable(pace.data.unreadableRecords)}
        </p>
      )}
      {pace.error ? (
        <RetryNotice
          message={M.pace.readError(pace.error.message)}
          onRetry={() => void pace.refetch()}
        />
      ) : !pace.data ? (
        <p className="muted small" role="status">
          {common.loading}
        </p>
      ) : pace.data.items.length ? (
        <div className="table-scroll">
          <table className="data-table" aria-label={M.pace.title}>
            <thead>
              <tr>
                <th scope="col">{M.pace.reviewer}</th>
                <th scope="col" className="num">
                  {M.pace.decisions}
                </th>
                <th scope="col" className="num">
                  {M.pace.fast}
                </th>
                <th scope="col" className="num">
                  {M.pace.unmeasured}
                </th>
              </tr>
            </thead>
            <tbody>
              {pace.data.items.map((r) => (
                <tr key={r.reviewer}>
                  <td>{person(r.reviewer)}</td>
                  <td className="num">{M.pace.count(r.decisions)}</td>
                  <td className="num">{M.pace.count(r.underOneSecond)}</td>
                  <td className="num">{M.pace.count(r.unmeasured)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        !pace.data.unreadableRecords && <p className="muted small">{M.pace.empty}</p>
      )}
    </section>
  );
}

function Connections({
  id,
  name,
  api,
  admin,
}: {
  id: string;
  name: string;
  api: ProjectAccessApi;
  admin: boolean;
}) {
  const person = usePersonName();
  const [open, setOpen] = useState(false);
  // 연동 양식과 같은 프로젝트별 조회를 쓴다. 저장·발급·회수 직후 요약도 함께 갱신된다.
  const live = Boolean(useApi().site);
  const list = useInferenceKeys(open ? id : undefined);
  const webhook = useWebhook(open ? id : undefined);
  const fallback = useQuery({
    queryKey: ['access', id, 'connections'],
    queryFn: () => api.connections(id),
    enabled: open && !live,
  });
  const all = live ? list.data : fallback.data?.[0].items;
  const keys = all?.filter((k) => !k.revoked) ?? [];
  const hook = live ? webhook.data : fallback.data?.[1];
  const failed = live ? list.isError || webhook.isError : fallback.isError;
  const retry = () => {
    if (live) {
      void list.refetch();
      void webhook.refetch();
    } else void fallback.refetch();
  };
  const whoKeys = [...new Set(keys.map((k) => person(k.createdBy)).filter(Boolean))].join(', ');
  return (
    <details className="adv line-settings" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>
        {M.connections.summary} <span className="muted small">{M.connections.note}</span>
      </summary>
      <div className="body stack">
        <p className="small muted">{M.connections.lead}</p>
        {failed ? (
          <RetryNotice message={M.connections.failed} onRetry={retry} />
        ) : !all || !hook ? (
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
        <div className="row">
          {admin && (
            <Link
              className="btn sm"
              to={`/admin/line-keys?project=${encodeURIComponent(id)}#line-key-title`}
            >
              {M.connections.manage}
            </Link>
          )}
          <Link className="link small" to={`/p/${id}/operate`}>
            {M.connections.overview}
          </Link>
        </div>
        {!admin && <ProjectLineKeys key={id} projectId={id} projectName={name} />}
      </div>
    </details>
  );
}

function claimTarget(item: QueueItem) {
  if (item.kind === 'line')
    return [
      LR.id(formatShortId(item.id.slice('line/'.length))),
      item.partId && LR.part(item.partId),
      item.photoName,
    ]
      .filter(Boolean)
      .join(' · ');
  if (item.run)
    return item.runDisplayName
      ? M.claims.runNamed(item.runDisplayName, item.photoName ?? null)
      : M.claims.run(item.run.slice(-6));
  if (item.photoId)
    return item.photoName
      ? M.claims.photoNamed(item.photoName)
      : M.claims.photo(item.photoId.slice(-6));
  return '';
}

function PassCopyHistory({
  id,
  read,
}: {
  id: string;
  read: NonNullable<ProjectAccessApi['passCopyHistory']>;
}) {
  const m = M.copies;
  const person = usePersonName();
  const [open, setOpen] = useState(false);
  const [limit, setLimit] = useState(PAGE);
  const calendar = useOperationDay(id, open);
  const clock = calendar.error ? null : calendar.data;
  const q = useQuery({
    queryKey: ['access', id, 'pass-copy-history'],
    queryFn: () => read(id),
    enabled: open,
    staleTime: 0,
  });
  return (
    <details className="adv" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>
        {m.summary} <span className="muted small">{m.note}</span>
      </summary>
      <div className="body stack">
        <p className="small muted">
          {m.lead} {clock ? overview.today.zone(clock.timeZone, clock.legacy) : 'UTC'}
        </p>
        {q.error ? (
          <RetryNotice
            message={storageWarning(q.error) ?? m.failed}
            onRetry={() => void q.refetch()}
          />
        ) : !q.data ? (
          <p role="status">{common.loading}</p>
        ) : !q.data.length ? (
          <p className="small muted">{m.empty}</p>
        ) : (
          <>
            <div className="table-scroll">
              <table className="data-table copy-history" aria-label={m.summary}>
                <thead>
                  <tr>
                    <th scope="col">{m.when}</th>
                    <th scope="col">{m.who}</th>
                    <th scope="col">{m.target}</th>
                    <th scope="col">{m.action}</th>
                  </tr>
                </thead>
                <tbody>
                  {q.data.slice(0, limit).map((row) => (
                    <tr key={row.at}>
                      <td>{operationStamp(row.at, clock?.timeZone ?? 'UTC', true) ?? row.at}</td>
                      <td>{person(row.actor)}</td>
                      <td>
                        {row.items.map(({ run, photoId }) => (
                          <div key={`${run}-${photoId}`} title={run}>
                            {field.send.selection(formatShortId(run), String(photoId))}
                          </div>
                        ))}
                      </td>
                      <td>
                        {row.note}
                        {row.removedCopies?.map((copy) => (
                          <div
                            className="small muted folder-path"
                            key={`${copy.run}-${copy.photoId}`}
                          >
                            {m.removed(copy.folder, copy.file)}
                          </div>
                        ))}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {q.data.length > limit && (
              <Button size="sm" onClick={() => setLimit(limit + PAGE)}>
                {m.more(Math.min(PAGE, q.data.length - limit))}
              </Button>
            )}
          </>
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
  const [done, setDone] = useState<{ text: string; item: QueueItem; taken: boolean } | null>(null);
  const noteId = useId();
  const q = useQuery({
    queryKey: ['review-queue', id, 'claimed'],
    queryFn: () => api.queue(id, { includeClaimed: true, claimedOnly: true }),
    enabled: open,
    refetchInterval: open ? 30000 : false,
  });
  const refresh = () => cache.invalidateQueries({ queryKey: ['review-queue', id] });
  const resetForm = () => {
    setNote('');
    setPicked(null);
    setDone(null);
  };
  const take = useMutation({
    mutationFn: (item: QueueItem) =>
      api.act(id, {
        item: item.id,
        action: 'takeover',
        expectedClaim: expectedClaim(item),
        ...(note.trim() ? { note: note.trim() } : {}),
      }),
    onSuccess: async (_r, item) => {
      resetForm();
      await refresh();
      setDone({
        text: M.claims.taken(person(item.claimedBy), Q.kinds[item.kind], now()),
        item,
        taken: true,
      });
    },
    onError: () => refresh(),
  });
  // 담당자는 다른 사람의 맡음을 풀 수 있다 (action=release). 담당자가 아니면 서버가 claim_release_forbidden으로 거절한다.
  const free = useMutation({
    mutationFn: (item: QueueItem) =>
      api.act(id, { item: item.id, action: 'release', expectedClaim: expectedClaim(item) }),
    onSuccess: async (_r, item) => {
      resetForm();
      await refresh();
      setDone({
        text: M.claims.freed(person(item.claimedBy), Q.kinds[item.kind], now()),
        item,
        taken: false,
      });
    },
    onError: () => refresh(),
  });
  const start = useMutation({
    mutationFn: async (item: QueueItem) => {
      const to = target(id, { ...item, claimedBy: me, claimedAt: null });
      if (!to) throw new Error(M.claims.failed);
      await api.act(id, { item: item.id, action: 'claim' });
      if (item.kind === 'second') forgetVerdicts(cache, id);
      return to;
    },
    onSuccess: (to) => navigate(to.path, { state: to.state }),
    onSettled: () => void refresh(),
  });
  const busy = take.isPending || free.isPending || start.isPending;
  const error = take.error ?? free.error ?? start.error;
  const held = (q.data?.items ?? []).filter((i) => i.claimedBy);
  const doneDetail = done && claimTarget(done.item);
  const clock = Date.now();
  return (
    <details className="adv" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>
        {M.claims.summary}{' '}
        <span className="muted small">
          {q.isSuccess ? M.claims.noteCount(held.length) : M.claims.note}
        </span>
      </summary>
      <div className="body stack">
        <p className="small muted">{M.claims.lead}</p>
        {error && <FormError>{error.message}</FormError>}
        {q.error ? (
          <RetryNotice
            message={storageWarning(q.error) ?? M.claims.failed}
            onRetry={() => void q.refetch()}
          />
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
                  const kind = item.trial
                    ? `${Q.kinds[item.kind]} · ${O.trial.tag}`
                    : Q.kinds[item.kind];
                  const detail = claimTarget(item);
                  const reference = JSON.stringify([item.id, item.claimedBy, item.claimedAt]);
                  const suffix = detail ? ' · ' + detail : '';
                  return (
                    <ClaimRow
                      key={reference}
                      kind={kind}
                      detail={detail}
                      who={person(item.claimedBy)}
                      since={
                        at && minutes !== null
                          ? M.claims.sinceValue(formatTimeOfDay(item.claimedAt) ?? '', minutes)
                          : '—'
                      }
                      until={until ?? '—'}
                      canTake={!mine}
                      busy={busy}
                      expanded={picked === reference && !mine}
                      onPick={() => {
                        take.reset();
                        free.reset();
                        start.reset();
                        resetForm();
                        setPicked(picked === reference ? null : reference);
                      }}
                      form={
                        <form
                          className="takeover-form"
                          onSubmit={(e) => {
                            e.preventDefault();
                            if (!busy) take.mutate(item);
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
                            <Button type="submit" variant="primary" disabled={busy}>
                              {M.claims.confirm}
                            </Button>
                            <Button disabled={busy} onClick={resetForm}>
                              {M.claims.cancel}
                            </Button>
                          </div>
                        </form>
                      }
                      takeAria={M.claims.takeAria(kind, person(item.claimedBy)) + suffix}
                      release={
                        mine ? null : (
                          <LinkButton
                            disabled={busy}
                            aria-label={M.claims.freeAria(kind, person(item.claimedBy)) + suffix}
                            onClick={() => {
                              take.reset();
                              start.reset();
                              resetForm();
                              free.mutate(item);
                            }}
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
          <p className="save-line small form-ok claim-result" role="status">
            <span>
              {done.text}
              {doneDetail && <span>{doneDetail}</span>}
            </span>
            {target(id, done.item) && (
              <button
                type="button"
                className="link"
                disabled={busy}
                onClick={() => start.mutate(done.item)}
              >
                {done.taken ? M.claims.open : Q.claim}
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
  busy,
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
  busy: boolean;
  expanded: boolean;
  onPick: () => void;
  form: ReactNode;
  takeAria: string;
}) {
  return (
    <>
      <tr>
        <td>
          <Pill>{kind}</Pill>{' '}
          {detail && (
            <span title={detail} className="small muted claim-target">
              {detail}
            </span>
          )}
        </td>
        <td>{who}</td>
        <td>{since}</td>
        <td>{until}</td>
        <td>
          {release}{' '}
          {canTake && (
            <Button
              size="sm"
              disabled={busy}
              aria-expanded={expanded}
              aria-label={takeAria}
              onClick={onPick}
            >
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
