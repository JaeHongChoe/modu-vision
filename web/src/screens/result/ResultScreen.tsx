import { FieldScreen } from '../field/FieldScreen';
import { DriftScreen } from '../field/DriftScreen';
import { useApi } from '../../api/context';
import { useEffect, useRef } from 'react';
import { Link, useParams } from 'react-router-dom';
import { home as H } from '../../messages.home';
import { ApiError, useMarkStep, useProject, useResults } from '../../api';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { result as M } from '../../messages';
import { InspectionScreen } from '../inspection/InspectionScreen';
import { AnomalyReview } from './AnomalyReview';
import { PackageScreen } from './PackageScreen';
import { PatchReview } from './PatchReview';
import { ReviewView } from './ReviewView';
import { ImproveEntry } from '../train/ImproveEntry';
import { SegmentationReview } from './SegmentationReview';
import { ReadingResult } from '../reading/ReadingResult';
import { EnhancementResult } from '../enhancement/EnhancementResult';
import { ImpactView } from '../enhancement/ImpactView';

/**
 * 4. 확인하고 쓰기 — 결과 보기(/result)와 현장 적용 두 가지:
 * 폴더 검사(/result/inspect, /result/inspect/:검사번호)와 모델 패키지(/result/package)
 */
export function ResultScreen() {
  const { projectId = '', '*': sub = '' } = useParams();
  const project = useProject(projectId);
  const field = useApi().field;
  if (field && sub === 'field') return <FieldScreen key={projectId} id={projectId} />;
  if (field && sub === 'drift') return <DriftScreen key={projectId} id={projectId} />;
  if (project.data?.task === 'reading' && !sub.startsWith('inspect') && sub !== 'package')
    return <ReadingResult project={project.data} />;
  if (project.data?.task === 'enhancement' && sub !== 'package')
    return <EnhancementResult project={project.data} />;
  if (project.data && sub === 'enhancement') return <ImpactView project={project.data} />;
  return <GenericResultScreen />;
}

function GenericResultScreen() {
  const { projectId = '', '*': sub = '' } = useParams();
  const project = useProject(projectId);
  const apply = sub.startsWith('inspect') || sub === 'package';
  // 현장 적용 화면은 결과(학습 평가)를 읽지 않는다. 학습 직후가 아니어도 열 수 있어야 한다.
  const results = useResults(projectId, !apply);
  const markStep = useMarkStep(projectId);
  const marked = useRef(false);

  useEffect(() => {
    if (!marked.current && project.data) {
      marked.current = true;
      if (!project.data.reached.includes('result')) markStep.mutate('result');
    }
  }, [project.data, markStep]);

  if (project.isError || (!apply && results.isError))
    return (
      <ErrorBlock
        message={results.error instanceof ApiError ? results.error.message : M.loadFailed}
        onRetry={() => {
          void project.refetch();
          void results.refetch();
        }}
      />
    );
  if (!project.data || (!apply && !results.data)) return <LoadingBlock text={M.loading} />;

  if (sub.startsWith('inspect'))
    return (
      <InspectionScreen
        project={project.data}
        {...(sub.split('/')[1] ? { runId: sub.split('/')[1] as string } : {})}
      />
    );
  if (sub === 'package') return <PackageScreen project={project.data} />;
  const data = results.data;
  if (!data) return <LoadingBlock text={M.loading} />;
  const view = data.patch ? (
    <PatchReview project={project.data} facts={data.patch} />
  ) : data.segmentation ? (
    <SegmentationReview
      project={project.data}
      facts={data.segmentation}
      evidence={data.passEvidence}
    />
  ) : data.anomaly ? (
    <AnomalyReview project={project.data} facts={data.anomaly} />
  ) : (
    <ReviewView key="review" project={project.data} results={data} />
  );
  // 결과 아래 "결과가 만족스럽지 않으면": 고급 학습·화질 개선으로 가는 입구 하나
  return (
    <>
      {project.data.sample && (
        <p className="quiet-line result-sample">
          {H.sampleGuide.result}
          <Link className="link" to="/">
            {H.sampleGuide.home}
          </Link>
        </p>
      )}
      {view}
      <div className="result-improve">
        <ImproveEntry project={project.data} />
      </div>
    </>
  );
}
