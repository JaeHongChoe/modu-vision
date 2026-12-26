# 서버 관리와 검사 사본의 보관 기한을 합친 결과

기준은 `48be0f4dd`, 합친 쪽은 `07868ecbd`입니다. `020ba2690`이 두 부모를 둔 병합입니다. 이름표 작업과 Windows 접속이 들어 있는 기준에서 시작했습니다. 이후 `c09a82b9a`에서 라인이 가동 중일 때의 출력 잠금과 수량 확인을 보완했습니다. 이어서 `7ff1d6071`에서 판정이 이어져도 점검이 끝나도록 고치고, `98c3846dc`에서 기록이 없어 보이는 사본을 두 번 확인하도록 했습니다. 사본을 지울 근거는 서버가 그 파일을 쓰면서 남긴 기록 하나입니다. 판정 기록이나 사진과 같은 내용이라는 사실만으로 근거를 새로 만들지 않습니다.

코드는 `8a78cf1e8`에서 업그레이드의 버전 파일, `3a6cae83c`에서 백업 목록과 복원 확인, `0f816d4b2`와 `acbd86d6e`에서 사본 이동과 삭제 순서를 맞췄습니다. `efaf9e338`에서 관리자 안내와 브라우저 검증을 정리했고 `0785b1a90`, `207be5d62`, `3533e52ac`, `c74acf60d`에서 시험 준비를 맞췄습니다.

## 충돌 24개

| 파일 | 합친 방법 |
|---|---|
| `backend/api/v2/__init__.py`, `access.py` | 기존 주소·인증서와 새 서버 관리·사본 보고 경로를 함께 등록하고 관리자 권한을 유지했습니다. |
| `backend/main.py`, `server_setup.py` | 라인 원본 관리와 사본 점검을 모두 시작하고 서버 관리 작업을 복구합니다. 복원 결과에는 기존 영수증과 접근 확인, 제외한 파일과 저장소 비교 결과를 함께 보입니다. |
| `inspection_folders.py` | 출력 폴더의 표식과 관리자 재확인을 유지했습니다. 등록을 확정하는 트랜잭션에서 기존 입력과 새 출력, 기존 출력과 새 입력을 모두 대조합니다. |
| `inspection_retention.py` | 관리 쪽의 기록별 점검을 살렸습니다. 뒤에서 같은 출력 폴더의 이동 및 등록 해제와 맞물리는 부분을 추가했습니다. |
| `inspection.py` 8곳 | 판정 재확인과 공개 사이에 잠금을 풀지 않습니다. 쓰기를 시작한 시각과 실제로 쓴 바이트의 요약값, 크기, 수정 시각, 파일 번호를 보관합니다. 실시간 검사와 판정별 복사 모두 영수증을 쓴 다음 사본 기록을 씁니다. |
| `live_copies.py` 5곳 | 기준의 판정별 양방향 이동, 취소, 뒤늦은 완료와 재시도를 살렸습니다. 예전 한 방향 이동의 결과 대신 아래 표의 실제 이름 변경마다 기록을 연결했습니다. |
| `backend/team_restore.py` 10곳 | 개인 키 판별을 공통 함수로 통일했습니다. 제품이 만든 자료 목록, 복사 중 바뀐 파일의 재시도, 실제 보관한 바이트의 요약값과 모델 목록을 함께 씁니다. 기록 저장소는 같은 파일을 가리키는 다른 이름이 있어도 일반 파일로 넣습니다. 읽을 수 있는 형식, 제품 버전, 여유 공간, 따로 둔 데이터 대조와 라인 사진·이어받은 합격·접근 권한 처리, 복원 영수증과 거절한 폴더 이름을 보존했습니다. |
| `deploy/install-service` 2곳 | 접속 주소·인증서 설정과 서비스 환경 파일 위치, 예약 서비스 및 타이머를 함께 둡니다. |
| `web/src/messages.adminSetup.ts`, `StoragePanel.tsx`, `BackupCard.tsx` | 저장 공간, 보관 기한, 백업 예약과 점검에 기존 복원 경고와 제외한 항목을 함께 표시합니다. |
| `docs/manual/administrator.md` 4곳 | 첫 쪽에 Windows 접속 안내를 연결했습니다. 먼저 내린 판정을 볼 수 있는 범위, 라인 판정, 설정을 읽지 못할 때의 처리에는 기준 쪽 설명을 두고 서버 관리 절은 합친 쪽에서 가져왔습니다. 재전송의 현재 판정과 어긋나는 이전 409 안내 두 줄은 뺐습니다. |
| `line-connection.md` 4곳, `commissioning.md`, `auto-pass.md`, `limits.md`, `references.md` | 현재의 라인 응답, 재전송, 판정 제한을 기준으로 장비 연결과 재설치, 시운전, 근거 문서를 보충했습니다. 판정별 폴더를 장비의 합격 신호로 쓰지 않도록 했습니다. |
| `web/src/screens/help/manual.ts`, `manual.test.ts` | 라인 원본과 사본 보관 기한을 모두 남기고 설명서 첫 쪽과 항목 번호를 맞췄습니다. 전체 19쪽 중 관리자 안내는 8번째이며 저장 공간과 보관은 그 안의 7절입니다. Windows 접속 안내는 19번째입니다. |
| `src/renderer/services/generated/apiTypes.ts`, `web/src/api/generated.ts`, `docs/rebuild/assistant-coverage.md` | 개발 서버에서 병합한 소스로 `scripts/generate_api_types.py`, `scripts/generate_web_api_types.py`, `scripts/generate_assistant_coverage.py`를 실행해 나온 파일을 가져왔습니다. 처음에 기본 파이썬 명령이 없어 개발 환경의 인터프리터로 다시 실행했습니다. |

### 여러 곳에서 겹친 변경

- `team_restore.py` ① 등록 폴더 확인과 서비스 환경·접근 권한 모듈을 모두 불러옵니다. ② 모델 쓰기 도중 생기는 파일과 기록 저장소의 구분을 같이 둡니다. ③ 제외 수를 세는 객체와 실제 복사한 내용을 모으는 객체를 함께 만듭니다. ④ 폴더를 내려갈 때 작성 중인 항목과 제품 목록 밖 항목을 가릅니다. ⑤ 라인 사진의 이름과 실제 내용 비교, 개인 키 확인을 모두 적용합니다. ⑥ 저장소·제외 수·인증서 짝·달라진 사진·복사 내역을 함께 돌려줍니다. ⑦ 압축 파일 전체의 요약값과 실제로 보관한 모델 파일의 요약값을 따로 구합니다. ⑧ 백업 결과에 사라진 사진 경고, 압축 파일 요약값, 제외 수를 함께 남깁니다. ⑨ 복원 영수증에 접근 권한, 최신 판정 시각·시각 미상 수, 저장소·버전 대조, 사라진 사진 경고를 넣습니다. ⑩ 명령 결과에 경고와 제외 안내를 둘 다 출력합니다.
- `inspection.py` ① 사본 기록 모듈을 더했습니다. ② 실시간 출력은 기존 표식 확인을 거쳐 엽니다. ③ 열린 폴더와 기록을 같이 넘깁니다. ④ 숨긴 파일을 준비하고 마지막에 판정을 다시 묻는 기존 흐름에 실제로 쓴 파일 정보를 연결했습니다. ⑤ 판정별 복사 요청의 등록 사용 표시와 표식 확인을 유지했습니다. ⑥ 묶음 복사도 열린 폴더와 기록을 함께 받습니다. ⑦ 준비한 각 파일과 만든 폴더를 기억합니다. ⑧ 계획·판정 재확인·공개·검사와 원장 확정 순서를 지킨 뒤 보관 기록을 씁니다.
- `live_copies.py`의 가져오기와 기록 스레드, 시작 시 복구, 철회와 뒤이은 기록에서는 기존 원장·영수증 처리를 유지했습니다. 예전 `placed` 한 쌍을 원장에 기록한 뒤 읽는 방식으로는 이름을 두 번 바꾸는 경우를 설명할 수 없어 이름을 바꾼 스레드에서 그 순서를 남깁니다.
- 관리자 안내의 실시간 검사 시작, 두 번째 확인 대기, 업데이트 뒤 라인 사진 확인, 재전송은 기준을 따릅니다. 장비 연결 안내의 ONVIF 주소와 재전송 설명도 기준을 따르고, 카메라 시각 확인과 설치 명령 점검은 현재 명령에 맞췄습니다. 시운전 문서에는 응답 제한 시간과 MQTT 시운전 주제 발행 권한도 남겼습니다.

## 파일을 쓰거나 옮기거나 지우는 자리

아래에서 출력 잠금은 열린 출력 폴더의 장치 번호와 파일 번호로 함께 찾는 `copy_records._Changes.lock`입니다. 서비스 한 프로세스 안에서 같은 폴더를 다른 이름으로 연 작업도 이 잠금을 씁니다. 파일 서버나 사람이 따로 하는 변경까지 잠그지는 못합니다.

