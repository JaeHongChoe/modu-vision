import type { SynthesisCounts, SynthesisSettings } from '../domain/synthesis';

/** 결함 생성. 서버 계약: docs/rebuild/synthetic-defects.md. 합성 사진은 실제 사진 목록·이름표·내보내기 밖에 있다. */
export interface SyntheticRequest {
  /** 학습 분할의 확인한 양품 */
  photoId: string;
  options: SynthesisSettings;
  seed: number;
}

export interface SyntheticPreview {
  id: string;
  /** 항상 참: 합성한 사진이다 */
  synthetic: true;
  sourcePhotoId: string;
  /** 실제 결함 조각을 붙여넣었는가 */
  pasted: boolean;
  /** SYNTHETIC 표시가 찍힌 미리보기 PNG */
  previewUrl: string;
  /** 실제로 달라진 픽셀만 흰색인 PNG (원본 크기) */
  maskUrl: string;
  /** 원본 크기 RGB PNG (합성 출처가 들어 있다) */
  imageUrl: string;
  seed: number;
}

/** 학습한 모델이 기록한 결함 생성 설정과 사진 수. 결함 생성을 쓰지 않았으면 둘 다 null. */
export interface SynthesisRecord {
  synthesis: SynthesisSettings | null;
  counts: SynthesisCounts | null;
}

export interface SyntheticApi {
  /** 양품이 아니거나 학습 분할이 아니면 ApiError('good_photo_required' | 'held_out_photo'), 범위가 틀리면 'invalid_synthesis' */
  createSyntheticPreview(projectId: string, request: SyntheticRequest): Promise<SyntheticPreview>;
  getSynthesisRecord(projectId: string, modelId: string): Promise<SynthesisRecord>;
}
