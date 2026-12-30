import { useRef, useState } from 'react';
import type { ReadingBox } from '../../api';
import {
  boxFromDrag,
  growBox,
  moveBox,
  resizeBox,
  type Handle,
  type RegionDraft,
} from '../../domain/reading';
import { reading as M } from '../../messages.reading';

export interface Proposed {
  id: string;
  box: ReadingBox;
  label: string;
}

interface Drag {
  kind: 'draw' | 'move' | 'resize';
  id?: string;
  handle?: Handle;
  start: [number, number];
  origin?: ReadingBox;
  current: [number, number];
}

const HANDLES: Handle[] = ['nw', 'ne', 'sw', 'se'];

/**
 * 참조 사진 위의 영역 편집. 끌어서 그리고, 끌어서 옮기고, 모서리를 끌어 크기를 바꾼다.
 * 키보드: 영역에 포커스를 두면 화살표 이동(Shift 10px), Ctrl+화살표 크기, Delete 삭제. 좌표는 사진의 픽셀이다.
 */
export function RegionCanvas({
  src,
  width,
  height,
  regions,
  selected,
  proposals,
  onSelect,
  onChange,
}: {
  src: string;
  width: number;
  height: number;
  regions: RegionDraft[];
  selected: string | null;
  proposals?: Proposed[];
  onSelect: (id: string | null) => void;
  /** group: 같은 영역을 화살표로 연달아 옮기는 동작은 되돌리기 한 단계로 묶는다 */
  onChange: (regions: RegionDraft[], group?: string) => void;
}) {
  const stage = useRef<HTMLDivElement>(null);
  const [drag, setDrag] = useState<Drag | null>(null);

  const toImage = (e: { clientX: number; clientY: number }): [number, number] => {
    const r = stage.current?.getBoundingClientRect();
    if (!r || r.width === 0) return [0, 0];
    return [((e.clientX - r.left) / r.width) * width, ((e.clientY - r.top) / r.height) * height];
  };
  const pct = (b: ReadingBox) => ({
    left: `${(b[0] / width) * 100}%`,
    top: `${(b[1] / height) * 100}%`,
    width: `${((b[2] - b[0]) / width) * 100}%`,
    height: `${((b[3] - b[1]) / height) * 100}%`,
  });
  // 고르기만 한 누름은 옮긴 것이 아니다. 저장하면 서버의 판이 바뀌어 다른 창이 까닭 없이 묻는다
  const update = (id: string, box: ReadingBox, group?: string) => {
    if (regions.find((r) => r.id === id)?.box?.every((v, i) => v === box[i])) return;
    onChange(
      regions.map((r) => (r.id === id ? { ...r, box } : r)),
      group,
    );
  };

  const preview = (): { id: string | null; box: ReadingBox } | null => {
    if (!drag) return null;
    if (drag.kind === 'draw') {
      const b = boxFromDrag(drag.start, drag.current, width, height);
      return b ? { id: null, box: b } : null;
    }
    if (!drag.origin || !drag.id) return null;
    if (drag.kind === 'move')
      return {
        id: drag.id,
        box: moveBox(
          drag.origin,
          Math.round(drag.current[0] - drag.start[0]),
          Math.round(drag.current[1] - drag.start[1]),
          width,
          height,
        ),
      };
    return {
      id: drag.id,
      box: resizeBox(drag.origin, drag.handle as Handle, drag.current, width, height),
    };
  };
  const live = preview();

  const begin = (e: React.PointerEvent, next: Omit<Drag, 'start' | 'current'>) => {
    e.stopPropagation();
    (stage.current as HTMLDivElement).setPointerCapture(e.pointerId);
    const p = toImage(e);
    setDrag({ ...next, start: p, current: p });
  };
  const finish = () => {
    const p = preview();
    if (drag && p) {
      if (drag.kind === 'draw') {
        const id = `r${Date.now().toString(36)}${regions.length}`;
        onChange([...regions, { id, box: p.box, rule: {} }]);
        onSelect(id);
      } else if (p.id) update(p.id, p.box);
    }
    setDrag(null);
  };

  const onKey = (e: React.KeyboardEvent, r: RegionDraft) => {
    if (!r.box) return;
    const step = e.shiftKey ? 10 : 1;
    const d: Record<string, [number, number]> = {
      ArrowLeft: [-step, 0],
      ArrowRight: [step, 0],
      ArrowUp: [0, -step],
      ArrowDown: [0, step],
    };
    const delta = d[e.key];
    if (delta) {
      e.preventDefault();
      const grow = e.ctrlKey || e.metaKey || e.altKey;
      update(
        r.id,
        grow
          ? growBox(r.box, delta[0], delta[1], width, height)
          : moveBox(r.box, delta[0], delta[1], width, height),
        `${grow ? 'grow' : 'nudge'}:${r.id}`,
      );
    } else if (e.key === 'Delete' || e.key === 'Backspace') {
      e.preventDefault();
      const boxes = Array.from(
        stage.current?.querySelectorAll<HTMLElement>('.region-box[role="button"]') ?? [],
      );
      const index = boxes.indexOf(e.currentTarget as HTMLElement);
      const next = boxes[index + 1] ?? boxes[index - 1];
      if (!next) onSelect(null);
      (next ?? stage.current)?.focus();
      onChange(regions.filter((x) => x.id !== r.id));
    } else if (e.key === 'Escape') onSelect(null);
  };

  return (
    <div
      className="region-stage"
      style={{ aspectRatio: `${width} / ${height}` }}
      ref={stage}
      role="application"
      tabIndex={-1}
      aria-label={M.data.stageLabel}
      aria-roledescription="영역 편집 영역"
      onPointerDown={(e) => {
        onSelect(null);
        begin(e, { kind: 'draw' });
      }}
      onPointerMove={(e) => drag && setDrag({ ...drag, current: toImage(e) })}
      onPointerUp={finish}
      onPointerCancel={() => setDrag(null)}
    >
      <img src={src} alt="" draggable={false} />
      {(proposals ?? []).map((p) => (
        <div
          key={p.id}
          className="region-box proposal"
          style={pct(p.box)}
          aria-hidden="true"
          title={p.label}
        />
      ))}
      {regions.map((r, i) => {
        if (!r.box) return null;
        const shown = live?.id === r.id ? live.box : r.box;
        const on = selected === r.id;
        return (
          <div
            key={r.id}
            className={`region-box${on ? ' sel' : ''}`}
            style={pct(shown)}
            tabIndex={0}
            role="button"
            aria-pressed={on}
            aria-label={`${M.data.regionLabel(i + 1)} ${M.data.coords(shown)}`}
            onFocus={() => onSelect(r.id)}
            onKeyDown={(e) => onKey(e, r)}
            onPointerDown={(e) => {
              onSelect(r.id);
              begin(e, { kind: 'move', id: r.id, origin: r.box as ReadingBox });
            }}
          >
            <span className="region-no">{i + 1}</span>
            {on &&
              HANDLES.map((h) => (
                <span
                  key={h}
                  className={`region-handle ${h}`}
                  aria-hidden="true"
                  onPointerDown={(e) =>
                    begin(e, { kind: 'resize', id: r.id, handle: h, origin: r.box as ReadingBox })
                  }
                />
              ))}
          </div>
        );
      })}
      {live && live.id === null && <div className="region-box drawing" style={pct(live.box)} />}
    </div>
  );
}
