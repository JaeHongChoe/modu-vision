import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import {
  useEnhancementCatalogue,
  useEnhancementPhotos,
  useEnhancementRecipe,
  useSetEnhancementRecipe,
  useMarkStep,
  useProject,
  type Project,
} from '../../api';
import { Button, LinkButton } from '../../components/Button';
import { PageHeading } from '../../components/PageHeading';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { enhancement as M } from '../../messages.enhancement';
import { usePageTitle } from '../../usePageTitle';
import { useRestorationChoice } from './useRestorationChoice';
import { PairedTraining } from './PairedTraining';
import { RecipeStatus } from './RecipeStatus';
import { RecipeStudio } from './RecipeStudio';
import { RestorationResults } from './RestorationResults';

/**
 * 만들기 · 화질 개선. 사진 복원 프로젝트에서는 만들기 화면 자체이고,
 * 분류·검출·분할 프로젝트에서는 /train/enhancement 로 열어 검사 전처리를 정한다.
 */
export function EnhancementTrain({ project, embedded }: { project: Project; embedded: boolean }) {
  const navigate = useNavigate();
  usePageTitle(M.trainTitle, project.name);
  const catalogue = useEnhancementCatalogue(project.id);
  const photos = useEnhancementPhotos(project.id);
  const { models, model, choose, missing, state } = useRestorationChoice(project.id);
  const markStep = useMarkStep(project.id);
  const live = useProject(project.id).data ?? project;
  const marked = useRef(false);
  useEffect(() => {
    if (!marked.current) {
      marked.current = true;
      if (!project.reached.includes('train')) markStep.mutate('train');
    }
  }, [project.reached, markStep]);

  const inspection = !embedded;
  const task = project.task;
  const recipeTask: 'none' | 'classification' | 'geometry' =
    task === 'enhancement'
      ? 'none'
      : task === 'location' || task === 'segmentation'
        ? 'geometry'
        : 'classification';
  const busy = live.status === 'training';
  // 사진 복원 프로젝트는 복원 학습이 주 작업이고, 검사 프로젝트는 전처리 설정이 주 작업이다.
  // 결과 확인의 `복원한 사진 미리보기`는 ?view=preview 로 미리보기 탭을 연다.
  const [params] = useSearchParams();
  const [tab, setTab] = useState<'recipe' | 'pairs'>(
    inspection || params.get('view') === 'preview' ? 'recipe' : 'pairs',
  );

  const recipe = useEnhancementRecipe(project.id, inspection && tab === 'recipe');
  const setRecipe = useSetEnhancementRecipe(project.id, recipe.data ?? null);
  const manage = live.access?.actions.includes('manage') ?? true;

  // 쌍을 고르는 목록은 이름순(장면02 다음 장면10)으로 둔다. 서버 순서는 넣은 순서와 다를 수 있다.
  const sorted = useMemo(
    () =>
      photos.data
        ? [...photos.data].sort((a, b) =>
            a.name.localeCompare(b.name, 'ko', { numeric: true, sensitivity: 'base' }),
          )
        : undefined,
    [photos.data],
  );

  if (missing)
    return (
      <div className="stack" role="alert">
        <p>{M.modelMissing}</p>
        <div>
          <Button onClick={() => choose(null)}>{M.selectAgain}</Button>
        </div>
      </div>
    );
  if (catalogue.isError)
    return <ErrorBlock message={M.catalogueFailed} onRetry={() => void catalogue.refetch()} />;
  if (photos.isError)
    return <ErrorBlock message={M.dataFailed} onRetry={() => void photos.refetch()} />;
  if (!catalogue.data || !sorted) return <LoadingBlock />;
  const restoration = catalogue.data.models.find((m) => m.model === 'restoration');
  return (
    <section className="screen s3">
      <div>
        <p className="eyebrow">{project.name}</p>
        <PageHeading>{M.trainTitle}</PageHeading>
        <p className="lead">{inspection ? M.trainLead : M.restorationTrainLead}</p>
        {inspection && (
          <LinkButton onClick={() => navigate(`/p/${project.id}/train`)}>
            ← {M.backToTrain}
          </LinkButton>
        )}
      </div>
      <div className="subnav" role="tablist" aria-label={M.trainTitle}>
        {(
          [
            ['recipe', M.tabRecipe],
            ['pairs', M.tabPairs],
          ] as const
        ).map(([k, label]) => (
          <button
            key={k}
            type="button"
            role="tab"
            id={`enh-tab-${k}`}
            aria-selected={tab === k}
            aria-controls={`enh-panel-${k}`}
            tabIndex={tab === k ? 0 : -1}
            onClick={() => setTab(k)}
            onKeyDown={(e) => {
              if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
                setTab(k === 'recipe' ? 'pairs' : 'recipe');
                e.preventDefault();
              }
            }}
          >
            {label}
          </button>
        ))}
      </div>
      {tab === 'recipe' ? (
        <div
          className="stack"
          role="tabpanel"
          id="enh-panel-recipe"
          aria-labelledby="enh-tab-recipe"
        >
          {inspection && recipe.isError ? (
            <ErrorBlock message={M.recipeReadFailed} onRetry={() => void recipe.refetch()} />
          ) : models.isError ? (
            <ErrorBlock message={M.modelsFailed} onRetry={() => void models.refetch()} />
          ) : (inspection && !recipe.isSuccess) || models.isLoading ? (
            <LoadingBlock />
          ) : (
            <>
              {inspection && (
                <RecipeStatus
                  projectId={project.id}
                  busy={busy}
                  current={recipe.data ?? null}
                  manage={manage}
                  set={setRecipe}
                />
              )}
              <RecipeStudio
                projectId={project.id}
                catalogue={catalogue.data.models}
                photos={sorted}
                restorationModels={models.data ?? []}
                restorationId={model?.id}
                onModelChange={choose}
                recipeTask={recipeTask}
                recipeBusy={busy}
                manage={manage}
                activeRecipe={recipe.data ?? null}
                setRecipe={setRecipe}
              />
            </>
          )}
        </div>
      ) : (
        <div className="stack" role="tabpanel" id="enh-panel-pairs" aria-labelledby="enh-tab-pairs">
          <PairedTraining
            projectId={project.id}
            photos={sorted}
            catalogue={restoration}
            onStarted={() => choose(null)}
            matchFolders={project.task === 'enhancement'}
          />
          <RestorationResults
            models={models}
            projectId={project.id}
            photos={sorted}
            modelId={model?.id ?? null}
            onModelChange={choose}
          />
        </div>
      )}
      {embedded && (models.data?.length ?? 0) > 0 && (
        <div className="row acts">
          <Button variant="primary" onClick={() => navigate(`/p/${project.id}/result`, { state })}>
            {M.toResult}
          </Button>
        </div>
      )}
    </section>
  );
}
