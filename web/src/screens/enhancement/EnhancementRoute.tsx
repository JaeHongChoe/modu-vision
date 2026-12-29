import { retainedProject } from '../../api/projectFile';
import { useParams } from 'react-router-dom';
import { useProject } from '../../api';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { common } from '../../messages';
import { EnhancementTrain } from './EnhancementTrain';

/** /p/:id/train/enhancement — 분류·검출·분할 프로젝트의 검사 전처리와 사진 쌍 학습 */
export function EnhancementRoute() {
  const { projectId = '' } = useParams();
  const project = useProject(projectId);
  if (project.isError && !retainedProject(project))
    return <ErrorBlock message={common.projectLoadFailed} onRetry={() => void project.refetch()} />;
  if (!project.data) return <LoadingBlock />;
  return <EnhancementTrain project={project.data} embedded={project.data.task === 'enhancement'} />;
}
