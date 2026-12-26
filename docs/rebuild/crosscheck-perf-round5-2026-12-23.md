# 검사 처리량과 감시 폴더 수정의 5차 독립 검토

**아직 통합할 준비가 되지 않았습니다.** `f72d24697`에서 4차 시험의 예상 실패 표시를 뗀 여섯 건은 모두 원래 지적한 순서에서 통과했습니다. 그러나 감시 폴더에서 새 사진 한 장이 기록 없이 사라졌고, 중지 복구 중에는 대기 한 장을 남긴 채 총계 0장으로 끝났습니다. **이 분기에서 D8과 D13을 먼저 고쳐야 합니다.** 라인 변경을 합친 뒤에는 저장 직전 중지(D4)와 영역 변경 뒤 재전송(C10)에서도 합격을 막는지 확인해야 합니다.

## 4차 지적별 판정

`git diff -U0 b068b9be8 f72d24697 -- backend/tests/test_crosscheck_perf_round4_2026_12_23.py`에서 추가 0줄, 삭제 6줄을 확인했습니다. 삭제한 줄은 아래의 `해제` 여섯 함수 바로 위 `defect` 표시뿐입니다. 입력, 조건 분기, 단언은 그대로입니다. 표의 판정은 같은 위험을 다른 순서로도 확인한 결과입니다. 파일은 `backend/api/v2/`, `engine/`은 `backend/engine/` 기준이며 줄 번호는 `f72d24697` 기준입니다. 라인 두 파일은 `b068b9be8`부터 변경이 없습니다.

| 지적과 4차 시험 행 | 판정 | 커밋과 결정 코드 | 시험이 확인한 내용 |
|---|---|---|---|
| D6 해제 50 `test_reuse_after_both_classes_agree` | 해결 | `32612c40c` engine/stateless_graph.py:35–80, session_reuse.py:63–86,145–185, inspection.py:718–721,789–793 | 양쪽 표본의 답이 같아도 `RandomUniform`이 있어 재사용을 막습니다. 라인은 불합격이고 묶음의 두 번째 사진도 합격하지 않습니다. 밝은 불량을 추가하면 `differs`입니다. 첫 확인이 거절되면 4차 시험은 장수 확인을 건너뛰므로 5차에서 별도로 확인했습니다. |
| D7 해제 82 `test_sixth_defect_on_cold_accelerator` | 해결 | `32612c40c` acceleration.py:52,705,741–767,783–786 | 불량 여섯 장 모두 비교하고 여섯 번째도 새 세션 첫 답이 완화돼 `lenient_verdict`로 거절합니다. |
| D7 해제 305 `test_first_reference_answer_discarded` | 해결 | `32612c40c` acceleration.py:743–745,753–767, engine/inspection_session.py:375–394 | 기준의 첫 불합격을 가속 첫 답과 비교합니다. 두 번째 답끼리 같아도 완화를 거절합니다. 두 D7 시험 모두 거절에서 끝나므로 적용 차단은 별도 시험으로 확인했습니다. |
| D8 해제 128 `test_batch_on_coarse_file_clock` | 일부 해결·중대 | `1df0c9486` watch.py:349–358,475–499,505–531,569–571 | 사진이 남아 있는 동안 표시를 거둔 사실을 저장합니다. 같은 변경 시각을 주입해도 돌아온 표시에서 내용을 대조해 두 장이 됩니다. 하위 폴더가 통째로 빠지면 이 사실을 잊습니다. |
| D8 해제 153 `test_batch_unreadable_replacement_removed` | 일부 해결·중대 | `1df0c9486` watch.py:404–411,432–452,511–516,536–543,553–564 | 비교할 수 없으면 별도 접수로 기다립니다. 네 차례 읽기 실패 뒤에는 두 번째 행이 남습니다. 재시도 소진 전 제거한 경우도 감시 시험에서 따로 확인했습니다. 표시가 돌아온 것으로 인식해야 작동합니다. |
| D13 해제 186 `test_no_space_at_stop` | 일부 해결·중대 | `1df0c9486` watch.py:248–268,281–299, inspection.py:586–643,995–1008 | 첫 쓰기 실패를 되돌리고 다시 실패하면 사본 없는 재검 한 장으로 셉니다. 4차 시험은 총계만 보므로 별도 중지 시험에서 부분 파일 삭제, 처리 수, 결정 기록까지 확인했습니다. 복구 작업 초기 오류는 아래와 같습니다. |
| D4 유지 236 `test_line_stop_before_commit` | 일부 해결·중대 | `86a2e3bbb` inspection.py:849–859, `b068b9be8` line_inference.py:403–417,491–529 | 묶음은 저장 직전 중지를 확인합니다. 라인은 모델이 복구된 뒤에도 남아 있는 중지를 반영하지 않습니다. |
| C10 유지 259 `test_replay_and_new_request_after_exclusion` | 미해결·중대 | `b068b9be8` line_inference.py:464–484,606–637 | 영역을 바꾸면 새 키만 재검이고 기존 키는 합격입니다. |
| C5 유지 371 `test_replay_after_activity_write_failure` | 미해결·경미 | `b068b9be8` line_inference.py:591–606,672–674 | 불합격을 저장한 뒤 같은 키로 다시 보냅니다. 활동 갱신이 실패하면 저장한 답을 읽기 전에 오류가 납니다. 원장에 불합격이 남고 반대 판정은 없습니다. |
| D14 적용 이력, 3차 613 | 해결 | `32612c40c` acceleration.py:152–159,303–323,848–853,905–910,923–935 | 적용 자체가 사라졌습니다. 구형 승인 번호는 최근 10건과 별도로 남으며 번호로 원래 측정을 조회했습니다. |
| D21 처리 완료, 4차 209 | 해결 | `038210f61` inspection_counts.py:60–95,204–217, inspection.py:1732,2021–2031,2555–2562 | 사진 없는 중지 건도 총계와 재검 집계에 한 번 남습니다. 닫으면 재검 대기에서 빠지고 처리 완료에서만 조회됩니다. |

