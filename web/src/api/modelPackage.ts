/** 독립 실행 ONNX 모델 패키지 화면 계약. 서버 계약은 docs/rebuild/api-v2.md "제품 외부에서 모델 사용". */

import type { RegionEvaluation, RegionModelStatus } from './generated';

export interface PackageFile {
  name: string;
  /** 압축을 풀었을 때의 크기(바이트) */
  size: number;
}

/** 패키지의 metadata.json에서 읽은, 화면이 보이는 사실. 서버가 준 값만 담고 모르는 값은 비운다. */
export interface PackageContract {
  /** 서버가 지은 모델 이름 (보고서·화면과 같다). 이전 서버의 묶음에는 없다 */
  modelDisplayName: string | null;
  /** 학습 엔진 식별자: 지원 문의용이라 관리자 접힘에만 보인다 */
  engine: string | null;
  classes: string[];
  inputSize: [number, number] | null;
  mean: number[] | null;
  std: number[] | null;
  /** 내보낼 때 운영 검사에 쓰지 못하는 모델 */
  trial: boolean;
  /** 검사 영역을 따로 정한 모델은 적용할 판과 그 판의 평가 여부를 함께 표시한다. */
  region: {
    revision: number;
    masked: boolean;
    evaluated: boolean;
    latestEvaluation?: RegionEvaluation;
    approvalBlockedBy?: RegionModelStatus['approvalBlockedBy'];
  } | null;
  /** 양품 이름표가 없는 분류 모델은 종류만 고른다. */
  sorting: boolean | null;
  /** 패키지를 만들 때의 판정 기준 */
  threshold: number | null;
  defectThreshold: number | null;
  /** 예전 이상 영역 모델은 기준 하나만 사용한다. null이면 명시적으로 불합격 기준이 없다. */
  failThreshold: number | null | undefined;
  /** 자동 합격 보류 여부 (서버가 알려 준 값) */
  suspendOK: boolean | null;
  /** 패키지를 만들 때 불합격 후보도 모두 재검으로 보내도록 설정했는지 확인한다. */
  automaticRejectHeld?: boolean;
  normal: string[];
  trainingPhotosBySplit: Record<string, number>;
  runtimeVersions: Record<string, string>;
  pretrained: boolean | null;
  pretrainedSource: string | null;
}

export interface ModelPackage {
  modelId: string;
  /** 저장할 때의 파일 이름 */
  filename: string;
  /** zip 전체 크기(바이트) */
  size: number;
  files: PackageFile[];
  contract: PackageContract;
  /** LICENCE.txt 전문 */
  licence: string;
  /** 사용자가 누르면 저장할 zip */
  blob: Blob;
}
