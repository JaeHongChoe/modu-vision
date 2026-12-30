import { ReportButton } from '../result/ReportButton';
import { useRestorationChoice } from './useRestorationChoice';
import { useEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  useEnhancementPhotos,
  useMarkStep,
  useRestorationResults,
  type Project,
  type RestorationResults as Results,
} from '../../api';
import { Button } from '../../components/Button';
import { ErrorBlock } from '../../components/StateMessage';
import { PageHead } from '../../components/PageHeading';
import { ResultHero, type HeroFact } from '../../components/ResultHero';
import { heroes } from '../../messages.review';
import { enhancement as M } from '../../messages.enhancement';
import { usePageTitle } from '../../usePageTitle';
import { RestorationResults, worsePhotos } from './RestorationResults';

/** 4. 확인하고 쓰기 (사진 복원): 검증·시험 장면의 복원 전후 수치. 검사 정확도를 뜻하지 않는다. */
export function EnhancementResult({
  project,
  requestedId,
}: {
  project: Project;
  requestedId?: string;
}) {
  const navigate = useNavigate();
  usePageTitle(M.resultsTitle, project.name);
  const photos = useEnhancementPhotos(project.id);
  const markStep = useMarkStep(project.id);
  const marked = useRef(false);
  useEffect(() => {
    if (!marked.current) {
      marked.current = true;
      if (!project.reached.includes('result')) markStep.mutate('result');
    }
  }, [project.reached, markStep]);
  const { models, model, choose, missing, state } = useRestorationChoice(
    project.id,
    true,
    requestedId,
  );
  const modelId = model?.id ?? null;
  const results = useRestorationResults(project.id, modelId);
  if (missing)
    return (
      <div className="stack" role="alert">
        <p>{M.modelMissing}</p>
        <div>
          <Button onClick={() => choose(null)}>{M.selectAgain}</Button>
        </div>
      </div>
    );
  const hero = results.data ? restorationHero(results.data) : null;
  return (
    <section className="screen s4">
      {hero ? (
        <ResultHero
          eyebrow={`${M.resultsTitle} · ${project.name}`}
          headline={hero.headline}
          facts={hero.facts}
          aside={
            !requestedId && modelId ? (
              <ReportButton
                key={modelId}
                compact
                projectId={project.id}
                target={{ kind: 'model', modelId }}
                taskSummary
              />
            ) : undefined
          }
          advice={<p>복원 수치는 자동 합격 근거로 쓰지 않습니다. {M.limits}</p>}
        />
      ) : (
        <PageHead
          above={project.name}
          title={models.data?.length === 0 ? H.noModel : M.resultsTitle}
          lead={M.limits}
        />
      )}
      {!requestedId && (
        <div className="row acts">
          {(models.data?.length ?? 0) > 0 && (
            <Button
              variant="primary"
              onClick={() => navigate(`/p/${project.id}/train?view=preview`, { state })}
            >
              {M.previewRestored}
            </Button>
          )}
          {modelId && !models.isError && (
            <Button onClick={() => navigate(`/p/${project.id}/result/package`, { state })}>
              {M.openPackage}
            </Button>
          )}
          <Button onClick={() => navigate(`/p/${project.id}/train`, { state })}>
            {M.backToTrain}
          </Button>
        </div>
      )}
      {!requestedId && modelId && !models.isError && <p className="small muted">{M.usePackage}</p>}
      {photos.isError && (
        <ErrorBlock message={M.dataFailed} onRetry={() => void photos.refetch()} />
      )}
      <RestorationResults
        models={models}
        projectId={project.id}
        photos={photos.data ?? []}
        modelId={modelId}
        onModelChange={choose}
      />
    </section>
  );
}

const H = heroes.restoration;

/** 첫 문장과 사실 세 줄: 검증 사진(없으면 시험 사진)의 복원 전후 PSNR·SSIM과 나빠진 사진 수 */
export function restorationHero(r: Results): { headline: string; facts: HeroFact[] } {
  const split = r.val ?? r.test;
  const word = r.val ? M.validation : M.test;
  if (!split) return { headline: M.resultsTitle, facts: [{ text: M.noEvaluation }] };
  const before = split.before.psnrDb.toFixed(2);
  const after = split.after.psnrDb.toFixed(2);
  const delta = Number(after) - Number(before);
  const validation = r.photos.filter((photo) => photo.split === 'val').length;
  const worse = worsePhotos(r.photos).length;
  return {
    headline: delta === 0 ? H.same(word) : delta > 0 ? H.better(word) : H.worse(word),
    facts: [
      {
        text: `${word} ${M.photosN(split.total)} · ${H.factPsnr(before, after)}`,
        tone: delta === 0 ? undefined : delta > 0 ? 'ok' : 'bad',
      },
      { text: H.factSsim(split.before.ssim.toFixed(4), split.after.ssim.toFixed(4)) },
      {
        text: H.factWorse(worse, validation, r.photos.length - validation),
        tone: !r.photos.length ? undefined : worse > 0 ? 'bad' : 'ok',
      },
    ],
  };
}
