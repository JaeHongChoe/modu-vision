/** 독립 실행 ONNX 모델 패키지 화면 계약. 서버 계약은 docs/rebuild/api-v2.md "제품 외부에서 모델 사용". */

export interface PackageFile {
  name: string;
  /** 압축을 풀었을 때의 크기(바이트) */
  size: number;
}

/** 패키지의 metadata.json에서 읽은, 화면이 보이는 사실. 서버가 준 값만 담고 모르는 값은 비운다. */
export interface PackageContract {
  engine: string | null;
  classes: string[];
  inputSize: [number, number] | null;
  mean: number[] | null;
  std: number[] | null;
  /** 내보낸 순간의 판정 기준 */
  threshold: number | null;
  /** 자동 합격 보류 여부 (서버가 알려 준 값) */
  suspendOK: boolean | null;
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
