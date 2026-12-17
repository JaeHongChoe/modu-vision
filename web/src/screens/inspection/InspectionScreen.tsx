import { useNavigate } from 'react-router-dom';
import type { Project } from '../../api';
import { RunView } from './RunView';
import { StartView } from './StartView';
import { WatchStartView } from './WatchStartView';

/** 운영 → 검사. /operate/inspect 는 시작과 기록, /operate/inspect/:runId 는 검사 하나. */
export function InspectionScreen({ project, runId }: { project: Project; runId?: string }) {
  const navigate = useNavigate();
  if (runId === 'watch') return <WatchStartView project={project} />;
  if (runId) return <RunView project={project} runId={runId} />;
  return <StartView project={project} onBack={() => navigate(`/p/${project.id}/operate`)} />;
}
