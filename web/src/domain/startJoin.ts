/**
 * 팀 서버에서 보이는 프로젝트가 하나도 없는 사람(관리자 제외)인지. 새 프로젝트를 만들 수는 있지만
 * 이미 있는 프로젝트에 역할을 받지 못한 사람일 수도 있어, 오늘 화면이 역할을 요청하는 길을 함께 알린다.
 */
export function seesNoProject(
  projects: readonly unknown[] | undefined,
  account: { administrator: number | boolean } | null,
  teamSettings: boolean,
): boolean {
  return teamSettings && !!account && !account.administrator && projects?.length === 0;
}
