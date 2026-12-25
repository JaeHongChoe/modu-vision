import { useNavigate } from 'react-router-dom';
import type { Project } from '../../api';
import { RunView } from './RunView';
import { StartView } from './StartView';
import { InspectionPlace } from './useFolderChoice';
import { WatchStartView } from './WatchStartView';

/** 운영 → 검사. /operate/inspect 는 시작과 기록, /operate/inspect/:runId 는 검사 하나. */
export function InspectionScreen({ project, runId }: { project: Project; runId?: string }) {
  const navigate = useNavigate();
  return (
    <InspectionPlace.Provider value={{ projectId: project.id, ...(runId ? { runId } : {}) }}>
      {runId === 'watch' ? (
        <WatchStartView project={project} />
      ) : runId ? (
        <RunView project={project} runId={runId} />
      ) : (
        <StartView project={project} onBack={() => navigate(`/p/${project.id}/operate`)} />
      )}
    </InspectionPlace.Provider>
  );
}
