import { useQuery } from '@tanstack/react-query';
import { useApi, useCapabilities } from '../../api';

/**
 * 이 프로젝트가 두 사람 확인을 쓰는가. 팀 서버라는 것만으로는 알 수 없으므로 프로젝트의 설정을 읽는다. 아직 읽지 못했으면
 * 아니라고 답한다: 쓰지 않는 확인을 말하지 않는다.
 */
export function useSecondCheckOn(projectId: string): boolean {
  const access = useApi().projectAccess;
  const team = Boolean(useCapabilities().teamSettings);
  const settings = useQuery({
    queryKey: ['access', projectId, 'second-check'],
    queryFn: () => access!.checkSettings!(projectId),
    enabled: team && Boolean(access?.checkSettings),
  });
  return team && (settings.data?.secondCheckPercent ?? 0) > 0;
}
