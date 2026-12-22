import { useEffect, useMemo, useState } from 'react';
import { numberedModelTitle } from '../../domain/modelNames';
import { useNavigate } from 'react-router-dom';
import {
  ApiError,
  useAuditEnhancement,
  useEnhancementCatalogue,
  useEnhancementRecipe,
  useMarkStep,
  useRestorationModels,
  type EnhancementAudit,
  type EnhancementComparison,
  type EnhancementMethod,
  type EnhancementRecipe,
  type Project,
} from '../../api';
import { Button, LinkButton } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { ConfirmDialog } from '../../components/Dialogs';
import { comparisonTestCount } from '../../domain/training';
import { training as T } from '../../messages';
import { Card } from '../../components/Card';
import { PageHeading } from '../../components/PageHeading';
import { Pill } from '../../components/Tag';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import {
  bodyFromResolved,
  draftFor,
  impactRows,
  inconsistentNewMisses,
  isLearned,
  matchesRecipe,
  readImpact,
  recipeBody,
  recipeProblem,
  type RecipeDraft,
} from '../../domain/enhancement';
import { enhancement as M } from '../../messages.enhancement';
import { usePageTitle } from '../../usePageTitle';
import { useResultModel } from '../result/useResultModel';
import { ImpactChanges } from './ImpactChanges';
import { RecipeFields } from './RecipeFields';

const label = {
  missed: [M.impactMissed, M.impactMissedHelp],
  falseRejects: [M.impactFalse, M.impactFalseHelp],
  review: [M.impactReview, M.impactReviewHelp],
} as const;

const dirText = { worse: M.worse, better: M.better, same: M.same } as const;

function SplitTable({ title, c }: { title: string; c: EnhancementComparison }) {
  const rows = impactRows(c);
  if (!rows.length || c.before.total == null || c.before.defects == null)
    return <FormError>{M.why.incomplete}</FormError>;
  return (
    <div className="stack">
      <h3 className="h4">{M.impactTotals(title, c.before.total, c.before.defects)}</h3>
      <div className="table-scroll">
        <table className="data-table">
          <caption className="sr">{title}</caption>
          <thead>
            <tr>
              <th scope="col" />
              <th scope="col" className="num">
                {M.impactWithout}
              </th>
              <th scope="col" className="num">
                {M.impactWith}
              </th>
              <th scope="col">{M.impactChange}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <th scope="row">
                  {label[r.id][0]}
                  <span className="small muted"> {label[r.id][1]}</span>
                </th>
                <td className="num">{r.before}</td>
                <td className="num">{r.after}</td>
                <td className={r.direction === 'same' ? '' : r.direction}>
                  {r.direction === 'worse' ? '▲ ' : r.direction === 'better' ? '▼ ' : ''}
                  {r.after - r.before > 0 ? '+' : ''}
                  {r.after - r.before} · {dirText[r.direction]}
                </td>
              </tr>
            ))}
            <tr>
              <th scope="row">{M.impactMs}</th>
              <td className="num">{M.impactMsValue(c.before.meanMs)}</td>
              <td className="num">{M.impactMsValue(c.after.meanMs)}</td>
              <td className="small muted">{M.impactMsUse}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p className="small muted">
        {M.impactChanged(c.changed)} · {M.impactRecovered(c.recoveredMisses)}
      </p>
    </div>
  );
}

