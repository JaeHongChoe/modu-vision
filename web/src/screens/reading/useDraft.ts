import { useCallback, useState } from 'react';
import { browserStorage, loadDraft, saveDraft, type ReadingDraft } from '../../domain/reading';

/** 리더를 만들기 전의 영역·정답. 화면을 오가도 남도록 이 브라우저에만 보관한다. */
export function useDraft(projectId: string) {
  const [draft, setDraft] = useState<ReadingDraft>(() => loadDraft(projectId, browserStorage()));
  const update = useCallback(
    (patch: Partial<ReadingDraft> | ((d: ReadingDraft) => ReadingDraft)) =>
      setDraft((d) => {
        const next = typeof patch === 'function' ? patch(d) : { ...d, ...patch };
        saveDraft(projectId, next, browserStorage());
        return next;
      }),
    [projectId],
  );
  return [draft, update] as const;
}
