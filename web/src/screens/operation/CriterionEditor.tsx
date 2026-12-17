import { thresholdPercent } from '../../domain/thresholdText';
import { region } from '../../messages.region';
import { routing } from '../../messages.routing';
import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { ApiError, keys, useCanAdminister, type Project } from '../../api';
import type {
  OverviewPassCriterion as PassCriterion,
  ReviewedCriterionChange,
} from '../../api/generated';
import { actionProblem, storageWarning } from '../../api/storageWarning';
import { Button } from '../../components/Button';
import { TypedConfirmDialog } from '../../components/Dialogs';
import { recordedModelName } from '../../domain/modelNames';
import { evidence as E } from '../../messages.evidence';
import { overview } from '../../messages.operation';
import { ActionMessage } from '../StorageReadNotice';
import { cardHelpProps } from '../help/CardHelp';
import {
  criterionChange,
  hasException,
  longMinimum,
  readableReason,
  shownMinimum,
  type CriterionDraft,
} from './criterion';
import { operatePath } from './paths';

const M = overview.passCriterion;

/** 자릿수가 긴 이전 값은 확인 창의 경고나 새 장수가 가려지지 않도록 따로 펼친다. */
export function OriginalMinimum({ criterion }: { criterion: PassCriterion }) {
  const raw = longMinimum(criterion);
  return raw ? (
    <details className="small">
      <summary>{M.fullMinimum(raw.length)}</summary>
      <bdi>{raw}</bdi>
    </details>
  ) : null;
}

interface Props {
  project: Project;
  modelId: string | null;
  criterion: PassCriterion;
  revision?: string | null;
  stale: boolean;
  conflict: boolean;
  modelPending: boolean;
  onCheck: () => Promise<unknown>;
  stopped: boolean;
  change: (
    projectId: string,
    input: ReviewedCriterionChange,
    approvalRevision?: string,
  ) => Promise<void>;
  children: ReactNode;
}

interface Submission {
  request: ReviewedCriterionChange;
  reviewed: PassCriterion;
}

const modelLabel = (id: string | null) => (id ? recordedModelName(null, id) : M.noModel);

/** 저장 응답 뒤의 조회는 다른 사용자의 변경까지 포함할 수 있다. 이 화면에서 확인한 값은 따로 표시한다. */
function SavedChange({
  submission,
  criterion,
  modelId,
  stale,
  children,
}: {
  submission: Submission;
  criterion: PassCriterion;
  modelId: string | null;
  stale: boolean;
  children: ReactNode;
}) {
  const { request, reviewed } = submission;
  const minimum = request.minimumDefects ?? reviewed.minimumDefects;
  const exact = request.minimumDefects == null ? (reviewed.minimumDefectsExact ?? null) : null;
  const allow = request.allowException ?? hasException(reviewed);
  const exceptionReason =
    request.allowException == null
      ? (reviewed.exceptionReason ?? reviewed.reason ?? null)
      : request.allowException
        ? request.reason
        : null;
  const currentReason = criterion.exceptionReason ?? criterion.reason ?? null;
  const reasonChanged =
    request.expectedModelId === modelId &&
    allow &&
    hasException(criterion) &&
    exceptionReason !== currentReason;
  const different =
    request.expectedModelId !== modelId ||
    minimum !== criterion.minimumDefects ||
    exact !== (criterion.minimumDefectsExact ?? null) ||
    allow !== hasException(criterion) ||
    exceptionReason !== currentReason;
  return (
    <div role="status" className="stack">
      <p className={stale || different ? 'warn' : undefined}>
        {stale ? M.savedUnverified : different ? M.savedDifferent : M.saved} {children}
      </p>
      <p className="small">
        {M.savedHere} · {M.savedSetting(request.minimumDefects ?? shownMinimum(reviewed), allow)} ·{' '}
        {modelLabel(request.expectedModelId)}
      </p>
      {exact && (stale || different) && <OriginalMinimum criterion={reviewed} />}
      {!stale && different && (
        <>
          <p className="small">
            {M.current(shownMinimum(criterion), hasException(criterion))} · {modelLabel(modelId)}
            {reasonChanged && <> · {M.reasonChanged}</>}
          </p>
          {reasonChanged && exceptionReason && (
            <details className="small">
              <summary>{M.savedReason}</summary>
              <bdi className="op-criterion-reason">
                {readableReason(exceptionReason) ? exceptionReason : M.unreadableReason}
              </bdi>
            </details>
          )}
        </>
      )}
    </div>
  );
}

