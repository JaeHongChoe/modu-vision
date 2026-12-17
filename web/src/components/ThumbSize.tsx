import { useEffect, useState } from 'react';
import { thumbs as M } from '../messages.workscreen';
import '../styles/workscreen.css';

export type ThumbSize = 'small' | 'medium' | 'large';
const SIZES: readonly ThumbSize[] = ['small', 'medium', 'large'];
const KEY = 'mv.thumbSize';

/** 이 브라우저에 기억한 사진 크기 (읽지 못하면 보통) */
export function readThumbSize(): ThumbSize {
  try {
    const v = window.localStorage.getItem(KEY);
    return SIZES.includes(v as ThumbSize) ? (v as ThumbSize) : 'medium';
  } catch {
    return 'medium';
  }
}

/** 사진 판의 칸 크기는 문서 뿌리의 data-thumbs 하나로 정한다 (CSS가 칸 최소 폭을 바꾼다). */
function apply(size: ThumbSize) {
  document.documentElement.dataset.thumbs = size;
}

/**
 * 사진 화면의 사진 크기 (작게·보통·크게). 넓은 화면에서 사진을 크게 보거나, 많은 사진을 한 번에 훑을 때 쓴다.
 * 고른 크기는 이 브라우저에 기억하고, 화면을 떠나면 기본 크기로 돌린다(다른 화면의 섬네일에는 영향이 없다).
 */
export function ThumbSizeControl({ hidden = false }: { hidden?: boolean }) {
  const [size, setSize] = useState<ThumbSize>(readThumbSize);
  useEffect(() => {
    if (hidden) return;
    apply(size);
    return () => {
      delete document.documentElement.dataset.thumbs;
    };
  }, [size, hidden]);
  if (hidden) return null;
  const pick = (next: ThumbSize) => {
    setSize(next);
    try {
      window.localStorage.setItem(KEY, next);
    } catch {
      /* 기억하지 못해도 지금 화면에는 적용된다 */
    }
  };
  return (
    <div className="thumb-size" role="radiogroup" aria-label={M.label} title={M.title}>
      <span className="thumb-size-label" aria-hidden="true">
        {M.label}
      </span>
      {SIZES.map((s) => (
        <button
          key={s}
          type="button"
          role="radio"
          aria-checked={size === s}
          className="chip"
          onClick={() => pick(s)}
          onKeyDown={(e) => {
            const d = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0;
            if (!d) return;
            e.preventDefault();
            const next = SIZES[(SIZES.indexOf(size) + d + SIZES.length) % SIZES.length]!;
            pick(next);
            (
              e.currentTarget.parentElement?.querySelector(
                `[data-size="${next}"]`,
              ) as HTMLElement | null
            )?.focus();
          }}
          data-size={s}
          tabIndex={size === s ? 0 : -1}
        >
          {M[s]}
        </button>
      ))}
    </div>
  );
}
