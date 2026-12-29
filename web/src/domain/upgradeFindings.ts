/** 이전 판의 사전 점검도 한 줄씩 준다. 폴더 위치가 알려진 두 형식만 묶는다. */
export function upgradeFindings(lines: string[]) {
  const groups = new Map<string, { title: string; paths: string[] }>();
  for (const [i, line] of lines.entries()) {
    const parts = line.split(' | ');
    const index =
      parts[0] === '업그레이드 후 열 수 없는 서버 폴더'
        ? 1
        : parts[1] === 'MODU_INSPECTION_ROOTS'
          ? 2
          : -1;
    if (index < 0 || parts.length <= index + 1) {
      groups.set(String(i), { title: parts.join(' · '), paths: [] });
      continue;
    }
    const path = parts.splice(index, parts.length - index - 1).join(' | ');
    const title = parts.join(' · ');
    const group = groups.get(title) ?? { title, paths: [] as string[] };
    group.paths.push(path);
    groups.set(title, group);
  }
  return [...groups.values()];
}
