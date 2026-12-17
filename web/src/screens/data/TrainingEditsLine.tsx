import { storageWarning } from '../../api/errors';
import { Link } from 'react-router-dom';
import { useInputChanges, useTrainingJob, type Project } from '../../api';
import { home as H } from '../../messages.home';
import { dataTraining } from '../../domain/dataTraining';
import { record as M } from '../../messages.record';

/**
 * 학습 중에도 사진과 이름표를 고칠 수 있다. 막지 않고, 고친 것이 이번 학습이 아니라 다음 학습에 들어간다는 것만
 * 머리 아래 한 줄로 알린다 (학습을 시작한 뒤 고친 사진 수는 서버의 inputChanges).
 */
export function TrainingEditsLine({ project }: { project: Project }) {
  const job = useTrainingJob(project.status === 'training' ? project.jobId : undefined);
  const running = job.data?.status === 'running';
  const changes = useInputChanges(project.id, running, 5000);
  const warning = storageWarning(job.error) ?? storageWarning(changes.error);
  if (warning)
    return (
      <p className="quiet-line form-error" role="alert">
        {warning}
      </p>
    );
  if (!running || job.error || changes.error || !changes.data) return null;
  const change = changes.data.find((c) => c.running);
  return (
    <p className="quiet-line" role="status">
      {change?.count ? M.duringTrainingCount(change) : M.duringTrainingNone}
      {dataTraining(project).operate && (
        <Link className="link" to={`/p/${project.id}/train`}>
          {M.trainingOpen}
        </Link>
      )}
    </p>
  );
}

/** 샘플 프로젝트의 사진 화면: 다음 할 일 하나만 말한다 */
export function SampleLine({ project }: { project: Project }) {
  if (!project.sample || project.status !== 'draft') return null;
  // 서버의 샘플 이름표(OK·NG)를 쓰는 경우에만 뜻을 한 번 풀어 준다.
  const okNg = project.normalLabel?.toUpperCase() === 'OK';
  return (
    <p className="quiet-line">
      {H.sampleGuide.data}
      {okNg && ` ${H.sampleGuide.okNg}`}
    </p>
  );
}
