import { memo, type DragEvent, type KeyboardEvent, type MouseEvent, type ReactNode } from 'react';
import type { Photo } from '../api/types';
import { lightbox } from '../messages';
import { photoWork as W } from '../messages.photowork';
import { CheckIcon, ZoomIcon } from './icons';
import { thumbMoveIndex, type ThumbDirection } from '../domain/thumbKeys';

interface PhotoThumbProps {
  photo: Photo;
  pressed: boolean;
  /** 편집기는 확인 표시와 구별하도록 현재 사진에 짧은 글을 붙인다. */
  pressedLabel?: string;
  /** 누름. Shift 범위 고르기를 위해 이벤트를 넘긴다. */
  onToggle: (e: MouseEvent<HTMLButtonElement>) => void;
  /** 주면 오른쪽 아래에 "크게 보기" 단추가 생기고, 두 번 눌러도 크게 본다. */
  onZoom?: () => void;
  /** 사진 한 장 왼쪽 아래의 작은 표지 (예: "중복", 확인 표시와 박스 수) */
  flag?: ReactNode;
  ariaLabel?: string;
  draggable?: boolean;
  onDragStart?: (e: DragEvent<HTMLButtonElement>) => void;
  onDragEnd?: (e: DragEvent<HTMLButtonElement>) => void;
  dataKey?: string;
  /** 보드에서 마지막으로 고른 항목 (aria-current) */
  current?: boolean;
  /** 방향키로 같은 격자(.grid)의 이웃 섬네일에 초점을 옮긴다 */
  arrowKeys?: boolean;
}

const DIRECTION: Record<string, ThumbDirection> = {
  ArrowLeft: 'left',
  ArrowRight: 'right',
  ArrowUp: 'up',
  ArrowDown: 'down',
};

/** 방향키: 같은 격자 안 보이는 섬네일 사이에서 초점만 옮긴다 (고르기는 Space·Enter). */
function moveFocus(e: KeyboardEvent<HTMLButtonElement>) {
  const direction = DIRECTION[e.key];
  if (!direction || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
  const grid = e.currentTarget.closest('.grid');
  if (!grid) return;
  const thumbs = [...grid.querySelectorAll<HTMLButtonElement>('button.thumb')];
  const index = thumbs.indexOf(e.currentTarget);
  // 한 줄의 칸 수: 첫 섬네일과 같은 높이에 놓인 섬네일 수
  const rowOf = (t: HTMLElement) => Math.round(t.getBoundingClientRect().top);
  const top = thumbs[0] ? rowOf(thumbs[0]) : 0;
  const columns = thumbs.filter((t) => rowOf(t) === top).length;
  const next = thumbMoveIndex(index, thumbs.length, columns, direction);
  e.preventDefault();
  if (next !== null) thumbs[next]?.focus();
}

/** 사진 섬네일: 누르면 선택(aria-pressed)된다. 사진은 화면에 가까워질 때 받는다. */
export const PhotoThumb = memo(function PhotoThumb({
  photo,
  pressed,
  pressedLabel,
  onToggle,
  onZoom,
  flag,
  ariaLabel,
  draggable,
  onDragStart,
  onDragEnd,
  dataKey,
  current,
  arrowKeys,
}: PhotoThumbProps) {
  const button = (
    <button
      type="button"
      className="thumb"
      aria-pressed={pressed}
      {...(current ? { 'aria-current': 'true' as const } : {})}
      aria-label={
        photo.inputIssue
          ? `${ariaLabel ?? photo.file} · ${W.format.thumbnail}`
          : (ariaLabel ?? photo.file)
      }
      title={photo.file}
      onClick={onToggle}
      onKeyDown={arrowKeys ? moveFocus : undefined}
      onDoubleClick={photo.inputIssue ? undefined : onZoom}
      draggable={draggable}
      onDragStart={onDragStart}
      onDragEnd={onDragEnd}
      data-key={dataKey}
      data-photo={photo.id}
    >
      {photo.inputIssue ? (
        <span className="small">{W.format.thumbnail}</span>
      ) : (
        <img src={photo.url} alt="" draggable={false} loading="lazy" decoding="async" />
      )}
      {pressed && pressedLabel ? (
        <span className="thumb-current" aria-hidden="true">
          {pressedLabel}
        </span>
      ) : pressed ? (
        <span className="tick" aria-hidden="true">
          <CheckIcon size={12} />
        </span>
      ) : null}
      {flag ? (
        <span className="flag" aria-hidden="true">
          {flag}
        </span>
      ) : null}
    </button>
  );
  if (!onZoom || photo.inputIssue) return button;
  return (
    <div className="thumb-cell">
      {button}
      <button
        type="button"
        className="zoom"
        aria-label={lightbox.zoom(photo.file)}
        title={lightbox.zoom(photo.file)}
        onClick={onZoom}
      >
        <ZoomIcon />
      </button>
    </div>
  );
});
