# 개방형 산업 검사 영상 데이터셋 추가 조사

이 문서는 기존 조사 문서 3종([open-industrial-datasets.md](open-industrial-datasets.md) 및 CSV 84건, [aihub-manufacturing-datasets.md](aihub-manufacturing-datasets.md) 83건, [corpus-collection.md](corpus-collection.md) 3차 수집 12건 및 본문 언급 세트)에서 누락된 산업 시각검사 영상 데이터셋을 보완 조사한 공학 분석입니다. 법률 자문이 아니며, 이미지 원본은 내려받지 않고 공식 페이지·API 메타데이터·README·LICENSE 파일만 확인했습니다. 조사 기준일은 2026-12-04이며, 121건의 상세 항목은 [open-industrial-datasets-additions.csv](open-industrial-datasets-additions.csv)에 수록했습니다.

기존 문서와 중복되는 항목(3차 수집의 BDFD9·RAW-FABRID·VisuCeram·LUSITANOv2·Fab-IL·CoinDefect6k, 본문 검토 대상인 RobustAD·BeltCrack·KM-IAD·Mendeley 병 포장 `vk4hms8m6c/1` 등)은 신규 목록에서 제외했습니다. 재업로드 또는 기존 세트의 재분할본(RIAWELC-RG, SegCODEBRIM, PKU-Market-Phone, SFID)은 행으로 표시하되 신규 장수 합계에서는 0으로 처리해 중복 계상을 막았습니다. 재업로드는 원본보다 관대한 라이선스를 부여할 수 없습니다.

분류 기준은 기존과 같습니다. A는 상업적 이용과 파생 가중치 공개가 라이선스상 막히지 않는 세트(CC BY 4.0, CC0, MIT, Apache-2.0, 미국 연방 퍼블릭 도메인), B는 동일 조건 변경 허락·카피레프트(CC BY-SA 4.0, GPL-3.0)로 가중치 공개 전 법률 검토가 필요한 세트, C는 비상업·연구 전용·대회 규칙·국내 기관 승인 필요 세트, D는 라이선스 미기재·원출처 미확인 세트입니다.

## 1. 등급별·유형별·도메인별 신규 영상 합계

신규 수록 121건은 검사 본연(inspection) 100건, 자기지도 사전학습용 인접 자료(adjacent) 15건, 합성(synthetic) 6건으로 구성됩니다. 아카이브 용량만 공개되고 장수가 명시되지 않은 세트는 장수 합계에서 0으로 두었으므로 아래 합계는 보수적 하한입니다.

### 등급별 합계

| 등급 | 전체 세트 수 | 전체 확인 장수 | 검사 전용(inspection) 장수 | 비고 |
| --- | ---: | ---: | ---: | --- |
| A | 51 | 1,878,489 | 1,383,663 | 인접 480,995장, 합성 13,831장 포함 |
| B | 5 | 16,677 | 6,677 | CC BY-SA 4.0 / GPL-3.0 (법률 검토 필요) |
| C | 41 | 5,248,967 | 4,587,090 | KAMP 322만, Sewer-ML 130만, 인접 60.5만 포함 |
| D | 24 | 195,007 | 194,046 | ZJU-Leaper 9.9만, MixedWM38 3.8만, RIAWELC 2.4만 등 |
| **합계** | **121** | **7,339,140** | **6,171,476** | 중복·재업로드 픽셀 제외 |

### 도메인별 합계 (상위 도메인 중심, 전체 26개 도메인)

