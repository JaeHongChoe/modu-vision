import { useId } from 'react';
import type { MarkRect } from '../domain/markOutline';

/** 표시와 윤곽 사이의 틈, 윤곽의 두께 (화면 픽셀) */
export const OUTLINE_GAP = 4;
export const OUTLINE_WIDTH = 2;

/**
 * 영역의 바깥 윤곽: 표시한 자리와 그 둘레의 틈은 어느 배율에서나 비워 둔다.
 * path는 원본 픽셀 좌표이고, 원본 크기를 viewBox로 둔 svg 안에 놓는다.
 */
export function OutsideOutline({
  path,
  bounds,
  scale,
  color,
  gap = OUTLINE_GAP,
  dashed = false,
  testId,
}: {
  path: string;
  /** 경로를 모두 감싸는 사각형 */
  bounds: MarkRect;
  /** 원본 픽셀 하나가 화면에서 차지하는 px */
  scale: number;
  color: string;
  gap?: number;
  dashed?: boolean;
  testId?: string;
}) {
  const id = 'ring' + useId().replace(/:/g, '');
  const px = 1 / Math.max(scale, 1e-6);
  const room = (gap + OUTLINE_WIDTH + 2) * px;
  const area = {
    x: bounds.x - room,
    y: bounds.y - room,
    width: bounds.width + room * 2,
    height: bounds.height + room * 2,
  };
  const shape = { d: path, fillRule: 'evenodd' as const, strokeLinejoin: 'round' as const };
  return (
    <g data-testid={testId}>
      <mask id={id} maskUnits="userSpaceOnUse" {...area}>
        <path
          {...shape}
          fill="none"
          stroke="#fff"
          strokeWidth={2 * (gap + OUTLINE_WIDTH) * px}
          strokeDasharray={dashed ? `${7 * px} ${4 * px}` : 'none'}
        />
        {/* 바깥 묶음의 점선을 물려받으면 틈이 끊겨 윤곽이 표시에 닿는다 */}
        <path
          {...shape}
          fill="#000"
          stroke="#000"
          strokeWidth={2 * gap * px}
          strokeDasharray="none"
        />
      </mask>
      <rect {...area} fill={color} mask={`url(#${id})`} />
    </g>
  );
}
