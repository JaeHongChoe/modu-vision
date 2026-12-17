import type {
  ExclusionShape,
  InspectionRegionState,
  LabelConflict,
  RegionBody,
  RegionChange,
  RegionModelStatus,
  RegionRecord,
  RegionShape,
} from './generated';

/**
 * 검사 영역(ROI)과 제외 영역. 프로젝트마다 하나이고 판 번호와 변경 이력이 있다.
 * 같은 영역이 학습·평가·검사·라인 판정·모델 묶음에 적용된다 (서버 계약: backend/api/v2/inspection_region.py).
 * 영역을 바꾸면 운영 모델은 새 영역으로 다시 평가할 때까지 자동 합격을 보류한다.
 */
export type {
  ExclusionShape,
  InspectionRegionState,
  LabelConflict,
  RegionBody,
  RegionChange,
  RegionModelStatus,
  RegionRecord,
  RegionShape,
};

export interface RegionApi {
  /** 읽기 권한. 지금 영역, 변경 이력, 운영 모델이 이 영역으로 평가되었는지 */
  getInspectionRegion(projectId: string): Promise<InspectionRegionState>;
  /**
   * 담당자 이상. 영역 전체를 바꾼다. 다른 사람이 먼저 바꿨으면 ApiError('region_changed'),
   * 가리는 곳에 사유가 없으면 ApiError('reason_required'), 불량 표시와 겹치면 ApiError('labels_in_masked_area')
   */
  setInspectionRegion(projectId: string, body: RegionBody): Promise<InspectionRegionState>;
  /** 저장된 영역으로 서버가 만든 모델 입력 사진의 주소. 없으면 null (화면이 직접 칠한다) */
  regionPreviewUrl(projectId: string, photoId: string): string | null;
}
