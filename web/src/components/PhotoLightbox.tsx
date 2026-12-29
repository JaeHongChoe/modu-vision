import * as Dialog from '@radix-ui/react-dialog';
import { useEffect, useLayoutEffect, useRef, type ReactNode, type RefObject } from 'react';
import { useDialogReturnFocus } from './useDialogReturnFocus';
import { useStagePhoto } from './useStagePhoto';
import type { Mark, Photo } from '../api/types';
import { keys as K } from '../messages.editor';
import { common, lightbox as M } from '../messages';
import { CloseIcon } from './icons';
import { PhotoMarks } from './PhotoView';
import { ZoomStage } from './ZoomStage';
import { photoRenditions } from '../domain/photoRenditions';
import { strayClick, type ClickPlace } from '../domain/labelWalk';
import { photoPixels } from '../domain/pixels';
import { shortcuts as SC } from '../messages.workscreen';
import { useShortcuts } from './ShortcutSheet';
import { photoWork } from '../messages.photowork';

const W = photoWork.lightbox;

/** 단축키(key), 이름이 적힌 단추(click), 앞 사진에서 시작한 잇단 누르기의 나머지(stray) */
export type PressedBy = 'key' | 'click' | 'stray';

export interface LightboxAction {
  key: string;
  label: string;
  brief?: string;
  /** 키보드 단축키 (한 글자) */
  shortcut?: string;
  pressed?: boolean;
  disabled?: boolean;
  primary?: boolean;
  /** 화면의 사진에 하는 일이 아니다 (예: 되돌리기). 사진을 불러오는 동안에도 받는다 */
  anytime?: boolean;
  /** 같은 단추가 누를 때마다 다른 것에 하는 일이면 지금의 대상 (예: 되돌릴 이름표). 대상이 바뀌면 잇단 누르기는 끊긴다 */
  aim?: string;
  onAction: (by: PressedBy) => void;
  /** 꺼져 있거나 사진이 아직 나오지 않아 쓰지 않은 키. 누른 사람에게 말없이 버리지 않게 한다 */
  onRefused?: (why: 'disabled' | 'loading') => void;
}

interface LightboxProps {
  photos: readonly Photo[];
  /** 사진 주소가 원본 크기의 무손실 파일을 바로 반환한다. */
  losslessSource?: boolean;
  index: number;
  onIndex: (i: number) => void;
  onClose: () => void;
  /** 표나 차트에서 열었다면 같은 사진이 다른 목록에도 있어도 원래 단추로 돌아간다. */
  returnTo?: 'opener' | RefObject<HTMLElement>;
  /** 사진 위에 덧그릴 표시 (결과 화면) */
  marksOf?: (photo: Photo) => Mark[];
  /** 제목 줄 옆에 붙는 설명 (예: 이름표, 정답과 판정) */
  caption?: (photo: Photo) => ReactNode;
  /** 아래 단추 (예: 선택, 이름표로 이동) */
  controls?: (photo: Photo, ready: boolean) => ReactNode;
  /** 대화 상자 바깥의 알림은 가려지므로 저장 결과는 사진 바로 아래에 둔다. */
  feedback?: ReactNode;
  image?: (photo: Photo) => ReactNode;
  actions?: (photo: Photo) => LightboxAction[];
  /** 보는 목록의 참 전체 수. photos가 앞쪽 일부일 때 위치를 이 수로 보이고 끝 가까이에서 onNearEnd를 부른다 */
  total?: number;
  /** 쪽별로 읽는 경우 photos[0]의 전체 목록 내 위치. index와 onIndex는 전체 목록 기준이다. */
  offset?: number;
  /** 받아 둔 사진의 끝 가까이(5장 안)에 오면 다음 쪽을 받게 한다. 같은 순서로 photos 뒤에 붙여야 한다 */
  onNearEnd?: () => void;
  /** 다음 쪽을 받는 중 */
  loadingMore?: boolean;
}

/** 받아 둔 사진이 이만큼 남으면 다음 쪽을 받는다 */
const NEAR_END = 5;

/**
 * 사진 크게 보기. ←/→로 넘기고 Esc로 닫는다. 단추마다 한 글자 단축키를 줄 수 있다.
 * 사진은 공통 뷰어(ZoomStage)로 휠·끌기·핀치로 확대·이동하고, 확대하면 원본 해상도를 받는다.
 */
