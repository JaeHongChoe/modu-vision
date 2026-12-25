# 이름표 형식 감사 (2026-12-19)

다른 도구에서 만든 이름표를 가져올 때, 경고 없이 분류나 위치가 바뀌면 다음 모델이 그 잘못을 배운다. 가져오기와 내보내기 경로를 읽고, 합성 사진으로 확인했다. LF-1, LF-2, LF-3은 그 뒤에 고쳤다.

## 판정

**가져오기 전에 미리보기가 대부분의 손상을 말한다. 조용히 합쳐지던 분류 이름은 이제 철자마다 보여주고, 사람이 정하기 전에는 가져오지 않는다.**

앞뒤 공백, 대소문자, 유니코드 정규화(NFC와 NFD), 전각·반각만 다른 이름은 미리보기의 충돌로 철자마다 나온다. 각 철자를 기존 이름표, 새 이름표 또는 건너뛰기로 정해야 적용된다. 똑같은 이름은 지금처럼 한 이름표다. 위치 불일치, 회전된 사진, 짝이 없는 파일, 빈 박스는 거절하거나 미리보기에 나온다. Label Studio JSON과 CVAT XML은 어느 형식을 골라도 한 문장으로 거절하고 사진으로 저장하지 않는다.

## 시험 본문

LF-1과 LF-2의 시험 본문은 조정자의 결정으로 바꿨다. 처음 본문은 같게 보이는 두 철자를 경고 없이 따로 저장하는 쪽을 기대했다. 그렇게 두면 화면에 같게 보이는 이름표가 둘 생기고, 예를 들어 하나는 양품 이름표로, 같게 보이는 다른 하나는 불량 이름표로 쓰일 수 있다. 그래서 두 본문은 이제 철자별 개수(`sourceLabelsPerClass`), 철자마다 짝을 적은 충돌(`classCollisions`), 매핑 없는 적용의 거절, 매핑대로 한 이름표로 합친 적용과 두 이름표로 남긴 적용을 확인한다. LF-3의 본문은 바꾸지 않고 xfail 표시만 뺐다. CVAT 시험의 본문도 그대로다.

## 경로

| 경로 | 하는 일 |
|---|---|
| `POST /api/v2/projects/{id}/label-imports` | 올린 묶음의 미리보기와 적용. `backend/api/v2/label_exchange.py` |
| `POST /api/v2/projects/{id}/label-imports/folder` | 등록한 서버 폴더에서 같은 검사 |
| `POST /api/v2/projects/{id}/label-imports/apply` | 미리보기 번호로 적용 |
| `GET /api/v2/projects/{id}/label-exports/{format}` | 이름표만 담은 zip. `backend/api/v2/label_export.py` |
| `POST /api/v2/projects/{id}/imports` | 사진 가져오기. 분류는 폴더 이름. 박스 형식은 읽지 않는다 |
| `web/src/screens/data/LabelExchange.tsx` | 미리보기, 분류 매핑, 적용, 내보내기 |

지원하는 가져오기 형식은 `coco`, `yolo`, `voc`, `folders`, `labelme`, `dota`, `yolo_obb`다. 화면은 검출에 일곱, 분할에 넷, 분류에 넷을 보여 준다. 내보내기는 `coco`, `yolo`, `yolo_obb`, `dota`, `labelme`다. VOC와 폴더 형식은 내보내지 않는다. 이상 탐지는 이 경로를 거절한다.

## 제조 현장에서 오는 형식

| 형식 | 제품 | 쓰는 정도 |
|---|---|---|
| 폴더당 분류 | 지원. 분류의 기본 | 분류 자료에서 가장 흔하다 |
| YOLO 텍스트 (검출, 분할 다각형) | 지원 | 현장 검출에서 가장 흔하다. 실시간 모델이 이 형식을 받는다 |
| COCO JSON (박스, 다각형, RLE) | 지원 | 연구와 정밀 분할에서 흔하다. 도구의 내보내기 대상으로 자주 고른다 |
| Pascal VOC XML | 가져오기만 | 예전 도구와 LabelImg 계열에 남는다. 새 작업에서는 YOLO보다 적다 |
| LabelMe JSON | 지원 | 다각형을 직접 그리는 작은 작업에서 쓴다 |
| DOTA, YOLO OBB | 지원 | 회전 박스가 필요한 부품에서 쓴다. 일반 검출보다는 적다 |
| CVAT XML | 미지원 | 팀 주석 도구의 자체 형식. 보통 COCO나 YOLO로 내보낸 뒤 가져온다 |
| Label Studio JSON | 미지원 | 범용 주석 도구의 자체 형식. 마찬가지로 COCO나 YOLO로 내보내는 경우가 많다 |
| CSV 분류 | 미지원 | 표로 파일 이름과 분류를 주는 검사 기록. 폴더 분류보다 적다 |

