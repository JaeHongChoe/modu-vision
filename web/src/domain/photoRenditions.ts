import type { Photo } from '../api/types';

/** 사진 뷰어가 쓰는 그림: 먼저 보일 바탕(줄인 사진)과, 확대하면 겹칠 원본 해상도 */
export interface Renditions {
  base: string;
  /** 바탕의 긴 변 픽셀. 모르면 undefined (원본과 같다고 본다) */
  baseLongSide?: number;
  /** 원본 해상도 주소. 바탕이 이미 원본이면 undefined */
  detail?: string;
}

const PHOTO_PATH =
  /^(.*\/projects\/[^/]+\/photos\/[^/?#]+)\/(original|thumbnail|preview)(?:\?.*)?$/;
const PREVIEW = 2048;

function sizeParam(url: string): number | undefined {
  const m = /[?&]size=(\d+)/.exec(url);
  return m ? Number(m[1]) : undefined;
}

/**
 * 서버 사진 주소(`…/photos/{id}/original|thumbnail|preview`)에서 바탕과 원본 해상도 주소를 만든다.
 * 바탕은 서버가 캐시하는 긴 변 2048 px JPEG, 원본은 `full.jpg`다 (EXIF 방향을 적용한 원본 픽셀).
 * 서버 주소가 아니면(가짜 자료, data: 주소) 가진 주소 하나를 그대로 쓴다.
 */
export function photoRenditions(photo: Photo): Renditions {
  const known = photo.original;
  const longSide = known ? Math.max(known.width, known.height) : undefined;
  // 원본 주소 없이 미리보기만 받은 경우에는 확대해도 별도 원본을 요청하지 않는다.
  if (known && photo.preview && known.url === photo.preview) return { base: photo.preview };
  // 저장한 평가는 현재 사진의 full.jpg를 쓰지 않는다. 내보내기 권한이 있을 때만 원본 주소가 따로 있다.
  if (photo.preview && /\/models\/[^/]+\/evidence\/photos\//.test(photo.preview)) {
    if (known && known.url !== photo.preview) {
      return longSide !== undefined && longSide <= PREVIEW
        ? { base: known.url }
        : { base: photo.preview, baseLongSide: PREVIEW, detail: known.url };
    }
    return { base: photo.preview };
  }
  const source = known?.url ?? photo.preview ?? photo.url;
  const m =
    PHOTO_PATH.exec(source) ?? PHOTO_PATH.exec(photo.preview ?? '') ?? PHOTO_PATH.exec(photo.url);
  if (!m) return { base: photo.preview ?? known?.url ?? photo.url };
  const root = m[1] as string;
  const detail = `${root}/full.jpg`;
  if (known) {
    // 작은 사진은 원본이 곧 바탕이다 (줄인 사진을 따로 받지 않는다).
    if (longSide !== undefined && longSide <= PREVIEW) return { base: known.url };
    return { base: `${root}/preview?size=${PREVIEW}&colour=444`, baseLongSide: PREVIEW, detail };
  }
  const base = photo.preview ?? photo.url;
  return { base, baseLongSide: sizeParam(base) ?? PREVIEW, detail };
}