export function PhotoLightbox({
  photos,
  losslessSource = false,
  index,
  onIndex,
  onClose,
  returnTo,
  marksOf,
  caption,
  actions,
  controls,
  feedback,
  image,
  total,
  offset,
  onNearEnd,
  loadingMore,
}: LightboxProps) {
  const returnFocus = useDialogReturnFocus(true, returnTo === 'opener' ? undefined : returnTo);
  const dialog = useRef<HTMLDivElement>(null);
  // 누른 단추가 저장 중 꺼지면 브라우저가 초점을 본문에 놓는다. 다음 키를 받기 전에
  // 창으로 돌리되 글을 쓰고 있거나 다른 대화 상자가 열린 동안에는 옮기지 않는다.
  useLayoutEffect(() => {
    const node = dialog.current;
    if (!node || node.closest('[aria-hidden="true"]')) return;
    const active = document.activeElement;
    if (active === document.body || (node.contains(active) && active?.matches(':disabled')))
      node.focus({ preventScroll: true });
  });
  const count = Math.max(total ?? 0, (offset ?? 0) + photos.length);
  const multiple = count > 1 || loadingMore;
  const more = offset === undefined && count > photos.length;
  const last = (offset === undefined ? photos.length : count) - 1;
  const local = index - (offset ?? 0);
  const waiting = offset !== undefined && loadingMore;
  const photo = waiting ? undefined : photos[local];
  const acts = photo && !photo.inputIssue && actions ? actions(photo) : [];
  /** 잇단 누르기가 시작된 사진과 단추. 사진이 바뀌면 그 뒤의 첫 누르기부터 다시 센다 */
  const clickBegan = useRef<ClickPlace | null>(null);
  useLayoutEffect(() => {
    clickBegan.current = null;
  }, [photo?.id]);
  const rend = photo ? photoRenditions(photo) : null;
  const src = rend?.base ?? '';
  const current = useStagePhoto(photo?.id, src, !photo?.inputIssue);
  // 단축키 목록: 넘기기·닫기에 더해 아래 단추에 붙은 한 글자 키를 그대로 보인다
  const actKeys = acts
    .filter((a) => a.shortcut && !/^[1-9]$/.test(a.shortcut))
    .map((a) => [a.shortcut!.toUpperCase(), a.label] as const);
  const digits = acts.some((a) => a.shortcut && /^[1-9]$/.test(a.shortcut));
  useShortcuts(
    'lightbox',
    [...(multiple ? SC.lightbox : []), ...(digits ? [SC.lightboxDigits] : []), ...actKeys],
    'view',
  );

  useEffect(() => {
    // 다음 사진을 미리 받아 둔다 (넘길 때 빈 화면이 보이지 않게).
    const next = photos[local + 1];
    if (next && !next.inputIssue) new Image().src = photoRenditions(next).base;
  }, [photos, local]);

  useEffect(() => {
    if (more && !loadingMore && index >= photos.length - NEAR_END) onNearEnd?.();
  }, [more, loadingMore, index, photos.length, onNearEnd]);

  if (!waiting && (!photo || !rend)) return null;

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (
      e.defaultPrevented ||
      e.nativeEvent.isComposing ||
      e.altKey ||
      e.ctrlKey ||
      e.metaKey ||
      e.target instanceof HTMLInputElement ||
      e.target instanceof HTMLTextAreaElement ||
      (e.target instanceof HTMLElement && e.target.isContentEditable) ||
      e.target instanceof HTMLSelectElement
    )
      return;
    // ← →와 함께 모든 사진 편집 화면과 같은 [ ]도 받는다
    if ((e.key === 'ArrowRight' || e.key === ']') && index < last) {
      e.preventDefault();
      onIndex(index + 1);
    } else if ((e.key === 'ArrowLeft' || e.key === '[') && index > 0) {
      e.preventDefault();
      onIndex(index - 1);
    } else if (multiple && e.key === 'Home') {
      e.preventDefault();
      onIndex(0);
    } else if (multiple && e.key === 'End') {
      e.preventDefault();
      onIndex(last);
    } else {
      // 다음 사진으로 자동 이동한 뒤에도 누른 채인 키로 새 사진을 바꾸지 않는다.
      if (e.repeat) {
        if (e.key === 'Enter' && e.target instanceof Element && e.target.closest('.lb-acts'))
          e.preventDefault();
        return;
      }
      const a = acts.find((x) => x.shortcut && x.shortcut === e.key.toLowerCase());
      if (a) {
        e.preventDefault();
        if (a.disabled) a.onRefused?.('disabled');
        else if (!current.ready && !a.anytime) a.onRefused?.('loading');
        else a.onAction('key');
      }
    }
  };

  const marks = photo ? (marksOf?.(photo) ?? []) : [];
  const busy = waiting || (!photo?.inputIssue && !current.ready && !current.failed);
  return (
    <Dialog.Root open onOpenChange={(open) => !open && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="overlay lb-overlay" />
        <Dialog.Content
          ref={dialog}
          className="dialog-base lightbox"
          aria-describedby={undefined}
          onKeyDown={onKeyDown}
          onCloseAutoFocus={(e) => {
            // 넘겨 본 사진이 접힌 목록에 있거나 아직 불러오는 중이면 처음 연 곳에서 이어 간다.
            if (!returnTo && photo) {
              const thumb = document.querySelector<HTMLElement>(
                `[data-photo="${CSS.escape(photo.id)}"]`,
              );
              if (thumb && thumb.getClientRects().length && !thumb.matches(':disabled')) {
                thumb.focus();
                if (document.activeElement === thumb) {
                  e.preventDefault();
                  return;
                }
              }
            }
            returnFocus(e);
          }}
        >
          <div className="lb-head">
            <Dialog.Title className="lb-title">
              <span className="mono">{photo?.file ?? common.loading}</span>
            </Dialog.Title>
            {multiple && <span className="lb-pos">{M.position(index + 1, count)}</span>}
            {loadingMore && offset === undefined && index >= last && (
              <span className="small muted" role="status">
                {W.loadingMore}
              </span>
            )}
            {photo && caption && <span className="lb-caption">{caption(photo)}</span>}
            <span className="sp" />
            <Dialog.Close asChild>
              <button type="button" className="iconbtn" aria-label={M.close}>
                <CloseIcon />
              </button>
            </Dialog.Close>
          </div>
          <div className="lb-stage">
            {multiple && (
              <button
                type="button"
                className="lb-nav prev"
                aria-label={M.prev}
                disabled={index === 0}
                onClick={() => onIndex(index - 1)}
              >
                ‹
              </button>
            )}
            <div className={busy ? 'lb-photo loading' : 'lb-photo'} aria-busy={busy}>
              {/* 확대·이동·밝기는 공통 뷰어. 표시와 겹침 그림은 사진 위에 백분율로 얹혀 어느 배율에서나 맞는다. */}
              {photo?.inputIssue && (
                <p role="status" className="warn">
                  {photoWork.format.reason[photo.inputIssue]}
                </p>
              )}
              {photo && !photo.inputIssue && rend && (
                <ZoomStage
                  fill
                  losslessSource={losslessSource}
                  image={
                    photo.original
                      ? { width: photo.original.width, height: photo.original.height }
                      : null
                  }
                  previewOnly={!!photo.preview && photo.original?.url === photo.preview}
                  src={src}
                  {...(rend.baseLongSide ? { baseLongSide: rend.baseLongSide } : {})}
                  {...(rend.detail ? { detailSrc: rend.detail } : {})}
                  pixels={photoPixels(photo)}
                  alt={photo.file}
                  name={photo.file}
                  stable
                  {...current.stage}
                  notice={current.notice}
                  adjustScope="lightbox"
                >
                  {current.ready &&
                    (image ? (
                      <div key={photo.id} className="lb-custom">
                        {image(photo)}
                      </div>
                    ) : marks.length > 0 ? (
                      <PhotoMarks marks={marks} />
                    ) : null)}
                </ZoomStage>
              )}
            </div>
            {multiple && (
              <button
                type="button"
                className="lb-nav next"
                aria-label={M.next}
                disabled={index >= last}
                onClick={() => onIndex(index + 1)}
              >
                ›
              </button>
            )}
          </div>
          {feedback && <div className="lb-feedback">{feedback}</div>}
          <div className="lb-foot">
            {acts.length > 0 && (
              <div className="lb-acts">
                {acts.map((a) => (
                  <button
                    key={a.key}
                    type="button"
                    className={['btn', 'sm', a.primary && 'primary'].filter(Boolean).join(' ')}
                    title={a.brief ? a.label : undefined}
                    aria-label={a.brief ? a.label : undefined}
                    aria-pressed={a.pressed}
                    disabled={(!current.ready && !a.anytime) || a.disabled}
                    onClick={(e) => {
                      const at = { photo: photo!.id, action: a.aim ?? a.key };
                      const stray = strayClick(clickBegan.current, at, e.detail);
                      if (e.detail <= 1) clickBegan.current = at;
                      a.onAction(stray ? 'stray' : 'click');
                    }}
                  >
                    {a.brief ?? a.label}
                    {a.shortcut && (
                      <kbd className="kbd" aria-hidden="true">
                        {a.shortcut.toUpperCase()}
                      </kbd>
                    )}
                  </button>
                ))}
              </div>
            )}
            {photo && controls?.(photo, current.ready)}
            <p className="small muted lb-help">
              {multiple ? K.lightboxHelp : K.singlePhotoHelp} · {SC.more}
            </p>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
