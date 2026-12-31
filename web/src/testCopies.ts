interface Row {
  state?: string;
  place?: string | null;
  target?: string | null;
  folderChanged?: boolean;
  inPassFolder?: boolean;
  warnsPhoto?: boolean;
}
type Issues = { items?: Row[] } & Record<string, unknown>;
const KINDS = ['missing', 'released', 'unconfirmed', 'found'];

/**
 * 시험이 준비한 사본의 답에 서버가 언제나 싣는 warnsPhoto를 더한다. 행의 값은 서버의 조건(live_copies.py의 _COPY_ROWS)을
 * 따르되, 합격 폴더에 간 적이 있는지는 행에 없으므로 missing은 모두 참으로 본다. 수는 실린 그런 행에, 실리지 않았다고 말한
 * 행을 더한 것이다. 이미 적은 값은 바꾸지 않으므로 이전 서버의 답은 `warnsPhoto: undefined`로 적는다. 화면은 이 조건을 갖고
 * 있지 않다.
 */
export function servedCopies<T extends object>(issues: T): T & { warnsPhoto?: number } {
  const from = issues as Issues;
  const items = (from.items ?? []).map((row) =>
    'warnsPhoto' in row
      ? row
      : {
          ...row,
          warnsPhoto:
            row.inPassFolder === true ||
            ['missing', 'released', 'unconfirmed'].includes(row.state!) ||
            (row.state === 'found' && row.place === '합격') ||
            (row.folderChanged === true && row.target !== '합격'),
        },
  );
  const unlisted = (count: unknown, rows: (row: Row) => boolean | undefined) =>
    Math.max(0, Number(count ?? 0) - items.filter(rows).length);
  const warnsPhoto =
    items.filter((row) => row.warnsPhoto).length +
    unlisted(from.inPassFolder, (row) => row.inPassFolder) +
    unlisted(from.folderChanged, (row) => row.folderChanged) +
    KINDS.reduce((sum, kind) => sum + unlisted(from[kind], (row) => row.state === kind), 0);
  return { warnsPhoto, ...issues, items };
}

/** 운영 현황의 답 전체 */
export const servedStatus = <T extends object>(answer: T): T => {
  const { passCopyIssues } = answer as { passCopyIssues?: object | null };
  return passCopyIssues ? { ...answer, passCopyIssues: servedCopies(passCopyIssues) } : answer;
};