| 자리 | 남기는 기록과 대상 | 보호 방법 |
|---|---|---|
| `inspection.pending_rows → copy_watch_results → StagedCopy._appear` | 숨긴 임시 파일을 판정 이름으로 공개합니다. 검사 계획과 영수증, `copies` 한 행을 남깁니다. 분류 전용도 사본을 기록합니다. | 프로젝트와 검사·판정 쓰기 잠금, 마지막 표식·합격 조건 확인, 출력 잠금. |
| `inspection.copy_inspection → sorted_copy → live_copies.show` | 숨긴 묶음이 최종 이름을 얻을 때 사진별 한 행과 만든 폴더의 번호를 기록합니다. | 등록 사용 표시, 프로젝트 잠금과 검사·원장 쓰기 예약, 버전과 표식·합격 조건을 마지막에 재확인하고 출력 잠금 아래 공개합니다. |
| `StagedCopy.__exit__`, `call_off`, `discard`, 묶음 복사 정리 | 공개 전 임시 이름을 취소하거나 버립니다. 공개되지 않은 파일의 보관 행은 만들지 않습니다. | 계획과 실제 공개 여부를 구별합니다. 응답이 늦은 공개는 작업 스레드가 끝날 때까지 남깁니다. |
| `copy_verdict.py`, `live_copies._move → _into` | 판정을 읽어 갈 곳을 정하고 실제로 옮긴 각 출발지에서 도착지로 경로를 바꿉니다. 재검으로 우회하거나 이름이 겹치면 실제 이름을 씁니다. 두 이름이 같은 파일인 경우에만 남은 출발 이름을 지웁니다. | 등록 사용 표시, 원래 폴더 대조와 출력 잠금. 합격에 들어갈 때 프로젝트·검사·원장 잠금과 마지막 확인도 거칩니다. |
| `_renamed_out`, `_record_left → _went_out`, `_replaced` | 합격에서 먼저 빼는 일괄 이동, 이후 임시로 붙인 이름을 합치는 이동, 다른 내용이 든 파일의 별도 이름을 순서대로 기록합니다. | `_put_in` 또는 `_move`가 출력 잠금을 잡습니다. 표시와 내용이 다른 파일은 이동해도 원래 증명이 바뀌지 않습니다. |
| `_taken_out` | 출처를 모르는 파일도 합격에서 빼고 발견 내역을 남깁니다. 보관 행이 있을 때만 경로가 바뀝니다. | 등록 사용 표시와 출력 잠금. 새 삭제 근거를 주지 않습니다. |
| `inspection_retention.sweep`, `_remove`, `_put_back`, `_return`, `_remove_empty_folders`, `forget_missing` | 비공개 이름을 먼저 기록하고 그 이름에서 대조합니다. 지웠거나 없어진 행을 정리합니다. 대조가 맞지 않거나 기간에서 빠지면 이름을 돌려줍니다. 직접 만든 빈 폴더만 정리합니다. | 출력 잠금, 입력 경로와 실제 폴더 식별, 링크를 따라가지 않는 열기, 등록·출력·폴더 번호, 소유자·크기·수정 시각·파일 번호·내용 대조, 매 사진 직전 중단 여부 확인. |
| `inspection.py`의 검사 재개·게시와 사진 추가 | 검사 임시 폴더를 검사 번호 아래 게시하고 실패한 추가분을 걷습니다. 검사 DB와 작업 기록을 남깁니다. | 프로젝트 잠금, 검사 직전 재확인과 취소 처리. 이 경로는 서버 내부 검사 원본이므로 출력 사본 행을 만들지 않습니다. |
| `routes.py`의 프로젝트 삭제, `lifecycle.py`의 모델·검사 삭제 | 프로젝트를 삭제용 이름으로 옮겨 지웁니다. 모델과 검사는 별도로 사용 여부와 삭제 상태를 기록한 뒤 자료와 캐시를 정리합니다. | 권한과 실행 중인 작업, 보호된 원본, 프로젝트 경계와 링크 검사. |
| `photo_work.py`, `moves.py`, `store.py`, `import_files.py`, `photo_pages.py` | 사진 가져오기, 제외·되돌리기·영구 삭제, 이름 바꿈과 일괄 이동. 사진 목록, 임시 목록과 `pending-move.json`으로 중간 상태를 식별합니다. | 프로젝트 잠금과 목록 트랜잭션, 이동 중단 시 원래 위치 복구. 등록 입력 폴더 안에서 원본을 지우거나 옮기는 자리는 찾지 못했습니다. |
| `defect_book.py`, `model_manifests.py`, `training_preparation.py`, `routes_dataset_versions.py`, `engine/artifact_retention.py` | 사례 사진, 모델 원본, 학습 준비 파일, 데이터 버전, 보관 산출물을 교체하거나 정리합니다. | 참조와 사용 여부, 버전별 준비 폴더와 교체 전 사본, 산출물 보관 기록과 경로별 잠금을 각 작업에서 씁니다. |
| `line_originals.py` | 보관한 라인 사진을 두 그룹 사이에서 옮기고 보관 대상에서 빠진 원본과 남은 임시 파일을 정리합니다. | 내용별 이름, 라인 원본 색인과 원장 참조, 보관 조건으로 구별합니다. |
| `team_restore.py`, `backup_drill.py` | 백업 임시 파일·영수증, 복원 대상의 경로 변경, 미완료 표식과 점검용 복원 폴더를 처리합니다. | 저장 목록·요약값·제품·용량 대조와 별도 복원 경로, 게시 전 검증. 점검용 폴더와 실제 복원 대상을 구별합니다. |
| `backup_rotation.py`, `backup_schedule.py`, `deploy/backup-scheduled` | 예약 및 업그레이드 전 백업의 보관 수를 적용합니다. 실패 표식, 요청과 이력도 관리합니다. | 해당 종류의 이름과 보관 설정으로 결정합니다. 직접 만든 백업은 순환 대상에서 뺍니다. |
| `deploy/install-service`, `upgrade`, `rollback`, `uninstall` | 환경·서비스 파일을 교체하고 설치 작업 폴더를 정리합니다. 되돌릴 때 데이터는 따로 두며 설치 자료 일부를 복원본에 다시 넣습니다. 제거 시 데이터까지 지우는 선택은 별도입니다. | 임시 이름, 서비스 정지와 작업 잠금, 따로 둔 데이터와 복원본 대조, 명시적 제거 선택. |
| `integrations/gateway/gateway.py`, `collector/collector.py`, `windows/install.ps1` | 장비 쪽 대기 사진을 정해진 수만큼 남기고 수집 임시 파일과 전달 표식을 정리합니다. 재설치 시 기존 설정과 키를 보존합니다. | 대기 폴더와 이름, 보관 수, 수집 요청별 이름과 교체, 교체 선택 시 이전 설정을 별도 이름으로 보관합니다. |

### 가동 중인 라인에서의 점검과 이동

`3d6ab47f0`에서는 새 사본을 한 장 공개할 때도 점검이 그 자리에서 끝났습니다. 이동 둘이 대기하면 먼저 들어간 쪽이 나머지의 대기 표시까지 지웠습니다. 관리자가 기존 사본을 셀 때도 새 공개가 들어오면 수를 확정할 수 없었습니다. 세 가지를 다음과 같이 고쳤습니다.

1. **점검은 한 장을 마치고 양보합니다.** 같은 출력 폴더에서 이동 중이거나 기록할 일이 남았으면 `checking`이 최대 20밀리초씩 기다리며 중단 여부를 확인합니다. 파일 하나를 대조하고 지우거나 돌려줄 때만 다른 이름 변경을 막습니다. 새 공개가 지나가면 해당 행을 다시 읽습니다. 기록한 사본이 옮겨지면 마지막으로 처리한 경로 다음부터 행을 다시 읽습니다. 이미 지나간 위치로 옮겨진 사본은 다음 점검에서 봅니다. 사라진 파일의 행을 정리할 때도 같은 순서로 진행합니다. 지운 장수는 한 번의 점검이 끝날 때까지 누적합니다. 대기 자체를 ‘읽거나 지울 수 없음’으로 보고하지 않습니다.
2. **대기하는 작업의 수를 셉니다.** 판정에 따른 이동과 새 공개 모두 `_guard` 아래에서 대기 수를 하나 올리고 출력 잠금을 얻은 뒤 한 개만 내립니다. 점검 쪽이 먼저 잠금을 잡더라도 대기 수가 한 개 이상이면 바로 놓습니다. 일을 시작하기 전에 판정이 바뀌어 이름을 바꾸지 않고 끝나는 경우도 같습니다.
3. **기존 사본 수를 셀 때는 공개를 막지 않습니다.** 기준 시각에 앞서 쓴 행만 셉니다. 폴더를 세기 전과 후에만 잠깐 잠그고 이동 기록이 끝났는지 봅니다. 새 공개만 있었다면 그대로 확정합니다. 기록한 경로가 바뀌었거나 그사이 삭제 점검이 비공개 이름을 썼다면 그 폴더의 두 합계만 버리고 다시 셉니다. 앞에서 센 다른 폴더의 수와 처음 정한 10초 한도는 유지합니다. 이동 때문에 즉시 실패하던 안내 두 문장은 쓸 일이 없어 뺐습니다. 제한 시간 안에 다 세지 못했을 때의 안내와 관리자가 수를 확인하는 절차는 그대로입니다.