| 도메인 | 세트 수 | 확인 장수 | 도메인 | 세트 수 | 확인 장수 |
| --- | ---: | ---: | --- | ---: | ---: |
| 반도체·웨이퍼(semiconductor) | 9 | 2,252,815 | 강철·금속·주조(steel-metal) | 11 | 25,496 |
| 배관·하수관(pipeline-sewer) | 2 | 1,310,201 | 교량·콘크리트(bridge-concrete) | 3 | 15,274 |
| 적층제조(additive-manufacturing) | 7 | 1,227,789 | 목재·도장(wood) | 1 | 13,400 |
| 일반 재질·제품[인접](general-materials) | 9 | 888,047 | 풍력 블레이드(wind-turbine) | 4 | 11,908 |
| 자동차 부품·도장(automotive) | 7 | 801,805 | 디스플레이·유리(display-glass) | 5 | 10,704 |
| PCB·납땜(pcb) | 8 | 223,293 | 철도·대차(rail) | 3 | 9,101 |
| 현미경·금속조직[인접](microscopy) | 4 | 132,286 | 송전선·애자(power-line) | 6 | 7,548 |
| 산업 3D 부품[인접·합성](industrial-3d) | 5 | 119,331 | 항공기 외피(aerospace) | 1 | 6,000 |
| 직물·복합재(textile-composite) | 6 | 106,385 | 세라믹(ceramics) | 1 | 2,900 |
| 배터리·전극(battery) | 3 | 61,670 | 사출성형(injection-molding) | 3 | 2,000 |
| 포장·병·용기(packaging-bottle) | 7 | 45,401 | 선체 수중검사(maritime-hull) | 1 | 1,893 |
| 용접·방사선·CT(welding) | 7 | 37,455 | 가공·공구·베어링(machining-tool) | 3 | 859 |
| 태양광 열화상(solar) | 3 | 25,579 | 식품 라인(food) | 2 | 미기재(2.3 GB+) |

## 2. 실제 생산·현장 영상 수 기준 상위 20개 신규 데이터셋

합성 및 인접 자료를 제외하고 실제 생산라인(`real-production`) 또는 현장(`field`)에서 촬영된 검사 영상 기준 상위 20건입니다.

| 순위 | 데이터셋 | 등급 | 확인 장수 | 도메인 | 획득 경로 |
| ---: | --- | --- | ---: | --- | --- |
| 1 | KAMP 실증 #21: ACF필름 이미지 제조AI데이터셋 | C | 2,200,000 | 반도체·전자필름 | 한국 기관 문의 |
| 2 | Sewer-ML (Aalborg Univ., CVPR 2021) | C | 1,300,201 | 하수관로 | 신청 양식 |
| 3 | CAXTON (Univ. Cambridge, Apollo) | A | 1,200,000 | 3D 프린팅(FDM) | 직접 다운로드 |
| 4 | KAMP 지역 #119: 대구 워터씰 비전검사 | C | 780,000 | 자동차·고무부품 | 대구 제조AI센터 문의 |
| 5 | KAMP 실증 #12: PCB/롤투롤 코팅 공정 기포 | C | 200,000 | PCB·코팅 | 한국 기관 문의 |
| 6 | ZJU-Leaper (Zhejiang Univ.) | D | 98,777 | 직물 | 직접 다운로드 |
| 7 | EV Battery Weld Aesthetical Defects (OPENZDM) | A | 61,670 | 배터리 용접 | 직접 다운로드 |
| 8 | RIAWELC (Radiographic Weld Defects) | D | 24,407 | 용접 방사선 | 직접 다운로드 |
| 9 | InfraredSolarModules (Raptor Maps) | A | 20,000 | 태양광 열화상 | 직접 다운로드 |
| 10 | KAMP 지역 #21: 충북 식품 용기 검사 | C | 13,409 | 포장·용기 | 충북 제조AI센터 문의 |
| 11 | Water-Based Coated Wood Products (Zenodo) | A | 13,400 | 도장 목재 | 직접 다운로드 |
| 12 | DsPCBSD+ (Scientific Data / Figshare) | A | 10,259 | PCB AOI | 직접 다운로드 |
| 13 | Tianchi Aluminium Profile (APDDD) | C | 10,000 | 알루미늄 압출 | Tianchi 계정 |
| 14 | SubPipe (REMARO, Zenodo) | A | 10,000+ | 해저 배관 | 직접 다운로드 |
| 15 | dacl10k (WACV 2024) | C | 9,920 | 교량 다중결함 | 계정/신청 |
| 16 | FICS-PCB / FPIC-Component (Univ. Florida) | C | 9,912 | PCB | 신청 양식 |
| 17 | WTBs2025 (Figshare, CC0) | A | 7,544 | 풍력 블레이드 | 직접 다운로드 |
| 18 | KAMP 실증 #25: 용접 전극 이미지 | C | 7,100 | 용접 전극 | 한국 기관 문의 |
| 19 | Aircraft Dent Detection (DLR, Zenodo, MIT) | A | 6,000 | 항공기 외피 | 직접 다운로드 |
| 20 | KAMP 지역 #99: 울산 자동차 유리 면취 파단면 | C | 6,000 | 유리·디스플레이 | 울산 제조AI센터 문의 |

