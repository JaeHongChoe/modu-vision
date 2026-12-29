# 팀 서버 사전 학습 파일 검토표

[제품 상태](STATUS.md)에서 옮긴 검토 기록입니다. 아래 표는 배포 승인을 뜻하지 않습니다. 현재 설치할 선택 파일과 해시는 [선택 설치 목록](../deploy/optional-weights.tsv), 등록은 [설치 안내](deploy.md), 설치 묶음의 별도 검토는 [배포 결정 사항](rebuild/licence-decisions.md)을 참조하십시오. [이전 제품의 자동 생성 목록](model-license-matrix.md)은 적용 범위가 다릅니다.

게시자가 제공한 파일·코드의 표기를 기록했습니다. 저장소의 코드 라이선스, 원 학습 데이터의 권리, 변환·추가 학습 모델 전달 및 배포 이미지의 의무는 각각 검토 대상입니다.

| 파일 | 게시자 | 확인한 표기 | 운영 책임자가 확인할 사항 |
|---|---|---|---|
| `efficientnet_b0-0752-0e386130.pth.zip` | OSMR/pytorchcv | 저장소 MIT | 릴리스 파일 및 파생 가중치 권리의 직접 고지 없음 |
| `efficientnet_b3_rwightman-b3899882.pth` | PyTorch/torchvision | torchvision 코드 BSD-3-Clause | 해당 가중치의 직접 고지와 파생·재배포 범위 확인 |
| [yolox_tiny_8x8.pth](https://storage.openvinotoolkit.org/repositories/openvino_training_extensions/models/object_detection/v2/yolox_tiny_8x8.pth) | OpenVINO | 원본 YOLOX·별도 FP16 IR Apache-2.0 | SHA-256 `4ff3b67e005a6356a5794f5fbc42b133e077aa30ddcb0449b2153cfd953a0030`. 검출 기본값의 초기화. 운영자가 직접 설치하며 번들·자동 다운로드하지 않는다. 학습 직전 해시를 대조하고 관리 → 사전 학습 파일에 상태를 표시한다. 해당 PyTorch 파일의 직접 재배포 고지 미확인, 소유자 결정 대기 |
| `yolox_s_8x8_300e_coco_20211121_095711-4592a793.pth` | OpenMMLab | 코드 Apache-2.0 | 해당 파일·파생물과 재배포 조건 |
| [mscan_t_20230227-119e8c9f.pth](https://download.openmmlab.com/mmsegmentation/v0.5/pretrain/segnext/mscan_t_20230227-119e8c9f.pth) | OpenMMLab | SegNeXt 컬렉션 Apache-2.0, 50,432,382바이트 검증 | SHA-256 `119e8c9f4479cb5ed7906c26adc3c9fe722d5c5fff63651549669bff941d11c4`. 분할 기본값의 초기화. 설치·해시 대조·상태 표시는 YOLOX-Tiny와 같다. 백본 파일의 직접 재배포 고지 미확인, 소유자 결정 대기 |
| SegNeXt-S 레시피 MSCAN-S 백본 | OpenMMLab | SegNeXt 컬렉션 Apache-2.0 | 실제 다운로드 파일·해시와 백본 자체의 고지 확인 |
| `resnet18.a1.safetensors` | timm/Hugging Face | 모델 카드 Apache-2.0 | 배포 고지와 원 학습 자료 관련 권리 범위 |
| `resnet34.a1.safetensors` | timm/Hugging Face | 모델 카드 Apache-2.0 | 배포 고지와 원 학습 자료 관련 권리 범위 |
| `vit_small_patch14_reg4_dinov2.lvd142m.safetensors` | timm, Meta DINOv2 | Apache-2.0 | 변환 배포본의 고지 및 파생물 전달 |
| `vit_base_patch14_reg4_dinov2.lvd142m.safetensors` | timm, Meta DINOv2 | Apache-2.0 | 변환 배포본의 고지 및 파생물 전달 |
| `det.onnx` | PaddlePaddle | 모델 카드 Apache-2.0 | 모바일 검출기 고지를 ZIP과 설치 저장소에 유지 |
| `rec.onnx` | PaddlePaddle | 모델 카드 Apache-2.0 | 한국어 인식기 파생 ONNX의 고지 |
| `rec.yml` | PaddlePaddle | 같은 배포 저장소 Apache-2.0 | 한국어 사전 동봉 범위와 고지 |
| `server_det.onnx` | PaddlePaddle | 모델 카드 Apache-2.0 | 서버 검출기 고지를 ZIP과 설치 저장소에 유지 |
| `server_rec.onnx` | PaddlePaddle | 모델 카드 Apache-2.0 | 서버 인식기 배포 고지 |
| `server_rec.yml` | PaddlePaddle | 같은 배포 저장소 Apache-2.0 | 서버 사전 동봉 범위와 고지 |
| `LibreRFDETRn-obb.pt` | LibreYOLO | CC BY 4.0 | 기반 가중치 계보, LICENSE·NOTICE·변환/추가 학습 표기를 포함한 고객 전달 방식 |
| `RealESRNet_x4plus.safetensors` 및 로컬 변환 `RealESRNet.onnx` | Kornia | BSD-3-Clause | 저작권·고지 승계와 그래프·패키지 배송 조건 |
