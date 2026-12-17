/**
 * 사진 보드의 방향키. 같은 칸의 보이는 섬네일 사이에서만 초점을 옮긴다.
 * 왼쪽·오른쪽은 줄 끝에서 멈추고, 위·아래는 한 줄만큼 옮긴다. 칸 밖이면 null.
 */

export type ThumbDirection = 'left' | 'right' | 'up' | 'down';

export function thumbMoveIndex(
  index: number,
  count: number,
  columns: number,
  direction: ThumbDirection,
): number | null {
  if (count <= 0 || index < 0 || index >= count) return null;
  const cols = Math.max(1, columns);
  const next =
    direction === 'left'
      ? index - 1
      : direction === 'right'
        ? index + 1
        : direction === 'up'
          ? index - cols
          : index + cols;
  if (next < 0 || next >= count) return null;
  if (cols > 1 && direction === 'left' && index % cols === 0) return null;
  if (cols > 1 && direction === 'right' && index % cols === cols - 1) return null;
  return next;
}