function Report({ audit, projectId }: { audit: EnhancementAudit; projectId: string }) {
  const reading = readImpact(audit);
  if (
    reading.why === 'incomplete' ||
    inconsistentNewMisses(audit.validation) ||
    inconsistentNewMisses(audit.test)
  )
    return <FormError>{M.why.incomplete}</FormError>;
  const splits = [
    { id: 'val', title: M.validation, c: audit.validation },
    { id: 'test', title: M.test, c: audit.test },
  ] as const;
  const newTotal = audit.validation.newMisses + audit.test.newMisses;
  return (
    <div className="stack enh-impact" aria-live="polite">
      <div
        className={`enh-verdict ${reading.recommended ? 'recommended' : 'not'}`}
        role="status"
        title={M.reasonCode(audit.reason)}
      >
        <b>
          {reading.recommended ? M.verdictRecommended : M.verdictNot}{' '}
          <Pill tone={reading.recommended ? 'ok' : 'bad'}>
            {reading.recommended ? '추천' : '추천하지 않음'}
          </Pill>
        </b>
        {reading.recommended ? (
          <p className="small">{M.verdictRecommendedNote}</p>
        ) : (
          reading.why && <p className="small">{M.why[reading.why]}</p>
        )}
        {reading.contradiction && <p className="small">{M.contradiction}</p>}
      </div>

      {/* 미검 위험이 커진 불량을 가장 먼저 보인다 */}
      <section className={`enh-new${newTotal > 0 ? ' some' : ''}`} aria-labelledby="enh-new-title">
        <h3 id="enh-new-title" className="h4">
          {M.impactNewTitle}
        </h3>
        <p className="small muted">{M.impactNewLead}</p>
        <ul>
          {splits.map((s) => (
            <li key={s.id} className={s.c.newMisses > 0 ? 'worse' : ''}>
              {s.title}: {s.c.newMisses > 0 ? M.impactNewSome(s.c.newMisses) : M.impactNewNone}
            </li>
          ))}
        </ul>
      </section>
      <ImpactChanges projectId={projectId} audit={audit} />
      <div className="small">
        <p>{M.impactPolicy}</p>
        <p>{M.impactReviewNote}</p>
        {isLearned(audit.recipe.method) && (
          <p>
            <b>{M.impactLearnedPolicy}</b>
          </p>
        )}
      </div>

      <div className="small muted">
        <p>{M.impactMsNote}</p>
        <p>{M.impactMsContext(audit)}</p>
      </div>
      {splits.map((s) => (
        <SplitTable key={s.id} title={s.title} c={s.c} />
      ))}
      <p className="small muted">{M.impactLimit}</p>
    </div>
  );
}

