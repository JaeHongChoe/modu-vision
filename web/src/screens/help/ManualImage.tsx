import * as Dialog from '@radix-ui/react-dialog';
import { createContext, useContext, useRef, useState } from 'react';
import { Button } from '../../components/Button';
import { ZoomIcon } from '../../components/icons';
import { help as M } from '../../messages.help';
import type { Inline } from './markdown';
import { pictureUrl } from './manual';

type Picture = Extract<Inline, { kind: 'image' }>;
declare const __MANUAL_IMAGE_SIZES__: Record<string, { width: number; height: number }>;

/** 인쇄 재시도 때 실패한 그림만 새 주소로 다시 읽는다. */
export const PictureRetry = createContext(0);

function usePicture(node: Picture) {
  const batch = useContext(PictureRetry);
  const url = pictureUrl(node.src);
  const [failed, setFailed] = useState<{ url: string; batch: number } | null>(null);
  const failure = failed?.url === url ? failed : null;
  const [attempt, retry] = useState(0);
  const size = __MANUAL_IMAGE_SIZES__[node.src.replace(/^\.\//, '')];
  const [loaded, setLoaded] = useState<string>();
  const src =
    url && failure?.batch !== batch
      ? attempt || failure
        ? `${url}${url.includes('?') ? '&' : '?'}retry=${attempt}-${failure ? failure.batch + 1 : 0}`
        : url
      : null;
  const image =
    url && src
      ? {
          src,
          alt: node.alt,
          onLoad: () => setLoaded(src),
          onError: () => setFailed({ url, batch }),
        }
      : null;
  const pending =
    image && loaded !== image.src ? (
      <span role="progressbar" aria-label={M.imageLoading} className="help-image-pending">
        {M.imageLoading}
      </span>
    ) : null;
  const error = !image && (
    <span className="help-missing" role="status" data-missing-image tabIndex={-1}>
      {M.imageMissing(node.alt)}
      {url && (
        <Button
          size="sm"
          onClick={() => {
            setFailed(null);
            retry((n) => n + 1);
          }}
        >
          {M.retryImage}
        </Button>
      )}
    </span>
  );
  return { image, size, error, pending };
}

export function ManualImage({ node, inline = false }: { node: Picture; inline?: boolean }) {
  const { image, size, error, pending } = usePicture(node);
  const trigger = useRef<HTMLButtonElement>(null);
  if (inline)
    return image ? (
      <img
        {...image}
        aria-busy={!!pending}
        className="help-inline-img"
        loading="lazy"
        decoding="async"
      />
    ) : (
      error
    );
  if (!image) return <figure className="help-figure">{error}</figure>;
  return (
    <figure className="help-figure">
      {pending}
      <Dialog.Root>
        <Dialog.Trigger asChild>
          <button
            ref={trigger}
            type="button"
            className="help-enlarge"
            aria-busy={!!pending}
            aria-label={M.enlarge + ' · ' + node.alt}
          >
            <img {...size} {...image} loading="lazy" decoding="async" />
            <span>
              <ZoomIcon />
              {M.enlarge}
            </span>
          </button>
        </Dialog.Trigger>
        <Dialog.Portal>
          <Dialog.Overlay className="overlay" />
          <LargePicture
            node={node}
            restoreFocus={() => trigger.current?.focus({ preventScroll: true })}
          />
        </Dialog.Portal>
      </Dialog.Root>
      {node.alt && <figcaption>{node.alt}</figcaption>}
    </figure>
  );
}

// 확대 창의 오류와 배율은 본문과 분리한다. 창을 닫으면 읽던 위치와 단추 초점이 유지된다.
function LargePicture({ node, restoreFocus }: { node: Picture; restoreFocus: () => void }) {
  const { image, size, error, pending } = usePicture(node);
  const [zoom, setZoom] = useState<0 | 1 | 2>(0);
  const view = useRef<HTMLDivElement>(null);
  return (
    <Dialog.Content
      className="dialog-base modal help-picture"
      onCloseAutoFocus={(event) => {
        event.preventDefault();
        restoreFocus();
      }}
      onOpenAutoFocus={(event) => {
        event.preventDefault();
        view.current?.focus({ preventScroll: true });
      }}
    >
      <div className="help-picture-head">
        <Dialog.Title>{node.alt || M.view}</Dialog.Title>
        <div role="group" aria-label={M.zoom} className="help-picture-tools">
          {([0, 1, 2] as const).map((level) => (
            <Button
              key={level}
              size="sm"
              aria-pressed={zoom === level}
              onClick={() => setZoom(level)}
            >
              {level ? `${level * 100}%` : M.fit}
            </Button>
          ))}
        </div>
        <Dialog.Close asChild>
          <Button size="sm">{M.close}</Button>
        </Dialog.Close>
      </div>
      <div
        className="help-picture-body"
        role="region"
        aria-label={M.view}
        tabIndex={0}
        ref={view}
        aria-busy={!!pending}
      >
        {pending}
        {image ? (
          <img
            {...image}
            className={zoom ? '' : 'fit'}
            width={zoom && size ? size.width * zoom : undefined}
            height={zoom && size ? size.height * zoom : undefined}
          />
        ) : (
          error
        )}
      </div>
      <Dialog.Description>{M.pan}</Dialog.Description>
    </Dialog.Content>
  );
}
