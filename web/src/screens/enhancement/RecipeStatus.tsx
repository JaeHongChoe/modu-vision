import { useNavigate } from 'react-router-dom';
import { ApiError, useEnhancementRecipe, useSetEnhancementRecipe } from '../../api';
import { Button, LinkButton } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { Card } from '../../components/Card';
import { Pill } from '../../components/Tag';
import { PARAMS, isLearned } from '../../domain/enhancement';
import { enhancement as M } from '../../messages.enhancement';

/** 프로젝트에 설정한 검사 전처리. 기본은 꺼짐이며 학습형 보정은 꺼 두는 이유를 말한다. */
export function RecipeStatus({ projectId, busy }: { projectId: string; busy: boolean }) {
  const navigate = useNavigate();
  const recipe = useEnhancementRecipe(projectId);
  const set = useSetEnhancementRecipe(projectId);
  const current = recipe.data ?? null;
  return (
    <Card pad role="region" className="stack" aria-labelledby="enh-recipe">
      <h2 id="enh-recipe" className="h3">
        {M.recipeTitle}
      </h2>
      <p className="small">{M.recipeLead}</p>
      {recipe.isLoading ? (
        <p role="status">…</p>
      ) : current ? (
        <div className="stack" role="status">
          <p>
            <b>{M.recipeCurrent}</b> <Pill tone="warn">{M.recipeOn}</Pill> {current.name} ·{' '}
            {M.methods[current.method]}
            {PARAMS[current.method].map((p) => {
              const v = current[p.key];
              return v === undefined ? null : (
                <span key={p.key} className="muted">
                  {' '}
                  · {M.params[p.key]} {v}
                </span>
              );
            })}
          </p>
          {isLearned(current.method) && <p className="small">{M.learnedNote}</p>}
          <p className="small muted">{M.recipeExisting}</p>
        </div>
      ) : (
        <div className="stack" role="status">
          <p>
            <b>{M.recipeCurrent}</b> <Pill>{M.recipeOffDefault}</Pill>
          </p>
          <p className="small">{M.recipeNone}</p>
        </div>
      )}
      <div className="row">
        {current && (
          <Button disabled={busy || set.isPending} onClick={() => set.mutate(null)}>
            {set.isPending ? M.recipeTurningOff : M.recipeTurnOff}
          </Button>
        )}
        <LinkButton onClick={() => navigate(`/p/${projectId}/result/enhancement`)}>
          {M.openImpact}
        </LinkButton>
      </div>
      {busy && <p className="small">{M.recipeBusy}</p>}
      {set.isError && (
        <FormError>{set.error instanceof ApiError ? set.error.message : M.recipeFailed}</FormError>
      )}
      {set.isSuccess && !current && <p role="status">{M.recipeOffSaved}</p>}
    </Card>
  );
}
