# 산업 검사 영상 코퍼스 수집 기록

2026-12-04 개발 서버에서 공개 원본을 수집했습니다. 1차 검토 당시 카탈로그의 91개 행 중 플랫폼 안내 7개를 뺀 84개는 A 25개, B 4개, C 33개, D 22개였습니다. 2차에는 A 등급 PVMD를 [카탈로그 CSV](open-industrial-datasets.csv)에 추가했습니다. A·B·D를 검토했고 D는 내부 이용으로 한정했습니다. VIADUCT는 선택적 평가 후보입니다. 학습과 GPU 사용은 없었습니다.

C 전부와 VisA, MVTec·Real-IAD 계열, MPDD, Kolektor 계열, CID-20, Defect Spectrum, VISION을 제외했습니다. HSS-IAD는 Kolektor 재구성본, Crackseg9k는 비상업 제한이 있는 DeepCrack을 포함하므로 제외했습니다. PillQC는 [원본 저장소](https://github.com/matlab-deep-learning/pillQC)가 MathWorks 제품·서비스와 함께 소프트웨어를 사용하도록 제한하는 XSLA를 명시합니다. 영상에 대한 별도 허락이 확인될 때까지 보류합니다.

## 4차 추가 조사 검증 및 수집

[추가 조사 CSV](open-industrial-datasets-additions.csv)의 121개 ID를 유지했습니다. `verified_at_source_on`은 해당 날짜에 확인한 발행처 근거가 있다는 뜻입니다. 이 열에 66개 행, 발행 파일 목록 열에 43개 행을 기록했습니다. `source_file_list`와 `verification_notes`에 파일 및 장수의 확인 범위를 기록했습니다. 장수, 파일 목록, 크기 또는 원본의 이용 조건이 확인되지 않은 행은 후속 검토가 필요합니다. 조사 당시 A였지만 영상의 상업 이용 근거를 확인하지 못한 공개 후보는 내부 검토용 D로 표시했습니다. D 표시는 수집 완료를 뜻하지 않습니다.

| 대상 | 발행처 확인과 수집 상태 |
| --- | --- |
| OPENZDM EV 용접 | CC BY 4.0, 사진 61,670장, ZIP 1개. 기존 2차 전송이 Zenodo 호스트 잠금을 사용 중입니다. |
| DsPCBSD+ | Figshare 페이지의 CC BY 4.0, 영상 10,259장·박스 20,276개 및 ZIP 128,541,608바이트를 확인했습니다. 개발 서버의 파일 호스트가 HTTP 403을 반환했습니다. |
| 도장 목재, CR7-DET, Aalto LPBF, Carinthia-S, MPI-PCB | 발행 목록과 권리 표시를 확인했습니다. 도장 목재 13,400장에는 변환본이 포함됩니다. Aalto LPBF의 5,312장은 원본입니다. Carinthia-S는 원본 4,591장에 마스크가 대응합니다. MPI-PCB는 무수정 1,742장과 변형 55장에 별도 파생본이 있습니다. Zenodo 전송은 기존 호스트 잠금 해제 후 가능합니다. |
| 항공기 덴트, 고해상도 풍력 도장, SegWeldCT | 배포 파일과 크기 및 영상 이용 조건을 한꺼번에 확인하지 못해 보류했습니다. |
| WTBs2025 및 드론 풍력 블레이드 | Figshare API는 각각 CC0 7,544장·478,814,559바이트, CC BY 4.0 실사 1,065장·78,958,553바이트를 표시합니다. 원본 전송은 완료되지 않았습니다. |
| Raptor Maps 태양광 | MIT, 원본 ZIP 15,495,990바이트. 20,000장을 인덱싱했고 JSON 분류 20,000건과 표본 디코딩 200건을 검증했습니다. |
| RIAWELC | 저자 README는 자유 공개와 인용을 명시합니다. 표준 상업 라이선스가 없어 D로 내부 코퍼스에 보관합니다. 19분할 RAR 490,670,723바이트를 받았고 원본 24,407장 및 분류 24,407건을 확인했습니다. 표본 200장을 디코딩했습니다. 원본 학습·시험 등 분할 사이의 동일 SHA-256 그룹 2,443개를 표시했습니다. |
| 세라믹 기판 결함 | CC BY 4.0, 발행 RAR 4,489,115,776바이트. 원본 2,892장과 분할본의 SHA-256이 모두 일치했습니다. 분할본 2,892장과 결함 박스 7,689개를 인덱싱했습니다. 원본 주석의 6개 클래스 ID와 분할을 보존했습니다. |
| ZJU-Leaper | 저자 저장소의 다운로드 링크가 미등록 상태이며 연결된 대학 페이지도 열리지 않았습니다. 배포 링크와 내부 학습 이용 범위를 저자에게 확인해야 합니다. |
| CAXTON | Cambridge Apollo에 CC BY 4.0, 1,272,273장 및 선별 948,396장이 기재되어 있습니다. Apollo에서 확인한 배포 파일은 CSV 5개입니다. 전체 영상 아카이브의 위치와 크기를 확인해야 합니다. CSV와 인덱스에 샘플링 상한이 필요한 세트로 표시했습니다. |
| 인접 영상 | ABO 최대 256픽셀 축소판 TAR 3,253,381,120바이트의 영상 멤버 수와 인덱스가 398,212장으로 일치했습니다. T-LESS는 Primesense 실사 학습 ZIP 2,486,152,818바이트에서 RGB 37,584장 및 물체 분류 37,584건을 인덱싱했습니다. 깊이·물체 마스크 파일과 나머지 센서·시험·렌더링 배포본은 결함 주석 집계에 포함하지 않았습니다. NFFA SEM v2는 CC BY 4.0, 21,169장 및 TAR 10개 13,578,803,200바이트입니다. 발행처 robots가 파일의 API 경로를 차단해 전송을 보류했습니다. |
| 합성 영상 | ICMarkingSynthetic의 이미지에 CC BY-SA 4.0이 적용되어 B로 정정했습니다. MAD-Sim은 이미지 CC BY-NC-SA 4.0, SFID는 저자 비상업 조건을 확인해 C로 정정했습니다. 자동차 도어 가상 스캔은 발행처와 ZIP을 확인했고 Zenodo 호스트 대기 상태입니다. |

세트별 발행처는 [추가 조사 CSV](open-industrial-datasets-additions.csv)에 있습니다. [DsPCBSD+](https://figshare.com/articles/dataset/DsPCBSD_/24970329) · [CAXTON](https://doi.org/10.17863/CAM.84082) · [MAD 이용 조건](https://github.com/EricLee0224/PAD#license) · [ICMarkingSynthetic](https://zenodo.org/records/23600809)

4차 원본·압축 해제본·라벨은 같은 코퍼스의 `pass4/raw/`, `pass4/images/` 및 `pass4/labels/`에 저장합니다. 개별 인덱스와 라벨 검증 영수증은 `pass4/abo-view/`, `pass4/tless-view/`, `pass4/ceramic-view/`에도 있습니다. [전송 매니페스트](../../scripts/research/corpus/pass4-sources.json)는 확인한 파일 크기를 요구하고 최대 4 TB, 공유 전송 슬롯 4개와 호스트별 잠금 1개를 사용합니다. 4차 신규 원본은 5세트, 23파일, 10,734,816,427바이트입니다. 4차 합산 결과는 `pass4/cumulative/summary.json` 및 `pass4/cumulative/{inspection,adjacent,synthetic}/corpus.csv`에 있습니다. 합산은 공유 인덱스와 3차 스테이징 스냅샷 및 4차 행을 읽고 SHA-256 완전 중복을 재계산합니다. 기존 인덱스의 근접 중복 표시는 보존합니다. 배치 간 전체 근접 영상 재비교는 남아 있습니다. 3차 배포가 완료되어 스테이징의 원본 경로가 바뀌면 최신 공유 인덱스로 합산을 다시 실행합니다.

### 누적 인덱스 및 실행 상태

공유 인덱스 211,068장, 3차 스테이징 45,220장과 4차 신규 483,095장을 합쳐 **739,383행**입니다. SHA-256 대표 이미지 731,195장과 동일 바이트 중복 8,188행을 확인했습니다. 3차 스테이징에는 Vina의 원본 1,080장과 별도 라벨링 뷰 954장이 포함됩니다. Chenille 파일 한 장은 기존 자료를 다시 읽는 중 디코딩 오류로 표시했습니다.

| 범위 | 영상 행 | 박스 | 마스크 | 박스 또는 마스크 |
| --- | ---: | ---: | ---: | ---: |
| 전체 | 739,383 | 16,980 | 19,949 | 34,959 |
| A | 645,007 | 15,180 | 4,451 | 17,661 |
| B | 9,768 | 0 | 2,332 | 2,332 |
| D | 84,608 | 1,800 | 13,166 | 14,966 |
| 검사 | 298,987 | 16,980 | 19,349 | 34,359 |
| 인접 | 435,796 | 0 | 0 | 0 |
| 합성 | 4,600 | 0 | 600 | 600 |

전체 상위 3개 도메인은 상품 카탈로그 사진 398,212장, 콘크리트 96,092장, 직물 41,494장으로 **72.47%**입니다. ABO 한 세트의 전체 비중은 53.86%입니다. 검사 유형만 보면 콘크리트, 직물 및 전자 부품 27,039장의 합이 **55.06%**입니다. 전체 상위 5개 세트는 ABO 398,212장, SDNET2018 56,092장, Özgenel 콘크리트 40,000장, T-LESS 37,584장, 3CAD 27,039장입니다. 다른 도메인과 상위 10개 세트는 누적 JSON에 기록했습니다. 라벨은 영상 분류 272,592, 마스크 21,477, 약한 마스크 600, COCO 28,086, YOLO 5,307, LabelMe 3,286, VOC 1,800, 미변환 또는 미제공 406,235행입니다.

누적 검증 11건과 4차 신규 5세트의 표본 디코딩 1,000건이 통과했습니다. 해시 대표 경로, 등급·도메인·유형·라벨별 행 수, 유형별 CSV 및 각 세트에서 선택한 실제 이미지 경로를 대조했습니다. 세라믹 기판에서 발행 분할을 넘는 동일 SHA-256 그룹 2개를 확인했습니다. RIAWELC에서도 같은 문제가 있으므로 원본 분할 값과 중복 표시를 함께 보존합니다.

4차에서 PID를 기록한 작업 16개는 모두 종료됐습니다. 전송과 압축 해제는 `logs/pass4-collect.log`, `logs/pass4-riawelc.log`, `logs/pass4-resume.log`, `logs/pass4-abo-extract.log`, `logs/pass4-tless.log`, `logs/pass4-ceramic.log`에 있습니다. 최종 확인 로그는 `logs/pass4-index-final.log`, `logs/pass4-prior-ready.log`, `logs/pass4-abo-list.log`, `logs/pass4-abo-index.log`, `logs/pass4-tless-index.log`, `logs/pass4-ceramic-index.log`, `logs/pass4-publish-verified.log`에 있습니다. 종료 확인 시 가용 공간은 약 46.1 TB였습니다.

| 계속 실행 중인 이전 작업 | 코퍼스 기준 로그 |
| --- | --- |
| 2차 Zenodo 전송 | `logs/pass2-zenodo.log` |
| 2차 최종 인덱스 대기 | `logs/pass2-index-final.log` |
| 3차 후속 전송 | `logs/pass3-followup.log` |
| 3차 공유 인덱스 발행 대기 | `logs/pass3-publish.log` |

### 소유자 계정 및 서면 요청

- KAMP에 회원 가입하고 로그인합니다. 무료 목록 `/aidataList`에서 #12 식품 포장 X-ray와 #25 크로메이트 표면처리를 찾아 다운로드합니다. 무료 목록의 콘텐츠 변경 허용 표시는 공개 모델 가중치 배포 허락과 별개입니다. [KAMP](https://www.kamp-ai.kr/)
- 실증 목록 `/proveDataList`에서 #21 ACF 코팅, #12 PCB 코팅 기포, #25 용접 전극, #2 자동차 시트 레일, #3 검단 직물, #4 웨이퍼를 찾고 해당 기관에 문의해 신청합니다. 실증 우선순위는 ACF, PCB 코팅, 레일 순입니다. [추가 조사 §4·§6](open-industrial-datasets-additions.md)
- 지역 목록 `/regionDataList`에서 #119 워터씰을 대구 제조AI센터에, #99 강화유리 파단면과 #101/#102 주조를 울산테크노파크 측에 문의합니다. 충북 제조AI센터에는 #21 식품 용기와 #18 파우치, 경기 제조AI센터에는 #131 LED, #134 사출성형, #128 엔진 조립, #125 초음파 융착면을 문의합니다. 지역 우선순위는 대구 워터씰과 울산 강화유리입니다. [추가 조사 §4·§6](open-industrial-datasets-additions.md)
- 각 기관에 국내 상업용 모델 학습·평가 및 배포 범위를 확인합니다. 전 세계 공개 가중치에 쓰려면 별도 서면 이용허락을 요청합니다. 기타 계정·양식 대상은 추가 CSV의 `acquisition_method`에 있습니다. ScienceDB, IEEE DataPort, Roboflow 등은 소유자 계정에서 버전과 계약 조건을 확인합니다. Zenodo 신청형 기록은 레코드의 접근 요청 양식을 사용합니다. [추가 조사 CSV](open-industrial-datasets-additions.csv)

## 3차 공개 저장소 검색 및 수집

### 발견 결과

공개 검색 결과를 저장소별 레코드 ID로 합쳤습니다. 검색어는 검사·결함과 재질·공정의 조합을 사용했고 한국어, 중국어, 일본어, 독일어 동의어를 포함했습니다. 초기 검색은 14개 검색어를 사용했습니다. 확장 검색은 전체 검색어와 Hugging Face 태그를 사용하며, 검색어별 최대 2쪽을 이번 실행 범위로 잡았습니다. 조회 상한에 도달한 질의와 접근 오류는 결과 요약에 표시합니다.

| 저장소·경로 | 발견 | 관련 후보 | A | B | C | D | 수량 표기가 있는 후보의 합계 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Hugging Face Hub, 확장 | 2,196 | 116 | 51 | 1 | 22 | 42 | 27,356 |
| Figshare, 확장 | 3,644 | 22 | 5 | 0 | 0 | 17 | 724 |
| Dryad, 초기 | 43 | 5 | 5 | 0 | 0 | 0 | 미확인 |
| Harvard Dataverse, 초기 | 700 | 10 | 0 | 0 | 0 | 10 | 미확인 |
| Zenodo, DataCite 경로 | 2,742 | 331 | 280 | 2 | 44 | 5 | 392,048 |
| Mendeley, DataCite 경로 | 297 | 91 | 88 | 0 | 3 | 0 | 22,930 |
| 4TU, DataCite 경로 | 23 | 8 | 2 | 0 | 6 | 0 | 180,000 |
| TIB·ScienceDB, DataCite 경로 | 113 | 19 | 6 | 3 | 9 | 1 | 18,620 |
| NIST, DataCite 경로 | 1 | 0 | 0 | 0 | 0 | 0 | — |
| RADAR·Fordatis, DataCite 경로 | 0 | 0 | 0 | 0 | 0 | 0 | — |
| data.gov 공개 카탈로그 | 36 | 0 | 0 | 0 | 0 | 0 | — |
| EU 공개 검색 API | 173 | 21 | 0 | 0 | 0 | 21 | 8,231 |
| OSF·Borealis·DaRUS·DataverseNO | — | — | — | — | — | — | robots 제한 |
| GitHub 무인증 REST | — | — | — | — | — | — | 공유 IP 요청 한도 |
| Roboflow Universe | — | — | — | — | — | — | 검색 요청 403, 공개 프로젝트 페이지는 별도 확인 |

관련 후보는 제목·설명·파일 이름으로 거른 결과입니다. 라이선스 열은 기록에서 읽은 선언을 분류하며, 원문 세부 조회를 하지 못한 후보도 D에 포함됩니다. 장수에는 여러 DOI 버전, 마스크 파일, 증강 및 기존 데이터의 재등록이 섞일 수 있습니다. DataCite에서 반환한 설명의 첫 장수 표현을 집계하므로 LUSITANOv2처럼 결함 영상 수와 전체 수가 다른 경우도 있습니다. 후보 장수는 가용 코퍼스 추정에 사용하지 않았습니다. 4TU 집계도 영상 원본과 재사용 권리를 대조하기 전의 텍스트 수치입니다. 검색 결과가 없는 경로는 해당 저장소 전체를 조사한 결과로 해석할 수 없습니다.

Zenodo의 robots는 검색 API를 막고 파일 API를 허용합니다. 공개 DOI 메타데이터로 검색하고 발행 레코드와 공식 파일 목록에서 승인 후보를 검토했습니다. DaRUS의 DataCite DOI 범위를 스크립트에 추가했습니다. data.gov의 현행 API는 키를 요구해 공개 웹 카탈로그를 조회했습니다. Roboflow 공개 화면에서 [PCB Defect v1](https://universe.roboflow.com/university-of-strathclyde-m436x/pcb-defect-94yfu/dataset/1)의 693장과 CC BY 4.0 표기를 확인했습니다. 영상 원본을 확인할 수 없어 보류했습니다. [Solder 검색](https://universe.roboflow.com/search?q=class%3Asolder)의 244개 프로젝트는 버전과 원본 중복을 제거하기 전의 탐색 범위입니다.

VisA, MVTec, Real-IAD, Kolektor, MPDD와 기존 제외군은 이름과 설명에서 걸러냈습니다. 원본이 비상업 조건인 DeepPCB, Severstal 등의 이름이 담긴 재배포 기록도 승인 매니페스트에서 제외했습니다. 검토한 신규 예시 중 Mendeley의 [위생도기](https://data.mendeley.com/datasets/2bkhytgwm8/1), [병 포장](https://data.mendeley.com/datasets/vk4hms8m6c/1) 및 Zenodo [KM-IAD](https://zenodo.org/records/14998203)는 C입니다. 비교에 사용할 평가 원본 표본이 코퍼스 작업 디렉터리에 없어 평가 데이터 dHash 확인은 실행하지 못했습니다. 이미 허가받은 참조 영상이 있을 경우 인덱서의 `--holdout-reference`로 세트당 최대 200장을 SHA-256 및 dHash로 확인할 수 있습니다. 일치 후보가 있으면 인덱스 출력을 중단합니다.

[RobustAD](https://huggingface.co/datasets/AmazonScience/RobustAD)의 공개 파일 목록에는 사진과 마스크를 합쳐 영상 형식 파일 5,354개, 16,274,023,451바이트가 있습니다. 현재 배치는 파일별 원본 계층을 보존할 수 있는 아카이브를 우선했습니다. [Intel 로봇 용접](https://huggingface.co/datasets/IntelLabs/Intel_Robotic_Welding_Multimodal_Dataset)은 연구 전용으로 제외했습니다. [MPW-AD](https://huggingface.co/datasets/vpan1226/MPW-AD)는 접근 동의가 필요하고 주요 2D 데이터가 깊이 스캔에서 렌더링한 뷰라 제외했습니다.

### 전송 및 검증

공식 원본과 A 등급 조건을 대조한 12세트, 파일 20개, 71,131,464,293바이트를 [수집 매니페스트](../../scripts/research/corpus/discovered-sources.json)에 고정했습니다. 등록 장수는 170,371장입니다. 파생 패치와 다중 조명·각도 영상이 포함된 장수이며, 물리 샘플 수는 배포본마다 다릅니다. 3 TB는 이번 작업에서 전송할 새 아카이브의 상한입니다.

| 묶음 | 원본에 기재된 장수 | 검증 상태 |
| --- | ---: | --- |
| BDFD9 | 1,088 | 770,948,880바이트 ZIP의 발행처 SHA-256 일치. 영상 1,088장 인덱싱, 200/200 디코딩. 1,086장에 박스와 다각형이 모두 있습니다. |
| RAW-FABRID | 20,561 | 원본 709장과 원본에서 만든 패치 19,852장. 4,133,046,386바이트 ZIP의 발행처 SHA-256 일치. 영상 20,561장 인덱싱, 200/200 디코딩. 884장에 박스와 마스크가 모두 있습니다. |
| Fabric Defect | 2,468 | ZIP의 SHA-256 일치. 영상 2,468장 중 2,443장에 박스가 있습니다. |
| DefectDet | 268 | ZIP의 SHA-256 일치. COCO 박스 1,292개를 읽었고 영상 268장 모두에 유효한 박스가 있습니다. |
| Vina-Embroidery, FabriD, Chenille yarn | 8,487 | 순차 전송에 등록했습니다. Vina의 라벨 보조 영상은 원본 영상과 중복될 수 있습니다. |
| M2 screw | 5,536 | 원본 RAR 두 개를 후속 전송에 등록했습니다. |
| VisuCeram | 3,265 | 공식 Apache-2.0 ZIP의 Git LFS SHA-256 일치. 영상 3,265장 중 2,945장에 유효한 결함 박스가 있습니다. 정상 영역과 변환하지 못한 원본 주석 14건은 결함 박스 집계에서 제외했습니다. |
| LUSITANOv2 | 25,120 | 생산라인 RGB 라인스캔과 YOLO 박스. 배포 문서상 결함 영상 12,654장, 박스 18,557개. 기존 Zenodo 전송 뒤에 배치했습니다. |
| Fab-IL | 97,575 | 네 생산 현장의 영상과 17개 영상 단위 클래스. 기존 Zenodo 전송 뒤에 배치했습니다. |
| CoinDefect6k | 6,003 | 생산급 설비에서 수집한 동전 영상. 일부 결함을 물리적으로 조성했으며 두 ZIP을 배치에 등록했습니다. |

[RAW-FABRID](https://data.mendeley.com/datasets/db6g85xsyg/1) · [BDFD9](https://data.mendeley.com/datasets/z49cc7zvfc/3) · [LUSITANOv2](https://zenodo.org/records/22150068) · [Fab-IL](https://zenodo.org/records/19353920) · [CoinDefect6k](https://zenodo.org/records/18773634)

공유 인덱스는 2차 최종 배치가 먼저 끝나도록 기다립니다. 신규 파일은 별도 스테이징에서 검증하고, 완료 세트만 같은 코퍼스의 `raw/`와 `images/`로 옮긴 뒤 전체 인덱스를 재생성합니다. 실패와 미완료 건은 스테이징에 유지합니다. 이번 배치는 기존 네 전송 슬롯을 공유하고 호스트별 한 건씩, 낮은 CPU·디스크 우선순위로 실행합니다. 가용 공간을 확인해 25 TB 아래에서 중단합니다. 작업별 로그와 PID는 코퍼스 내부에 남깁니다.

| 작업 | 코퍼스 기준 로그 | 상태 |
| --- | --- | --- |
| 초기 및 포털 발견 | `logs/pass3-discovery.log`, `logs/pass3-discovery-portals.log` | 종료 |
| 확장 발견·메타데이터 검토 | `logs/pass3-discovery-expanded.log` | 분리 실행 |
| 첫 전송 및 압축 해제 | `logs/pass3-collect.log` | 분리 실행 |
| BDFD9 중간 라벨·인덱스 검증 | `logs/pass3-index-interim.log` | 종료 |
| RAW-FABRID 포함 중간 인덱스 | `logs/pass3-index-expanded.log` | 종료 |
| VisuCeram 전송·추가 중간 인덱스 | `logs/pass3-visuceram.log`, `logs/pass3-checkpoint.log` | 종료 |
| M2 screw, Zenodo 후속 전송 | `logs/pass3-followup.log` | 분리 실행, 기존 전송에 대기 |
| 공유 인덱스 발행 | `logs/pass3-publish.log` | 분리 실행, 전송 및 2차 인덱스에 대기 |

작업 PID, 종료 여부 및 다운로드 자식 프로세스는 `logs/pass3-process-audit.txt`와 각 전송 로그에 기록했습니다.

검색 캐시는 `pass3/discovery*/responses/`에 저장됩니다. 각 발견 실행의 `records.json`에 후보 필드가, `discovery-summary.json`에 저장소별 통계와 질의 오류가 있습니다. 같은 파일 해시는 기존 코퍼스와 전체 인덱스에서 비교하며, 근접 후보는 기존 dHash·종횡비·명도 기준으로 표시합니다. 합산 결과에 들어간 BDFD9와 RAW-FABRID는 중간 인덱스 수치입니다. 공유 인덱스 재생성, 신규 세트 간 근접 중복 확인과 장수 확정은 후속 배치에 남아 있습니다.

### 확인된 누적 스냅샷

공유 인덱스 211,068장과 신규 스테이징 27,650장을 합산했습니다. 신규 5세트에서 1,000/1,000장의 표본을 디코딩했고, 기존 인덱스에 대한 교차 세트 SHA-256 일치는 없었습니다. 수치는 인덱스 영상 행 기준이며 RAW-FABRID의 패치 19,852장을 포함합니다.

| 등급 | 영상 | 박스 영상 | 마스크 영상 | 박스 또는 마스크 영상 |
| --- | ---: | ---: | ---: | ---: |
| A | 168,749 | 12,288 | 3,505 | 13,823 |
| B | 9,768 | 0 | 2,332 | 2,332 |
| D | 60,201 | 1,800 | 13,166 | 14,966 |
| **합계** | **238,718** | **14,088** | **19,003** | **31,121** |

| 검사 분야·재질 | 영상 | 검사 분야·재질 | 영상 |
| --- | ---: | --- | ---: |
| 콘크리트 | 96,092 | 전자 부품 | 27,039 |
| 농산물 | 22,793 | 가죽 | 15,330 |
| 세라믹 | 12,185 | 직물 | 29,460 |
| 강철 | 6,270 | 포장 제품 | 6,124 |
| PCB | 5,057 | 합성 텍스처 | 4,600 |
| 산업 멀티센서 | 4,054 | 범용 제조 부품 | 3,644 |
| 혼합 산업 제품 | 2,905 | 자기 세라믹 | 1,344 |
| 태양광 | 1,000 | 금속 나사 | 776 |
| SEM 나노섬유 | 45 | 합성 과자 | 0 |

| 인덱스 라벨 형식 | 영상 |
| --- | ---: |
| 영상 분류 | 175,065 |
| 마스크 | 21,477 |
| 약한 마스크 | 600 |
| COCO | 28,086 |
| VOC | 1,800 |
| YOLO | 4,353 |
| LabelMe | 394 |
| 미변환·미라벨 | 6,943 |

스냅샷의 영상 수 상위 20세트입니다.

| 순위 | 세트 | 영상 | 등급 |
| ---: | --- | ---: | --- |
| 1 | sdnet2018 | 56,092 | A |
| 2 | ozgenel-concrete | 40,000 | A |
| 3 | 3cad | 27,039 | D |
| 4 | raw-fabrid | 20,561 | A |
| 5 | fruit-spoiled | 16,000 | A |
| 6 | leather-mendeley | 15,330 | D |
| 7 | ceramic-mendeley | 8,920 | A |
| 8 | vegnet | 6,793 | A |
| 9 | goodsad | 6,124 | B |
| 10 | pcb-ind | 4,789 | A |
| 11 | dagm | 4,600 | A |
| 12 | neu-seg | 4,470 | D |
| 13 | mulsen-ad | 4,054 | D |
| 14 | visuceram | 3,265 | A |
| 15 | tilda | 3,211 | D |
| 16 | ad3-viaduct | 2,905 | A |
| 17 | btad | 2,540 | B |
| 18 | mendeley-fabric-defect | 2,468 | A |
| 19 | itdd | 1,885 | D |
| 20 | neu-det | 1,800 | D |

### 소유자 계정이 필요한 후속 수집

| 경로 | 소유자 환경에서의 절차 |
| --- | --- |
| Kaggle | 로그인 후 [API 설정](https://www.kaggle.com/settings/api)에서 **Generate New Token**을 선택합니다. 소유자 환경의 `KAGGLE_API_TOKEN`에만 설정하고, 후보의 Data 카드와 이용 조건을 점검한 다음 `kaggle datasets download -d OWNER/DATASET`을 실행합니다. 대회 규칙으로 묶인 자료는 제외합니다. [공식 CLI](https://github.com/Kaggle/kaggle-cli/blob/main/docs/README.md) |
| Roboflow Universe | 후보 프로젝트의 **Dataset**에서 버전과 라이선스를 확인하고 **Download Dataset**에서 COCO 또는 YOLO를 선택합니다. API가 필요하면 소유자 작업공간의 **Settings → API Keys**에서 키를 발급하고 로컬 `ROBOFLOW_API_KEY`로 사용합니다. 원본 출처와 증강 여부를 확인한 버전만 받습니다. [공식 CLI](https://github.com/roboflow/roboflow-python/blob/main/CLI-COMMANDS.md) |
| Google Drive | 카탈로그의 원저자 링크를 소유자 계정으로 열고 필요한 경우 **Request access**를 선택합니다. 승인 후 원본 ZIP 또는 해당 폴더에 **Download**를 선택합니다. 할당량 초과 시 파일 소유자의 정상 배포 경로를 확인합니다. [Drive 도움말](https://support.google.com/drive/answer/2423534) |
| IEEE DataPort | IEEE 계정으로 로그인하고 카탈로그의 3DVis, RSDDs, FabricDefect 레코드를 엽니다. 접근 조건과 라이선스를 확인하고 **Data / Download**에서 파일을 받습니다. 접근권이 없으면 레코드의 요청 절차를 진행합니다. FabricDefect는 첨부가 실제로 있는지 먼저 확인합니다. |
| ScienceDB | [BeltCrack](https://doi.org/10.57760/sciencedb.31181)의 CC BY-SA 4.0, 주석과 원본 영상 패키지를 확인합니다. 화면이 로그인이나 이용 목적 확인을 요구할 때 소유자 환경에서 진행합니다. |

확인 가능한 로그인 후보 중 Fabric Stain, FDM, PharmaVision, 3DVis, RSDDs의 등록 장수는 5,510장입니다. 원본 첨부·중복·이용 조건을 확인하기 전 수치입니다. BeltCrack은 원문이 순차 촬영 현장 영상 14,087장을 보고합니다. 이 세트까지 승인되고 공개 표기와 파일이 일치하면 대략 2만 장 규모의 후보입니다. Drive의 미확인 파일과 Roboflow의 244개 검색 결과는 이 추정에서 제외했습니다. 이들의 수가 늘어도 원본 제공권과 중복을 확인하기 전에는 가용 장수를 추정할 근거가 부족합니다.

```sh
nice -n 19 ionice -c3 python3 scripts/research/corpus/discover.py \
  --root "$CORPUS_ROOT" --output "$CORPUS_ROOT/discovery" --pages 2 --details 8
```

## 2차 수집

Zenodo의 목재, PCB-IND, DAGM은 원본 API의 권한 필드가 모두 CC BY 4.0으로 표시됩니다. 세 레코드의 파일 크기와 MD5를 매니페스트에 고정했습니다. Fordatis 레코드의 화면 다운로드 링크는 재시도 중 HTTP 500을 반환했습니다. 같은 버전의 공식 REST API에서 ZIP 49개의 다운로드 링크·크기·MD5를 확인했고, 첫 ZIP을 발행처 MD5로 검증했습니다. [목재](https://zenodo.org/records/4694695) · [PCB-IND](https://zenodo.org/records/19723114) · [DAGM](https://zenodo.org/records/12750201) · [VIADUCT 공식 API](https://fordatis.fraunhofer.de/rest/handle/fordatis/363.2?expand=bitstreams)

| 확인 상태 | 데이터셋과 범위 |
| --- | --- |
| 원본 확보 | PCB-IND는 COCO·VOC·YOLO 원본 전체를 보관하고 사진 4,789장은 COCO 기준으로 한 번만 인덱싱했습니다. 양의 면적을 가진 결함 박스가 있는 사진은 4,662장입니다. |
| 배치 진행 | DAGM은 10개 클래스 ZIP과 소개 사진으로 구성됩니다. Class1 ZIP의 MD5, 원본 사진과 약한 타원 마스크의 대응을 확인했습니다. 목재 박스·시맨틱 맵·원본 사진 ZIP은 같은 호스트의 DAGM 뒤에 대기합니다. VIADUCT 나머지 ZIP은 별도 호스트에서 이어서 받습니다. |
| 공개 재포장 확보 | SDNET2018의 대학 다운로드와 보조 링크는 모두 403을 반환했습니다. 공개 재포장에 JPEG 56,092개가 있고, 발행처 논문의 총계와 일치합니다. 재포장 경로와 로컬 체크섬을 기록했습니다. 발행처 원본과 바이트 동일성은 검증할 수 없었습니다. [대학 원본](https://digitalcommons.usu.edu/all_datasets/48/) · [자료 논문](https://pmc.ncbi.nlm.nih.gov/articles/PMC6247444/) · [재포장](https://www.kaggle.com/datasets/aniruddhsharma/structural-defects-network-concrete-crack-images) |
| D 원본 확보 | 저자 배포본 3CAD 영문판, CAD-SD, ITDD, NEU-DET와 BP 가죽 원본을 받았습니다. ITDD의 저자 README에는 코드와 데이터의 MIT 조건이 있으며 수집 목록의 D 등급을 유지했습니다. BP는 원저자 배포이며 기존 `leather-mendeley` ID를 유지했습니다. 라이선스가 다른 MVTec 영상이 포함된 BP-mixed는 제외했습니다. [3CAD](https://github.com/ShuCvlab/3CAD) · [CAD-SD](https://github.com/IshidaKengo/Co-occurrence-Anomaly-Detection-Screw-Dataset) · [ITDD](https://github.com/cqylunlun/CRAS) · [NEU-DET](https://faculty.neu.edu.cn/songkc/en/zdylm/263265/list/index.htm) · [BP](https://github.com/LEATHER-SEE/bp) |
| 태양광 자료 추가 | 저자가 Mendeley에 공개한 PVMD v1의 CC BY 4.0을 확인했습니다. 내부 RAR의 열화상 1,000장에는 균열·핫스폿·차광 분류가 있습니다. 별도 `pvmd` ID로 수록했고 PAD/PV라는 이름의 영상 배포본은 확인하지 못했습니다. PVEL-AD는 서명 요청이 필요하며 ELPV는 비상업 조건이 적용됩니다. [PVMD](https://data.mendeley.com/datasets/5ssmfpgrpc/1) · [PVEL-AD](https://github.com/binyisu/PVEL-AD) · [ELPV](https://github.com/zae-bayern/elpv-dataset) |
| 배포 한도·접근 보류 | SWRD는 저자 README가 가리키는 Drive 폴더의 `SWXD_Data.zip`을 특정했고, 파일 전송에는 다운로드 한도 화면이 반환됐습니다. Eyecandies도 공식 Drive 아카이브의 전송 한도에 걸렸습니다. Crack500은 저자 배포가 여러 데이터셋을 함께 제공하며, 분리된 원본 아카이브 또는 출처가 명확한 재포장을 확인해야 합니다. GC10-DET는 저자 README의 Baidu 경로가 남아 있습니다. [SWRD](https://github.com/bit628/RapidX-Annotator#companion-swrd-dataset) · [Eyecandies](https://eyecan-ai.github.io/eyecandies/download) · [Crack500](https://github.com/fyangneil/pavement-crack-detection) · [GC10-DET](https://github.com/lvxiaoming2019/GC10-DET-Metallic-Surface-Defect-Datasets) |

`index/summary.json`은 등급·재질 또는 검사 분야·라벨 종류별로 영상 수와 바이트를 집계합니다. 양의 면적이 있는 박스, 전경이 있는 마스크, 둘 중 하나 이상을 가진 영상 수를 각각 기록합니다. DAGM의 약한 타원 마스크는 별도 계수에 포함됩니다. 목재 시맨틱 맵은 원본 RGB 맵과 발행처 색상표를 직접 가리키므로 클래스와 픽셀을 보존합니다. `--baseline`으로 지정한 1차 CSV와 SHA-256이 일치하는 교차 데이터셋 행에는 `first_pass_exact_path`를 표시합니다. 유사 후보는 기존 종횡비·해밍 거리·명도 기준을 사용합니다.

실제 결함 위치를 학습할 수 있는 A 등급 데이터의 주요 공백은 VIADUCT의 나머지 범주와 목재 전체입니다. DAGM은 합성 영상이며 약한 영역을 표시합니다. SDNET2018·PVMD·BP·CAD-SD는 영상 단위 분류를 보완합니다. 3CAD·ITDD의 마스크와 NEU-DET의 박스는 D 내부 검토 범위에 포함됩니다. 용접 방사선의 다각형 데이터는 SWRD 전송이 필요합니다. 중간 인덱스는 확보분을 집계하고, 다운로드 작업이 끝난 뒤 마지막 인덱스를 다시 생성합니다.

## 1차 인덱스 실측

| 등급 | 데이터셋 | 검사 이미지 | 압축 해제 파일 | 아카이브 바이트 | 이미지 바이트 | 무작위 디코딩 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| A | ceramic-mendeley | 8,920 | 8,920 | 5,783,905,333 | 5,898,700,062 | 200/200 |
| A | fruit-spoiled | 16,000 | 16,000 | 99,928,214 | 100,055,504 | 200/200 |
| A | ozgenel-concrete | 40,000 | 40,000 | 241,363,336 | 245,462,983 | 200/200 |
| A | vegnet | 6,793 | 6,794 | 139,110,965 | 143,143,887 | 200/200 |
| B | bsdata | 1,104 | 1,506 | 122,251,073 | 77,565,967 | 200/200 |
| B | btad | 2,540 | 2,831 | 1,229,193,337 | 5,973,068,881 | 200/200 |
| B | goodsad | 6,124 | 13,868 | 13,338,776,535 | 14,982,992,437 | 200/200 |
| D | aitex | 247 | 354 | 176,086,896 | 175,999,118 | 200/200 |
| D | magnetic-tile | 1,344 | 2,691 | 52,991,408 | 50,798,253 | 200/200 |
| D | mulsen-ad | 4,054 | 7,283 | 8,973,642,033 | 3,514,869,839 | 200/200 |
| D | nanotwice | 45 | 85 | 30,669,069 | 32,213,312 | 45/45 |
| D | neu-seg | 4,470 | 8,941 | 38,096,891 | 36,800,638 | 200/200 |
| D | tilda | 3,211 | 6,084 | 824,932,745 | 1,265,839,816 | 200/200 |
| **합계** | **13개** | **94,852** | **115,357** | **31,050,947,835** | **32,497,510,697** | **2,445/2,445** |

| 등급 | 검사 이미지 | 아카이브 바이트 | 라벨을 변환한 이미지 | 완전 중복 행 |
| --- | ---: | ---: | ---: | ---: |
| A | 71,713 | 6,264,307,848 | 71,713 | 3,458 |
| B | 9,768 | 14,690,220,945 | 9,058 | 22 |
| D | 13,371 | 10,096,419,042 | 7,138 | 44 |

인덱스에 포함된 13개 데이터셋의 라이선스 근거 파일을 확인했습니다. SHA-256 완전 중복 3,524건은 모두 데이터셋 내부에서 발견됐습니다. 최초 dHash 단독 비교의 교차 데이터셋 후보 30건은 종횡비와 명도 차이까지 대조한 뒤 남지 않았습니다. 대표 경로가 가리키는 모든 행과 완전 중복 대상의 SHA-256 일치를 검증했습니다.

BTAD 카탈로그의 2,830은 사진 2,540장과 마스크 290장의 합계입니다. AITEX 원본은 카탈로그 245장보다 2장 많으며 VegNet 원본은 약 6,850장 표기에 비해 57장 적습니다. MulSen-AD는 RGB·적외선 4,054장을 인덱싱했고 포인트 클라우드 및 마스크를 파일 수에만 포함했습니다. TILDA는 카탈로그 3,200장보다 11장이 많고 무작위 표본 밖에서 잘린 TIFF 한 장이 발견됐습니다. 원본은 보존했고 CSV에 오류를 기록했습니다.

NEU-Seg 마스크는 이름 매핑을 확인할 수 없어 원본 정수 ID로 보존했습니다. AITEX의 마스크 1건에 변환 미완료 표시를 남겼습니다. TILDA의 레거시 주석은 원본을 유지했으며 공통 형식 변환은 추가 작업이 필요합니다. MulSen-AD는 대응 규칙이 확인된 2차원 마스크와 정상 클래스만 변환했습니다. 3차원 및 그 밖의 원본 주석은 압축 해제본에 남았습니다.

## 원본과 처리본

- ceramic-mendeley의 원본 1,600장과 처리본 7,320장을 `source_variant` 필드에서 구분했습니다. Mendeley 공개 파일 및 전체 ZIP 링크는 로그인 없이 원본을 반환했습니다.
- GoodsAD 원본 GPL 근거를 유지하고, 평가 세트와 파일이 분리된 MMAD의 GoodsAD.zip을 발행처 SHA-256과 대조했습니다. 정상 이미지 4,465장과 마스크 1,659건을 변환했습니다. 함께 들어온 MMAD 문답 및 캡션은 원본 아카이브와 압축 해제본에 남겼습니다. [MMAD 파일 목록](https://huggingface.co/datasets/jiang-cc/MMAD/tree/main)

## 1차 실패와 보류

| 데이터셋 | 확인한 현상 및 남은 작업 |
| --- | --- |
| wood-sawn, pcb-ind, dagm | 개발 서버에서 Zenodo 파일 API와 레코드 직링크가 HTTP 403을 반환했습니다. 작업용 컴퓨터의 소량 범위 요청에는 원본이 응답했습니다. 일반 브라우저에서 레코드의 Files 목록을 열어 파일을 받은 뒤 발행처 체크섬과 대조해야 합니다. 목재는 원본 영상 ZIP 10개와 박스·시맨틱 맵을 포함합니다. [목재](https://zenodo.org/records/4694695) · [PCB](https://zenodo.org/records/19723114) · [DAGM](https://zenodo.org/records/12750201) |
| ad3-viaduct | Fordatis 레코드와 49개 범주 링크를 확인했습니다. 첫 ZIP 직링크는 재시도 후 HTTP 500을 반환했습니다. 레코드의 Download/Open으로 원본 릴리스를 다시 확인해야 합니다. [Fordatis](https://fordatis.fraunhofer.de/handle/fordatis/363.2) |
| sdnet2018 | 원본 및 보조 링크가 HTTP 403을 반환했습니다. 레코드에서 Download 또는 하단의 SDNET2018.zip을 직접 열어야 합니다. [USU](https://digitalcommons.usu.edu/all_datasets/48/) |
| healthy-defective-fruit | Mendeley 버전 1의 폴더·파일 목록이 비어 있었고 전체 ZIP 요청은 Not Found를 반환했습니다. 레코드의 파일 패널에 유효한 원본이 추가됐는지 확인해야 합니다. [Mendeley](https://data.mendeley.com/datasets/p73b8byghp/1) |
| vegqual | 현재와 확인한 이전 Figshare 버전의 라이선스 API 필드가 비어 있어 카탈로그의 A 표기를 검증하지 못했습니다. 레코드의 권한 표시 또는 저자의 명시적 허락 확인이 필요합니다. [Figshare](https://api.figshare.com/v2/articles/30596084) |
| pad-pv, swrd, leather-mendeley | 재현 가능한 공개 원본을 특정하지 못했습니다. SWRD는 배포 파일과 이용 조건을 함께 확인해야 하며 가죽 항목은 데이터셋 ID와 발행처가 필요합니다. |
| real3d-ad, industreal-tu-e | 원본의 주 형식은 각각 포인트 클라우드와 작업 절차 동영상입니다. 정지 검사 영상 수집 범위에서 제외했습니다. |
| roboflow-bottle-example | 여러 프로젝트를 묶은 후보입니다. 프로젝트별 원본 출처와 업로더의 권리를 확인할 수 있는 버전을 특정해야 합니다. |

## 소유자가 직접 열어야 하는 배포

원본 링크는 [카탈로그 CSV](open-industrial-datasets.csv)의 `official_url` 열에 있습니다. 계정 확인과 동의는 소유자 환경에서 진행하고, 개발 서버에는 승인받은 원본 아카이브와 이용 조건만 전달합니다.

| 경로 | 대상과 절차 |
| --- | --- |
| Kaggle | fabric-stain, fdm-3d-print, wm-811k, pharmavision 페이지에서 로그인하고 데이터 카드 라이선스를 확인한 뒤 Download로 ZIP을 받습니다. WM-811K는 웨이퍼 맵 자료입니다. 대회용 Severstal은 제외 대상입니다. |
| IEEE DataPort | rsdds, 3dvis, fabricdefect-ieee 레코드에 IEEE 계정으로 로그인한 뒤 첨부 파일 탭에서 Download를 선택합니다. FabricDefect는 카탈로그 조사 때 파일이 표시되지 않았으므로 첨부 유무를 먼저 확인합니다. |
| Google Drive | wfdd와 mad-real은 GLASS README의 해당 Download Link, itdd는 CRAS README의 ITDD 링크, itd-textile은 README의 Download 폴더, ae-bad는 MMR의 데이터 섹션, 3cad와 cad-sd는 저자 README의 데이터 링크를 엽니다. Crack500은 저자 README의 Drive 또는 OneDrive에서 CRACK500 데이터만 선택합니다. neu-det는 대학 페이지의 For NEU-DET 링크를 선택합니다. eyecandies는 저자 페이지의 범주별 데이터 링크를 확인합니다. 공유 화면에서 Download를 선택하고 추가 확인이 나오면 직접 확인합니다. WFDD, ITDD, Crack500의 Drive 링크는 파일 대신 확인 화면을 반환했습니다. ITDD는 저자 README가 코드와 데이터에 MIT를 명시하므로 원문도 함께 보관합니다. |
| OneDrive·Baidu | gc10-det는 README의 Download link와 거기에 적힌 추출 코드를 사용합니다. GoodsAD 재배포본에 문제가 있는 경우 원본 README의 Download 표에서 6개 범주의 아카이브를 선택합니다. 필요한 계정 확인은 소유자가 진행합니다. |
| ScienceDB | msdd 레코드에서 파일 목록과 CC BY 문구를 열고, 원시 단채널과 합성 영상 패키지를 구분합니다. 사이트가 요구하는 로그인·이용 목적 확인을 진행한 뒤 선택한 원본과 버전 정보를 전달합니다. |
| PVEL-AD | 저자 README에서 Industrial Datasets Request Form을 받아 날짜를 기입하고 자필 서명한 뒤 소속 기관 이메일로 제출합니다. 허가 조건을 확인하고 받은 공식 다운로드 링크를 사용합니다. [저자 README](https://github.com/binyisu/PVEL-AD) |
| AI Hub | 이번 코퍼스에서는 제외했습니다. 별도 신청 시 상세 페이지에서 본인 인증하고 활용 목적을 기재해 데이터 신청을 제출합니다. 승인과 데이터셋별 조건을 확인한 뒤 국내 보관 조건에 맞춰 원본을 받습니다. [정책 설명](README.md#ai-hub-데이터에-대한-정정-2026-12-04) |

## 실행과 산출물

Python 3.10 이상과 Pillow를 사용합니다. ZIP·tar 외의 형식에는 libarchive-c와 시스템 libarchive가 필요하고, YOLO YAML을 읽을 때는 PyYAML을 사용합니다.

```sh
python3 scripts/research/corpus/collect.py \
  --root "$CORPUS_ROOT" --catalogue docs/research/open-industrial-datasets.csv \
  --manifest scripts/research/corpus/sources.json --jobs 4
python3 scripts/research/corpus/index_corpus.py \
  --root "$CORPUS_ROOT" --catalogue docs/research/open-industrial-datasets.csv \
  --baseline "$CORPUS_ROOT/index/corpus-first-pass.csv"
```

`raw/<id>/SOURCE.json`과 `LICENCE.txt`에 발행처, 등급, 라이선스 근거, 다운로드 완료 시각, 아카이브별 SHA-256을 둡니다. 발행처 크기와 체크섬이 있으면 대조합니다. 압축에서 꺼낸 파일을 `images/<id>/`에 원래 바이트 그대로 둡니다. 미완료 전송은 `.part`로 남으며 다음 요청에 curl 재개 기능을 사용합니다. 동시 전송은 최대 네 건이며 Zenodo와 Fordatis는 호스트별로 한 건씩 진행합니다. curl은 5xx 등 일시적 실패에 점차 간격을 늘려 재시도하고 서버의 `Retry-After`를 반영합니다. 전송과 압축 해제 중 디스크 공간 및 inode를 확인합니다.

개발 서버 Python에 Parquet 도구가 없어 `index/corpus.csv`를 작성했습니다. 파일별 SHA-256, dHash, 가로·세로 크기와 이미지 모드, 바이트, 원본 split, 라벨 종류, 등급 및 중복 대표 경로가 들어갑니다. 완전 중복은 SHA-256으로 확인합니다. 교차 데이터셋 유사 후보는 dHash 해밍 거리 3 이하, 종횡비 차이 2% 이하, 16×16 명도 평균 절대차 5 이하를 모두 만족해야 합니다. 대표 경로는 A, B, D 순으로 우선합니다. `labels/<id>/labels.ndjson`은 이미지별 픽셀 좌표의 박스·다각형 및 클래스 문자열을 담습니다. 지원 형식은 COCO·YOLO·LabelMe, 대응 규칙을 확인한 마스크 및 폴더 정답입니다. COCO RLE와 알 수 없는 형식은 원본과 검증 집계에 남깁니다.

데이터셋별 계수, 표본 디코딩과 오류, 라벨 변환 수 및 라이선스 파일 존재 여부는 `index/verification.json`에 기록했습니다. CSV의 94,852행과 NDJSON의 87,909개 레코드를 대조했습니다. 마지막 확인에서 여유 공간은 43 TiB이며, 기록한 작업 PID 33개는 모두 종료됐습니다. 작업 로그는 `logs/collect.log`, `logs/retry.log`, `logs/mendeley.log`, `logs/mendeley-zip.log`, `logs/goodsad.log`, `logs/index-final.log`, `logs/index-goodsad.log`에 있습니다. 프로세스 기록은 `logs/process-audit.txt`에 남겼습니다.