## 3. 로그인 없이 바로 받을 수 있는 세트

신규 121건 중 **A등급이면서 별도 로그인이나 승인 양식 없이 즉시 내려받을 수 있는 세트는 48건(확인 장수 1,877,339장)**입니다. 기존 코퍼스의 A등급(약 17만 장, 콘크리트 균열 비중 높음) 대비 규모와 도메인 다양성이 크게 확장됩니다.

- **대규모 실제 생산·현장 검사(A, 무로그인)**: CAXTON(120만 장, 3D 프린팅, CC BY 4.0), OPENZDM EV 배터리 용접(61,670장, 1.15 GB, CC BY 4.0), NIST AMMT/LPBF 분말베드·열화상(2만 장 이상, 퍼블릭 도메인), Raptor Maps InfraredSolarModules(20,000장, MIT), 수성 도장 목재 결함(13,400장, 2.76 GB, CC BY 4.0), DsPCBSD+(10,259장·20,276 박스, 0.13 GB, CC BY 4.0 — Figshare 페이지 라이선스 최종 확인 권장), SubPipe(1만 프레임 이상, 39.04 GB, CC BY 4.0), WTBs2025 풍력 블레이드(7,544장, CC0), DLR 항공기 정반사 덴트(6,000장, 9.58 GB, MIT), Aalto LPBF 분말베드·OT(5,312장, 1.61 GB, CC BY 4.0), Carinthia-S 반도체 웨이퍼 SEM 마스크(4,500장, CC BY 4.0), CR7-DET 냉연강판(4,140장, CC BY 4.0), 고해상도 풍력 도장 결함(3,775장, 15.20 GB, CC BY 4.0), SegWeldCT 용접 3D CT(30 볼륨·46.65 GB, CC BY 4.0), CeraMIRScan 세라믹 OCT(29 볼륨·10.70 GB, CC BY 4.0), SSGD 스마트폰 커버글라스(2,504장, Apache-2.0 보고), MPI-PCB(1,742장, 16.84 GB, CC BY 4.0), TTPLA 송전선 4K(1,100장, Apache-2.0), Zenodo 항공 전력 인프라(12.12 GB, CC BY 4.0).
- **대규모 인접·합성 사전학습(A, 무로그인)**: Amazon Berkeley Objects(ABO, 398,212장, 150 GB+, CC BY 4.0), T-LESS 산업 무텍스처 부품(49,000장, CC BY 4.0), NFFA-EUROPE SEM(21,283장, 11 GB, CC BY 4.0), ambientCG·Poly Haven PBR 텍스처(12,500+ 맵, CC0), ICMarkingSynthetic IC 마킹 결함(6,000장, 1.30 GB, CC BY 4.0), MAD-Sim/PAD 다자세 결함(5,231장, MIT), Anomaly-ShapeNet 3D(1,600 모델, CC BY 4.0).
- **Mendeley 무로그인/직링크 후보(A)**: PCB-Defect v2(`vdj74sngvn/2`, OBB, CC BY 4.0), MIXED PCB(`fj4krvmrr5/4`, CC BY 4.0 — 외부 원본 중복 점검 필요), 세라믹 기판(반도체 패키징), 샴푸 용기 표면 결함, SMAW 용접 표면 결함(448장).

