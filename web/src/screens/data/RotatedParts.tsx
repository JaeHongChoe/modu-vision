import type { Rotated } from '../../domain/rotated';
import type { Box } from '../../api/types';
import { rotationHandleSide, type Size, type StagePx } from '../../domain/boxEdit';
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

/**
 * 화면에서 어느 한 변이라도 이보다 짧은 박스는 작은 박스다: 손잡이와 이름을 박스 바깥에 두어 불량을 가리지 않는다.
 * 모서리마다 누르는 영역이 안쪽으로 12 px씩 들어오므로, 40 px보다 짧으면 옮기려고 잡을 자리가 16 px도 남지 않는다.
 */
export const SMALL_BOX_PX = 40;
/** 작은 박스의 손잡이가 누르는 영역까지 차지하는 바깥 폭 */
const OUTSIDE_GRIP = 24;

/**
 * 네 모서리의 크기 손잡이. 모두 같은 모양(보이는 10 px, 누를 수 있는 24 px)이다.
 * 작은 박스에서는 박스 바깥에 놓인다 (`BoxCaption`의 data-small, editor.css).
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

/** 사진과 평행하게 표시한다. 작은 원본에서도 선택한 이름은 각도 옆에서 줄바꿈한다. */
export function BoxCaption({
  box,
  name,
  brief,
  selected,
  stage,
  size,
  proposal = false,
}: {
  box: Pick<Box, 'x' | 'y' | 'w' | 'h' | 'rotated'>;
  name: string;
  brief?: string;
  selected: boolean;
  stage: StagePx | null;
  size: Size | null;
  proposal?: boolean;
}) {
  if (!stage) return null;
  const cx = ((box.x + box.w / 2) * stage.width) / 100;
  const cy = ((box.y + box.h / 2) * stage.height) / 100;
  const halfHeight = (box.h * stage.height) / 200;
  const rotation = selected && box.rotated;
  const turned = box.rotated && size ? box.rotated : null;
  const small =
    Math.min(
      turned ? (turned.width * stage.width) / size!.width : (box.w * stage.width) / 100,
      turned ? (turned.height * stage.height) / size!.height : (box.h * stage.height) / 100,
    ) < SMALL_BOX_PX;
  const handle = rotation && size ? rotationHandleSide(rotation, size, stage) : null;
  // 외접 사각형 위에서 원형 손잡이와 모서리를 피한다. 자리가 모자라면 아래에 둔다.
  const height = 18;
  const gap = selected || proposal ? (small ? OUTSIDE_GRIP + 2 : 10) : 2;
  const above = cy - halfHeight - (handle === 'top' ? 32 : gap) - height;
  const below = cy + halfHeight + (handle === 'bottom' ? 32 : gap);
  const belowFits = below + height <= stage.height - 2;
  // 제안과 채택한 박스가 겹칠 때는 제안 표지를 아래에 둔다.
  const y =
    above >= 2 && !(proposal && belowFits)
      ? above
      : belowFits
        ? below
        : Math.max(2, cy + halfHeight - gap - height);
  // 박스 위에서는 이름이 두 줄 이상이어도 아래쪽 끝을 손잡이 위에 고정한다.
  const lift = y === above ? `translateY(calc(${height}px - 100%))` : '';
  // 이름의 실제 폭은 글꼴에 따라 달라지므로 사진 양 끝 제약은 브라우저에서 계산한다.
  const x = `clamp(${2 - cx}px, -50%, calc(${stage.width - cx - 2}px - 100%))`;
  return (
    <>
      <span
        className="box-caption"
        aria-hidden="true"
        data-small={small || undefined}
        data-compact={stage.width < 180 || undefined}
        style={{
          maxWidth: Math.max(0, stage.width - 4),
          transform: `rotate(${-(box.rotated?.angle ?? 0)}deg) translate(${x}, ${y - cy}px) ${lift} translateY(var(--caption-offset, 0px))`,
        }}
      >
        <span className="bl" title={name}>
          {brief ?? name}
        </span>
        {rotation && <span className="angle-badge">{Math.round(rotation.angle * 10) / 10}°</span>}
      </span>
      {handle && (
        <span
          className="rotate-handle"
          data-side={handle}
          aria-hidden="true"
          title={M.handleTitle}
        />
      )}
    </>
  );
}
