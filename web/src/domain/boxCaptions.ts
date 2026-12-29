export type Caption = { left: number; right: number; top: number; bottom: number };

function overlaps(a: Caption, b: Caption) {
  return a.left < b.right + 2 && b.left < a.right + 2 && a.top < b.bottom + 2 && b.top < a.bottom + 2;
}

/** 먼저 일반 이름의 자리를 고정한다. 선택한 박스를 옮겨도 이웃의 이웃까지 바뀌지 않는다. */
export function placeCaptions(rects: Caption[], selected: number, hovered: number, bounds: Caption) {
  const chosen = rects[selected];
  const pointer = rects[hovered];
  let shift = 0;
  if (chosen && pointer && selected !== hovered && overlaps(chosen,pointer)) {
    const down = chosen.bottom + 2 - pointer.top;
    shift = pointer.bottom + down <= bounds.bottom ? down : chosen.top - 2 - pointer.bottom;
  }
  const moved = pointer && {...pointer,top:pointer.top+shift,bottom:pointer.bottom+shift};
  const kept: Caption[] = [];
  const visible = rects.map((r,i) => {
    if (i === selected || i === hovered) return true;
    for (const other of kept) if (overlaps(r,other)) return false;
    kept.push(r);
    return !(chosen && overlaps(chosen,r)) && !(moved && overlaps(moved,r));
  });
  return {visible,shift};
}