## 4. 한국 계정·본인인증·기관 문의가 필요한 세트

기존 한국어 조사가 AI Hub(83건)에만 집중하면서 **중소벤처기업부·KAIST·지역 제조AI센터가 운영하는 KAMP(인공지능 중소벤처 제조 플랫폼, `kamp-ai.kr`)**가 완전히 누락됐습니다. 2026-12-04 기준 KAMP의 무료(49건)·실증(99건)·지역(126건) 목록을 전수 스캔해 **실제 국내 공장 비전·이미지 검사 데이터셋 17건(확인 장수 3,226,818장)**을 확인했습니다.

- **KAMP 무료(`/aidataList`, 회원 로그인 후 다운로드)**: #12 식품 포장 X-ray 이물질 검출(BMP, YOLOv3 가이드 포함), #25 크로메이트 표면처리 품질 이상탐지(JPG+센서). 페이지상 `콘텐츠 변경허용`으로 표기되나 해외 공개 가중치 재배포를 명시 허용하는 오픈 라이선스(CC BY 등)가 아니므로 전 세계 공개 가중치 기준 C등급으로 분류합니다.
- **KAMP 실증(`/proveDataList`, 2025년 등록, 기관 문의·신청)**: #21 ACF필름 코팅 이미지(220만 건, 29.5 GB), #12 PCB/롤투롤 코팅 기포 이미지(20만 건, 1 TB), #25 용접 전극 이미지(7,100건, 35 GB), #2 자동차 시트 레일 제품(4,805장+라벨, 1.5 GB), #3 의류 검단기 직물(4,208장, 2.0 GB), #4 시지트로닉스 Wafer Test(300장, PNG).
- **KAMP 지역(`/regionDataList`, 2026년 9~10월 등록, 지역 제조AI센터 별도 문의)**: #119 대구 워터씰 사상공정 비전검사(약 78만 건, 158 GB, 대구 제조AI센터), #21 충북 식품 용기(13,409건, 58.5 GB, 충북 제조AI센터), #99 울산 자동차 강화유리 면취 파단면(6,000장, 8MP, 14 GB, 울산테크노파크), #18 충북 파우치 검사(2,992건, BMP, 15.4 GB), #131 경기 차량용 LED(2,000건), #134 경기 사출성형(2,000건), #128 경기 엔진부품 오조립(2,000건), #125 경기 초음파 융착면(1,000건), #101/#102 울산 주조 정상·결함(1,004건).
- **공공데이터포털(`data.go.kr`)**: 시설물(교량) 손상, 하수관로 결함 등 상당수가 AI Hub·지자체 연계 자료로 기존 AI Hub 목록과 도메인이 겹치며, 제조 공장 부품 전용 고해상도 비전 세트는 KAMP 쪽이 훨씬 풍부합니다.

국내에 소재한 소유자는 KAMP 회원 가입 및 각 지역 제조AI센터(대구·울산·충북·경기) 문의를 통해 국내 전용 상업 모델 학습 및 평가용으로 실공정 비전 데이터를 확보할 수 있습니다. 단, 공개 오픈소스 가중치에 포함하려면 서면 이용허락 확인이 선행돼야 합니다.

## 5. 인접(Adjacent) 대규모 사전학습 세트 및 합성(Synthetic) 세트