출력 잠금을 잡고 기록 DB가 저장을 마치기를 기다리지 않습니다. 점검은 한 번에 최대 200개 행에 쓸 비공개 이름을 정해 실제 파일을 건드리기 전에 기록합니다. 아직 쓰지 않은 이름은 해당 점검만 기억합니다. 먼저 이동한 파일은 그 예약과 정확히 일치하는 경우에만 예약을 취소하고 기존 증명을 새 경로로 옮깁니다. 앞선 점검이 실제로 숨긴 이름까지 취소하지 않습니다. 점검이 한 장을 처리할 때는 행의 비공개 이름을 다시 확인하며, 뒤에 같은 경로로 들어온 사본의 기록은 정리하지 않습니다. 등록을 쓰는 동안 해제를 막고 번호·경로와 등록할 때 기록한 표식도 다시 확인합니다.

실제 이름 변경을 실행한 스레드가 잠금을 풀기 전에 같은 폴더의 기록 대기열에 순서를 잡습니다. 공개한 뒤 검사 영수증이 확정될 때까지 그 칸은 비워 두며 요청이 먼저 끝나면 늦게 공개한 쪽에서 채웁니다. 이동 기록은 별도 스레드가 순서대로 씁니다. 기록 DB가 다른 작업에 잡혀 있어도 불합격 파일을 합격에서 빼고 판정 원장에 결과를 남길 수 있습니다. 대기열 자체는 메모리에 있으므로 기록 전에 강제 종료되거나 DB 쓰기가 실패하면 사본이 남을 수 있습니다. 이때 이름이나 영수증만 보고 삭제 권한을 새로 만들지 않습니다.

관리 쪽의 비공개 이름과 복구 절차, 파일 대조 순서, 입력 보호, 읽지 못한 설정과 시작 시각이 없는 기한의 처리, 쓰기를 시작한 시각과 기한을 정한 시각의 비교, 기존 수량 재확인, 사진마다 호출하는 `stop()`을 유지했습니다. 파일의 위치, 크기, 수정 시각, 번호, 소유자와 내용이 모두 같으면 서버가 쓴 사본과 구별할 수 없습니다. 변경 시각을 따로 비교하는 규칙은 넣지 않았습니다.

### 사본 시험

`test_join_admin_2026_12_26.py`에서 실제 실시간 검사와 판정별 복사 양쪽을 사용했습니다. 기한을 하루로 먼저 정하고 시간을 이틀 뒤로 옮겼습니다. 매번 새 위치에 기록이 한 행인지, 같은 내용의 다른 이름을 하나 더 둔 뒤 그 한 장만 지우고 나머지 파일은 바이트까지 같은지 봤습니다.

- `test_expiry_follows_the_verdict`는 합격에서 재검·불합격으로, 재검에서 합격으로, 불합격에서 재검으로 옮깁니다.
- `test_expiry_follows_the_settings_hold_and_its_end`는 설정을 두 번 읽지 못해 재검으로 옮긴 뒤와 설정을 다시 읽어 합격으로 돌아온 뒤를 따로 봅니다.
- `test_a_late_pass_taken_out_again_expires`는 다른 스레드에서 합격으로 옮기는 중간에 점검하고, 판정을 불합격으로 바꾼 뒤 늦게 끝난 이름 변경을 다시 바로잡습니다.
- `test_a_withdrawn_pass_is_settled_before_its_copy_record_is_written`는 실제 이동 뒤 기록 쓰기만 멈춥니다. 원장 처리가 끝났어도 점검과 수량 확인은 기다리고 이전 경로의 행을 버리지 않아야 합니다.
- `test_a_late_publication_keeps_its_original_write_time`은 사용자에게 시간이 지났다고 답한 뒤 실제 공개가 끝나는 경우를 다룹니다. 늦게 받은 시각을 쓰지 않고 쓰기를 시작한 시각을 유지해야 합니다.
- `test_the_record_follows_a_move_between_publication_and_receipt`는 새 묶음을 공개한 뒤 첫 기록을 쓰기 전에 합격에서 재검으로 옮깁니다. 기한을 정하기 전에 쓴 첫 묶음은 남아야 합니다.
- `test_a_missing_output_mark_stops_cleanup`은 표식이 없어진 폴더에서 확인을 중단하고 표식이 돌아온 뒤에만 해당 사본을 지우는지 봅니다.

#### 가동 중인 라인에서 추가로 확인한 경우

같은 시험 파일에서 다음 경우를 추가했습니다.

- `test_one_check_finishes_on_a_running_line`은 이틀 전에 쓴 사본 350장을 등록된 출력 폴더에 준비합니다. 다른 스레드는 25밀리초를 기다릴 때마다 한 장을 복사하고 `Publication.rename`과 `live_copies.show`로 새 묶음을 공개합니다. 점검을 한 번만 호출했을 때 이번에 지운 수와 누계가 모두 350인지, 새 사본의 실제 내용과 모든 행이 남았는지 확인합니다.
- `test_after_a_handover_the_check_reads_the_new_path[expiry]`와 `[missing]`은 점검 도중 아직 살피지 않은 사본을 이미 지나간 경로보다 앞쪽으로 옮기고 기록 쓰기도 멈춥니다. 기한 점검은 이번에 세 장을 지웁니다. 이미 지나간 곳으로 옮겨진 한 장은 새 경로에 기록과 함께 남았다가 다음 점검에서 지워집니다. 사라진 사본을 찾을 때는 실제로 사라진 행만 걷습니다.
- `test_a_rename_passes_while_the_check_writes_private_names`는 점검이 기록 DB의 쓰기 잠금을 잡고 있을 때 실제 이름 변경이 먼저 완료되는지 봅니다.
- `test_a_second_waiter_is_not_forgotten`은 먼저 들어간 작업이 이름을 그대로 두고 끝난 뒤, 뒤의 작업보다 점검이 먼저 잠금을 얻어도 그 작업부터 진행시키는지 봅니다.
- `test_count_during_publications`는 새 공개가 이어지는 동안 앞서 쓴 250장을 한 번씩만 세는지 봅니다. `test_count_restarts_when_a_record_crosses_the_cursor[OK]`와 `[NG]`는 이미 센 한 장이 뒤로 갈 때와 아직 세지 않은 한 장이 앞으로 갈 때 모두 전체 7장, 기한 밖 6장인지 확인합니다.
- 종전 시험 중 늦게 끝나는 합격 이동과 이동 기록 쓰기를 멈춘 경우는 이제 대기 중의 중단 요청을 확인합니다. 기록 쓰기가 끝나지 않으면 수량 확인이 지정한 제한 시간까지 기다려야 합니다.

## 백업 목록

기준에서 새로 쓰는 이름은 `backend/team_contents.py`에 넣었습니다. 이번 병합에서 `LEFT_OUT`에 새로 넘긴 이름은 없습니다.

| 위치 | 처리와 이유 |
|---|---|
| 최상위 `line-timing.sqlite`, `line-decisions.sqlite`, `line-keys.sqlite`, `inspection-folders.sqlite`, `inspection-copies.sqlite`, `server-settings` | 라인 시간과 판정, 키, 폴더 등록·표식, 사본 증명과 설정을 보관합니다. |
| `projects/deleted-projects.jsonl` 및 공통 색인 | 삭제 이력과 프로젝트 공통 기록을 보관합니다. |
| `v2/line-originals`, `v2/line-passes`, `line-originals/index.sqlite`, `v2/line-decisions.sqlite` | 두 폴더와 색인, 판정 기록은 보관합니다. 원래 설계에서 `line_originals.left_out`이 가리키는 미확인 자동 합격 사진의 바이트만 빼고 복원한 기록에 표시합니다. |
| `v2/anomaly-score-maps.sqlite`, `v2/shown.sqlite`, 모델의 `*.scores.npy` | 점수와 표시 근거를 보관합니다. 모델 아래 파일도 모델과 함께 갑니다. |
| `v2/label-staging`, 그 아래 `paths.json`과 `review-*`, `v2/pending-move.json`, `v2/inspections` 아래 `.room`·`.spool` | 중단된 작업의 위치와 복구 자료를 보관합니다. 이미 보관하는 하위 폴더의 이름은 검사 목록에도 연결했습니다. |
| `v2/catalog.sqlite` | `photo_pages.connection`의 실제 DB 경로를 `pragma database_list`로 확인했습니다. 복원본을 읽기 전용으로 열어 `label_requests`, `missed_truths`, `missed_defects`, `missed_scans`, `label_order`, `label_undo` 여섯 표와 넣어 둔 한 행을 확인합니다. 별도 파일로 저장되지 않습니다. |
| 각 검사의 `.worker.lock`, 학습 실행의 `.journal.lock`, 프로젝트와 상태 폴더의 `migration_admission.lock`, 프로젝트와 v2의 `runtime_lifecycle.lock`, `.metadata_locks`, `.preferences.lock`, 알림의 `alert-delivery.lock`, `alert-mail.lock` | 제품의 기존 목록대로 이름을 보관합니다. 실행 중인 잠금의 효력까지 복원하는 것은 아닙니다. |
| `projects`, `state`, `flows`, `splits`, `thumbs`, `cache`, `weights`, `accounts`, `assistant`, `tls`, `.team-data-root.json` | 제품이 쓰는 이름을 보관합니다. 인증서, 계정과 도우미 자료는 관리 쪽의 비밀 자료 제외 절차를 그대로 거칩니다. |
| `backups`, `tmp`, `admin-password`, `secrets`, `assistant-subscriptions` | 백업 자체와 그 아래의 `upgrade.lock`, 작업용 파일, 최초 암호, 별도 준비하는 비밀 파일과 다시 로그인할 개인 연결은 제외합니다. |
| `.team-backup.json`, `.team-restore-incomplete`, `.rollback`, `.after-upgrade-*`, 마운트의 `lost+found` | 압축 안에서 새로 만드는 목록과 미완료 표식, 되돌리기 작업 및 따로 둔 데이터, 파일 시스템 관리 폴더는 원본 데이터와 구별합니다. |
| 그 밖의 파일 | 제품이 만든 것으로 확인하지 못한 이름을 임의로 추가하지 않습니다. 관리자 안내에 백업 밖에 남는 자료와 별도 준비 사항을 적었습니다. |

