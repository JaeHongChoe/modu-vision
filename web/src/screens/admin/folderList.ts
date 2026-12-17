import type { RegisteredFolder } from '../../api';
import { folderDestination, folderNameKey } from '../../domain/serverFolderNames';

const normal = (s: string) => s.normalize('NFC').toLowerCase();

export type Receipt = { folder: RegisteredFolder; text: string; removed?: boolean };

// 경로 접근 상태는 등록 값과 별개다. 해제 뒤 같은 이름의 등록이 여럿 남으면
// 임의의 한 경로로 안내하지 않는다.
export function checkReceipt({ folder, removed }: Receipt, items: RegisteredFolder[]) {
  const target = items.find((row) => row.id === folder.id);
  if (!target) {
    const key = folderNameKey(folder.name);
    const copy = folderDestination(folder);
    const copyKey = copy === null ? null : folderNameKey(copy);
    const names = items.filter((row) => folderNameKey(row.name) === key);
    const destinations =
      copyKey === null
        ? []
        : items.filter((row) => {
            const label = folderDestination(row);
            return label !== null && folderNameKey(label) === copyKey;
          });
    // 등록 이름과 복사 표시 이름은 서로 다른 두 등록이 나눠 쓸 수 있다.
    const remaining = [...new Set([...names, ...destinations])];
    return {
      target: remaining.length === 1 ? remaining[0] : undefined,
      matches: !!removed && remaining.length === 0,
      nameReused: names.length > 0,
      copyReused: destinations.length > 0,
    };
  }
  const matches =
    !removed &&
    target.revision === folder.revision &&
    target.name === folder.name &&
    target.input === folder.input &&
    target.output === folder.output &&
    (target.outputName ?? null) === (folder.outputName ?? null);
  return { target, matches, nameReused: false, copyReused: false };
}

/** 입력과 출력이 모두 끊겨도 한 등록이다. 각 묶음 안에서는 서버의 이름 순서를 유지한다. */
export function folderList(items: RegisteredFolder[], query: string, editing?: string) {
  const term = normal(query.trim());
  const name = folderNameKey(term);
  const issues: RegisteredFolder[] = [];
  const ready: RegisteredFolder[] = [];
  let hiddenIssues = 0;
  for (const row of items) {
    const problem = Object.keys(row.issues ?? {}).length > 0;
    // 배경에서 이름이 바뀌어도 편집 중인 행과 입력 내용을 표에 남긴다.
    if (
      term &&
      row.id !== editing &&
      !(
        name &&
        [row.name, folderDestination(row)].some(
          (value) => value && folderNameKey(value).toLowerCase().includes(name),
        )
      ) &&
      ![row.input, row.output].some((value) => value && normal(value).includes(term))
    ) {
      if (problem) hiddenIssues++;
      continue;
    }
    if (problem) issues.push(row);
    else ready.push(row);
  }
  return {
    rows: [...issues, ...ready],
    issueCount: issues.length + hiddenIssues,
    hiddenIssues,
    filtered: !!term,
  };
}
