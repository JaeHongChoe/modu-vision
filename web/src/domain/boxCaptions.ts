export type Caption = { left: number; right: number; top: number; bottom: number };

function overlaps(a: Caption, b: Caption) {
  return (
    a.left < b.right + 2 && b.left < a.right + 2 && a.top < b.bottom + 2 && b.top < a.bottom + 2
  );
}

/** 먼저 일반 이름의 자리를 고정한다. 선택한 박스를 옮겨도 이웃의 이웃까지 바뀌지 않는다. */
export function placeCaptions(
  rects: Caption[],
  selected: number,
  hovered: number,
  bounds: Caption,
) {
  const clamp = (r: Caption) => Math.max(bounds.top - r.top, Math.min(0, bounds.bottom - r.bottom));
  // DOMRect의 좌표는 상속된 접근자이므로 펼침 연산으로 복사할 수 없다.
  const move = (r: Caption, dy: number) => ({
    left: r.left,
    right: r.right,
    top: r.top + dy,
    bottom: r.bottom + dy,
  });
  const first = rects[selected];
  const selectedShift = first ? clamp(first) : 0;
  const chosen = first && move(first, selectedShift);
  const pointer = rects[hovered];
  let shift = pointer ? clamp(pointer) : 0;
  if (chosen && pointer && selected !== hovered && overlaps(chosen, move(pointer, shift))) {
    const down = chosen.bottom + 2 - pointer.top;
    shift = pointer.bottom + down <= bounds.bottom ? down : chosen.top - 2 - pointer.bottom;
  }
  const moved = pointer && move(pointer, shift);
  const kept: Caption[] = [];
  const visible = rects.map((r, i) => {
    if (i === selected || i === hovered) return true;
    for (const other of kept) if (overlaps(r, other)) return false;
    kept.push(r);
    return !(chosen && overlaps(chosen, r)) && !(moved && overlaps(moved, r));
  });
  return { visible, shift, selectedShift };
}