`test_team_contents_names_2026_12_23.py`는 코드에서 만든 이름과 하위 경로를 대조합니다. 추가한 `test_joint_stores_and_six_label_tables_survive_backup_and_restore`는 실제 백업과 복원을 거쳐 위 여섯 표 외에 시간·표시·점수 저장소와 준비 중인 경로 목록도 읽습니다. 라인 사진의 포함과 제외는 `test_line_originals.py`의 두 시험으로 확인합니다.

## 함께 읽은 부분

양쪽이 바꾼 파일 중 충돌 표시가 없던 다음 20개는 두 부모와 결과 파일 전체를 한 줄씩 대조했습니다. 공통 줄은 자동 대조에 포함했고 달라진 문장과 호출이 이어지는 곳을 직접 읽었습니다. 두 부모 어디에도 없는 줄이 자동 병합으로 생긴 파일은 없었습니다.

- `README.md`, `backend/api/v2/lifecycle.py`, `backend/api/v2/operations_status.py`, `backend/assistant/route_policy.py`, `backend/conftest.py`, `backend/engine/shared_accounts.py`
- `docs/deploy.md`, `docs/manual/README.md`, `glossary.md`, `inspector.md`, `quality.md`
- `integrations/tests/windows_services.ps1`, `integrations/windows/install.ps1`
- `web/e2e-http/backup-status.spec.ts`, `web/src/api/fake/setup.ts`, `web/src/api/setupHooks.ts`, `web/src/manualPhrases.test.ts`, `web/src/messages.line.ts`, `web/src/screens/admin/AdminSummary.tsx`, `restoreFacts.ts`

추가로 `backend/api/v2/inspection_retention.py`, `copy_records.py`, `inspection.py`, `live_copies.py`, `__init__.py`, `server_care.py`, `backend/main.py`, `server_settings.py`, `team_restore.py`도 전체 줄을 양쪽과 대조했습니다. 삭제와 기록 두 모듈, `server_care.py`, `server_settings.py`, `__init__.py`, `backend/main.py`는 처음부터 끝까지 읽었습니다. `inspection.py`와 `live_copies.py`는 전체 줄 대조에 더해 사본과 관련된 함수·이름 변경·사용 등록·시작 및 종료 처리를 직접 따라갔습니다.

운영 알림의 종류와 필드는 늘지 않았습니다. 마지막 예약 실패와 기한 초과는 기존 종류를 씁니다. `test_notice_fields_2026_12_23.py::test_every_operating_notice_has_a_body_mail_and_page_names`가 본문, 메일과 화면의 이름을 대조합니다. `deploy/upgrade`는 새 판에서 꺼내는 백업 도구 옆에 `deploy/RELEASE`도 풉니다. 대상 버전에 이 파일이 없을 때에는 기존 처리를 따릅니다. `deploy/backup-scheduled`의 예약·순환과 `web/scripts/team-e2e.sh`의 `MODU_SERVICE_ENV=/dev/null`을 확인했습니다. 서비스 주소와 인증서는 기준의 설치 절차를 유지했습니다.

## 준비를 바꾸고 기대 결과를 유지한 시험 (changed set-up, equal expectation)

- `test_restore_ends_carried_passes_2026_12_23.py`의 38행에서 이전 판을 재현하는 `as_an_earlier_release_answered(earlier)`를 사용합니다. 구버전의 합격을 만들 때만 적용합니다. 45행에서 외부 응답의 출처는 `decisionSourceRun`으로 확인합니다. 사람의 판정을 담는 `carriedDecision`은 현재 외부 응답에서 비워 두므로 백업하기 전에 저장한 원장의 `carriedDecision.sourceRun`을 따로 확인합니다. 두 경우 모두 출처가 첫 검사여야 합니다. 조정자와 합의한 준비 변경입니다. 백업 뒤의 검증과 매개변수 두 개는 그대로입니다. 복원 직후 세 합격과 대조 표시 0개, 첫 시작 뒤 본인의 합격 한 건과 사유가 `carried_pass_ended`인 재검 두 건을 확인했습니다.
- `test_copy_retention_2026_12_22.py`에서 등록을 거치지 않는 분류 시험은 마지막 확인에 쓸 폴더가 없다고 `opened=None`으로 명시합니다. 폴더 등록은 실제 관리자 세션으로 요청합니다. 이동 시험은 목적지와 폴더 번호를 주고 세 칸의 반환값, 두 번째 시도 뒤 한 행만 남았는지 확인합니다. 예전 `_known_pass`와 이동 모형을 쓰던 시험은 같은 이름으로 합친 시험 파일로 옮겨 실제 검사와 원장을 사용합니다.
- `test_backup_holds_what_it_lists_2026_12_25.py`의 두 파일을 `state` 바로 아래에서 제품이 보관하는 `state/jobs` 아래로 옮겼습니다. 모델 밖의 임시 확장자 파일도 보관하고, 복사 중 내용이 개인 키가 된 파일은 백업을 중단시켜야 합니다. 목록에 없는 임의의 파일을 제품이 보관하게 바꾸지 않았습니다.
- `test_backup_secrets_by_hand_2026_12_22.py`의 업그레이드 준비는 기존 판에 없는 버전 파일을 새 판에만 넣고, 체크아웃 전에 실행한 도구 옆에 그 파일이 있는지 검사합니다.
- `web/e2e-team/server-care.spec.ts`는 복원 점검을 거절한 뒤 본인 비밀번호 칸이 비었는지 참·거짓만 비교합니다. 실패해도 입력값은 출력하지 않습니다.
- `test_crosscheck_allowed_folders_round2_2026_12_22.py`에서 점검을 잠시 멈추는 함수가 새 인자까지 그대로 건네도록 했습니다. 사용 중 해제 요청은 409, 점검이 끝난 뒤에는 204여야 합니다. `test_crosscheck_deploy_2026_12_22.py`의 새 입력 등록도 실제 관리자 세션으로 요청합니다. 이전 버전이 등록해 둔 입력 안의 사진을 보호하는 두 경우는 그대로입니다.
- 두 부모 위에서 움직인 엄격한 예상 실패 표시는 없습니다. `doubled-names.py HEAD 5c2292bb5`를 병합 직후와 `c74acf60d`에서 실행했습니다. 모두 차이가 있는 파이썬 파일 267개에서 중복 이름을 보고하지 않았습니다.

## 화면

개발 서버에서 다른 작업이 함께 도는 동안 임시 팀 서버와 임시 자료로 확인했습니다. 화면은 1366×768과 1920×1080에서 각 다섯 장을 원래 크기로 보았습니다. 사진은 저장소 밖에 두었습니다.

- 저장 공간은 빈 프로젝트의 항목별 0과 전체 볼륨 사용 막대를 분리합니다. 좁은 창에서도 각 수치와 단위가 보입니다. 실제로 쓴 사본 4장에 기한 30일을 적용한 뒤 60일을 입력하니 현재 값, 입력한 값, 이미 있는 4장에 대한 선택과 별도 확인이 나뉘어 보였습니다. 확인 전에는 저장이 흐립니다. 좁은 창에서는 되돌릴 수 없다는 문장이 두 줄이 됩니다.
- 백업 성공 한 건 뒤 실패 표식을 두었습니다. 실패 시각과 사유가 표에 표시되고, 기한 초과 안내와 실패 안내가 따로 보입니다. 실패 표식을 걷으면 기한 초과만 남습니다. 좁은 창에서는 안내를 모두 보려면 아래로 내려야 합니다. 긴 설치 명령은 명령 상자 안에서 가로로 넘기며 복사 단추도 있습니다. 기한 초과를 바로 보려고 시험에서 알림 기한을 1초로 두니 시간 단위 반올림 때문에 ‘0시간’으로 표시됐습니다. 기본 26시간은 브라우저 시험으로 확인했습니다. 이 표시 규칙은 바꾸지 않았습니다.
- 서버 관리의 실제 메뉴는 ‘업그레이드 준비’입니다. 버전, 두 폴더, 마지막 백업, 여유 공간, 실행 중인 작업이 없다는 표시가 서로 겹치지 않습니다. 화면을 찍기 위해 둔 임시 시험 파일 한 개에 대한 변경 경고도 나왔습니다. 작은 창에서는 사전 점검 단추를 보려면 아래로 내려야 합니다. 큰 창에서는 점검 기록이 없다는 안내와 단추가 한 화면에 들어옵니다.

## 첫 병합의 실행