4차에서 이미 닫은 나머지 항목은 재판정 범위에서 제외했습니다. 다만 4차 파일을 전부 실행해 최초 등록 경쟁과 확인 실패(D3·D5), 비교 사진 변경(D6), 구형 지도 최초 조회(D19)도 확인했습니다. 구형 지도의 최초 조회 전 위치 변경은 여전히 구별하지 못합니다.

## 이 분기에서 다시 재현한 중대 두 건

### D8 · 묶음 폴더가 비었다 돌아오면 읽지 못한 사진이 사라집니다

5차 시험 `test_batch_directory_returns_after_empty_scan`에서 하위 폴더의 사진 A와 `.batch.ready`를 확인하고 A를 접수했습니다. 하위 폴더 전체를 밖으로 옮긴 뒤 **비어 있는 입력 폴더를 한 차례 확인**했습니다. 밖에서 같은 파일에 길이가 같은 다른 사진 B를 쓰고 수정 시각을 복원한 뒤 폴더를 원래 자리로 옮겼습니다. 표시 파일 자체의 속성은 바뀌지 않았습니다. 시계나 파일 번호를 조작하는 대역은 쓰지 않았습니다. B를 열 때만 읽기 오류를 주입하고 6초 간격으로 네 번 확인한 다음 폴더를 치우고 다시 확인했습니다.

결과는 **A 한 장, B의 대기·미검사·중복 건너뜀 모두 0건**입니다. `watch.py:385–386,455–456,475–490`은 대기 중인 이름만 누락 대상으로 잡고 사진을 찾은 경우에만 완료 행의 표시를 지웁니다. 빈 폴더를 확인해도 A의 표시가 남습니다. 돌아온 표시가 이전과 같아서 498행의 `back`은 거짓입니다. B의 변경 시각을 보고 읽기를 시도해도 515–516행에서 계속 넘어가고, 사라진 뒤에도 553–568행의 대상에 들지 않습니다.

완전히 읽은 범위에서 이전에 보이던 묶음이나 사진이 빠지면 그 사실을 저장해야 합니다. 다시 나타나면 표시 속성이 같아도 내용을 대조하고 읽지 못한 경우 독립된 대기 행을 만들어야 합니다. 하위 폴더 읽기 자체가 실패한 경우와 구분해야 합니다.

### D13 · 재시작 때 잠금 파일을 열지 못해도 중지가 끝납니다