/** 4. 확인하고 쓰기 · 검사 영향 확인: 보정 없이와 보정하여 같은 검증·시험 사진의 판정을 비교한다. */
export function ImpactView({ project }: { project: Project }) {
  const navigate = useNavigate();
  usePageTitle(M.impactTitle, project.name);
  const { models, usedId: current, activeId } = useResultModel(project);
  const recipe = useEnhancementRecipe(project.id);
  const catalogue = useEnhancementCatalogue(project.id);
  const restoration = useRestorationModels(project.id);
  const audit = useAuditEnhancement(project.id);
  const markStep = useMarkStep(project.id);
  useEffect(() => {
    if (!project.reached.includes('result')) markStep.mutate('result');
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const candidates = useMemo(
    () => (models.data?.items ?? []).filter((m) => m.model !== 'restoration'),
    [models.data],
  );
  const [modelId, setModelId] = useState('');
  // 프로젝트의 분류 방식은 현재 모델에 해당한다. 이전 모델은 저장된 이름표 구성이 다를 수 있다.
  const otherClassifier =
    (project.task === 'goodbad' || project.task === 'kinds') && modelId && modelId !== current
      ? modelId
      : null;
  // 지정 검토는 시험 사진을 평가할 수 있습니다. 선택만 했을 때는 목록의 정보만 사용합니다.
  const selected = candidates.find((item) => item.id === modelId);
  const mode =
    selected?.currentClassificationMode ?? (otherClassifier ? null : project.classificationMode);
  const sorting = mode === 'sorting';
  const counts = selected?.splitCounts;
  const insufficient = counts && (counts.val < 2 || counts.test < 2);
  const unknown = !!otherClassifier && !mode;
  const [confirm, setConfirm] = useState<{
    modelId: string;
    recipe: EnhancementRecipe;
    message: string;
  } | null>(null);
  const [source, setSource] = useState<'project' | 'other'>('project');
  const [method, setMethod] = useState<EnhancementMethod>('illumination');
  const [draft, setDraft] = useState<RecipeDraft>(() => draftFor('illumination', undefined));
  const entry = catalogue.data?.models.find((m) => m.model === method);

  useEffect(() => {
    if (modelId || candidates.length === 0) return;
    setModelId(candidates.find((c) => c.id === current)?.id ?? candidates[0]?.id ?? '');
  }, [candidates, modelId, current]);
  const [seeded, setSeeded] = useState<EnhancementMethod | null>(null);
  useEffect(() => {
    if (!entry || seeded === method) return;
    setSeeded(method);
    const next = draftFor(method, entry);
    if (method === 'restoration') next.modelId = restoration.data?.[0]?.id ?? '';
    setDraft(next);
  }, [entry, method, seeded, restoration.data]);
  // 프로젝트에 설정한 보정이 없으면 다른 방법 고르기로 시작한다.
  useEffect(() => {
    if (recipe.isSuccess && !recipe.data) setSource('other');
  }, [recipe.isSuccess, recipe.data]);

  const projectRecipe = recipe.data ?? null;
  const otherProblem = recipeProblem(draft, entry, M.params);
  const body =
    source === 'project' && projectRecipe
      ? bodyFromResolved(projectRecipe)
      : otherProblem
        ? null
        : recipeBody(draft, M.methods[method]);
  // 수치나 프로젝트 설정이 바뀌면 이전 판정은 근거가 될 수 없다. 응답 대기 중 변경도 포함한다.
  const matches =
    !unknown &&
    !sorting &&
    !insufficient &&
    !!selected &&
    audit.variables?.modelId === modelId &&
    matchesRecipe(audit.variables.recipe, body);
  const shown = matches ? audit.data : undefined;
  const run = () => {
    if (!selected || !body || unknown || sorting || insufficient) return;
    const count = comparisonTestCount(selected);
    if (count) {
      setConfirm({
        modelId,
        recipe: body,
        message: M.impactConfirm(numberedModelTitle(selected), count),
      });
      return;
    }
    audit.mutate({ modelId, recipe: body });
  };

  if (restoration.isError)
    return <ErrorBlock message={M.modelsFailed} onRetry={() => void restoration.refetch()} />;
  if (models.isError || catalogue.isError || recipe.isError)
    return (
      <ErrorBlock
        message={M.impactFailed}
        onRetry={() => {
          if (models.isError) void models.refetch();
          if (catalogue.isError) void catalogue.refetch();
          if (recipe.isError) void recipe.refetch();
        }}
      />
    );
  if (!models.data || !catalogue.data || recipe.isLoading || restoration.isLoading)
    return <LoadingBlock />;
  const methods = catalogue.data.models.filter(
    (m) => m.model !== 'restoration' || (restoration.data?.length ?? 0) > 0,
  );
  return (
    <section className="screen s4">
      <div>
        <p className="eyebrow">{project.name}</p>
        <PageHeading>{M.impactTitle}</PageHeading>
        <p className="lead">{M.impactLead}</p>
        <p className="small muted">{M.limits}</p>
        <LinkButton onClick={() => navigate(`/p/${project.id}/result`)}>
          ← {M.impactBack}
        </LinkButton>
      </div>

      <Card pad role="region" className="stack" aria-labelledby="enh-impact-setup">
        <h2 id="enh-impact-setup" className="h3">
          {M.impactTitle}
        </h2>
        <p className="small muted">{M.impactFrozen}</p>
        {candidates.length === 0 ? (
          <p role="status">{M.impactModelNone}</p>
        ) : (
          <div className="field">
            <label htmlFor="enh-impact-model">{M.impactModel}</label>
            <select
              id="enh-impact-model"
              className="select"
              value={modelId}
              onChange={(e) => {
                setModelId(e.target.value);
                audit.reset();
              }}
            >
              {candidates.map((m) => (
                <option key={m.id} value={m.id}>
                  {numberedModelTitle(m)}
                  {m.id === current ? ` · ${activeId ? M.impactModelUsed : M.impactLatest}` : ''}
                </option>
              ))}
            </select>
          </div>
        )}

        {modelId &&
          (unknown || !selected ? (
            <ErrorBlock message={M.impactModeUnknown} onRetry={() => void models.refetch()} />
          ) : sorting ? (
            <p role="status">{M.impactSorting}</p>
          ) : insufficient ? (
            <div role="status" className="stack">
              <p>{M.impactTooFew(counts.val, counts.test)}</p>
              <p className="small">
                {project.task === 'location' || project.task === 'segmentation'
                  ? M.impactFirstSplit
                  : M.impactMorePhotos}
              </p>
            </div>
          ) : (
            <>
              <fieldset className="stack">
                <legend>{M.impactRecipe}</legend>
                <label className="check">
                  <input
                    type="radio"
                    name="enh-impact-source"
                    checked={source === 'project'}
                    disabled={!projectRecipe}
                    onChange={() => {
                      setSource('project');
                      audit.reset();
                    }}
                  />
                  {M.impactRecipeFromProject}
                  {projectRecipe
                    ? ` — ${projectRecipe.name} (${M.methods[projectRecipe.method]})`
                    : ` — ${M.recipeOffDefault}`}
                </label>
                <label className="check">
                  <input
                    type="radio"
                    name="enh-impact-source"
                    checked={source === 'other'}
                    onChange={() => {
                      setSource('other');
                      audit.reset();
                    }}
                  />
                  {M.impactRecipeOther}
                </label>
                {source === 'other' && (
                  <div className="stack">
                    <div className="field">
                      <label htmlFor="enh-impact-method">{M.impactMethod}</label>
                      <select
                        id="enh-impact-method"
                        className="select"
                        value={method}
                        onChange={(e) => {
                          setMethod(e.target.value as EnhancementMethod);
                          audit.reset();
                        }}
                      >
                        {methods.map((m) => (
                          <option
                            key={m.model}
                            value={m.model}
                            disabled={!m.engineAvailable && m.model !== 'restoration'}
                          >
                            {M.methods[m.model as EnhancementMethod] ?? m.displayName}
                            {isLearned(m.model as EnhancementMethod) ? ` (${M.learnedMark})` : ''}
                            {!m.engineAvailable && m.model !== 'restoration'
                              ? ` — ${M.notInstalled}`
                              : ''}
                          </option>
                        ))}
                      </select>
                    </div>
                    <RecipeFields
                      idPrefix="enh-impact-recipe"
                      method={method}
                      entry={entry}
                      draft={draft}
                      setDraft={setDraft}
                      restorationModels={restoration.data ?? []}
                    />
                    {otherProblem && (
                      <p className="small" role="status">
                        {otherProblem}
                      </p>
                    )}
                  </div>
                )}
                {!projectRecipe && source === 'project' && (
                  <p className="small">{M.impactRecipeNone}</p>
                )}
              </fieldset>

              <p className="small muted">{M.impactEvidence}</p>
              <div className="row">
                <Button
                  variant="primary"
                  disabled={!modelId || !body || audit.isPending}
                  onClick={run}
                >
                  {audit.isPending ? M.impactChecking : M.impactRun}
                </Button>
              </div>
            </>
          ))}
        {audit.isPending && <p role="status">{M.impactRunning}</p>}
        {matches && audit.isError && (
          <FormError>
            {audit.error instanceof ApiError ? audit.error.message : M.impactFailed}
          </FormError>
        )}
      </Card>

      {confirm && (
        <ConfirmDialog
          open
          title={T.holdout.title}
          body={`${confirm.message} ${T.holdout.caution}`}
          keepLabel={T.holdout.cancel}
          confirmLabel={T.holdout.runCompare}
          onOpenChange={(open) => {
            if (!open) setConfirm(null);
          }}
          onConfirm={() => {
            if (
              selected?.id === confirm.modelId &&
              !unknown &&
              !sorting &&
              !insufficient &&
              matchesRecipe(confirm.recipe, body)
            ) {
              audit.mutate({ modelId: confirm.modelId, recipe: confirm.recipe });
            }
          }}
        />
      )}
      {shown && !audit.isPending && (
        <Card pad role="region" className="stack" aria-label={M.impactTitle}>
          <Report projectId={project.id} audit={shown} />
        </Card>
      )}
      <p className="small muted">{M.stableOriginals}</p>
    </section>
  );
}
