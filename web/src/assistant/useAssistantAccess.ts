import { useCapabilities, useProject, useProjects } from '../api';
import { showsCreateBlock } from '../domain/teamStart';
import { useAccount } from '../screens/TeamSession';

/** 진행 중인 요청과 지금 보고 있는 화면의 프로젝트가 다를 수 있다. */
export function useAssistantAccess(project: string | undefined, isAdmin: boolean) {
  const info = useProject(project);
  const current = info.isError ? undefined : info.data;
  const projects = useProjects();
  const team = Boolean(useCapabilities().teamSettings);
  const account = useAccount();
  const canCreate =
    !team || isAdmin || (projects.isSuccess && showsCreateBlock(projects.data, account, team));
  const canOperate = project
    ? Boolean(current && (current.access?.actions.includes('operate') ?? !team))
    : canCreate;
  const canImport = project
    ? Boolean(current && (current.access?.actions.includes('label') ?? !team))
    : canCreate;
  return {
    canOperate,
    canImport,
    task: current?.task,
    projectName: current?.name,
    loading: project ? info.isPending : team && !isAdmin && projects.isPending,
    failed: project ? info.isError : team && !isAdmin && projects.isError,
    reload: project ? info.refetch : projects.refetch,
  };
}
