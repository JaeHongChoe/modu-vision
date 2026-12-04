import { useRef } from 'react';
import type { MaskInfo, useSaveMask } from '../../api';
import { emptyHistory, record, undo, redo, type History } from '../../domain/editHistory';

interface Snapshot {
  png: string;
  classes: string[];
  reviewed: boolean;
}
async function snapshot(info: MaskInfo): Promise<Snapshot> {
  const response = await fetch(info.maskUrl, { cache: 'no-store' });
  if (!response.ok) throw new Error('현재 영역을 읽지 못했습니다.');
  const blob = await response.blob();
  const png = await new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(',')[1]!);
    reader.onerror = () => reject(new Error('현재 영역을 읽지 못했습니다.'));
    reader.readAsDataURL(blob);
  });
  return { png, classes: info.classes, reviewed: info.reviewed };
}

export function useMaskProposalHistory(
  photo: string | undefined,
  info: MaskInfo | undefined,
  save: ReturnType<typeof useSaveMask>,
  notify: (s: string) => void,
  onBusy: (v: boolean) => void,
) {
  const histories = useRef(new Map<string, { revision: number; history: History<Snapshot> }>());
  const pending = useRef<Snapshot | null>(null);
  const busy = useRef(false);
  const stored = photo && histories.current.get(photo);
  const history =
    stored && stored.revision === info?.revision ? stored.history : emptyHistory<Snapshot>();
  const step = async (forward: boolean) => {
    if (!photo || !info || busy.current) return;
    busy.current = true;
    onBusy(true);
    try {
      const res = (forward ? redo : undo)(history, await snapshot(info));
      if (!res) return;
      const { png, classes, reviewed } = res.value;
      const result = await save.mutateAsync({
        photoId: photo,
        edit: {
          revision: info.revision,
          base: 'empty',
          strokes: [],
          reviewed,
          pngBase64: png,
          maskClasses: classes,
        },
      });
      histories.current.set(photo, { revision: result.mask.revision, history: res.history });
    } catch (e) {
      notify(e instanceof Error ? e.message : '영역을 저장하지 못했습니다.');
    } finally {
      busy.current = false;
      onBusy(false);
    }
  };
  return {
    before: async () => {
      if (info) pending.current = await snapshot(info);
    },
    accepted: (revision: number) => {
      if (photo && pending.current) {
        histories.current.set(photo, { revision, history: record(history, pending.current) });
        pending.current = null;
      }
    },
    undo: history.past.length ? () => void step(false) : undefined,
    redo: history.future.length ? () => void step(true) : undefined,
  };
}