function changed(error: unknown) {
  return (
    error instanceof ApiError &&
    [
      'pass_criterion_changed',
      'designation_changed',
      'region_changed',
      'limitation_changed',
      'policy_changed',
      'criterion_changed',
    ].includes(error.code)
  );
}

function forbidden(error: unknown) {
  return (
    error instanceof ApiError &&
    ['designation_forbidden', 'forbidden', 'unknown_project'].includes(error.code)
  );
}

/** 한 화면에서 이름이나 모델을 바꾸지 않는다. 기준 초안은 첫 입력 때의 버전과 사유를 함께 갖는다. */
export function CriterionEditor({
  project,
  modelId,
  criterion,
  revision,
  stale,
  conflict,
  modelPending,
  stopped,
  change,
  onCheck,
  children,
}: Props) {
  const admin = useCanAdminister();
  const cache = useQueryClient();
  const id = project.id;
  const restoration = project.task === 'enhancement';
  const [draft, setDraft] = useState<(CriterionDraft & { modelId: string | null }) | null>(null);
  // 작성 중에는 자동 갱신으로 두 기준을 섞지 않고, 담당자가 재확인한 뒤에만 초기화를 허용한다.
  const rechecking = useRef(false);
  useEffect(() => {
    if (!conflict) rechecking.current = false;
    if (draft || !conflict || rechecking.current || stale || modelPending) return;
    rechecking.current = true;
    void onCheck();
  }, [conflict, draft, stale, modelPending, onCheck]);
  const [confirming, setConfirming] = useState(false);
  const submitted = useRef(false);
  const submit = useRef<HTMLButtonElement>(null);
  const count = useRef<HTMLInputElement>(null);
  const comparison = useRef<HTMLDivElement>(null);
  const focusComparison = () => {
    const target = comparison.current ?? document.getElementById('op-pass-criterion');
    target?.focus({ preventScroll: true });
    target?.scrollIntoView({ block: 'center' });
  };
  const issueId = useId();
  const reasonId = useId();
  const save = useMutation({
    mutationFn: ({ request, reviewed }: Submission) =>
      change(id, request, reviewed.approvalRevision ?? undefined),
    retry: false,
    onSuccess: async () => {
      setDraft(null);
      // 상위 프로젝트 조회가 실패해도 저장 결과와 이력 경로가 사라지지 않도록
      // 화면이 열려 있으면 권한 변경을 확인하는 운영 현황의 재조회를 쓴다.
      const visible = !!submit.current;
      const refresh = visible ? 'none' : 'active';
      await Promise.all([
        cache.invalidateQueries({ queryKey: keys.project(id), refetchType: refresh }),
        cache.invalidateQueries({ queryKey: ['operations-status', id], refetchType: refresh }),
        visible && onCheck(),
        ...[keys.designations(id), ['designationPreview', id], keys.results(id), ['home']].map(
          (queryKey) => cache.invalidateQueries({ queryKey }),
        ),
      ]);
    },
    onError: (error) => {
      if (forbidden(error)) void cache.invalidateQueries({ queryKey: keys.project(id) });
      else if (!storageWarning(error)) onCheck();
    },
    onSettled: () => {
      submitted.current = false;
    },
  });
  const verified = typeof revision === 'string' && /^[a-f0-9]{64}$/.test(revision);
  const evidence =
    modelId && project.passEvidence?.modelId === modelId ? project.passEvidence : undefined;
  const spatial = project.task === 'segmentation' || project.task === 'location';
  const threshold = modelId ? (evidence?.threshold ?? project.reviewThreshold) : null;
  const ruleLabel =
    threshold != null
      ? M.forRule(
          spatial,
          project.task === 'anomaly' ? String(threshold) : thresholdPercent(threshold),
        )
      : null;
  const input = draft ?? {
    releaseRevision: evidence?.releaseRevision,
    modelId,
    reviewed: criterion,
    revision: revision ?? '',
    count: '',
    reason: '',
    allow: hasException(criterion),
  };
  const differentModel = !!draft && draft.modelId !== modelId;
  const recheckModel = modelPending || differentModel;
  const areaChanged = (input.reviewed.regionRevision ?? 0) !== (criterion.regionRevision ?? 0);
  const ruleChanged = (input.reviewed.ruleRevision ?? 0) !== (criterion.ruleRevision ?? 0);
  const changedBasis =
    areaChanged ||
    ruleChanged ||
    input.reviewed.approvalRevision !== criterion.approvalRevision ||
    input.releaseRevision !== evidence?.releaseRevision;
  const outdated =
    !!draft &&
    (recheckModel ||
      changed(save.error) ||
      changedBasis ||
      (verified && draft.revision !== revision));
  const blocked =
    modelPending || stale || !verified || conflict || save.isPending || forbidden(save.error);
  const disabled = blocked || outdated;
  // 화면에 새 모델이 도착해도 확인 창과 초안은 원래 대상에만 묶어 둔다.
  const plan = criterionChange(input, input.modelId);
  const restricted = !!(stopped || criterion.regionHold);
  const loweringBlocked =
    restricted && input.count !== '' && Number(input.count) < input.reviewed.minimumDefects;
  const cannotSave = disabled || loweringBlocked || (restricted && input.allow);
  const changingMinimum =
    input.count !== '' && Number(input.count) !== input.reviewed.minimumDefects;
  const edit = (fields: Partial<Pick<CriterionDraft, 'allow' | 'count' | 'reason'>>) => {
    if (disabled) return;
    save.reset();
    // 장수가 바뀌면 먼저 해제하고 담당자가 다시 선택하고 확인한 경우에만 유지한다.
    const resetException = fields.count !== undefined && hasException(input.reviewed);
    setDraft({ ...input, ...fields, ...(resetException ? { allow: false } : {}) });
  };
  const reset = () => {
    if (blocked || (!differentModel && !changedBasis && revision === draft?.revision)) return;
    save.reset();
    setDraft(null);
    requestAnimationFrame(() => count.current?.focus());
  };
  const commit = (confirmation?: string) => {
    if (cannotSave || submitted.current || !plan.input) return;
    if (plan.confirmation && !confirmation) {
      setConfirming(true);
      return;
    }
    submitted.current = true;
    setConfirming(false);
    const request = confirmation ? { ...plan.input, confirmation } : plan.input;
    save.mutate({ request, reviewed: input.reviewed });
  };
  const word =
    plan.confirmation === 'release'
      ? E.release.confirmWord
      : plan.confirmation === 'keep'
        ? M.keepWord
        : M.relaxWord;
  // 저장 응답만 유실될 수 있다. 이력과 대조하는 사이에 이 화면의 초안을 없애지 않는다.
  const uncertain =
    save.isError && !changed(save.error) && !storageWarning(save.error) && !forbidden(save.error);
  const compare =
    outdated && !blocked && (differentModel || changedBasis || revision !== input.revision);
  const history = (
    <Link
      className="link"
      to={operatePath(id, 'model')}
      target={draft ? '_blank' : undefined}
      rel={draft ? 'noopener' : undefined}
    >
      {draft ? M.historyInTab : M.history}
    </Link>
  );
  return (
    <>
      {save.isSuccess && (
        <SavedChange
          submission={save.variables}
          criterion={criterion}
          modelId={modelId}
          stale={stale || modelPending}
        >
          {history}
        </SavedChange>
      )}
      <details hidden={modelPending && !draft}>
        <summary>{modelId ? M.change : M.changeMinimum}</summary>
        <form
          className="stack"
          onSubmit={(event) => {
            event.preventDefault();
            commit();
          }}
        >
          {modelId && !outdated && !stale && !conflict && (
            <p className="small">
              {ruleLabel && <strong>{ruleLabel} </strong>}
              {M.ruleScope}
            </p>
          )}
          {!outdated && !stale && (!verified || conflict) && (
            <div className="row warn" role="alert">
              {!verified ? M.revisionUnavailable : M.conflict}
              <Button size="sm" onClick={onCheck}>
                {M.check}
              </Button>
            </div>
          )}
          {outdated && !save.isPending && (
            <div className="stack warn" role="alert" tabIndex={-1} ref={comparison}>
              <p>
                {uncertain
                  ? M.failed
                  : modelPending
                    ? M.draftPending
                    : differentModel
                      ? M.replaced
                      : areaChanged
                        ? M.staleArea(criterion.regionRevision ?? 0)
                        : ruleChanged
                          ? M.staleRule
                          : changedBasis
                            ? M.staleCriterion
                            : M.changed}
                {areaChanged && !criterion.regionEvaluation && !criterion.regionHold && (
                  <Link className="region-check-link" to={`/p/${project.id}/settings/region`}>
                    {routing.regionLink}
                  </Link>
                )}
              </p>
              {recheckModel && (
                <p>
                  {M.priorModel} · {modelLabel(input.modelId)}
                </p>
              )}
              <p>{M.prior(shownMinimum(input.reviewed), hasException(input.reviewed))}</p>
              <OriginalMinimum criterion={input.reviewed} />
              {compare ? (
                <>
                  {differentModel && (
                    <p>
                      {M.currentModel} · {modelLabel(modelId)}
                    </p>
                  )}
                  <p>{M.current(shownMinimum(criterion), hasException(criterion))}</p>
                  <OriginalMinimum criterion={criterion} />
                </>
              ) : !verified ? (
                <p>{M.revisionUnavailable}</p>
              ) : (
                conflict && <p>{M.conflict}</p>
              )}
              <div className="row">
                {compare ? (
                  <Button key="reset" onClick={reset}>
                    {M.reset}
                  </Button>
                ) : !stale || modelPending ? (
                  <Button
                    key="check"
                    onClick={() => {
                      // 재조회 뒤 이 자리에 생기는 초안 삭제 단추로 초점이 넘어가지 않게 한다.
                      focusComparison();
                      onCheck();
                    }}
                  >
                    {M.check}
                  </Button>
                ) : null}
                {history}
              </div>
            </div>
          )}
          <label className="field">
            <span className="flabel">{M.count}</span>
            <input
              ref={count}
              className="input"
              type="text"
              inputMode="numeric"
              autoComplete="off"
              disabled={disabled}
              value={input.count}
              placeholder={
                (stale && !draft) || longMinimum(input.reviewed)
                  ? ''
                  : (input.reviewed.minimumDefectsExact ?? String(input.reviewed.minimumDefects))
              }
              onChange={(event) => edit({ count: event.target.value })}
              aria-invalid={!!plan.issue}
              aria-describedby={issueId}
            />
          </label>
          <p className={plan.issue ? 'small form-error' : 'small muted'} id={issueId}>
            {plan.issue ? (
              M[plan.issue]
            ) : (
              <>
                {!!input.reviewed.minimumDefectsExact && (!stale || draft) && <>{M.oldMinimum} </>}
                {restoration ? M.enhancementScope : M.countHint}
              </>
            )}
          </p>
          {loweringBlocked && (
            <p className="form-error" role="alert">
              {M.noLowering}
            </p>
          )}
          {input.modelId && changingMinimum && hasException(input.reviewed) && !input.allow && (
            <p className="small" role="status">
              {M.resetException}
            </p>
          )}
          {input.modelId &&
            (restricted && !hasException(input.reviewed) ? (
              <p className="small">
                {criterion.regionHold ? region.status.exceptionBlocked : M.blocked}
              </p>
            ) : (
              <div className="stack">
                <label className="check">
                  <input
                    type="checkbox"
                    disabled={disabled}
                    checked={input.allow}
                    onChange={(event) => edit({ allow: event.target.checked })}
                  />
                  {restricted ? M.revokeException : spatial ? M.storedAllow : M.allow}
                  {!restricted && input.reviewed.regionRevision != null && (
                    <span className="small muted">
                      {' '}
                      · {region.status.areaOfApproval(input.reviewed.regionRevision)}
                    </span>
                  )}
                </label>
                {recheckModel || restricted ? null : input.allow ? (
                  <p className="warn small">
                    {restoration ? M.enhancementChange : spatial ? M.fieldRequired : M.earlyPass}{' '}
                    {hasException(input.reviewed) && M.keepHint}
                  </p>
                ) : (
                  hasException(input.reviewed) && <p className="small muted">{M.removeHint}</p>
                )}
              </div>
            ))}
          {spatial && modelId && !restricted && !input.allow && !hasException(input.reviewed) && (
            <p className="small">{M.fieldRequired}</p>
          )}
          <label className="field">
            <span className="flabel">{M.reason}</span>
            <textarea
              className="input"
              required
              aria-invalid={!!plan.reasonIssue}
              aria-describedby={reasonId}
              disabled={disabled}
              value={input.reason}
              onChange={(event) => edit({ reason: event.target.value })}
            />
          </label>
          <p className={plan.reasonIssue ? 'small form-error' : 'small muted'} id={reasonId}>
            {plan.reasonIssue ? M[plan.reasonIssue] : M.reasonHint}
          </p>
          {save.isError && !changed(save.error) && !(uncertain && outdated) && (
            <p role="alert" className="warn">
              <ActionMessage
                problem={actionProblem(save.error, forbidden(save.error) ? M.forbidden : M.failed)}
                admin={admin}
                project={id}
              />
              {uncertain && <> {history}</>}
            </p>
          )}
          <div className="row">
            <Button
              ref={submit}
              type="submit"
              disabled={cannotSave || !plan.input}
              hidden={!!modelId && stale && !save.isSuccess}
            >
              {M.save}
            </Button>
            {save.isPending ? (
              <span role="status">{M.saving}</span>
            ) : (
              !disabled &&
              !plan.changed &&
              !plan.issue &&
              (input.count || input.reason.trim()) && (
                <span className="small muted">{M.noChange}</span>
              )
            )}
          </div>
        </form>
      </details>
      {confirming && plan.confirmation && plan.input && (
        <TypedConfirmDialog
          open
          requireMatch
          {...cardHelpProps('criterion')}
          onOpenChange={(open) => {
            setConfirming(open);
            if (!open)
              requestAnimationFrame(() => {
                if (submit.current && !submit.current.disabled) submit.current.focus();
                else if (submit.current) focusComparison();
              });
          }}
          title={M[plan.confirmation]}
          word={word}
          typeLabel={cannotSave ? M.pausedConfirmation : E.release.typeLabel(word)}
          mismatch={E.release.mismatch}
          keepLabel={E.release.keep}
          confirmLabel={M.confirm}
          busy={cannotSave}
          error={recheckModel ? M.modelInDialog : cannotSave ? M.changedInDialog : null}
          onConfirm={() => commit(word)}
        >
          <div className="stack op-criterion">
            <p>
              <strong>
                <bdi>{project.name}</bdi> · {modelLabel(input.modelId)}
              </strong>
            </p>
            <p className="warn small">
              {recheckModel
                ? M.draftPending
                : restoration
                  ? M.enhancementScope
                  : input.allow
                    ? spatial
                      ? M.fieldRequired
                      : M.exceptionHint
                    : M.relaxHint}
            </p>
            {plan.input.minimumDefects == null ? (
              <p>{M.existing(shownMinimum(input.reviewed))}</p>
            ) : (
              <p>
                {M.compare(shownMinimum(input.reviewed), plan.input.minimumDefects)}
                <br />
                {restoration ? M.enhancementChange : M.countHint}
              </p>
            )}
            <OriginalMinimum criterion={input.reviewed} />
            {!recheckModel && plan.input.allowException === false && <p>{M.removeHint}</p>}
            {!cannotSave && ruleLabel && <p className="small">{ruleLabel}</p>}
            {!cannotSave && children}
            {plan.input.reason.length > 60 || plan.input.reason.includes('\n') ? (
              <details className="small">
                <summary>{M.reasonFull}</summary>
                <bdi className="op-criterion-reason">{plan.input.reason}</bdi>
              </details>
            ) : (
              <p className="small">
                {M.reason} · <bdi>{plan.input.reason}</bdi>
              </p>
            )}
            {!recheckModel && input.modelId && !restoration && (
              <p className="small muted">{M.approvalHint}</p>
            )}
          </div>
        </TypedConfirmDialog>
      )}
    </>
  );
}