CVAT와 Label Studio는 자체 형식보다 COCO·YOLO 내보내기로 넘어오는 일이 많다. CSV 분류는 이 제품의 사진 정보 CSV와 다르다. 그 CSV는 태그·LOT·카메라이고 분류를 바꾸지 않는다.

## 발견

재현은 `backend/tests/test_label_format_audit_2026_12_19.py`에 있다. 처음에는 strict xfail이었고, 고친 뒤 표시를 뺐다.

| id | 심각도 | 위치 | 현상 | 재현 |
|---|---|---|---|---|
| LF-1 | major | `backend/api/v2/label_exchange.py:357-370`, `:708` | YOLO `names`의 `긁힘`과 `긁힘 `이 미리보기 전에 한 분류로 합쳐진다. `sourceLabelsPerClass`는 `긁힘` 2건이고 `classCollisions`는 비어 있다. 적용하면 두 사진의 박스가 모두 `긁힘`이다. 앞뒤 공백을 뺀 뒤 비교하므로, 파일에 적힌 두 철자가 한 분류가 된다. | `test_class_names_that_differ_only_by_spaces_stay_distinct` |
| LF-2 | major | `backend/api/v2/label_exchange.py:708-719` | `classes.txt`의 `Scratch`와 `scratch`가 미리보기 전에 한 분류로 합쳐진다. `classCollisions`는 비어 있다. | `test_class_names_that_differ_only_by_case_stay_distinct` |
| LF-3 | minor | `backend/api/v2/label_exchange.py:290-294` | Label Studio JSON은 COCO 키가 없어 이름표 없음으로 남고, 파일은 `unmatchedFiles`에 올라간다. 좌표는 저장되지 않는다. 화면은 짝 없는 파일을 보여 주므로 조용한 위치 오류는 아니다. 형식을 고르면 거절하는 편이 낫다. | `test_label_studio_json_is_not_stored_as_an_unlabeled_photo` |

## 확인하고 문제가 없던 것

- COCO 박스, YOLO 박스, VOC, LabelMe 사각형은 미리보기가 200이고 분류 수가 맞다.
- COCO RLE(`iscrowd` 1)는 분할 미리보기에서 분류 1건으로 읽힌다. 군중 표시를 따로 거절하지는 않는다.
- 이름표의 가로·세로가 사진과 다르면 COCO는 422로 거절한다. VOC도 크기가 있으면 거절한다.
- 사진 밖 YOLO 박스는 미리보기의 `boxesOutsideImage`와 `boxesDropped`에 나오고, 저장할 분류 수는 0이다.
- 이름표가 없는 사진은 `emptyLabels`에 나온다. 짝이 없는 이름표 파일은 `unmatchedFiles`로 가는 경로가 있다.
- 폴더가 다른 같은 파일 이름은 이름만으로 짝을 짓지 않는다. 그 경우 두 사진 모두 이름표 없음으로 미리보기에 남는다.
- EXIF 방향 6인 JPEG는 이름표 가져오기에서 422다. 폴더 분류 가져오기는 회전 뒤 크기로 저장한다. 가로 80, 세로 40이 가로 40, 세로 80으로 바뀌고 분류는 폴더 이름이다. 이름표 좌표를 그 사진에 붙이는 경로는 거절하므로, 화면 기준 좌표가 저장 화소에 조용히 붙지는 않는다.
- 내보내기 zip에는 사진 파일이 없다. `photos.json`의 원래 이름과 이름표 파일만 있다. 그래서 내보낸 묶음만으로 다시 가져오면 사진이 없어 왕복이 되지 않는다. 이름표 줄 자체는 넣은 YOLO 박스와 같은 `0 0.5 0.5 0.25 0.25`였다.
- 한글 분류 이름은 미리보기와 저장에 그대로 남는다.

