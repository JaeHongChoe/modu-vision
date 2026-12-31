import { useRef } from 'react';
import type { MaskInfo, useSaveMask } from '../../api';
import { emptyHistory, record, undo, redo, type History } from '../../domain/editHistory';
import { reviewedAfter } from '../../domain/reviewedState';
import { decodeMask } from '../../components/maskImage';
import { REREAD_LIMIT_MS, within } from '../../domain/within';

export interface Snapshot {
  png: string;
  classes: string[];
  reviewed: boolean;
}
/** 되돌리기 단계로 남길 서버 마스크. 정한 시간 안에 읽지 못하면 던진다: 저장이 이 읽기를 끝없이 기다리지 않게 한다. */
async function snapshot(info: MaskInfo): Promise<Snapshot> {
  const read = await within(REREAD_LIMIT_MS, () => readSnapshot(info));
  if (!read) throw new Error('현재 영역을 읽지 못했습니다.');
  return read;
}
async function readSnapshot(info: MaskInfo): Promise<Snapshot> {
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

/**
 * 마스크 편집기의 저장된 단계 이력 (사진마다 최대 50단계).
 *
 * 저장하지 않은 획은 MaskCanvas가 한 획씩 되돌린다. 저장된 변경(획 저장, 불량 없음, 보조 도구·라벨 초안 채택)은 저장 직전의
 * 서버 마스크를 한 단계로 남기고, 되돌리면 그 마스크를 다시 저장한다. 이력은 이 화면이 만든 리비전에서만 쓴다: 다른 곳에서
 * 마스크가 바뀌면(리비전이 다르면) 비운다.
 */
export function useMaskProposalHistory(
  photo: string | undefined,
  info: MaskInfo | undefined,
  save: ReturnType<typeof useSaveMask>,
  notify: (s: string) => void,
  onBusy: (v: boolean) => void,
  /** 되돌리기·다시 실행으로 확인한 사진이 확인 전이 되었다 */
  onReopened: () => void,
  /** 되돌리기·다시 실행이 저장되었다 */
  onSaved: (id: string, revision: number) => void = () => undefined,
) {
  const histories = useRef(new Map<string, { revision: number; history: History<Snapshot> }>());
  const pending = useRef<Snapshot | null>(null);
  const busy = useRef(false);
  /** 마지막으로 보낸 되돌리기·다시 실행. 답을 잃었어도 서버에 있는 것을 알면 이력과 화면을 맺는다. */
  const sent = useRef<{
    photo: string;
    revision: number;
    history: History<Snapshot>;
    reviewed: boolean;
  }>();
  const stepSaved = (id: string, from: number, mask: MaskInfo) => {
    const was = sent.current;
    if (was?.photo !== id || was.revision !== from) return;
    sent.current = undefined;
    histories.current.set(id, { revision: mask.revision, history: was.history });
    onSaved(id, mask.revision);
    if (was.reviewed && !mask.reviewed) onReopened();
  };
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
      // 답을 잃으면 서버의 마스크가 이 단계 그대로인지 견준다.
      const raster = await decodeMask('data:image/png;base64,' + png, info.width, info.height);
      sent.current = {
        photo,
        revision: info.revision,
        history: res.history,
        reviewed: info.reviewed,
      };
      const result = await save.mutateAsync({
        photoId: photo,
        drawing: { raster, classes },
        edit: {
          revision: info.revision,
          base: 'empty',
          strokes: [],
          // 영역과 그 단계의 확인 상태를 함께 되살린다.
          reviewed: reviewedAfter(info.reviewed, { kind: 'restore', reviewed }),
          pngBase64: png,
          maskClasses: classes,
        },
      });
      stepSaved(photo, info.revision, result.mask);
    } catch (e) {
      notify(e instanceof Error ? e.message : '영역을 저장하지 못했습니다.');
    } finally {
      busy.current = false;
      onBusy(false);
    }
  };
  return {
    stepSaved,
    savedHere: (id: string, revision: number) => histories.current.get(id)?.revision === revision,
    before: async () => {
      if (info) pending.current = await snapshot(info);
    },
    accepted: (revision: number) => {
      if (photo && pending.current) {
        histories.current.set(photo, { revision, history: record(history, pending.current) });
        pending.current = null;
      }
    },
    /** 저장하기 전의 서버 마스크. 읽지 못하면 null (저장은 하되 되돌리기 단계는 남기지 않는다). */
    capture: async (): Promise<Snapshot | null> => {
      if (!info) return null;
      try {
        return await snapshot(info);
      } catch {
        return null;
      }
    },
    /**
     * 이 화면이 저장했다 (from → to 리비전): before가 있으면 한 단계로 남긴다. before가 없으면(확인만 바꾼 저장)
     * 단계를 더하지 않고 이력을 새 리비전으로 잇는다.
     */
    saved: (id: string, before: Snapshot | null, from: number, to: number) => {
      const h = histories.current.get(id);
      const base = h && h.revision === from ? h.history : emptyHistory<Snapshot>();
      histories.current.set(id, { revision: to, history: before ? record(base, before) : base });
    },
    undo: history.past.length ? () => void step(false) : undefined,
    redo: history.future.length ? () => void step(true) : undefined,
    undoSteps: history.past.length,
    redoSteps: history.future.length,
  };
}