각 행은 그때 실행한 수입니다. 같은 시험을 다시 실행한 수가 있으므로 서로 더하지 않습니다. 별도 표시가 없으면 건너뜀·오류·예상 실패는 없습니다. 개발 서버에서는 한 번에 시험 프로세스를 최대 네 개만 사용했습니다. 처음 실패하거나 준비 중 오류가 난 시험은 모두 재실행해 통과를 확인했습니다. 기존 예상 실패는 사본 폴더 4건과 공개 실행에서 제외한 검토 시험 3건입니다.

| 실행 경로 | 범위 | 통과 | 실패 | 비고 |
|---|---|---:|---:|---|
| mvr 첫 실행 | `team_contents_names_2026_12_23`, `copy_retention_2026_12_22`, `notice_fields_2026_12_23` | 34 | 5 | 준비 오류 31 |
| mvr 플러그인 제외 | 위에서 알림 제외 | 10 | 5 | 준비 오류 31 |
| mvr 3a6cae83c ① | 저장소 이름, 이어받은 합격, 복원 판정·영수증·사진, 라인 사진 두 건 | 136 | 2 | 이전 판 재현 단계 |
| mvr 3a6cae83c ② | 서버 관리와 서비스 관리자 | 87 | 0 | |
| mvr 3a6cae83c ③ | 백업·복원 검토, 직접 준비한 비밀 자료, 백업 인수, 복사 중 변경 | 104 | 2 | 시험 경로 |
| mvr 3a6cae83c ④ | 되돌리기 인수·따로 보관, 운영 저장 공간, 서버 설정 | 111 | 1 | 백그라운드로 시작한 셸의 INT 시간 초과 |
| mvr 0f816d4b2 플러그인 제외 | ①③④에서 실패한 다섯 건 | 0 | 5 | 외부 응답의 출처 필드, 시험 경로, INT |
| mvr 0f816d4b2 | 사본 보관 41건, 합친 시험 15건, 마지막 공개 확인 18건 | 74 | 0 | |
| mvr 3533e52ac 플러그인 제외 | 위 다섯 건을 포그라운드로 실행 | 5 | 0 | INT는 제품과 시험 변경 없이 통과 |
| mvr 3533e52ac | 임시 팀 서버 화면 촬영 | 1 | 0 | Playwright |
| mvg web 51902510554 | 형식 검사와 린트 통과, 단위 시험 | 2,599 | 1 | 빌드 전에 중단 |
| mvg web 51903914041 | 형식 검사, 린트, 단위 시험 280개 파일, 빌드 | 2,600 | 0 | |
| mvg team 51903047235 | `server-care.spec.ts`, `admin-setup.spec.ts` | 17 | 0 | |
| mvg browser 51903608742 | `server-care.spec.ts` | 5 | 0 | |
| mvr 3533e52ac ① | 실시간·묶음 사본의 판정별 이동 | 168 | 0 | |
| mvr 3533e52ac ② | 폴더 병합·해제 | 85 | 0 | |
| mvr 3533e52ac ③ | 배포·허용 폴더 교차 확인 | 111 | 2 | 예전 점검 인자, 관리자 로그인 준비 |
| mvr 3533e52ac ④ | 폴더 표식·관리자 사본 교차 확인 | 40 | 0 | 기존 예상 실패 4 |
| mvr acbd86d6e 플러그인 제외 | ③의 두 실패 재현 | 0 | 2 | 같은 원인 |
| mvr acbd86d6e | 병합 시험 `test_join_admin_2026_12_26.py` | 18 | 0 | 늦은 공개·영수증 전 이동·표식 확인 추가 |
| mvr acbd86d6e | 사본 보관 41건과 알림 필드 24건 | 65 | 0 | |
| mvr acbd86d6e | `integrations/tests/test_reinstall_2026_12_22.py`, `test_crosscheck_reinstall_2026_12_22.py` | 10 | 0 | Linux에서 실행 |
| mvr c74acf60d | 폴더 사용 중 해제와 중첩 등록 | 5 | 0 | 실패 두 건을 포함해 확인 |
| mvr c74acf60d | 서버 관리의 기한·사본 | 11 | 0 | 선택 밖 75 |
| mvr c74acf60d | 공개 실행에서 제외한 검토 시험 1묶음 | 14 | 0 | 기존 예상 실패 1 |
| mvr c74acf60d | 공개 실행에서 제외한 검토 시험 2묶음 | 15 | 0 | 기존 예상 실패 2 |

- mvr 3a6cae83c ① `test_team_contents_names_2026_12_23.py`, `test_restore_ends_carried_passes_2026_12_23.py`, `test_team_restore_decisions.py`, `test_team_restore_receipts.py`, `test_team_restore_photos.py`, `test_line_originals.py::test_kept_photos_are_in_the_backup_and_leave_with_the_project`, `test_line_originals.py::test_passes_are_not_in_the_backup_and_the_restored_record_says_so`
- mvr 3a6cae83c ② `test_server_care_2026_12_22.py`, `test_server_care_systemd_2026_12_22.py`
- mvr 3a6cae83c ③ `test_backup_restore_review_2026_12_22.py`, `test_backup_secrets_by_hand_2026_12_22.py`, `test_acceptance_backup.py`, `test_backup_holds_what_it_lists_2026_12_25.py`
- mvr 3a6cae83c ④ `test_acceptance_rollback_2026_12_22.py`, `test_rollback_set_aside_2026_12_22.py`, `test_team_operational_storage.py`, `test_server_setup.py`
- mvr 3533e52ac ① `test_copy_folders_follow_2026_12_23.py`
- mvr 3533e52ac ② `test_join_copy_folders_2026_12_23.py`, `test_released_folder_copies_2026_12_22.py`
- mvr 3533e52ac ③ `test_crosscheck_deploy_2026_12_22.py`, `test_crosscheck_allowed_folders_round2_2026_12_22.py`
- mvr 3533e52ac ④ `test_copy_folder_mark_2026_12_24.py`, `test_crosscheck_admin_copy_folders_2026_12_23.py`
- 마지막 공개 확인 파일은 `test_last_question_before_a_copy_2026_12_25.py`입니다.
- 폴더 점검 두 건은 `test_retention_holds_destination`과 `test_registered_input_inside_other_output[now]`입니다. 재확인 때는 이전 등록 두 경우와 `test_overlapping_registrations_are_refused_in_both_directions`도 포함했습니다. 서버 관리에서는 `-k 'period or copies'`로 기한과 사본을 골랐습니다.
- 공개 실행에 없는 파일은 개발 서버에서 두 묶음으로 나누었습니다.
  - 1묶음 `test_review_security_third_2026_12_22.py`, `test_review_security_third_c_au_manual_a_2026_12_23.py`, `test_review_security_third_c_au_manual_a_mounted_2026_12_23.py`, `test_review_security_third_c_fx_verdictout_1_2026_12_23.py`, `test_review_security_third_ft_adminops_1_2026_12_22.py`
  - 2묶음 `test_review_security_third_fx_linehard_1_2026_12_22.py`, `test_review_security_third_fx_verdictout_1_2026_12_22.py`, `test_review_security_third_rc_guard_1_2026_12_22.py`, `test_review_security_third_rc_line_1_2026_12_22.py`, `test_review_security_third_rc_perf_1_2026_12_22.py`

### 실패, 준비 오류와 기존 예상 실패의 전체 이름

중복된 이름은 한 번만 적었습니다. 첫 실행과 플러그인을 뺀 반복에서 준비 오류가 난 31건은 모두 등록한 폴더 인자 누락이었습니다. 앞에서 설명한 수정과 재실행으로 확인했습니다.

