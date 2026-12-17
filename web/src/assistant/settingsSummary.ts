import { roles, type RoleKey } from '../messages.access';
import { assistantLocal as L } from '../messages.assistantLocal';
import { gpu as G } from '../messages.line';
import { assistant as M } from '../messages';
import { num } from '../domain/num';
import type { ApprovalItem, StepItem } from './timeline';

type Target = ApprovalItem['target'];
type GPUSummary = Pick<Target, 'allowedGpuIndices' | 'maxConcurrentJobs'>;

export function roleName(name: string | null | undefined) {
  if (name === null) return roles.none.name;
  return name && Object.hasOwn(roles, name) ? roles[name as RoleKey].name : '역할 확인 필요';
}

export const serverScope = L.gpuScope;

export function stepScope(step: StepItem, projectName?: string, project?: string | null) {
  switch (step.tool) {
    case 'get_gpu_settings':
    case 'set_gpu_settings':
    case 'server_gpus':
    case 'server_disk_usage':
      return M.approval.scope(serverScope);
    case 'list_projects':
    case 'home_summary':
      if (!project) return M.approval.scope('이 계정이 볼 수 있는 프로젝트');
      break;
    case 'create_project':
      if (!projectName) return M.stepOnNew;
      break;
  }
  if (projectName) return M.stepOn(projectName);
  return project ? M.stepOnUnknown : null;
}

/** 빈 배열은 새 GPU 배정 중지다. 모든 GPU를 쓰는 null이나 누락된 정보와 다르다. */
export function gpuSummary(value: GPUSummary | undefined) {
  if (!value) return null;
  const { allowedGpuIndices: indices, maxConcurrentJobs: count } = value;
  if (typeof count !== 'number' || !Number.isSafeInteger(count) || count < 0) return null;
  if (
    indices !== null &&
    (!Array.isArray(indices) ||
      indices.some((i) => !Number.isInteger(i) || i < 0) ||
      new Set(indices).size !== indices.length)
  )
    return null;
  const devices =
    indices === null
      ? G.allDevices
      : indices.length === 0
        ? L.gpuStop
        : `허용한 GPU 번호 ${indices.map(num).join(', ')}`;
  return `${devices} · 동시 학습 상한 ${num(count)}건`;
}

export function gpuChange(target: Target) {
  if (target.scope !== serverScope || !target.maxConcurrentJobs || target.maxConcurrentJobs > 64)
    return null;
  const before = gpuSummary(target.current);
  const after = gpuSummary(target);
  if (!before || !after) return null;
  return [
    L.gpuCurrent(before),
    L.gpuProposed(after),
    G.settingsLead,
    ...(target.allowedGpuIndices?.length === 0 ? [G.noneSelected] : []),
  ];
}

export const incompleteSettings =
  '현재 설정과 변경할 값을 모두 확인할 수 없습니다. 거절한 뒤 관리 → GPU에서 다시 확인하십시오.';
