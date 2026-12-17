import type { PhotoView } from './generated';

/**
 * 한 장씩 확인의 사진 보기 정보 (서버 PhotoView 그대로). 원본 픽셀은 EXIF 방향을 적용한 크기다.
 * tileSize: 조각 한 변(그 단계의 픽셀), maxLevel: 가장 거친 조각 단계(단계 L은 원본을 2^L로 줄인 것),
 * baseLongSide: 바탕 그림의 긴 변 픽셀.
 */
export type InspectionPhotoView = PhotoView;
