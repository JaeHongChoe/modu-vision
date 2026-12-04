import { Link } from 'react-router-dom';
import { useInputChanges, useTrainingJob, type Project } from '../../api';
import { home as H } from '../../messages.home';
import { record as M } from '../../messages.record';

/**
 * 학습 중에도 사진과 이름표를 고칠 수 있다. 막지 않고, 고친 것이 이번 학습이 아니라 다음 학습에 들어간다는 것만
 * 머리 아래 한 줄로 알린다 (학습을 시작한 뒤 고친 사진 수는 서버의 inputChanges).
 */
export function TrainingEditsLine({ project }: { project: Project }) {
  const job = useTrainingJob(project.status === 'training' ? project.jobId : undefined).data;
  const running = job?.status === 'running';
  const changes = useInputChanges(project.id, running, 5000);
  if (!running) return null;
  const n = changes.data?.find((c) => c.running)?.count ?? 0;
  return (
    <p className="quiet-line" role="status">
      {n > 0 ? M.duringTrainingCount(n) : M.duringTrainingNone}
      <Link className="link" to={`/p/${project.id}/train`}>
        {M.trainingOpen}
      </Link>
    </p>
  );
}

/** 샘플 프로젝트의 사진 화면: 다음 할 일 하나만 말한다 */
export function SampleLine({ project }: { project: Project }) {
  if (!project.sample || project.status !== 'draft') return null;
  return <p className="quiet-line">{H.sampleGuide.data}</p>;
}
