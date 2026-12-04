import * as Dialog from '@radix-ui/react-dialog';
import { useEffect, useState, type ReactNode } from 'react';
import type { Mark, Photo } from '../api/types';
import { keys as K } from '../messages.editor';
import { lightbox as M } from '../messages';
import { CloseIcon } from './icons';
import { PhotoView } from './PhotoView';

export interface LightboxAction {
  key: string;
  label: string;
  /** 키보드 단축키 (한 글자) */
  shortcut?: string;
  pressed?: boolean;
  disabled?: boolean;
  primary?: boolean;
  onAction: () => void;
}

interface LightboxProps {
  photos: readonly Photo[];
  index: number;
  onIndex: (i: number) => void;
  onClose: () => void;
  /** 사진 위에 덧그릴 표시 (결과 화면) */
  marksOf?: (photo: Photo) => Mark[];
  /** 제목 줄 옆에 붙는 설명 (예: 이름표, 정답과 판정) */
  caption?: (photo: Photo) => ReactNode;
  /** 아래 단추 (예: 선택, 이름표로 이동) */
  controls?: (photo: Photo) => ReactNode;
  image?: (photo: Photo) => ReactNode;
  actions?: (photo: Photo) => LightboxAction[];
}

/** 사진 크게 보기. ←/→로 넘기고 Esc로 닫는다. 단추마다 한 글자 단축키를 줄 수 있다. */
export function PhotoLightbox({
  photos,
  index,
  onIndex,
  onClose,
  marksOf,
  caption,
  actions,
  controls,
  image,
}: LightboxProps) {
  const photo = photos[index];
  const acts = photo && actions ? actions(photo) : [];
  const [loaded, setLoaded] = useState<string | null>(null);

  useEffect(() => {
    // 다음 사진을 미리 받아 둔다 (넘길 때 빈 화면이 보이지 않게).
    const next = photos[index + 1];
    if (next) new Image().src = next.preview ?? next.original?.url ?? next.url;
  }, [photos, index]);

  if (!photo) return null;
  const src = photo.preview ?? photo.original?.url ?? photo.url;

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (
      e.altKey ||
      e.ctrlKey ||
      e.metaKey ||
      e.target instanceof HTMLInputElement ||
      e.target instanceof HTMLSelectElement
    )
      return;
    // ← →와 함께 모든 사진 편집 화면과 같은 [ ]도 받는다
    if ((e.key === 'ArrowRight' || e.key === ']') && index < photos.length - 1) {
      e.preventDefault();
      onIndex(index + 1);
    } else if ((e.key === 'ArrowLeft' || e.key === '[') && index > 0) {
      e.preventDefault();
      onIndex(index - 1);
    } else if (e.key === 'Home') {
      e.preventDefault();
      onIndex(0);
    } else if (e.key === 'End') {
      e.preventDefault();
      onIndex(photos.length - 1);
    } else {
      const a = acts.find((x) => x.shortcut && x.shortcut === e.key.toLowerCase() && !x.disabled);
      if (a) {
        e.preventDefault();
        a.onAction();
      }
    }
  };

  const marks = marksOf?.(photo) ?? [];
  const drawn = marks.length > 0 && photo.original !== undefined;
  const busy = !image && !drawn && loaded !== src;
  return (
    <Dialog.Root open onOpenChange={(open) => !open && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="overlay lb-overlay" />
        <Dialog.Content
          className="dialog-base lightbox"
          aria-describedby={undefined}
          onKeyDown={onKeyDown}
          onCloseAutoFocus={(e) => {
            // 보던 사진의 섬네일로 포커스를 돌려준다 (없으면 기본 동작).
            const el = document.querySelector<HTMLElement>(
              `[data-photo="${CSS.escape(photo.id)}"]`,
            );
            if (el) {
              e.preventDefault();
              el.focus();
            }
          }}
        >
          <div className="lb-head">
            <Dialog.Title className="lb-title">
              <span className="mono">{photo.file}</span>
            </Dialog.Title>
            <span className="lb-pos">{M.position(index + 1, photos.length)}</span>
            {caption && <span className="lb-caption">{caption(photo)}</span>}
            <span className="sp" />
            <Dialog.Close asChild>
              <button type="button" className="iconbtn" aria-label={M.close}>
                <CloseIcon />
              </button>
            </Dialog.Close>
          </div>
          <div className="lb-stage">
            <button
              type="button"
              className="lb-nav prev"
              aria-label={M.prev}
              disabled={index === 0}
              onClick={() => onIndex(index - 1)}
            >
              ‹
            </button>
            <div className={busy ? 'lb-photo loading' : 'lb-photo'} aria-busy={busy}>
              {image ? (
                image(photo)
              ) : drawn ? (
                <PhotoView photo={photo} marks={marks} fullImage label={photo.file} />
              ) : (
                <img
                  key={src}
                  src={src}
                  alt={photo.file}
                  onLoad={() => setLoaded(src)}
                  onError={() => setLoaded(src)}
                />
              )}
            </div>
            <button
              type="button"
              className="lb-nav next"
              aria-label={M.next}
              disabled={index >= photos.length - 1}
              onClick={() => onIndex(index + 1)}
            >
              ›
            </button>
          </div>
          <div className="lb-foot">
            {acts.length > 0 && (
              <div className="lb-acts">
                {acts.map((a) => (
                  <button
                    key={a.key}
                    type="button"
                    className={['btn', 'sm', a.primary && 'primary'].filter(Boolean).join(' ')}
                    aria-pressed={a.pressed}
                    disabled={a.disabled}
                    onClick={a.onAction}
                  >
                    {a.label}
                    {a.shortcut && (
                      <kbd className="kbd" aria-hidden="true">
                        {a.shortcut.toUpperCase()}
                      </kbd>
                    )}
                  </button>
                ))}
              </div>
            )}
            {controls?.(photo)}
            <p className="small muted lb-help">{K.lightboxHelp}</p>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
