import type { Rotated } from '../../domain/rotated';
import { rotated as M } from '../../messages.rotated';

/** 머리 쪽을 가리키는 화살표 (방향을 정한 회전 박스). 방향을 모르면 그리지 않는다. */
export function HeadArrow({ rotated }: { rotated: Rotated }) {
  if (rotated.direction === null || rotated.direction === undefined) return null;
  return (
    <span
      className={`head-arrow ${rotated.direction ? 'fwd' : 'back'}`}
      aria-hidden="true"
      title={M.headTitle}
    />
  );
}

/** 상자의 위쪽 변 가운데에서 위로 뻗은 회전 손잡이 */
export function RotateHandle() {
  return <span className="rotate-handle" aria-hidden="true" title={M.handleTitle} />;
}

/**
 * 네 모서리의 크기 손잡이. 모두 같은 모양(보이는 10 px, 누를 수 있는 24 px)이다.
 * 오른쪽 아래는 이전 시험·코드가 찾는 resize-handle 이름도 함께 가진다.
 */
export function CornerHandles() {
  return (
    <>
      {(['nw', 'ne', 'sw', 'se'] as const).map((c) => (
        <span
          key={c}
          className={`corner-handle ${c}${c === 'se' ? ' resize-handle' : ''}`}
          data-corner={c}
          aria-hidden="true"
        />
      ))}
    </>
  );
}

/** 고른 회전 박스의 손잡이 옆 각도 표시 (예: 12°) */
export function AngleBadge({ angle }: { angle: number }) {
  return (
    <span className="angle-badge" aria-hidden="true">
      {Math.round(angle * 10) / 10}°
    </span>
  );
}