- **인접(Adjacent) 15건 (1,096,833장)**: 기존 A등급 검사 코퍼스가 콘크리트 균열에 편중된 한계를 보완할 상업 허용(A) 사전학습 자원으로 **Amazon Berkeley Objects(398,212장, CC BY 4.0)**, **T-LESS 산업 부품(49,000장, CC BY 4.0)**, **NFFA-EUROPE SEM(21,283장, CC BY 4.0)**, **ambientCG·Poly Haven PBR 텍스처(CC0)**를 확인했습니다. NASA **MicroNet**은 11만 장 이상 현미경으로 학습된 MIT 사전학습 가중치를 바로 쓸 수 있으나 원본 이미지 묶음은 공개 재배포되지 않습니다. MINC(43.6만 장), OpenSurfaces, DTD, KTH-TIPS2-b, Kylberg, MetalDAM은 모두 비상업·원저작권 제약(C)입니다. Intrinsic **IPD**는 HF 카드가 CC BY 4.0이나 BOP 사이트가 CC BY-SA 4.0을 병기하므로 B로 분류했습니다.
- **합성(Synthetic) 6건 (70,831장)**: 상업 허용(A) 합성 세트로 **ICMarkingSynthetic(6,000장, CC BY 4.0)**, **MAD-Sim/PAD(5,231장, MIT)**, **Anomaly-ShapeNet(1,600개 3D 모델, CC BY 4.0)**, **3D 자동차 도어 결함 시뮬레이션(CC BY 4.0 보고)**을 확인했습니다. MVTec ITODD(5.3만 장)와 DTD-Synthetic은 원출처 제약으로 C입니다.

## 6. 소유자 우선 확보·신청 순위

공개 상업 가중치(A등급 무로그인 우선)와 국내 보유자 특권(KAMP)을 함께 고려한 실행 순위입니다.