5차 시험 `test_stop_resumed_with_unwritable_lock`에서 이름 바꾸기로 접수한 한 장이 대기할 때 중지했습니다. 기록 쓰기 실패와 서비스 종료를 겹쳐 `stopping` 및 대기 1장을 확인했습니다. 같은 저장 자료로 시작 시 실행하는 `resume_inspections`를 호출하고, 작업 원장은 쓸 수 있는 상태에서 해당 검사 폴더의 `.worker.lock` 쓰기 열기에만 읽기 전용 오류를 주었습니다. 실제 프로세스를 재시작하지 않고 종료 신호와 재개 함수를 사용했습니다.

결과는 **중지 완료(`aborted`), 총계 0, 처리 0, 대기 1, 결정 기록 0**입니다. 접수 행은 남습니다. `inspection.py:558–583,646–670`에서 잠금 파일을 여는 시점에는 검사 설정이 비어 있습니다. 예외 처리 1001–1008행은 `recipe.get("watch")`가 거짓이어서 `finish_stop`을 건너뛰고 곧바로 중지를 확정합니다. 이후 233–240행은 종료된 작업을 다시 시작하지 않습니다. 1747–1748행에서 대기 수는 여전히 1입니다.

설정을 읽기 전에는 중지 완료로 바꾸지 말아야 합니다. 작업 소유권을 얻고 접수·사진·결정 기록을 맞춘 뒤에만 확정해야 합니다. 설정을 읽은 뒤의 정상 경로는 한 번 즉시 다시 시도하고 이후 10초마다 재시도합니다. 시험에서는 간격을 줄여 저장 복구 후 완료를 확인했습니다. 종료 신호가 먼저 오면 그 경로는 중지를 보류합니다.

## 재사용 조건과 반례 탐색

`32612c40c`의 `engine/model_files.py:92–108,144–146,293–321`과 `engine/stateless_graph.py:18–80`을 대조했습니다. 읽어 둔 `.onnx`가 하나 이상이어야 하고 모든 그래프를 검사합니다. 노드의 도메인은 빈 값 또는 `ai.onnx`만 받습니다. 표준 도메인 버전이 없거나 최솟값이 11 미만인 경우, 파일 내 함수·학습 정보, 빈 그래프, 역직렬화 실패, 목록 밖 연산은 거절합니다. `g`와 `graphs` 속성을 재귀적으로 따라가므로 실행하지 않는 분기까지 포함합니다.

허용 목록 124개를 아래처럼 대조했습니다. **허용된 형태에서 난수를 뽑거나 이전 사진의 상태를 읽도록 정의된 연산은 찾지 못했습니다.**

