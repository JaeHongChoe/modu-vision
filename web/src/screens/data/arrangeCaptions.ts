import { placeCaptions } from '../../domain/boxCaptions';
/** 회전 보정과 글꼴을 적용한 실제 폭으로, 그리기 전에 한 번에 재고 한 번에 표시한다. */
export function arrangeCaptions(
  stage: HTMLElement,
  selected: string | null,
  hovered: string | null,
) {
  const labels = Array.from(stage.querySelectorAll<HTMLElement>('[data-box-id] > .box-caption'));
  const find = (id: string | null) =>
    id ? labels.findIndex((l) => l.parentElement?.dataset.boxId === id) : -1;
  const pointer = find(hovered);
  const picked = find(selected);
  for (const label of labels) label.style.removeProperty('--caption-offset');
  const { visible, shift, selectedShift } = placeCaptions(
    labels.map((l) => l.getBoundingClientRect()),
    picked,
    pointer,
    stage.getBoundingClientRect(),
  );
  labels.forEach((label, i) => {
    label.style.opacity = visible[i] ? '' : '0';
    label.parentElement!.style.zIndex = i === picked || i === pointer ? '5' : '';
    const offset = i === pointer ? shift : i === picked ? selectedShift : 0;
    if (offset) label.style.setProperty('--caption-offset', offset + 'px');
  });
}