```text
src/ciAssertions.test.ts > 공개 브라우저 시험에서 쿠키와 로그인 비밀을 단언 결과에 내보내지 않는다
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_a_clean_up_stopped_in_the_middle_is_finished_by_the_next_one
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_a_copy_in_the_making_when_the_period_is_set_is_not_covered
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_a_copy_is_recorded_after_its_place_is_committed
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_a_copy_taken_to_the_review_folder_meanwhile_is_recorded_there
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_a_copy_whose_record_cannot_be_written_is_made_and_never_deleted
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_a_file_of_another_account_stays
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_a_file_the_customer_put_at_the_recorded_path_stays[other]
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_a_file_the_customer_put_at_the_recorded_path_stays[same]
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_a_live_copy_a_person_moved_to_a_folder_of_the_same_kind_stays_and_is_named
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_a_newer_file_is_not_replaced_when_a_wrong_file_is_put_back
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_a_period_applies_only_to_copies_written_after_it_was_set
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_a_period_changed_during_a_check_ends_that_check[1]
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_a_period_changed_during_a_check_ends_that_check[200]
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_a_setting_that_cannot_be_read_deletes_nothing[no note]
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_a_setting_that_cannot_be_read_deletes_nothing[saved period]
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_a_setting_that_cannot_be_read_deletes_nothing[saved without since when]
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_a_setting_that_cannot_be_read_deletes_nothing[since when is no time]
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_a_setting_that_cannot_be_read_deletes_nothing[since when of the environment]
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_an_interrupted_delete_is_undone_when_the_period_no_longer_covers_the_copy[a new period]
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_an_interrupted_delete_is_undone_when_the_period_no_longer_covers_the_copy[no period]
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_an_interrupted_delete_is_undone_when_the_period_no_longer_covers_the_copy[unreadable]
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_an_output_that_cannot_be_opened_says_so
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_another_folder_at_the_same_path_is_left_alone
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_another_volume_whose_top_folder_has_the_same_number_is_left_alone
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_live_copies_expire_and_their_folders_stay_for_the_next_photo
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_the_file_checked_last_is_the_file_removed
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_the_hourly_check_reports_what_it_removed_and_left[0]
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_the_hourly_check_reports_what_it_removed_and_left[2]
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_the_number_of_earlier_copies_is_what_the_period_could_delete
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_the_record_of_a_run_is_no_proof_either
ERROR backend/tests/test_copy_retention_2026_12_22.py::test_the_upgrade_notice_counts_older_copies_without_changing_anything
FAILED backend/tests/test_backup_holds_what_it_lists_2026_12_25.py::test_a_private_key_that_comes_during_the_copy_is_no_backup
FAILED backend/tests/test_backup_holds_what_it_lists_2026_12_25.py::test_the_rule_is_for_models_and_weights_only
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_copy_the_server_moved_to_review_still_expires[live]
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_copy_the_server_moved_to_review_still_expires[per-verdict]
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_withdrawn_pass_is_settled_before_its_copy_record_is_written
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_overlapping_registrations_are_refused_in_both_directions
FAILED backend/tests/test_restore_ends_carried_passes_2026_12_23.py::test_the_first_start_after_a_restore_ends_the_passes_an_earlier_version_carried[earlier]
FAILED backend/tests/test_restore_ends_carried_passes_2026_12_23.py::test_the_first_start_after_a_restore_ends_the_passes_an_earlier_version_carried[present]
FAILED backend/tests/test_rollback_set_aside_2026_12_22.py::test_a_backup_that_is_cut_starts_the_service_again[INT]
FAILED backend/tests/test_team_contents_names_2026_12_23.py::test_every_name_the_product_writes_is_in_the_backup_list_or_left_out_with_a_reason
FAILED backend/tests/test_crosscheck_allowed_folders_round2_2026_12_22.py::test_retention_holds_destination
FAILED backend/tests/test_crosscheck_deploy_2026_12_22.py::test_registered_input_inside_other_output[now]
XFAIL backend/tests/test_crosscheck_admin_copy_folders_2026_12_23.py::test_newer_failed_publication_survives_conversion
XFAIL backend/tests/test_crosscheck_admin_copy_folders_2026_12_23.py::test_reader_at_withdrawal
XFAIL backend/tests/test_crosscheck_admin_copy_folders_2026_12_23.py::test_rejection_while_enter_is_late
XFAIL backend/tests/test_crosscheck_admin_copy_folders_2026_12_23.py::test_premerge_pass_folder_identity
XFAIL backend/tests/test_review_security_third_2026_12_22.py::test_one_assistant_message_does_not_hold_the_server_loop
XFAIL backend/tests/test_review_security_third_fx_linehard_1_2026_12_22.py::test_a_pass_that_did_not_arrive_can_be_reported_after_the_key_was_replaced
XFAIL backend/tests/test_review_security_third_rc_guard_1_2026_12_22.py::test_the_part_statement_is_answered_alike_whether_or_not_a_pass_waits[part]
```

### 첫 병합 검증을 마친 뒤

첫 병합 보고서에서 코드와 시험의 마지막 커밋은 `c74acf60d`입니다. 이 상태에서 개발 서버의 생성기 세 개를 다시 실행해 파일을 가져왔습니다. 커밋한 파일과 차이가 없습니다. 시험과 생성 명령이 끝난 것을 확인했습니다. 화면을 찍을 때 시작한 팀 서버만 해당 프로세스 번호로 종료하고 끝날 때까지 기다렸습니다. 개발 서버의 작업 폴더와 임시 폴더에서 실행 중인 프로세스 목록을 확인했을 때 남은 항목은 0개였습니다. `mvr --drop`으로 두 폴더를 정리했습니다.

## 가동 중인 라인의 추가 실행

아래 시험도 개발 서버에서 `mvr`로 실행했습니다. 공개 대기는 새 묶음이 출력 잠금을 요청한 순간부터 얻은 순간까지입니다. 사진 한 장의 내용을 대조할 때마다 4밀리초를 더 기다리게 해 처리 도중에 공개가 시작되도록 했습니다. 간격 25밀리초는 직전 공개가 끝난 뒤의 대기입니다. 표에 적은 부하는 시험에서 잠금 대기를 출력한 시점의 개발 서버 1분·5분·15분 평균입니다. 다른 작업도 함께 실행 중이었으며, 실제 현장 장비의 응답 시간을 측정한 값은 아닙니다.

| 개발 서버 실행 | 만료 삭제 | 새 공개 | 공개 한 건의 최장 대기 | 한 건이 기다리는 사이에 대조한 사진 최대 | 부하 |
|---|---:|---:|---:|---:|---|
| mvr 기록 저장까지 잠금을 유지한 중간판 | 350 | 351 | 138.21밀리초 | 1장 | 12.29 / 12.33 / 14.07 |
| mvr 기록 저장을 잠금 밖으로 옮긴 중간판 | 350 | 62 | 3.96밀리초 | 1장 | 10.40 / 11.17 / 13.21 |
| mvr `c09a82b9a` 기록 조회도 잠금 밖으로 옮긴 뒤 | 350 | 61 | 4.10밀리초 | 1장 | 11.59 / 13.04 / 12.91 |

각 단계의 결과를 별도로 적었습니다. 같은 시험을 다시 실행했으므로 합산하지 않습니다.

- mvr 첫 부분 실행은 4건 통과, 선택 밖 15건이었습니다. 계속 새 사본이 들어와 첫 장에 손대기 전에 다시 양보하는 일이 반복돼 해당 실행의 프로세스 번호를 확인하고 직접 중단했습니다.
- mvr에서 `-p no:mv_free_apps`로 `test_one_check_finishes_on_a_running_line` 한 건을 다시 실행해 통과했습니다. 첫 장까지 진행해도 출력 잠금을 잡은 채 DB가 저장을 마치기를 기다리면 위 표처럼 공개가 늦어졌습니다.
- mvr에서 같은 플러그인을 제외하고 저장 시점을 고친 뒤 7건 통과, 1건 실패, 선택 밖 15건이었습니다. `backend/tests/test_join_admin_2026_12_26.py::test_one_check_finishes_on_a_running_line`에서 시간을 재려고 잠금 객체를 감싼 시험 코드가 `with`를 지원하지 않았습니다. 점검이 끝났음을 알릴 때는 진행 중인 이름 변경을 기다릴 필요가 없어 대기 조건에서 알리도록 했습니다. 같은 경로에서 이 시험과 양보 뒤 재개 두 경우 모두 통과했습니다. 3건 통과, 선택 밖 22건입니다.

`c09a82b9a`의 코드로 지정한 시험 파일 일곱 개를 실행했습니다. mvr에서 한 번에 시험 프로세스 네 개를 사용했습니다. 시작 시 개발 서버의 1분·5분·15분 평균 부하는 6.93 / 9.51 / 12.30이었고 사용 가능한 메모리는 114GiB였습니다.

| 개발 서버 mvr 실행 | 대상 | 통과 | 실패 | 건너뜀 | 예상 실패 |
|---|---|---:|---:|---:|---:|
| ① | `test_join_admin_2026_12_26.py`, `test_copy_retention_2026_12_22.py`, `test_last_question_before_a_copy_2026_12_25.py` | 85 | 0 | 0 | 0 |
| ② | `test_server_care_2026_12_22.py`, `test_crosscheck_allowed_folders_round2_2026_12_22.py`, `test_copy_folder_mark_2026_12_24.py` | 140 | 0 | 0 | 0 |
| ③ | `test_copy_folders_follow_2026_12_23.py`의 앞 27개 시험 함수 | 97 | 0 | 0 | 0 |
| ④ | 같은 파일의 뒤 27개 시험 함수 | 71 | 0 | 0 | 0 |
| 합계 | 일곱 파일 전체 | 393 | 0 | 0 | 0 |

위 실행과 별도로 대기 시간을 출력하도록 `test_one_check_finishes_on_a_running_line` 한 건을 mvr에서 다시 실행해 통과했습니다. `c09a82b9a`의 측정에서는 점검 한 번에 지운 수와 누계가 모두 350장이었고 새 사본 61장과 기록이 그대로 남았습니다. 보관 기한이 없거나 읽히지 않을 때 지우지 않는 시험도 위 ①에 들어 있습니다.

개발 서버에서 이번 작업의 실행 폴더와 임시 폴더를 쓰는 프로세스를 확인했습니다. 직접 중단한 첫 실행과 나머지 시험이 모두 종료되어 남은 프로세스는 0개였습니다. `mvr --drop`으로 두 폴더를 정리했습니다. 이 수정에서는 추가 병합이나 전체 백엔드, 웹·브라우저 시험을 하지 않았습니다.

## 판정이 이어지는 동안의 점검과 기록 없는 사본 확인

### 마지막으로 처리한 경로 다음부터 읽기

`24d93e198`에서는 판정으로 사본이 옮겨질 때마다 폴더의 첫 행으로 돌아갔습니다. 앞에 남겨야 할 사본이 많으면 같은 파일을 계속 확인하느라 뒤의 만료 사본과 다음 출력 폴더까지 가지 못했습니다.

