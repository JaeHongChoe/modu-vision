import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  useEnhancementPhotos,
  useMarkStep,
  useRestorationModels,
  useRestorationResults,
  type Project,
  type RestorationResults as Results,
} from '../../api';
import { Button } from '../../components/Button';
import { PageHeading } from '../../components/PageHeading';
import { ResultHero, type HeroFact } from '../../components/ResultHero';
import { heroes } from '../../messages.review';
import { enhancement as M } from '../../messages.enhancement';
import { usePageTitle } from '../../usePageTitle';
import { RestorationResults, worsePhotos } from './RestorationResults';

/** 4. 확인하고 쓰기 (사진 복원): 검증·시험 장면의 복원 전후 수치. 검사 정확도를 뜻하지 않는다. */
export function EnhancementResult({ project }: { project: Project }) {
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
  const models = useRestorationModels(project.id);
  const [chosen, setChosen] = useState<string | null>(null);
  const modelId = chosen ?? models.data?.[0]?.id ?? null;
  const results = useRestorationResults(project.id, modelId);
  const hero = results.data ? restorationHero(results.data) : null;
  return (
    <section className="screen s4">
      {hero ? (
        <ResultHero
          eyebrow={`${M.resultsTitle} · ${project.name}`}
          headline={hero.headline}
          facts={hero.facts}
          advice={<p>{M.limits}</p>}
        />
      ) : (
        <div>
          <p className="eyebrow">{project.name}</p>
          <PageHeading>{models.data?.length === 0 ? H.noModel : M.resultsTitle}</PageHeading>
          <p className="lead">{M.limits}</p>
        </div>
      )}
      <RestorationResults
        projectId={project.id}
        photos={photos.data ?? []}
        modelId={modelId}
        onModelChange={setChosen}
      />
      <div className="row acts">
        <Button onClick={() => navigate(`/p/${project.id}/result/package`)}>{M.openPackage}</Button>
        <Button onClick={() => navigate(`/p/${project.id}/train`)}>← {M.backToTrain}</Button>
      </div>
      <p className="small muted">{M.usePackage}</p>
    </section>
  );
}

const H = heroes.restoration;

/** 첫 문장과 사실 세 줄: 검증 사진(없으면 시험 사진)의 복원 전후 PSNR·SSIM과 나빠진 사진 수 */
export function restorationHero(r: Results): { headline: string; facts: HeroFact[] } {
  const split = r.val ?? r.test;
  const word = r.val ? M.validation : M.test;
  if (!split) return { headline: M.resultsTitle, facts: [{ text: M.noModels }] };
  const delta = split.after.psnrDb - split.before.psnrDb;
  const worse = worsePhotos(r.photos).length;
  return {
    headline:
      delta >= 0 ? H.better(word, delta.toFixed(2)) : H.worse(word, Math.abs(delta).toFixed(2)),
    facts: [
      {
        text: H.factPsnr(split.before.psnrDb.toFixed(2), split.after.psnrDb.toFixed(2)),
        tone: delta >= 0 ? 'ok' : 'bad',
      },
      { text: H.factSsim(split.before.ssim.toFixed(4), split.after.ssim.toFixed(4)) },
      { text: H.factWorse(worse, r.photos.length), tone: worse > 0 ? 'bad' : 'ok' },
    ],
  };
}
