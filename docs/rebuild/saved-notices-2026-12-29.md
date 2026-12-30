# S526 저장 응답과 알림
저장 알림을 요청마다 따로 연결했습니다. 서버가 답하면 바로 알리고, 다시 보낼 위험이 있는 버튼은 새 목록이 올 때까지 잠급니다.

| 훅 | 기다리는 화면과 동작 | 처리 |
|---|---|---|
| useAnomalyGroup | 분류판의 사진 묶음 저장 알림 | 저장한 묶음을 반영하고 학습 계획은 따로 읽음 |
| useAnomalyChange | AnomalyReview 기준 알림, PassEvidence 사유 창과 오류 | 즉시 알리고 결과가 올 때까지 잠금 |
| usePassTargets, useSaveFieldSettings | ProjectSettings가 저장 결과를 기다려 초안을 지우거나 오류 표시 | 응답으로 기준을 반영하고 결과와 오류 후 조회는 따로 진행 |
| useReviewThreshold | 두 결과 카드의 기준 알림 | 기존에 응답 때 알리고 새 결과까지 잠금 |
| useImportPhotos | 직접 호출하는 화면 없음 | 유지 |
| useSaveAnnotation, useSaveMask | useBoxEdits는 저장을 기다림, SegmentationEditor는 저장 시각과 다음 사진, 마스크 이력은 되돌리기 | 이전 읽기 취소와 저장본 반영만 기다려 유지 |
| useRemoveDuplicates | DuplicatePairs가 완료 알림과 서랍 닫기 또는 실패 표시 | 재조회 전 알림, 실패 때 서랍 유지 |
| useStartInspection, useStartWatch, useBuildModelPackage | 검사 시작·감시·패키지의 기준 변경 오류 | 오류부터 표시하고 기준 확인까지 재시도 잠금 |
| useDescribeModel | useModelDescriptions가 이름·메모 초안을 지우고 알림 | 즉시 알리고 목록까지 잠금 |
| useSetAlertMail, useSetWebhook | 알림 설정의 주소·서명 키·중지 안내와 오류 | 응답에 맞춰 표시, 실패 때 입력 유지 |
| useSetEnhancementRecipe | RecipeStudio와 RecipeStatus의 저장 오류 | 오류부터 표시하고 복원 방식 확인까지 잠금 |
| useReleaseReservation | QueueReservations의 해제 결과와 사유 창 | 응답 때 성공한 창만 닫고 목록까지 잠금 |
| useSetGpuSettings, useSaveLineOriginals | 장치·라인 원본 설정 초안과 저장 안내 | 저장값을 반영하고 상태는 따로 읽음 |
| useFolderMutation (서버 폴더 등록·이름 변경·확인·해제·사본 처리 후 해제, 허용 경로 추가·삭제) | FoldersPanel과 AllowedFolders의 입력 지우기, 창 닫기, 처리 안내 | 응답 때 처리하고 최신 목록으로 일치 여부 확인 |
| useUndoLabels | 분류판의 되돌린 수와 크게 보기의 사진 복귀 | 즉시 알리고 사진 목록까지 잠금 |
| useSetRetention | StoragePanel의 보관 수와 초안 | 이전 읽기만 취소하고 저장값을 바로 써서 유지 |
| useConfigureInferenceKey | LineKeysPanel의 설정 창, 초점, 저장 안내 | 창을 닫고 즉시 알린 뒤 목록까지 재편집 잠금 |
| usePretrainedActions | PretrainedPanel의 파일 전송·버리기·승인 | 오류는 즉시, 성공은 전송 번호와 승인 기록 대조 후 표시 |
| useApplyPhotoInfo | PhotoInfoDrawer의 알림과 창 닫기 | 즉시 처리, 실패 때 입력 유지 |
| useAssignPhotos, useUndoAssignment | PhotoWork의 맡기기 창, 되돌리기와 결과 | 응답 때 알리고 목록까지 잠금 |
| useExcludePhotos, useRestorePhotos, usePurgeExcluded | PhotoWork의 제외·되돌리기·삭제 알림과 선택 해제 | 즉시 처리하고 목록까지 잠금 |

범위 밖인 TodayQueue.tsx:381,524는 담당 해제 안내가 늦습니다. LineReview.tsx:108,133과 hooks.ts:853(useResolveWrongPhoto, 기준 커밋)은 오류가 늦어질 수 있습니다.

## 개발 서버 mvr 시험 (통과 / 건너뜀 / 실패)
- 기준 013bed710에 시험만 추가한 class-board 1366×768 ‘이름표를 되돌리면 사진 목록을 다시 읽는 중에도 바로 알린다’ 0/0/1. 수정 후 두 크기 2/0/0. 1366×768과 1920×1080 원본 화면에서 목록을 기다리는 동안 12장 알림과 비어 있는 칸을 확인했습니다.
- c618eff486 실제 서버 26개 파일 278/1/2. 게시자 원본 파일이 필요한 1건은 건너뛰었습니다. 실패한 admin-setup 두 건은 다음과 같습니다.
- ‘다른 파일은 나누어 받고, 멈췄다 이어 올려도 전체 해시가 달라 설치하지 않고 지운다’에서 멈춤 안내가 두 번 나와 남은 용량은 조회 후 표시했습니다.
- ‘받은 파일을 지울 수 없으면 같은 전송을 찾아 정리하고 불일치한 파일의 승인을 권하지 않는다’에서 시험이 잠긴 입력란에 파일을 넣어, 선택 가능 여부를 먼저 확인했습니다.
- 최종 웹 7a71f41d1e 타입 검사·린트 통과, 단위 337개 파일 3116/0/0 (새 조회를 늦추고 화면을 닫는 경우 포함 66건).
- 같은 웹에서 대역 32개 파일 255/31/0 (화면 촬영 전용 제외), 팀 6개 파일 27/1/0 (별도 설치 필요).
- 최종 웹 실제 서버 재검은 admin-setup·allowed-folders·class-board·folders·line-keys 108/1/0, alert-mail·line·queue-recovery·sf-admin 25/0/0입니다. 앞서 통과한 나머지 17개 파일은 마지막 수정 뒤 반복하지 않았습니다.
- 실제 서버에서 한 번만 실행한 파일은 apply, criterion-change, enhancement, evaluation-sheet, journey, lifecycle, line-originals, model-description, organize, photo-import-checks, photo-work, result-fixes, setting-criteria, start-folders, training, training-curves, watch-markers입니다.
- 호스팅 검사와 백엔드 전체 시험은 실행하지 않았습니다. 시험용 웹·팀·API 서버와 수신기, 브라우저, 학습 작업은 종료됐습니다. 작업 폴더와 임시 폴더의 잔여 프로세스와 사용 포트가 없음을 확인하고 mvr --drop으로 정리했습니다.