- `sweep`과 `forget_missing`은 이동 뒤에 행을 새로 읽되 마지막으로 마친 경로 다음부터 읽습니다. 예를 들어 23행을 가져와 5장만 본 뒤 양보했다면 5번째 경로까지 마친 것입니다. 이미 살핀 곳에 들어온 사본은 다음 점검으로 넘깁니다. 아직 살피지 않은 곳으로 옮겨진 사본은 이번에도 살필 수 있습니다.
- 기한이 남은 수(`not_expired`), 기한을 정하기 전에 쓴 수(`before_period`), 출력 폴더가 바뀐 수(`folder_changed`)는 점검을 시작할 때 셉니다. 개별 파일을 남긴 이유는 확인할 때마다 더하므로 도중에 이동한 사본만큼 차이가 날 수 있습니다. 관리자가 확인하는 수(`existing_copies`)는 기존대로 해당 폴더를 다시 세며 10초 한도를 늘리지 않습니다.
- 사라진 파일을 찾을 때는 설정과 폴더 표식을 매번 잠금 안에서 읽던 일을 없앴습니다. `forget_missing`은 한 묶음마다 잠그기 전에 중단 여부를 묻고, 기다리는 동안에도 잠금 밖에서 다시 묻습니다. 각 파일 사이에는 이동을 기다리는 사람이 있는지만 봅니다. `test_missing_pass_asks_for_a_stop_before_each_page`에서 51행을 10행씩 읽을 때 질문이 6~7회이고 모두 잠금 밖임을 확인했습니다. 실제 삭제 점검은 계속 한 장마다 중단 여부를 묻습니다.

개발 서버에서 23행씩 읽으며 파일 60개를 확인할 때마다 다른 스레드에서 한 사본을 재검과 합격 사이로 옮겼습니다. 확인 횟수가 ‘시작 행 수 + 이동 횟수 × 23’에 닿으면 시험이 그 자리에서 실패합니다. 아래는 수정 후 mvr 부분 실행 결과입니다. 시작 시 부하는 1분·5분·15분 평균 4.83 / 7.03 / 10.08이었습니다.

| 시험 | 시작 행 | 이동 | 확인 횟수 | 상한(미만이어야 통과) | 결과 |
|---|---:|---:|---:|---:|---|
| `test_missing_pass_makes_progress_during_decisions` | 1,000 | 16 | 1,000 | 1,368 | 사라진 27행만 정리했고 남은 973행이 실제 파일 목록과 일치했습니다. |
| `test_expiry_pass_makes_progress_during_decisions` | 440 | 7 | 440 | 601 | 앞에서 내용이 바뀐 320장과 기록은 그대로 두고 만료된 120장을 지웠습니다. |
| `test_one_busy_output_does_not_hold_the_hourly_check`의 첫 폴더 | 250 | 4 | 250 | 342 | `Checks.run` 한 번에 첫 폴더 70장과 둘째 폴더 1장을 지우고 끝났습니다. |

### 기록이 없다고 알리기 전에 다시 확인하기

폴더를 읽은 뒤 파일이 옮겨졌거나 새 사본의 기록이 아직 저장되지 않았을 때에도 ‘기록이 없는 사본’에 들어가던 문제를 고쳤습니다. 목록을 읽을 때는 출력 폴더를 잠그지 않습니다. 첫 조회에서 기록이 없던 경로만 다시 확인합니다.

- 서버의 하루 한 번 조사에서는 해당 폴더의 기록 대기열이 비었을 때 다시 조회합니다. 기록 조회는 출력 잠금 밖에서 합니다. 그사이 이동이나 공개가 끝났으면 다시 확인합니다. 기록이 여전히 없으면 링크를 따라가지 않고 경로를 다시 엽니다. 그 자리에 일반 파일이 있을 때만 장수를 더하고 폴더 이름을 남깁니다.
- 업그레이드 안내는 실행 중인 서버와 별개로 동작합니다. 목록 읽기를 마치거나 시간 한도에 이르면 남은 시간에 기록 DB를 읽기 전용으로 다시 열어 그동안 저장된 기록을 반영하고 파일이 남았는지도 확인합니다. 서비스의 기록 대기열을 다른 프로세스에서 직접 확인하지는 않습니다.
- 새 사본 공개 뒤 기록을 늦춘 경우, 목록을 읽은 직후 이동한 경우, 업그레이드 안내가 목록을 읽는 동안 사본이 공개되고 기록된 경우를 각각 두 번 확인했습니다. 세 경우 모두 해당 사본은 0장으로 집계되고 그 사본의 폴더 이름은 나오지 않았습니다. 이전 버전의 기록 없는 사본 한 장을 더하면 그 한 장만 셌고 하루 한 번 조사에는 ‘이전’ 폴더만 나왔습니다. 업그레이드 안내에는 기존대로 등록한 출력 폴더와 장수가 나옵니다.

### 수정 전 재현과 수정 후 실행

개발 서버에서 mvr로만 실행했습니다. 수정 전과 후에 같은 시험을 다시 실행했으므로 아래 부분 실행을 전체 통과 수에 더하지 않습니다.

- `24d93e198` 코드에 이동 시험 두 개를 붙인 첫 실행은 실패 2건, 선택 밖 28건이었습니다. 사라진 파일을 찾는 시험을 준비하면서 옮길 파일까지 지웠습니다. 그 파일을 남기도록 준비만 고쳐 `-p no:mv_free_apps`로 재실행했습니다. 실패 2건, 선택 밖 28건입니다. 사라진 파일 확인은 26번 이동한 뒤 1,598회, 만료 확인은 11번 이동한 뒤 693회에서 각각 상한에 닿았습니다. 재실행 시작 시 부하는 4.79 / 7.64 / 10.57이었습니다. 수정 뒤 관련 시험은 통과 7건, 선택 밖 23건입니다.
- `7ff1d6071`에서 기록 없는 사본 조사와 업그레이드 안내를 실행했을 때 기존 시험은 통과했고 새 시험 6건은 실패했습니다. 선택 밖 70건입니다. 수정 후 `-p no:mv_free_apps`로 실행해 통과 7건, 선택 밖 70건이었습니다.

수정 전 위 두 묶음에서 실패한 시험은 다음과 같습니다.

```text
backend/tests/test_join_admin_2026_12_26.py::test_missing_pass_makes_progress_during_decisions
backend/tests/test_join_admin_2026_12_26.py::test_expiry_pass_makes_progress_during_decisions
backend/tests/test_join_admin_2026_12_26.py::test_survey_waits_for_a_publication_record[False]
backend/tests/test_join_admin_2026_12_26.py::test_survey_waits_for_a_publication_record[True]
backend/tests/test_join_admin_2026_12_26.py::test_survey_checks_again_after_a_move_since_the_listing[False]
backend/tests/test_join_admin_2026_12_26.py::test_survey_checks_again_after_a_move_since_the_listing[True]
backend/tests/test_join_admin_2026_12_26.py::test_upgrade_notice_reopens_records_after_the_walk[False]
backend/tests/test_join_admin_2026_12_26.py::test_upgrade_notice_reopens_records_after_the_walk[True]
```

`98c3846dc`에서 개발 서버 mvr로 네 파일을 한 번에 네 프로세스로 실행했습니다. 시작 시 평균 부하는 2.64 / 5.64 / 8.92였고 사용 가능한 메모리는 115GiB였습니다. 업그레이드 안내의 기존 시험과 새 시험 두 건도 첫 두 파일에 들어 있습니다.

| 개발 서버 mvr 실행 | 통과 | 실패 | 건너뜀 | 예상 실패 |
|---|---:|---:|---:|---:|
| `test_join_admin_2026_12_26.py` | 36 | 0 | 0 | 0 |
| `test_copy_retention_2026_12_22.py` | 41 | 0 | 0 | 0 |
| `test_server_care_2026_12_22.py` | 86 | 0 | 0 | 0 |
| `test_last_question_before_a_copy_2026_12_25.py` | 18 | 0 | 0 | 0 |
| 합계 | 181 | 0 | 0 | 0 |

같은 코드에서 mvr로 `test_one_check_finishes_on_a_running_line` 한 건을 별도로 다시 실행해 통과했습니다. 앞서 가동 중인 라인에서 측정할 때와 같이 사진 대조에 4밀리초를 더하고 공개가 끝날 때마다 25밀리초를 기다렸습니다. **점검 한 번에 만료 사본 350장을 지웠고, 새로 공개한 60장과 그 기록은 모두 남았습니다.** 이번에 지운 수와 누계 모두 350장입니다. 공개 한 건이 출력 잠금을 기다린 시간은 최대 4.21밀리초였고, 기다리는 동안 대조한 사진은 최대 한 장이었습니다. 측정 시점에 다른 작업도 함께 진행 중인 개발 서버의 평균 부하는 4.05 / 4.78 / 7.70이었습니다.

시험 뒤 작업 폴더와 임시 폴더에서 남은 실행 프로세스가 0개임을 확인하고 `mvr --drop`으로 정리했습니다. 이번 수정에서는 다른 작업을 병합하지 않았고 전체 백엔드, 웹, 호스팅 시험은 실행하지 않았습니다. 실제 네트워크 드라이브의 대규모 자료로 측정하지 않았습니다. 업그레이드 안내는 시험 안에서 실제 공개와 DB 재조회를 엇갈려 실행했고 별도 서비스 프로세스를 띄워 업그레이드하지는 않았습니다.

