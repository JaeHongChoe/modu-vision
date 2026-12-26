import { useId, useState } from 'react';
import type { Size } from '../../domain/zoom';
import { usePersonChoice } from './personChoice';

export type MaskTool = 'brush' | 'erase' | 'polygon' | 'rectangle' | 'pan';

/**
 * 처음 쓰는 사람의 브러시 크기(원본 픽셀). 작은 불량은 지름이 4–20픽셀이다: 8픽셀이면 가장 작은 불량도 한 번에 넘치게
 * 칠하지 않고, 20픽셀은 두세 번에 칠한다.
 */
export const START_BRUSH = 8;

export const largestBrush = ({ width, height }: Size) =>
  Math.max(8, Math.round(Math.max(width, height) / 4));

/** 이 사진에서 쓸 브러시 크기. 마지막으로 쓴 크기가 없으면 START_BRUSH이고, 아주 작은 사진에서는 더 작다. */
export function brushSize(last: number | null, image: Size): number {
  const start = Math.min(
    START_BRUSH,
    Math.max(3, Math.round(Math.min(image.width, image.height) / 40)),
  );
  return Math.max(1, Math.min(largestBrush(image), last ?? start));
}

const parse = (text: string | null) => {
  const n = Number(text);
  return text !== null && Number.isInteger(n) && n > 0 ? n : null;
};

/**
 * 영역 편집기의 도구와 배율. 사진을 넘겨도 편집기가 열려 있는 동안 그대로 두고, 브러시 크기는 그 사람과 프로젝트에
 * 기억한다.
 */
export function useMaskTools(projectId: string) {
  const memory = usePersonChoice('brush-size', projectId);
  const [tool, setTool] = useState<MaskTool>('brush');
  const [last, setLast] = useState(() => parse(memory.read()));
  const opened = useId();
  return {
    tool,
    setTool,
    brush: (image: Size) => brushSize(last, image),
    setBrush: (size: number) => {
      setLast(size);
      memory.save(String(size));
    },
    /** 사진 보기(ZoomStage)가 배율과 자리를 잇는 이름. 크기가 다른 사진에는 잇지 않는다. */
    viewKey: (image: Size) => `mask-editor:${opened}:${image.width}x${image.height}`,
  };
}
export type MaskTools = ReturnType<typeof useMaskTools>;
