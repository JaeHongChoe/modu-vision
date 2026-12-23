import { createContext, useContext, useLayoutEffect } from 'react';

/** 배정 사진을 크게 보는 동안 같은 확인란을 창 안으로 옮기되 입력한 의견은 보존한다. */
export type ExpertHost = { node: HTMLDivElement; ready: boolean };
/** 박스·마스크 편집기가 알리는 배정 사진의 상태. 사진이 보이고 저장이 끝나야 확정할 수 있다. */
export type EditorPhoto = { shown: boolean; unsaved: boolean; revision: number };
/**
 * 확정하면 지워질 표시 가운데 아직 화면에 보인 적이 없는 것의 수. 자리를 아직 모르면 unseen이 null이다.
 * openNext는 아직 보지 않은 다음 표시를 연다.
 */
export type RemovedMarksSeen = { total: number; unseen: number | null; openNext: () => void };
export const ExpertSlot = createContext<{
  kind: 'expert' | 'photo' | 'correction';
  photoId: string;
  attach: (host: ExpertHost | null) => void;
  report: (photo: EditorPhoto | null) => void;
  reportMarks: (marks: RemovedMarksSeen | null) => void;
} | null>(null);

/** 편집기에 배정 사진이 열려 있는 동안 그 상태를 확인란에 알린다. */
export function useClaimedPhoto(
  photoId: string | undefined,
  { shown, unsaved, revision }: EditorPhoto,
) {
  const slot = useContext(ExpertSlot);
  const report = slot && slot.photoId === photoId ? slot.report : null;
  useLayoutEffect(() => {
    if (!report) return;
    report({ shown, unsaved, revision });
    return () => report(null);
  }, [report, shown, unsaved, revision]);
}

/** 이름표 변경을 결정할 수 없는 까닭. 사진을 본 뒤 저장한 표시로만 결정한다. */
export function correctionHold(
  host: Pick<ExpertHost, 'ready'> | null,
  editor: EditorPhoto | null,
): 'photo' | 'unsaved' | null {
  if (host) return host.ready ? null : 'photo';
  if (!editor?.shown) return 'photo';
  return editor.unsaved ? 'unsaved' : null;
}
