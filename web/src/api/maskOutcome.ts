import type { MaskDrawing } from '../domain/mask';
import { segmentation } from '../messages';
import type { MaskEdit } from './segmentation';
import { ApiError, type Api } from './types';

export type MaskAttempt = {
  photoId: string;
  edit: MaskEdit;
  drawing?: MaskDrawing;
  /** 이때(performance.now)까지만 기다린다. 앞의 답을 잃은 사진이면 화면이 주지 않아도 정한다. */
  until?: number;
};
export type SavedMask = Awaited<ReturnType<Api['saveMask']>>;

/** 되돌리기·다시 실행의 저장. 획이 아니라 영역 전체를 보내므로 그 위에 획을 이어 붙이지 않는다. */
export const isMaskStep = ({ edit, drawing }: Pick<MaskAttempt, 'edit' | 'drawing'>) =>
  edit.pngBase64 !== undefined || !drawing;

/** 먼저 보낸 획 위에 이어 그린 것인가. 그러면 먼저 보낸 것이 저장된 뒤에 나머지만 더 보낼 수 있다. */
export const continues = (first: MaskAttempt, next: MaskAttempt) =>
  !isMaskStep(first) &&
  !isMaskStep(next) &&
  first.edit.strokes.every((stroke, i) => next.edit.strokes[i] === stroke);

/** 나중에 보낸 저장만 거절되었고, 그 앞에 답을 잃은 저장은 다시 읽지 못해 아직 모른다. */
export class MaskRefusedLater extends ApiError {
  constructor(readonly refusal: Error) {
    super('mask_refused_unknown', segmentation.refusedUnknown(refusal.message));
  }
}

/**
 * 답을 잃었던 앞의 저장이 서버에 그대로 있다. 나중에 보낸 것은 저장되지 않았다: 거절되었거나, 앞의 획을 되돌린 뒤에 그린
 * 것이어서 이어 붙이지 않았다. 화면은 저장된 것을 바탕으로 삼는다.
 */
export class MaskStoredBefore extends ApiError {
  constructor(
    readonly attempt: MaskAttempt,
    readonly found: SavedMask,
    refusal?: Error,
  ) {
    super(
      'mask_stored_before',
      refusal ? segmentation.storedThenRefused(refusal.message) : segmentation.storedBefore,
    );
  }
}
