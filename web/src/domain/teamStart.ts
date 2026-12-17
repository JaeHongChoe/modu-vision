import type { ProjectSummary } from '../api';

/**
 * 오늘 화면에 "새 검사"(프로젝트 만들기와 샘플로 시작)를 보일지.
 * 팀 서버에서 관리자가 아니고, 연습용 샘플이 아닌 프로젝트가 하나 이상 보이는데 그 어느 것에서도
 * 프로젝트 작업(operate)을 할 수 없는 계정(검사자·라벨러·보기 전용 역할만 받은 계정)에게는 감춘다.
 * 아직 보이는 프로젝트가 없는 계정, 로그인 없는 설치, 역할 정보를 주지 않는 이전 서버에는 그대로 보인다.
 */
export function showsCreateBlock(
  projects: readonly Pick<ProjectSummary, 'access' | 'sample'>[],
  account: { administrator: number | boolean } | null,
  teamSettings: boolean,
): boolean {
  if (!teamSettings || !account || account.administrator) return true;
  const real = projects.filter((p) => !p.sample);
  if (real.length === 0) return true;
  return real.some((p) => !p.access || p.access.actions.includes('operate'));
}
