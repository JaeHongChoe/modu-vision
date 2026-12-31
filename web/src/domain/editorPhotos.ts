import { board, detection } from '../messages';
import { labelEdit as L } from '../messages.labeledit';
import type { Photo } from '../api/types';

export function detectionStripLabel(
  photo: Pick<Photo, 'file' | 'duplicateOf'>,
  reviewed: boolean,
  boxes = 0,
) {
  const count = photo.duplicateOf && reviewed ? `, ${L.boxes(boxes)}` : '';
  const state = reviewed ? detection.reviewedAria : boxes ? L.openBoxesAria(boxes) : '';
  return photo.file + count + state + (photo.duplicateOf ? board.duplicateAria : '');
}

type EditorPhoto = Pick<Photo, 'id' | 'inputIssue'>;
type Reviewed = (id: string) => boolean;

/** 자동 이동만 판독 가능한 사진을 고른다. 번호 입력과 썸네일로는 오류 사진도 확인할 수 있다. */
export function nextEditorPhoto(
  photos: readonly EditorPhoto[],
  current: number,
  skipReviewed?: Reviewed,
) {
  for (let index = current + 1; index < photos.length; index++) {
    const photo = photos[index];
    if (photo && !photo.inputIssue && !skipReviewed?.(photo.id)) return photo.id;
  }
  return undefined;
}

export function firstEditorPhoto(photos: readonly EditorPhoto[], reviewed: Reviewed) {
  return nextEditorPhoto(photos, -1, reviewed) ?? nextEditorPhoto(photos, -1) ?? photos[0]?.id;
}
