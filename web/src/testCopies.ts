interface Row {
  state?: string;
  place?: string | null;
  target?: string | null;
  folderChanged?: boolean;
  inPassFolder?: boolean;
  warnsPhoto?: boolean;
}
type Issues = { items?: Row[] } & Record<string, unknown>;
/**
 * _COPY_ROWS의 두 값. 화면에서 보이지 않는 장부의 조건(합격 가능성, 이미 떠난 기록)은
 * 준비한 행의 inPassFolder와 warnsPhoto로 밝힌다. 생략하면 아직 떠나지 않았다고 본다.
 * 자리를 모르고 폴더까지 바뀌었으면 합격 폴더에 든 기록이 있는 쪽에만 두 값을 직접 쓴다.
 * 합격 폴더에 들어갈 예정이거나 목적지가 없는 대기 행과 폴더 변경 자체는 경고가 아니다.
 */
function servedRow(row: Row) {
  const inside =
    row.state === 'found'
      ? row.place === '합격'
      : row.state === 'released' ||
        row.state === 'unconfirmed' ||
        (row.state === 'waiting' &&
          !!row.target &&
          row.target !== '합격' &&
          (row.place === '합격' || (row.place == null && !row.folderChanged)));
  const inPassFolder = 'inPassFolder' in row ? row.inPassFolder : inside;
  return {
    inPassFolder,
    warnsPhoto: !!inPassFolder || row.state === 'missing',
    ...row,
  };
}

export function servedCopies<T extends object>(issues: T): T & { warnsPhoto?: number } {
  const from = issues as Issues;
  const items = (from.items ?? []).map(servedRow);
  // 합격 폴더의 합계에는 등록 해제·미확인·발견도 이미 들었다. 밖에서 경고할 수 있는 것은 미발견뿐이다.
  const extra = (count: unknown, listed: number) => Math.max(0, Number(count ?? 0) - listed);
  const warnsPhoto =
    items.filter((row) => row.warnsPhoto).length +
    extra(from.inPassFolder, items.filter((row) => row.inPassFolder).length) +
    extra(from.missing, items.filter((row) => row.state === 'missing').length);
  return {
    inPassFolder: items.filter((row) => row.inPassFolder).length,
    warnsPhoto,
    ...issues,
    items,
  };
}

/** 운영 현황의 답 전체 */
export const servedStatus = <T extends object>(answer: T): T => {
  const { passCopyIssues } = answer as { passCopyIssues?: object | null };
  return passCopyIssues ? { ...answer, passCopyIssues: servedCopies(passCopyIssues) } : answer;
};