## 기록 없는 사본이 많을 때의 조사 시간

`90c4389d7`에서 업그레이드 안내 시간을 출력 폴더별로 나누고, 하루 한 번 조사에서 한 폴더의 파일을 최대 200개씩 묶어 읽도록 바꿨습니다.

### 업그레이드 안내에 남겨 두는 시간

이전에는 목록을 읽는 데 1분을 다 쓰면 기록을 다시 읽을 시간이 없어 ‘0장 이상’이라고 나왔습니다. 이제 남은 시간을 아직 보지 않은 출력 폴더 수로 나눕니다. 각 폴더는 배정받은 시간의 약 3분의 2까지 목록을 읽고, 남은 시간에 기록을 새로 읽어 파일을 다시 확인합니다. 먼저 끝난 폴더의 남은 시간은 뒤의 폴더들이 나눠 씁니다. 목록 읽기나 재확인 중 하나라도 끝나지 않았으면 두 번 확인을 마친 장수에 ‘이상’을 붙입니다. 파일 목록을 받거나 DB를 복사하는 도중에는 멈출 수 없습니다. 저장 장치가 제한 시간 내내 응답하지 않으면 한 장도 다시 확인하지 못할 수 있습니다.

- `test_upgrade_notice_reserves_time_for_each_second_look`은 이전 사본 600장을 15개 폴더에 나누고 한 폴더를 열 때마다 시험 시계를 5초씩 진행시켰습니다. 출력이 하나면 처음 7개 폴더의 280장 이상, 둘이면 첫 출력에서 3개 폴더의 120장 이상을 안내하고 두 번째 출력에서는 4장을 모두 셉니다.
- `test_upgrade_notice_only_counts_completed_second_looks`는 이번에는 두 번째 확인에만 한 장당 1초가 들게 했습니다. 300장 중 실제로 확인한 ‘60장 이상’이 나왔습니다. 두 시험 모두 실제로 1분을 기다리지 않았습니다.

### 두 번째 확인을 묶어서 하는 방법

목록을 읽을 때와 다시 확인할 때 모두 같은 폴더의 경로를 모아 한 번에 조회합니다. 출력 잠금을 잠시 잡아 이동과 공개 횟수를 확인한 다음 잠금 밖에서 기록을 읽습니다. 다시 잠갔을 때 둘 중 하나라도 바뀌었으면 아직 확인하지 않은 경로부터 다시 조회합니다. 폴더는 묶음마다 출력 루트에서부터 링크를 따라가지 않고 한 번 열고 파일마다 일반 파일인지 봅니다. 이동이나 공개를 기다리면 한 장을 마친 뒤 잠금을 내줍니다.

- `test_survey_asks_once_per_page_outside_the_lock`은 51장을 10장씩 묶어 기록 조회 12회, 폴더 열기 6회를 확인합니다. 설정 읽기와 기록 조회는 모두 잠금 밖에서 합니다.
- `test_survey_yields_and_rechecks_the_rest_of_the_page`는 한 장을 본 순간 공개를 요청합니다. 공개가 그 한 장 뒤에 진행되고 새 기록이 생긴 파일은 빠져 11장만 한 번씩 확인합니다.
- `test_survey_discards_a_page_changed_during_the_query`는 재조회 결과를 받는 사이 이동 또는 공개로 사본 하나가 바뀌면 같은 경로를 다시 조회해 12장 중 11장만 세는지 봅니다. 앞서 `98c3846dc`에서 추가한 시험의 기대값은 그대로입니다.

### 개발 서버에서 이전 사본 10만 장을 센 시간

개발 서버 mvr에서 커밋별로 한 번씩 같은 자료에 `survey`를 실행했습니다. 폴더 20개에 3바이트씩인 시험 파일을 5,000개씩 두었고 사본 기록은 비어 있었습니다. 매번 시작 전에 폴더를 한 번 돌아 10만 장임을 확인했습니다. 하루 한 번 점검과 같이 중단 여부를 물을 때마다 저장한 보관 기한을 다시 읽었습니다. 표의 시간에는 파일 준비와 사전 확인을 제외하고 `survey` 호출만 넣었습니다. 세 번 모두 10만 장과 폴더 20개가 일치하고 조사가 끝났음을 확인했습니다.

| 개발 서버 mvr 실행 | 조사 시간 | 중단 여부 확인 | 조사 시작 시 평균 부하(1분 / 5분 / 15분) |
|---|---:|---:|---|
| `3d6ab47f0` 한 번 확인 | 1.35084초 | 21회 | 8.75 / 6.15 / 7.78 |
| `796ccf937` 한 장씩 재확인 | 6.79152초 | 200,021회 | 9.26 / 6.44 / 7.85 |
| `90c4389d7` 묶음으로 재확인 | 0.21586초 | 1,501회 | 4.47 / 5.77 / 7.34 |

이번에는 첫 조회도 묶어서 처리했습니다. **두 번 확인하면서도 첫 버전에서 한 번 확인할 때보다 짧게 걸렸습니다.** 마지막 실행의 서버 부하가 더 낮았고 각 버전당 한 번씩만 측정한 결과입니다. 기록이 많은 DB, 실제 네트워크 드라이브와 고객 자료에서의 소요 시간은 측정하지 않았습니다.

### 시험 결과

개발 서버 mvr에서 `796ccf937`에 새 시험을 더해 조사와 업그레이드 안내만 실행했을 때 통과 8건, 실패 4건, 선택 밖 70건이었습니다. 51장에 중단 여부를 104번 물었고, 안내 시간 배분 두 경우와 재확인 종료 시각 한 경우가 실패했습니다. 실패한 시험은 다음과 같습니다.

```text
backend/tests/test_join_admin_2026_12_26.py::test_survey_asks_once_per_page_outside_the_lock
backend/tests/test_join_admin_2026_12_26.py::test_upgrade_notice_reserves_time_for_each_second_look[False]
backend/tests/test_join_admin_2026_12_26.py::test_upgrade_notice_reserves_time_for_each_second_look[True]
backend/tests/test_join_admin_2026_12_26.py::test_upgrade_notice_only_counts_completed_second_looks
```

수정 뒤 mvr에서 `-p no:mv_free_apps`로 같은 범위를 실행해 통과 12건, 선택 밖 70건이었습니다. 조회 중 바뀌는 경우 두 건을 더해 기본 환경에서 통과 14건, 선택 밖 70건이었습니다. 이 부분 실행과 위의 측정 세 건(각각 1건 통과)은 두 파일 전체 실행에 더하지 않습니다.

코드 `90c4389d7`에서 두 파일 전체를 개발 서버 mvr로 두 프로세스에서 실행했습니다. 시작 시 평균 부하는 3.85 / 5.51 / 7.22였고 사용 가능한 메모리는 116GiB였습니다.

| 개발 서버 mvr 실행 | 통과 | 실패 | 건너뜀 | 예상 실패 |
|---|---:|---:|---:|---:|
| `test_join_admin_2026_12_26.py` | 43 | 0 | 0 | 0 |
| `test_copy_retention_2026_12_22.py` | 41 | 0 | 0 | 0 |
| 합계 | 84 | 0 | 0 | 0 |

업그레이드 안내 시험과 가동 중인 라인 시험도 위 두 파일에 포함됩니다. 만료 사본을 지우는 과정과 공개 잠금을 바꾸지 않아 공개 대기 시간은 따로 다시 측정하지 않았습니다. 추가 병합과 전체 백엔드·웹·호스팅 시험은 하지 않았습니다. 작업 폴더와 임시 폴더에서 남은 실행 프로세스가 0개임을 확인한 뒤 `mvr --drop`으로 측정용 사본과 서버 작업 폴더를 정리했습니다.

## 뒤에 합칠 일과 확인하지 않은 범위

- 업그레이드 비교 작업의 다섯 가지를 남겼습니다. 이전 폴더가 없어져도 비공개 이름의 행과 수량을 유지하기, 점으로 시작하는 분류 이름의 처리, 업그레이드 전 백업 순환에서 마지막 성공 파일 보존, 복원·되돌리기 뒤 관리자가 다시 저장할 때까지 사본 기한 보류, 설명서 세 문장 보완입니다. 세 문장은 동일한 파일을 구별할 수 없는 한계, 새 버전 백업으로의 되돌리기 거절, 별도 백업 볼륨의 필요 공간입니다.
- 업그레이드 뒤 돌아가는 한 가지 방법, 업그레이드 전 백업 거절 때 서비스를 멈춰 두지 않는 처리도 다음 작업입니다. 복원 뒤 라인 키 처리(R13), DB 자체 백업 기능과 성공한 백업의 경고(R86·R87·R339와 백업 목록 작업), 현장 시간대, 배포 작업의 서비스 파일은 변경하지 않았습니다.
- 전체 백엔드 시험은 조정자가 합친 뒤 실행합니다. 실제 운영 장비, 실제 고객 자료, Windows 서비스 재설치 실행과 전원 차단은 확인하지 않았습니다. 호스팅 환경에서 알려진 서비스 제한 시험과 인증서 공급 시험도 이번 실행 범위에서 뺐습니다. 두 사람이 판정을 확인하는 제품 규칙과 호스팅 작업 정의는 바꾸지 않았습니다.