1. **OPENZDM EV Battery Welds (Zenodo 14025630, A, 61,670장, 1.15 GB)**: 실제 전기차 배터리 용접 라인, CC BY 4.0, 용량 대비 장수 효율 최고.
2. **DsPCBSD+ (Figshare 24970329, A, 10,259장·20,276 박스, 0.13 GB)**: 실제 AOI PCB 결함 9종, 기존 PCB-IND(4,789장)의 2배 이상 규모. Figshare 웹페이지 라이선스 문구 최종 캡처 후 수집.
3. **Water-Based Coated Wood Products (Zenodo 15679291, A, 13,400장, 2.76 GB)**: 실제 도장 라인 4종 미세 결함, 기존 제재목(수백 GB)보다 훨씬 가볍고 도장면 결함 보강.
4. **CR7-DET (Zenodo 14263276, A, 4,140장, 0.05 GB) & Aalto LPBF (Zenodo 14996806, A, 5,312장, 1.61 GB)**: 기존 D등급이던 강판(NEU/GC10)의 A등급 대안과 금속 적층 분말베드·OT 박스 데이터.
5. **Carinthia-S (Zenodo 16895427, A, 4,500+ 마스크, 0.14 GB) & MPI-PCB (Zenodo 8213098, A, 1,742장, 16.84 GB)**: 반도체 웨이퍼 SEM 분할과 고해상도 조립 PCB 이상 탐지 공백 해소.
6. **Aircraft Dent Detection (Zenodo 17900121, A, 6,000장, 9.58 GB, MIT) & WTBs2025 (Figshare 28876406, A, 7,544장, 0.48 GB, CC0)**: 광택 금속 정반사 미세 요철과 CC0 풍력 블레이드 표면 결함.
7. **CAXTON (Cambridge Apollo, A, 120만 장) & InfraredSolarModules (GitHub, A, 20,000장, MIT)**: 적층제조 인라인 대규모 사전학습 및 열화상 태양광 즉시 확보.
8. **인접 사전학습 3종 (ABO 39.8만 + T-LESS 4.9만 + NFFA-EUROPE SEM 2.1만, 모두 A)**: 제품·무텍스처 금속부품·SEM 미세조직 표현 강화.
9. **SegWeldCT (Zenodo 23591479, A, 46.65 GB) & SubPipe (Zenodo 12666132, A, 39.04 GB)**: 용접 3D CT 슬라이스 및 배관 분할 등 비광학·특수 검사 도메인 확장.
10. **KAMP 국내 기관 문의 일괄 신청 (C, 국내 학습용)**: 대구 제조AI센터(#119 워터씰 78만 장), KAMP 실증(#21 ACF필름 220만 장, #12 PCB 코팅 20만 장, #2 레일 4,805장), 울산 제조AI센터(#99 유리 파단면 6,000장) 순으로 이용 범위(국내 상용 모델 배포 가능 여부) 확인과 함께 신청.

## 7. 기존 문서 3종에 대한 정정 및 보완 사항

1. **BSData 원문 라이선스 1차 확인** (`open-industrial-datasets.md` L66·L117, CSV 90행): 기존 조사는 `datasetninja.com/bsdata`에 의존해 `stated-secondary`로 두었으나, 공식 GitHub 저장소(`https://github.com/2Obe/BSData`)에서 SPDX `CC-BY-SA-4.0`을 직접 확인했습니다. 등급 **B** 유지, 신뢰도 `verified-primary`로 상향합니다.
2. **CSDD 원문 라이선스 1차 확인** (`open-industrial-datasets.md` L117, CSV 80행): 기존 조사는 2차 서술에 머물렀으나, 공식 저장소(`https://github.com/Kerio99/CSDD`) README에서 `CC BY-NC-SA 4.0` 및 상업 이용 금지 문구를 직접 확인했습니다. 등급 **C** 확정, `verified-primary`로 상향합니다.
3. **ITDD 저장소 라이선스 확인** (`open-industrial-datasets.csv` 79행 vs `corpus-collection.md` L160): CSV는 D를 유지했으나 공식 저장소(`https://github.com/cqylunlun/CRAS`)에 GitHub SPDX `MIT` LICENSE 파일이 존재함을 확인했습니다. Google Drive 아카이브 내 이미지 적용 범위만 확인되면 WFDD와 동일하게 **A 후보**로 상향 가능합니다.
4. **SWRD 원문 저장소 확인** (`open-industrial-datasets.csv` 91행): `https://github.com/bit628/RapidX-Annotator`는 GitHub 라이선스가 `NOASSERTION`이며 README가 `research source snapshot`으로만 기술하고 `SWXD_Data.zip`에 대한 CC BY 부여 문구가 없습니다. 프리프린트 표기와 무관하게 **D 유지**가 타당합니다.
5. **Real-IAD Variety HF 메타데이터 확인** (`open-industrial-datasets.csv` 9행): Hugging Face API 조회 결과 `gated=auto`, `license=None`으로 여전히 명시적 라이선스 태그가 없음을 1차 확인했습니다.
6. **한국 제조 데이터 포털 KAMP 누락 보완** (`aihub-manufacturing-datasets.md`): 기존 한국어 조사는 AI Hub만 다뤘으나, KAMP(`kamp-ai.kr`)에 322만 장 이상의 국내 실공정 비전 데이터가 별도 존재함을 확인해 본 문서 4절과 CSV에 보완했습니다.
7. **재업로드·파생 세트 라이선스 함정 주의**: Zenodo의 **SegCODEBRIM**(MIT 표기)은 비상업 `other-nc`인 **CODEBRIM** 이미지를 재사용하므로 **C**이며, **RIAWELC-RG**(CC BY 4.0 표기)는 무라이선스 원본 **RIAWELC**의 재분할이므로 **D**입니다. **MPID**(Zenodo CC BY 4.0)와 **Zenodo 14644158**(태양광 5개 출처 통합) 역시 원출처 권리 검증 전에는 **D**로 보류해야 합니다. **Roboflow Universe**의 산업 프로젝트(용접·병·LCD 등)도 원촬영자 권리와 증강 중복이 검증되지 않아 전부 **D**로 분류했습니다.
