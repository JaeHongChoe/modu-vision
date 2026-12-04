import { memo, type DragEvent, type MouseEvent, type ReactNode } from 'react';
import type { Photo } from '../api/types';
import { lightbox } from '../messages';
import { CheckIcon, ZoomIcon } from './icons';

interface PhotoThumbProps {
  photo: Photo;
  pressed: boolean;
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
}

/** 사진 섬네일: 누르면 선택(aria-pressed)된다. 사진은 화면에 가까워질 때 받는다. */
export const PhotoThumb = memo(function PhotoThumb({
  photo,
  pressed,
  onToggle,
  onZoom,
  flag,
  ariaLabel,
  draggable,
  onDragStart,
  onDragEnd,
  dataKey,
}: PhotoThumbProps) {
  const button = (
    <button
      type="button"
      className="thumb"
      aria-pressed={pressed}
      aria-label={ariaLabel ?? photo.file}
      title={photo.file}
      onClick={onToggle}
      onDoubleClick={onZoom}
      draggable={draggable}
      onDragStart={onDragStart}
      onDragEnd={onDragEnd}
      data-key={dataKey}
      data-photo={photo.id}
    >
      <img src={photo.url} alt="" draggable={false} loading="lazy" decoding="async" />
      {pressed ? (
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
  if (!onZoom) return button;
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