## 조치

LF-1, LF-2, LF-3을 고쳤다 (`backend/api/v2/label_exchange.py`의 `plan()`, `refuse_foreign()`, `unmapped_lookalikes()`).

- 파일에 적힌 철자는 앞뒤 공백을 지우기 전에 센다. 같게 보이는지는 NFKC로 정규화하고 앞뒤 공백을 지우고 대소문자를 접은 값으로만 판단한다. 저장하고 보여 주는 이름은 그대로다.
- 같은 묶음에 같게 보이는 철자가 둘 이상 있으면, 매핑하지 않은 철자마다 `classCollisions`에 짝을 적는다. 프로젝트에 있는 이름과 같게 보이면 그 이름이 짝이다. 프로젝트 이름과 똑같은 철자는 충돌이 아니고 그 이름표에 들어간다.
- 매핑한 철자는 새 이름으로 센다. 그래서 `긁힘 `을 `긁힘`으로 정하면 둘이 한 이름표가 되고, `표면 긁힘`으로 정하면 두 이름표로 남는다. 매핑하지 않은 철자가 남으면 적용은 422 `label_spellings`로 거절하고 남은 철자와 개수를 적는다.
- Label Studio JSON(내보내기와 JSON-MIN)과 CVAT XML은 고른 형식과 관계없이 미리보기에서 422 `invalid_labels`, `details.reason` `unsupported_format`으로 거절한다. 문장은 "이 형식은 지원하지 않습니다. 해당 도구에서 COCO 또는 YOLO로 내보낸 뒤 그 파일을 가져오십시오."다.
- 화면(`web/src/screens/data/LabelExchange.tsx`)은 이름표 정리 표에서 빈칸을 가운데점(·)으로 보이고, 같게 보이는 철자를 철자와 개수로 한 줄씩 알린다. 그 철자의 새 이름 칸은 비어 있고, 새 이름을 입력하거나 건너뛰기를 고른 뒤 다시 미리보기를 해야 가져오기 단추가 켜진다.

## 실행

개발 서버의 이 작업 사본에서 실행했다. 전체 묶음과 별도 GPU 서버는 쓰지 않았다.

| 묶음 | 기준 | 결과 |
|---|---|---|
| 이 감사 파일 + 이름표 교환 시험 4개 파일 (`test_api_v2_label_exchange.py`, `test_mask_exchange.py`, `test_v2_label_import_duplicates.py`, `test_v2_label_import_matching.py`) | ca763a9e1 | 84 passed (이 감사 파일만 40 passed) |
| 이름표 가져오기를 부르는 나머지 백엔드 시험 7개 파일 (검출, 분할, 오리엔티드, 모델 종류 등) | ca09f6737 | 180 passed, 2 skipped |
| `web` typecheck, eslint, prettier --check | ca09f6737 | 오류 없음 |
| `web` 단위 시험 (vitest) | ca09f6737 | 195 files, 1932 passed |
| `web/e2e/exchange.spec.ts` 가짜 어댑터 브라우저 시험 | ca09f6737 | 5 passed |

ca09f6737과 ca763a9e1 사이에는 건너뛴 중복 사진의 이름표 이름도 검사하는 백엔드 변경 한 건만 있다. 각 실행 전 1분 부하가 40 이하가 될 때까지 기다렸다.

## 확인하지 않은 것

- 한 파일 50 MiB와 이름표 합계 256 MiB의 실제 메모리. 한도를 낮춘 상태에서 거절만 확인했다.
- 등록 폴더 가져오기. 올린 파일과 같은 `load_rows`를 쓴다.
- NFC와 NFD 철자는 화면에서 같은 글자로 보인다. 화면은 같게 보인다고 알리지만 어느 쪽이 분해형인지는 표시하지 않는다.
- 내보낸 묶음만으로 다시 가져오기. zip에 사진이 없어 합성 사진을 다시 붙인 뒤 이름표만 비교했다.