| 검토한 연산 | 확인한 범위 |
|---|---|
| `Dropout BatchNormalization` | [Dropout](https://onnx.ai/onnx/operators/onnx__Dropout.html)은 학습 때 난수를 씁니다. 세 번째 입력 이름이 있으면 거짓 상수여도 차단합니다. [BatchNormalization](https://onnx.ai/onnx/operators/onnx__BatchNormalization.html)은 학습 속성이 켜졌거나 출력이 여럿이면 거절합니다. 남은 형태는 입력 통계를 읽습니다. |
| `If Loop Range CumSum` | 분기와 [반복](https://onnx.ai/onnx/operators/onnx__Loop.html)의 내부 노드도 검사합니다. 반복 중 전달값과 누계는 이번 호출의 입력에서 시작합니다. |
| `Constant ConstantOfShape EyeLike Identity Shape Cast CastLike DequantizeLinear QuantizeLinear OneHot` | 상수, 모양, 입력과 변환 인자를 사용합니다. |
| `Add Sub Mul Div Mod Pow Neg Abs Sign Ceil Floor Round Clip Reciprocal Sqrt Exp Log Sin Cos Tanh Acos Asin Atan Erf` | 원소별 산술과 함수입니다. |
| `And Or Xor Not Equal Greater GreaterOrEqual Less LessOrEqual IsInf IsNaN Where` | 현재 입력의 비교·논리·선택입니다. |
| `Celu Elu Gelu HardSigmoid HardSwish LeakyRelu Mish PRelu Relu Selu Sigmoid Softplus Softsign ThresholdedRelu Softmax LogSoftmax` | 입력과 주어진 축·계수로 계산합니다. |
| `Conv ConvTranspose Einsum Gemm MatMul GroupNormalization InstanceNormalization LRN LayerNormalization LpNormalization` | 가중치와 입력 안에서 계산하며 호출 사이에 통계 갱신을 요구하지 않습니다. |
| `AveragePool GlobalAveragePool GlobalMaxPool MaxPool GridSample Resize RoiAlign` | 이번 입력의 영역과 좌표를 사용합니다. |
| `Max Mean Min Sum ReduceL1 ReduceL2 ReduceLogSumExp ReduceMax ReduceMean ReduceMin ReduceProd ReduceSum ReduceSumSquare` | 합산 순서에 따른 수치 차이와 이전 사진의 상태를 구별했습니다. |
| `ArgMax ArgMin TopK Unique NonZero NonMaxSuppression Gather GatherElements GatherND ScatterElements ScatterND` | 선택·색인·갱신 대상은 이번 호출의 텐서입니다. 중복 색인과 동점의 해석은 별도 문제입니다. |
| `Compress Concat DepthToSpace Expand Flatten Pad Reshape Slice SpaceToDepth Split Squeeze Tile Transpose Trilu Unsqueeze` | 입력의 배치와 모양을 바꿉니다. |

엔진은 모듈명과 클래스명으로 확인합니다. `engine/getitune_runtime.py:36–42,69–73`의 분류기, `getitune_detection.py:36–57,79–85`의 검출기, `segmentation_runtime.py:71–96`의 분할기, `patch_runtime.py:41–55`의 타일 실행기를 읽었습니다. 검출기의 `overflow_score`는 스레드에 남지만 성공한 검출마다 이번 값으로 덮어씁니다. 이상 검사는 `5218357b4`의 `engine/patchcore_runtime.py:32–47`에서 첫 세션을 한 번만 꺼내고 다음 사진부터 새로 엽니다.

`session_reuse.py:42–44,63–86,128–185`에서 규칙 번호, 모델 해시, 실행 환경을 맞추고 최대 100장을 비교합니다. 재사용 두 번과 새 세션 한 번의 답이 같아야 하고, 같은 오류만 반복한 사진은 양쪽 장수에서 뺍니다. 다시 읽을 수 있는 불량과 양품이 각각 필요합니다. 5차 시험에서 검은 사진에 두 이름표를 주자 1장씩, 차이 0이어도 `RandomUniform` 때문에 `not_shown`이 됐습니다. 허용된 `If`와 `Loop` 그래프 두 개에 CPU로 A–B–A를 넣었습니다. B의 출력은 달랐고 A의 두 출력과 새 세션의 A 출력은 원소별로 같았습니다. 허용 검사를 통과하고 이전 사진 때문에 답이 바뀌는 반례는 확인하지 못했습니다.

**작성자가 열거한 한계만으로는 충분하지 않습니다.** 실행기·드라이버·커널 결함, GPU 반올림, 네 클래스에 나중에 추가되는 상태 외에도 다음은 이 검사로 보증할 수 없습니다.

- 연산 이름 검사는 모델 전체의 유효성 검사와 다릅니다. 지원 버전 상한, 자료형과 값 범위, [ScatterND](https://onnx.ai/onnx/operators/onnx__ScatterND.html)의 중복 색인 제약이나 [Cast](https://onnx.ai/onnx/operators/onnx__Cast.html)의 정의되지 않은 변환까지 검증하지 않습니다. 병렬 합산 순서와 반올림 문제는 CPU에도 있습니다. 이것만으로 사진 간 상태 의존을 입증할 수는 없습니다.
- 호출하는 전처리·후처리 및 라이브러리까지 코드가 같다는 보증은 없습니다. 규칙 번호는 수동으로 올리고, 환경 키는 실행기 버전과 기준 장치 정보만 사용합니다. `inspection.py:718–721,781–793`은 일단 재사용이 허용되면 같은 모델을 계속 쓰는 동안 매 사진마다 평가 파일이나 근거 철회를 다시 조회하지 않습니다. 근거 재조회에서 변경을 잡는 것과 이미 열린 실행의 즉시 중단은 구별해야 합니다.

## 가속 측정과 패키지

**새 버전의 서버에서 가속 답을 현장 판정으로 저장·집계·복사·전송하는 경로는 확인하지 못했습니다.** `engine/inspection_session.py:324–336,354–394`에서 매 호출마다 측정 문맥을 읽고 없으면 기준 세션으로 갑니다. 제품에서 이 문맥을 여는 곳은 `acceleration.py:708–719`입니다. 비교 결과의 건수와 사례는 측정 기록에 저장합니다(296–300,774–800행). 기준·가속의 첫 답 대조는 불량 우선 최대 100장입니다. 이후 사진에 대한 동등성 보증은 없습니다.

- 5차 시험에서 같은 세션의 측정값은 `[-99, 2]`였고 측정 뒤 그 세션과 새 세션은 모두 `[1, 2]`였습니다. 실제 측정 통과 뒤 적용은 409 `measurement_only`였습니다. 이전 승인 파일을 놓고 대역이 합격 쪽으로 점수를 바꾸도록 해도 라인은 두 번 불합격이었고 가속 세션은 한 번도 열지 않았습니다. `PUT`의 빈 실행 방식은 구형 승인만 삭제합니다. `inspection_evidence.py:17–60`의 판정 지문에서도 승인 파일은 빠집니다.
- 도우미의 조회 설명은 `backend/assistant/runtime.py:60`, `tool_help.py:127–128`에 있습니다. 적용을 요청해도 같은 서버 경로에서 거절합니다. 재개 시에는 `inspection.py:558–583,676–706`에서 다시 엽니다. **이미 구버전 코드로 실행 중인 프로세스**는 파일만 설치해도 메모리의 함수가 바뀌지 않습니다. 교체 시 구버전 작업 종료와 재시작이 전제입니다. 과거에 저장한 판정까지 재채점하는 변경은 없습니다. 실제 두 버전을 동시에 실행하지 않았습니다.
- 3차 `test_applied_check_falls_out_of_status`의 기존 목적은 적용 중인 확인이 최근 10건에서 밀려도 더 엄격해진 사진을 보여 주는 것이었습니다. `32612c40c`와 `467953f49`의 613–632행 변경으로 200 이후의 단언을 없앤 판단은 타당합니다. 활성 적용 상태가 생기지 않습니다. 5차 163행 시험은 구형 승인 후 새 이력 10개를 넣어 원래 측정이 목록에서 사라져도 승인 번호와 개별 조회가 남고 적용 효과가 없음을 확인합니다. 예전 화면의 사진 목록 자체는 보장하지 않습니다.

### 내보내기의 표시 범위 · 경미

모든 출력에 “비운영 검사 · 현장 판정 아님”이 붙지는 않습니다. `packages.py:218–231,347–354,381–384,426`에서 운영 모델 여부 등에 따라 표시를 선택합니다. `package_example.py:44–81,252–264`는 그 표시가 있는 모델만 판정 JSON에 전달합니다. 합성 분류기를 운영 지정한 경우와 지정 해제한 경우에 각각 패키지를 내려받고, 로컬 10장 비교를 통과시킨 뒤 출력 키를 확인했습니다. 가속기는 CPU 대역입니다.

| 내보낸 모델 | 메타데이터 | 기본·CPU 대체·가속 판정 JSON | 비교 보고서·`runtime-check.json` |
|---|---|---|---|
| 운영 모델 | 없음 | 세 경우 모두 없음 | 모두 없음 |
| 비운영 모델 | 있음 | 세 경우 모두 있음 | 모두 없음 |

`package_example.py:339–358`의 비교 보고서와 파일은 판정 결과가 아닙니다. 163–174,212–214행의 별도 PNG에도 해당 문구를 쓰지 않습니다. 두 패키지 모두 `suspendOK=true`였고 시험한 가속 답은 재검이었습니다. 패키지에 표시가 빠지는 범위와 압축 파일 밖에서 가속 답을 현장 합격으로 쓰는 문제를 구별했습니다. 후자는 재현하지 못했습니다.

## 남은 표시 10건과 라인 통합 순서

- **D4 · 3차와 4차, 중대.** 라인 저장 담당 변경을 기다리는 이유는 타당합니다. 5차 30행에서는 실제 합성 분류기가 합격을 계산한 뒤 다른 읽기에서 모델 교체를 확인하고 원래 파일을 복구했습니다. `model_binding.pass_stop`은 `model_files_changed`를 돌려주지만 응답과 결정 기록은 모두 합격입니다.
- **C10 · 2·3·4차, 중대.** 2차는 포함 영역을 줄이고, 3·4차는 제외 영역을 추가합니다. 5차 57행은 실제 합성 모델로 첫 합격을 얻고 제외 영역을 추가한 뒤 같은 사진을 보냈습니다. 새 키는 재검이고 기존 키는 합격입니다. 재전송에서 저장 당시 영역과 현재 영역을 대조해 재검 또는 재접수 요구로 막아야 합니다. 최초 저장을 고쳐도 재전송은 `record_line`을 거치지 않습니다.
- **C5 · 2·3·4차, 경미.** 활동 행 갱신 오류가 불합격 재전송을 막습니다. 2·3차의 DB 오류와 4차의 쓰기 오류가 모두 같은 순서입니다. 기존 응답과 사진의 일치 여부를 확인한 뒤 활동 기록 실패와 응답 전달을 분리하는 작업이므로 재전송 담당이 맞습니다. 위 세 항목 모두 통합 전 해결 여부를 다시 확인해야 합니다.
- **D8 · 3차 `[rename]`.** 최종 이름으로 바꾼 뒤 그 파일에 다시 쓰면 하드 링크도 바뀝니다(`watch_intake.py:52–74`). 첫 사진 대신 마지막 바이트 한 장만 남는 순서는 발신 규약 밖이므로 해제하지 않은 이유에 동의합니다. `docs/manual/administrator.md:406,410–412`는 임시 이름 사용과 확인 사이의 누락을 설명하지만 최종 파일에 제자리 쓰기를 금지한다는 경고는 명시하지 않습니다. 설명 보완은 경미합니다. 이번 묶음 표시 누락과는 다른 순서입니다.
- **D21 · 3차 `[all]`.** 세 판정 목록만 합치는 과거 시험의 기대가 맞지 않습니다. `web/src/screens/inspection/useRunRows.ts:185–205`는 처리 완료 건수가 있으면 `HANDLED`도 조회하고, 모르면 필터 없이 읽습니다. 4차 209행은 실제 API 네 목록과 결정 기록·CSV까지 확인합니다. 해당 표시는 제품 결함으로 세지 않았습니다.

제안한 라인 호출 위치는 타당합니다. **아직 구현하거나 실행하지 않았습니다.** 다음 순서를 지켜야 합니다.

1. `line_inference.py:197,280–281,586`의 판정 당시 모델 번호·파일 지문·지정 차수를 유지합니다. `record_line`의 프로젝트 잠금과 `begin immediate` 안에서 현재 상태를 읽습니다. 이어받은 사람 판정의 유효성, 표본 배정과 불합격 중지, 지정·영역·판정 규칙·양품 역할·변화 감지, `pass_invariant.enforce_line`과 철회한 근거 정리를 먼저 마칩니다(403–508행).
2. **여전히 모델 스스로 내린 합격에만** 같은 트랜잭션에서 현재 운영 모델의 지문을 얻어 `model_binding.pass_stop(state, item, current)`을 묻습니다(`model_binding.py:147–177`). 현재 파일을 읽지 못하거나 판정 당시 값이 없으면 확인 불가로 막습니다. 과거 값을 지금 값으로 채우지 않습니다. 중지 사유가 있으면 재검으로 바꾸고 `fieldAssignment.automaticPass`를 거둡니다. 모든 중지 사유에서 재검 사진을 남길 수 있도록 509–516행의 보관 조건을 점검해야 합니다.
3. 이미 내린 불합격·재검과 그 사유, 사람의 유효한 판정, 철회한 합격, 기존 표본 배정과 중지 기록을 되돌리지 않습니다. 이후 재검 분기, 시운전 롤백, 원장과 재전송용 기록 저장 순서를 지켜야 합니다(509–535행). 재전송에도 현재 상태를 별도로 적용해야 합니다. 라인 변경을 합친 뒤에는 지문 없는 대역으로 최초 합격을 만드는 옛 시험이 준비 단계에서 막히지 않는지 확인하십시오. 5차 D4·C10은 실제 파일 지문이 있는 모델을 씁니다.

## 실행 기록과 한계

모두 로컬 `mvl`에서 한 번에 pytest 프로세스 하나로 실행했습니다. 아래는 실행별 수치이며 중복 실행을 합산하지 않았습니다.

| 실행 | 통과 | 예상 실패 | 건너뜀 | 실패 |
|---|---:|---:|---:|---:|
| 기존 시험 선택 | 104 | 10 | 0 | 0 |
| 5차 초안 | 1 | 3 | 0 | 1 |
| 초안 중지 한 건 반복, `-p no:mv_free_apps` | 0 | 0 | 0 | 1 |
| 재개 순서 수정 후 | 1 | 4 | 0 | 0 |
| 5차 작성 중 8건과 임시 패키지 확인 2건 | 6 | 4 | 0 | 0 |
| 5차 9건, `-p no:mv_free_apps` | 5 | 4 | 0 | 0 |
| 최종 기존 선택과 5차 전체 | **109** | **14** | **0** | **0** |
| 최종 5차 단독, `-p no:mv_free_apps` | 5 | 4 | 0 | 0 |

초안에서 두 차례 실패한 항목은 `backend/tests/test_crosscheck_perf_round5_2026_12_23.py::test_stop_resumed_with_unwritable_lock`의 엄격한 예상 밖 통과였습니다. 준비 중 상태 GET이 먼저 작업을 재개했습니다(`inspection.py:1442–1446,1896`). 상태를 직접 읽은 뒤 시작 시 재개 함수를 한 번만 부르도록 새 시험을 고쳤습니다. 플러그인 유무에 따른 결과 차이는 없었습니다. 최종 5차에서 `defect`는 마지막 비교의 `Difference`만 예상 실패로 인정하며 준비 오류나 예상 밖 통과는 실패합니다.

최종 선택은 `backend/tests/`에서 4·5차 파일, `test_watch_replaced_photos.py`, `test_stop_numbers_2026_12_23.py` 전체와 `test_stateless_graph_2026_12_23.py`에서 학습을 부르는 `test_the_card_names_the_operator_and_a_proof_needs_the_present_rule`을 제외한 전부입니다. 2·3차는 아래 표시가 남은 함수들만 골랐고 매개변수의 다른 경우도 실행했습니다. 3차 `test_applied_check_falls_out_of_status`는 준비 과정에서 학습하므로 차이만 읽고 5차 합성 모델로 대체 확인했습니다. 패키지 확인용 임시 시험은 제거했습니다.

최종 예상 실패 목록은 다음과 같습니다.

```text
backend/tests/test_crosscheck_perf_round2_2026_12_22.py::test_status_write_does_not_prevent_replay
backend/tests/test_crosscheck_perf_round2_2026_12_22.py::test_region_changed_after_pass
backend/tests/test_crosscheck_perf_round3_2026_12_22.py::test_line_commit_observes_model_stop
backend/tests/test_crosscheck_perf_round3_2026_12_22.py::test_replay_on_activity_update_error
backend/tests/test_crosscheck_perf_round3_2026_12_22.py::test_replay_after_excluding_part_of_photo
backend/tests/test_crosscheck_perf_round3_2026_12_22.py::test_in_place_same_mtime[rename]
backend/tests/test_crosscheck_perf_round3_2026_12_22.py::test_handled_row_for_the_review_screen[all]
backend/tests/test_crosscheck_perf_round4_2026_12_23.py::test_line_stop_before_commit
backend/tests/test_crosscheck_perf_round4_2026_12_23.py::test_replay_after_activity_write_failure
backend/tests/test_crosscheck_perf_round4_2026_12_23.py::test_replay_and_new_request_after_exclusion
backend/tests/test_crosscheck_perf_round5_2026_12_23.py::test_stop_after_scoring_blocks_both_ledger_and_reply
backend/tests/test_crosscheck_perf_round5_2026_12_23.py::test_replay_after_exclusion_with_real_classifier
backend/tests/test_crosscheck_perf_round5_2026_12_23.py::test_batch_directory_returns_after_empty_scan
backend/tests/test_crosscheck_perf_round5_2026_12_23.py::test_stop_resumed_with_unwritable_lock
```

전체 백엔드, 학습, 개발 서버, 원격 CI, 웹 단위 시험과 브라우저, 실제 가속기·카메라·네트워크 저장 장치·외부 통지, 통합 라인은 실행하지 않았습니다. 화면은 코드만 읽었습니다. 로컬 전용 지시에 따라 개발 서버 체크아웃을 만들거나 삭제하지 않았습니다. 위 여덟 실행의 래퍼와 pytest가 모두 종료됐고 프로세스 목록에 남은 실행은 없었습니다. 제품 코드와 기존 시험은 바꾸지 않았습니다.
