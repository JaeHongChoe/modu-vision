import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  useEnhancementCatalogue,
  useEnhancementPhotos,
  useMarkStep,
  useProject,
  useRestorationModels,
  type Project,
} from '../../api';
import { Button, LinkButton } from '../../components/Button';
import { PageHeading } from '../../components/PageHeading';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { enhancement as M } from '../../messages.enhancement';
import { usePageTitle } from '../../usePageTitle';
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
  const models = useRestorationModels(project.id);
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
  const [tab, setTab] = useState<'recipe' | 'pairs'>(inspection ? 'recipe' : 'pairs');

  if (catalogue.isError)
    return <ErrorBlock message={M.catalogueFailed} onRetry={() => void catalogue.refetch()} />;
  if (!catalogue.data || !photos.data) return <LoadingBlock />;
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
          {inspection && <RecipeStatus projectId={project.id} busy={busy} />}
          <RecipeStudio
            projectId={project.id}
            catalogue={catalogue.data.models}
            photos={photos.data}
            restorationModels={models.data ?? []}
            recipeTask={recipeTask}
            recipeBusy={busy}
          />
        </div>
      ) : (
        <div className="stack" role="tabpanel" id="enh-panel-pairs" aria-labelledby="enh-tab-pairs">
          <PairedTraining projectId={project.id} photos={photos.data} catalogue={restoration} />
          <RestorationResults projectId={project.id} photos={photos.data} />
        </div>
      )}
      {embedded && (models.data?.length ?? 0) > 0 && (
        <div className="row acts">
          <Button variant="primary" onClick={() => navigate(`/p/${project.id}/result`)}>
            {M.toResult}
          </Button>
        </div>
      )}
    </section>
  );
}
