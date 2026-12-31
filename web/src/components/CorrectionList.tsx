export function CorrectionList({ removal }: { removal: unknown }) {
  if (!removal || typeof removal !== 'object' || !('allCorrectionIds' in removal)) return null;
  const ids = removal.allCorrectionIds;
  if (!Array.isArray(ids) || !ids.length || !ids.every((id) => typeof id === 'string')) return null;
  return (
    <details className="removal-corrections">
      <summary>확인된 정정 통보의 판정 번호 전체</summary>
      <ul>
        {ids.map((id) => (
          <li key={id}>{id}</li>
        ))}
      </ul>
    </details>
  );
}
