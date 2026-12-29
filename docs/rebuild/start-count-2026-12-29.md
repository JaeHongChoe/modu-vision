# 서버를 다시 켰을 때 표본 집계를 확인하는 방법

**측정 조건 정정(2026-12-29)** 아래 표의 100만 건 9.38초와 10만 건 1.09초는 판정 기록만 늘리고 부품 집계에는 처음 사진 4장의 이름 12개만 남은 원장으로 잰 값이다. ‘최종’은 당시 병합한 코드로 실행한 시점을 뜻한다. 이 수치로 모든 부품을 집계한 프로젝트의 시작 시간이나 대조 시간을 판단할 수 없다.

세 규칙의 판정 100만 건을 모두 집계한 원장(부품 98만 개, 이름 300만 개)에서 같은 10번 시험을 다시 실행했다. 개발 서버 부하 23.20~38.04에서 12.68초에 열렸고 추가 대조에 440.86초가 걸렸다. 라인 최장은 3.35초였다. 대조가 쓰기 잠금을 기다리는 시간을 줄인 뒤 부하 22.22~43.70에서 11.43초에 열렸고 추가 대조는 343.11초, 라인 최장은 1.076초였다. [전체 집계 원장 측정과 업데이트 첫 시작](start-with-complete-counts-2026-12-29.md)에 재측정 조건과 남은 문제를 적었다.

병합 전 같은 종류의 CPU로 네 번씩 비교했을 때 100만 건의 일반 시작은 148.29~151.40초에서 9.83~10.15초로 줄었다. 이 네 번의 시작과 대조에서 라인 최장 응답은 0.909초였다. 10만 건에서는 13.82~17.29초가 1.00~1.33초로 줄었다. CPU 종류를 섞어 쓴 다른 네 번은 100만 건에서 15.49~18.26초가 걸려 시작 기준 15초를 넘었다. 각 회차의 부하와 초 단위 기록은 아래 표에 있다.

## 작업자가 보는 변화

서버는 먼저 읽지 못하는 판정 기록을 따로 보관하고, 이전 판정을 이어받은 합격을 끝내고, 검사 결과와 판정 기록을 맞춘다. 이때는 프로젝트를 여는 즉시 진행 상황을 알려 준다(503). 요청이 직접 대조를 시작한 경우에는 라인에서 최대 0.5초, 화면에서 최대 1.5초까지 같은 작업을 기다린다.

이 과정에서 새로 쓰거나 바꾼 판정만 다시 센다. 읽지 못해 재검으로 바꾼 기록은 예전에 어느 표본에 들어 있었는지도 확인한다. 마지막 값으로 정책을 갱신하고 실제로 달라진 합격 조건을 한 번 알린다. 집계표 일부가 없거나 형식이 옛날 것이거나 변경된 기록의 번호가 없으면 해당 규칙만 이때 다시 만든다. 이 경우에는 처음부터 진행 상황을 알리지만 더 오래 걸릴 수 있다.

표본 규칙의 기록이 5,000건 이하면 나머지 확인도 이때 끝낸다. 5,000건을 넘으면 검사와 사람의 판정을 먼저 받는다. 원래 자동으로 합격할 새 사진에는 다음 문구가 보인다.

> 서버를 다시 켠 뒤 표본 집계를 판정 기록과 대조하고 있습니다. 대조가 끝날 때까지 합격 후보를 재검으로 보냅니다.

불합격은 그대로다. 확인 중이라는 이유만으로 정책을 바꾸거나 알림을 보내거나 이미 합격한 사진을 옮기지 않는다. 확인 도중 사람이 실제 누락을 확인하면 즉시 집계하고 자동 합격을 중단한 이유를 알린다. 다른 표본 규칙의 누락도 같은 모델의 합격을 막을 수 있어 프로젝트의 대조가 끝날 때까지 새 자동 합격을 보류한다.

## 기록을 확인하는 순서

1. 기록 번호 순으로 원장과 집계에 보관한 행을 함께 읽는다. 양쪽 중 한 곳에만 있는 행, 판정과 이력, 사진과 묶음, 집계에 쓰는 값과 순서가 다른 행을 찾는다.
2. 한 부품으로 묶인 사진들이 실제로 이어지고, 그 사진의 모든 이름이 같은 부품을 가리키는지 확인한다. 부품별 값을 사진에서 구하고, 규칙별 합계를 부품에서 구한 뒤 화면에 쓰는 요약과 맞춘다.
3. 차이가 있으면 쓰기 전에 다시 읽는다. 해당 행이나 부품만 고치며, 합계를 내는 도중에 사람이 바꾼 값은 같은 쓰기 안에 남긴다. 이미 더한 부품의 변동만 합계에 보태서 같은 판정을 두 번 세지 않는다.
4. 별도 연결로 읽는다. 개발 서버의 실측 원장은 SQLite의 `delete` 모드였다. 읽는 동안 쓰기 완료가 늦어질 수 있어 읽기 트랜잭션를 끝낸 다음에 쉰다. 40밀리초를 기준으로 기록 또는 부품 사이에서 끊고, 일한 시간 이상 쉰다. 한 부품 자체가 아주 크거나 저장 장치가 멈춘 경우까지 50밀리초를 보장하지는 못한다. 한 부품의 연결 관계를 확인할 때에는 해당 부품의 사진 번호와 묶음 이름을 메모리에 둔다.
5. 서비스가 끝나면 구간 사이에서 멈춘다. 원장이 바뀌거나 읽을 수 없게 되면 새 원장에서 처음부터 다시 확인한다. 한 검사만 다시 읽으라는 요청은 다른 기록의 확인을 되돌리지 않는다.

## 추가로 확인한 다섯 가지

1. 첫 부품에 사람이 확인한 놓침이 1건 있었는데 쓰기를 마치기 전에 합계 대조를 시작하면 이전 코드가 0건으로 덮어썼다. 이제 쓰기 잠금을 잡고 합계 변경 기록을 시작해 1건과 자동 합격 중단이 유지된다.
2. 기록, 부품, 합계를 읽을 때 각각 0.5초 넘게 파일을 잠그면 프로젝트가 다시 준비 중이 됐다. 이제 잠긴 구간만 최대 5초 간격으로 재시도한다. 보정과 합계, 최종 저장에서 실패한 트랜잭션의 중간값도 버린다.
3. 예외가 반복되면 프로젝트를 다시 막았다. 이제 프로젝트는 열어 두고 새 자동 합격만 보류한다. 규칙을 다시 만들었으면 1초 후에 그 목록을 새로 읽고, 다른 오류는 한 줄을 기록한 뒤 1분, 2분, 4분 순으로 최대 30분 간격으로 대조만 다시 한다. 시험에서는 두 번 실패한 뒤 스스로 확인을 마쳤다.
4. 시각이 정수 범위를 넘으면 SQLite에 넣을 때 중단됐다. 접수·배정·표본 기한의 64비트 밖 정수를 양쪽 집계에서 같은 실수로 읽고 절댓값을 10의 300제곱까지로 제한했다. 큰 정수 4종에서 시작과 대조의 결과가 전체 집계와 같았다.
5. 확인할 검사 수를 아직 모를 때는 업그레이드와 0/0건 대신 서버 시작 안내를 보여 준다. 검사 수를 알게 되면 기존 진행 안내로 바뀐다.

## 개발 서버 측정(초기 사진만 집계된 이전 자료)

`mvr`로 개발 서버에서 `bench_scale_2026_12_28.py` 10번을 실행했다. 60일, 모델 3개, 사람의 합격 10%, 불합격 2%인 합성 원장이다. CPU 여섯 개에 고정했고 예측 결과를 고정한 팀 서버 시험 클라이언트로 측정했다. 네트워크와 모델 연산은 포함하지 않는다. 긴 측정은 시험 대기열 밖에서 한 번에 한 프로세스만 실행했다. 새 앱에서 프로젝트 대조를 시작해 끝날 때까지 라인 요청을 반복했다. 기록 수는 최초 원장 기준이다. 같은 원장에서 반복할 때 직전 측정 중 판정한 사진도 남는다.

이전 방식은 대조를 끝내야 프로젝트가 열렸다. 아래 표에서 이전 방식의 집계는 시작 시간에 포함된 `finish`이고, 변경 뒤의 대조는 프로젝트가 열린 뒤에 추가로 걸린 시간이다. 라인 최장은 대조 시작부터 끝까지 503과 429를 포함한 모든 응답 가운데 가장 늦은 값이다. 운영 화면은 대조 중 `operations-status`를 열 번 읽은 최장 시간이다. 메모리는 프로세스 RSS를 시작 전, 측정 중 최대, 종료 직후 순으로 적었다. 시간 단위는 초, 메모리 단위는 MiB, 부하는 개발 서버의 1분 평균이다.

표에서 100만 건의 ‘변경 뒤’는 부하가 낮은 논리 CPU 여섯 개를 뽑았지만 두 종류의 코어가 섞인 경우다. ‘동일 조건 추가’는 이전 측정과 같은 종류의 물리 코어 여섯 개에 하나씩 고정했다. 변경 뒤 10만 건도 이 여섯 개에서 쟀다. 시작·종료 RSS는 앱을 다시 열 때마다 따로 쟀으므로 여러 번 연 앱의 메모리가 시작 전에 이미 쌓여 있을 수 있다. 최대값은 50밀리초 간격 표본과 종료값 중 가장 큰 값이다.

| 건수 | 방식 | 부하(시작 / 최대 / 끝) | 열릴 때까지 | 집계 또는 대조 | 라인 최장 | 운영 최장 | 200 / 503 / 429 | RSS |
|---|---|---|---:|---:|---:|---:|---|---|
| 10만 | 이전 재요청 | 14.88 / 15.73 | 19.376 | 17.261 | 3.036 | 해당 없음 | 1 / 45 / 0 | 750.6 / 1174.4 / 925.4 |
| 10만 | 이전 | 15.11 / 12.35 | 17.290 | 15.530 | 3.027 | 해당 없음 | 0 / 43 / 0 | 956.1 / 1238.5 / 1013.9 |
| 10만 | 이전 | 12.35 / 10.14 | 13.817 | 12.443 | 3.026 | 해당 없음 | 0 / 32 / 0 | 1054.7 / 1301.1 / 1105.4 |
| 10만 | 이전 | 10.14 / 8.56 | 13.879 | 12.534 | 3.031 | 해당 없음 | 0 / 17 / 17 | 1143.9 / 1360.9 / 1178.3 |
| 10만 | 이전 | 8.56 / 7.59 | 14.243 | 12.874 | 3.835 | 해당 없음 | 0 / 26 / 9 | 1218.3 / 1417.1 / 1240.3 |
| 100만 | 이전 재요청 | 4.31 / 6.59 | 141.115 | 127.576 | 4.157 | 해당 없음 | 0 / 288 / 123 | 749.6 / 5135.1 / 2144.2 |
| 100만 | 이전 | 6.30 / 2.92 | 148.341 | 134.986 | 4.172 | 해당 없음 | 0 / 313 / 118 | 1845.5 / 5398.9 / 2521.6 |
| 100만 | 이전 | 2.77 / 3.08 | 151.398 | 138.273 | 4.722 | 해당 없음 | 0 / 297 / 147 | 2384.4 / 5479.5 / 2868.9 |
| 100만 | 이전 | 3.08 / 2.55 | 148.420 | 135.053 | 3.904 | 해당 없음 | 0 / 303 / 129 | 2761.3 / 5339.3 / 3135.2 |
| 100만 | 이전 | 2.55 / 1.60 | 148.295 | 135.197 | 4.181 | 해당 없음 | 0 / 291 / 139 | 3060.7 / 5584.6 / 3385.4 |
| 10만 | 변경 뒤 | 7.21 / 7.21 / 6.03 | 1.168 | 22.061 | 0.175 | 0.039 | 56 / 4 / 0 | 746.7 / 761.6 / 761.6 |
| 10만 | 변경 뒤 | 6.03 / 6.18 / 5.20 | 0.999 | 26.317 | 0.171 | 0.060 | 66 / 4 / 0 | 825.8 / 829.1 / 829.1 |
| 10만 | 변경 뒤 | 5.20 / 5.20 / 4.73 | 1.326 | 23.869 | 0.366 | 0.106 | 60 / 4 / 0 | 884.5 / 884.9 / 884.9 |
| 10만 | 변경 뒤 | 4.73 / 9.43 / 9.39 | 1.148 | 32.052 | 0.172 | 0.114 | 51 / 5 / 46 | 940.4 / 941.0 / 941.0 |
| 100만 | 변경 뒤 | 8.46 / 8.89 / 4.77 | 18.265 | 331.627 | 0.474 | 0.049 | 544 / 67 / 0 | 747.3 / 763.6 / 763.6 |
| 100만 | 변경 뒤 | 4.77 / 5.04 / 4.88 | 17.915 | 336.934 | 0.507 | 0.063 | 557 / 66 / 39 | 828.4 / 835.8 / 835.8 |
| 100만 | 변경 뒤 | 4.88 / 6.71 / 6.66 | 15.490 | 346.405 | 0.577 | 0.084 | 573 / 57 / 19 | 892.8 / 900.6 / 900.6 |
| 100만 | 변경 뒤 | 6.53 / 21.66 / 21.66 | 18.156 | 323.263 | 0.866 | 0.065 | 516 / 68 / 35 | 956.9 / 957.2 / 957.2 |
| 100만 | 동일 조건 추가 | 8.45 / 10.91 / 7.28 | 9.974 | 287.170 | 0.740 | 0.120 | 504 / 37 / 0 | 746.4 / 762.4 / 762.4 |
| 100만 | 동일 조건 추가 | 7.28 / 8.75 / 5.48 | 9.907 | 253.265 | 0.540 | 0.066 | 447 / 37 / 9 | 828.5 / 834.4 / 834.4 |
| 100만 | 동일 조건 추가 | 6.96 / 17.55 / 14.76 | 10.150 | 310.561 | 0.909 | 0.063 | 520 / 37 / 4 | 904.7 / 912.6 / 912.6 |
| 100만 | 동일 조건 추가 | 14.76 / 14.76 / 8.43 | 9.832 | 274.609 | 0.547 | 0.079 | 483 / 37 / 6 | 968.8 / 969.1 / 969.1 |
| 100만 | 이전 재현 | 7.53 / 4.49 | 154.497 | 141.067 | 5.643 | 해당 없음 | 0 / 356 / 98 | 746.3 / 5144.2 / 1924.2 |

이전 방식은 시작과 끝의 부하만 기록했다. 변경 뒤의 최대 부하는 라인 응답 때마다 기록한 값 가운데 가장 큰 값이다. 재요청은 `ask_again`을 호출한 경우이며, 나머지는 이 호출 없이 시작했다. 아래는 일반 시작에서 단계별로 잰 시간이다. 기타는 전체 시간에서 각 단계 시간을 뺀 값이다.

| 건수 | 방식 | 부하(시작 / 최대 / 끝) | 분리 | 이어받은 합격 종료 | 색인 누락 | 미등록 검사 | 달라진 판정 | 라인 이력 | 표본 반영 | 기타 |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 10만 | 이전 | 15.11 / 12.35 | 0.5225 | 0.0007 | 0.4976 | <0.0001 | <0.0001 | 0.6786 | 15.5297 | 0.0605 |
| 10만 | 이전 | 12.35 / 10.14 | 0.5329 | 0.0006 | 0.3855 | <0.0001 | <0.0001 | 0.4017 | 12.4433 | 0.0532 |
| 10만 | 이전 | 10.14 / 8.56 | 0.5218 | 0.0007 | 0.3789 | <0.0001 | <0.0001 | 0.3959 | 12.5342 | 0.0474 |
| 10만 | 이전 | 8.56 / 7.59 | 0.5267 | 0.0006 | 0.3815 | <0.0001 | <0.0001 | 0.4077 | 12.8742 | 0.0526 |
| 100만 | 이전 | 6.30 / 2.92 | 5.2062 | 0.0006 | 3.9642 | <0.0001 | <0.0001 | 4.0581 | 134.9861 | 0.1256 |
| 100만 | 이전 | 2.77 / 3.08 | 5.1520 | 0.0007 | 3.8199 | <0.0001 | <0.0001 | 4.0504 | 138.2727 | 0.1025 |
| 100만 | 이전 | 3.08 / 2.55 | 5.2549 | 0.0007 | 3.8508 | <0.0001 | <0.0001 | 4.1356 | 135.0526 | 0.1250 |
| 100만 | 이전 | 2.55 / 1.60 | 5.1377 | 0.0006 | 3.7809 | <0.0001 | <0.0001 | 4.0472 | 135.1971 | 0.1313 |
| 10만 | 변경 뒤 | 7.21 / 7.21 / 6.03 | 0.5855 | 0.0007 | 0.0001 | <0.0001 | <0.0001 | 0.4046 | 0.0042 | 0.1733 |
| 10만 | 변경 뒤 | 6.03 / 6.18 / 5.20 | 0.5221 | 0.0007 | 0.0001 | <0.0001 | <0.0001 | 0.4262 | 0.0042 | 0.0460 |
| 10만 | 변경 뒤 | 5.20 / 5.20 / 4.73 | 0.5164 | 0.0007 | 0.0001 | <0.0001 | <0.0001 | 0.7711 | 0.0042 | 0.0335 |
| 10만 | 변경 뒤 | 4.73 / 9.43 / 9.39 | 0.6411 | 0.0007 | 0.0002 | <0.0001 | <0.0001 | 0.4449 | 0.0058 | 0.0554 |
| 100만 | 변경 뒤 | 8.46 / 8.89 / 4.77 | 10.7464 | 0.0010 | 0.0002 | <0.0001 | <0.0001 | 7.3815 | 0.0603 | 0.0755 |
| 100만 | 변경 뒤 | 4.77 / 5.04 / 4.88 | 10.5429 | 0.0010 | 0.0003 | <0.0001 | <0.0001 | 7.1668 | 0.0618 | 0.1416 |
| 100만 | 변경 뒤 | 4.88 / 6.71 / 6.66 | 8.7010 | 0.0010 | 0.0005 | <0.0001 | <0.0001 | 6.6678 | 0.0591 | 0.0602 |
| 100만 | 변경 뒤 | 6.53 / 21.66 / 21.66 | 10.7964 | 0.0010 | 0.0006 | <0.0001 | <0.0001 | 7.2544 | 0.0597 | 0.0438 |
| 100만 | 동일 조건 추가 | 8.45 / 10.91 / 7.28 | 5.5115 | 0.0007 | 0.0001 | <0.0001 | <0.0001 | 4.3477 | 0.0461 | 0.0681 |
| 100만 | 동일 조건 추가 | 7.28 / 8.75 / 5.48 | 5.3688 | 0.0009 | 0.0003 | <0.0001 | <0.0001 | 4.4549 | 0.0386 | 0.0429 |
| 100만 | 동일 조건 추가 | 6.96 / 17.55 / 14.76 | 5.9197 | 0.0007 | 0.0003 | <0.0001 | <0.0001 | 4.1402 | 0.0360 | 0.0527 |
| 100만 | 동일 조건 추가 | 14.76 / 14.76 / 8.43 | 5.4988 | 0.0007 | 0.0004 | <0.0001 | <0.0001 | 4.2554 | 0.0375 | 0.0395 |

### 병합 뒤 최종 확인

지정된 통합본 `013931c681`을 `32a8d306a9`에서 병합했다. 병합 직후 10만 건 측정 때는 지정한 CPU 일부가 이미 사용 중이었다. 진행 상태 응답을 고친 `fef0ecb885`에서 여유 있는 물리 코어 여섯 개를 골라 두 규모를 다시 확인했다. 위와 같은 개발 서버의 같은 10번 시험이며 대조 중 운영 화면을 회차마다 열 번 열어 모두 200 응답을 받았다.

| 건수 | 시점 | 부하(시작 / 최대 / 끝) | 열릴 때까지 | 추가 대조 | 라인 최장 | 운영 최장 | 200 / 503 / 429 | RSS |
|---|---|---|---:|---:|---:|---:|---|---|
| 10만 | 병합 직후 | 20.43 / 20.63 / 19.43 | 1.282 | 32.965 | 0.239 | 0.094 | 80 / 5 / 0 | 763.3 / 781.2 / 781.2 |
| 10만 | 최종 | 3.73 / 3.73 / 3.10 | 1.086 | 22.291 | 0.169 | 0.045 | 56 / 4 / 0 | 748.2 / 766.0 / 766.0 |
| 100만 | 최종 | 1.05 / 5.66 / 4.12 | 9.384 | 237.881 | 0.411 | 0.060 | 464 / 35 / 0 | 748.0 / 766.8 / 766.8 |

| 건수 | 시점 | 부하(시작 / 최대 / 끝) | 분리 | 이어받은 합격 종료 | 색인 누락 | 미등록 검사 | 달라진 판정 | 라인 이력 | 표본 반영 | 기타 |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 10만 | 병합 직후 | 20.43 / 20.63 / 19.43 | 0.6491 | 0.0007 | 0.0001 | <0.0001 | <0.0001 | 0.5318 | 0.0052 | 0.0951 |
| 10만 | 최종 | 3.73 / 3.73 / 3.10 | 0.5253 | 0.0007 | 0.0001 | <0.0001 | <0.0001 | 0.4137 | 0.0042 | 0.1423 |
| 100만 | 최종 | 1.05 / 5.66 / 4.12 | 5.2074 | 0.0007 | 0.0001 | <0.0001 | <0.0001 | 4.0839 | 0.0363 | 0.0560 |

## 남은 일

- 판정 기록을 따로 보관하는 `record_recovery.set_aside`는 모든 행의 문법과 문자 인코딩을 확인한다. `_restate`는 사람이 합격시킨 라인 기록을 찾아 `history_entries`로 각 이력을 읽는다. 두 절차는 이번 작업에서 바꾸지 않기로 한 판정 복구와 이력 해석을 포함한다. 원장을 직접 고친 뒤에도 확인해야 해서 지난번에 읽었다는 이유로 건너뛰지 않았다.
- `index_gaps`는 사람이 판정한 검사 사진에만 부분 색인을 적용했다. 새 색인을 처음 만드는 시간은 일반 재시작과 구분한다. 이전 원장 형식의 변환과 대량 손상 복구는 일반 재시작 시간에 포함되지 않는다.
- 전날 기록된 5.3412초(부하 5.83), 5.8530초(4.64)는 당시의 스택이 남아 있지 않다. 그 두 요청이 어디서 멈췄는지는 사후에 확정할 수 없다. 이전 코드의 100만 건 재현(시작 부하 7.53, 끝 4.49)에서는 5.643초가 걸린 503을 포착했다. 첫 3.022초 응답은 비교 스레드를 기다렸다. 5.643초 응답의 0.95초 지점에서 요청은 프로젝트를 열려는 단계에 있었고 시작 스레드는 모든 표본을 메모리에 올려 `summarize`를 실행 중이었다. 이 요청 중 파이썬이 사용하지 않는 객체를 정리하느라 두 차례(1.249초, 1.339초) 멈췄다. 나머지 지연의 원인은 단정할 수 없다.

## 병합한 뒤의 확인

개발 서버에서 `mvr`로 표의 각 파일을 따로 실행했다. 병합 뒤 32개 파일의 최종 결과는 통과 807건, 기존 예상 실패 60건, 건너뜀 0건, 예상 밖 실패 0건이다. 이 중 병합 직후 요청한 12개 파일에서 통과 400건, 기존 예상 실패 32건을 확인했다. 이전 코드로 따로 재현한 `test_history_entries_c_2026_12_24.py::test_every_value_in_the_assignment_reads_the_same_everywhere[100]`의 정수 범위 오류도 사라졌다.

| 백엔드 시험 파일 | 통과 | 기존 예상 실패 | 건너뜀 |
|---|---:|---:|---:|
| `test_crosscheck_explain_merge_2026_12_28.py` | 11 | 2 | 0 |
| `test_crosscheck_followup_2026_12_19.py` | 8 | 0 | 0 |
| `test_crosscheck_good_label_seams_2026_12_26.py` | 26 | 1 | 0 |
| `test_crosscheck_guard_2026_12_22.py` | 33 | 30 | 0 |
| `test_crosscheck_join_3c_2026_12_24.py` | 10 | 2 | 0 |
| `test_crosscheck_rounds_sixth_2026_12_26.py` | 39 | 10 | 0 |
| `test_evidence_outlook.py` | 236 | 11 | 0 |
| `test_field_evidence.py` | 48 | 0 | 0 |
| `test_field_tally_2026_12_24.py` | 163 | 0 | 0 |
| `test_first_opinion_reader_2026_12_23.py` | 25 | 0 | 0 |
| `test_held_files_2026_12_27.py` | 26 | 0 | 0 |
| `test_history_entries_2026_12_24.py` | 12 | 0 | 0 |
| `test_history_entries_b_2026_12_24.py` | 8 | 0 | 0 |
| `test_history_entries_c_2026_12_24.py` | 8 | 2 | 0 |
| `test_history_entries_d_2026_12_24.py` | 14 | 0 | 0 |
| `test_history_entries_line_2026_12_24.py` | 26 | 0 | 0 |
| `test_review_security_third_2026_12_22.py` | 4 | 0 | 0 |
| `test_review_security_third_c_au_manual_a_mounted_2026_12_23.py` | 2 | 0 | 0 |
| `test_review_security_third_c_fx_deploy_1_2026_12_23.py` | 1 | 0 | 0 |
| `test_review_security_third_c_fx_evalinput_1_2026_12_23.py` | 1 | 0 | 0 |
| `test_review_security_third_c_fx_verdictout_1_2026_12_23.py` | 5 | 0 | 0 |
| `test_review_security_third_ft_adminops_1_2026_12_22.py` | 1 | 0 | 0 |
| `test_review_security_third_ft_upgradecmp_1_2026_12_22.py` | 4 | 0 | 0 |
| `test_review_security_third_fx_linehard_1_2026_12_22.py` | 2 | 1 | 0 |
| `test_review_security_third_fx_verdictout_1_2026_12_22.py` | 2 | 0 | 0 |
| `test_review_security_third_rc_explain_1_2026_12_22.py` | 1 | 0 | 0 |
| `test_review_security_third_rc_guard_1_2026_12_22.py` | 1 | 1 | 0 |
| `test_review_security_third_rc_line_1_2026_12_22.py` | 5 | 0 | 0 |
| `test_review_security_third_rc_perf_1_2026_12_22.py` | 5 | 0 | 0 |
| `test_scale_requests_2026_12_29.py` | 7 | 0 | 0 |
| `test_start_count_2026_12_29.py` | 47 | 0 | 0 |
| `test_unseen_comparison.py` | 26 | 0 | 0 |

- 서버 전용 시험 `backend/tests/test_review_security_third_c_fx_verdictout_1_2026_12_23.py::test_the_other_projects_are_answered_while_one_is_compared[/models/operating/infer]`에서 라인이 먼저 503을 받은 뒤에도 진행 조회는 화면 대기 시간이 끝나기 전까지 대조 중이 아니라고 답했다. 기본 설정과 시험 정리 기능을 끈 상태에서 모두 4건 통과, 1건 실패했다. 첫 503 응답과 동시에 진행 상황을 보여 주도록 고쳐 파일 전체가 5건 통과했다. 수정 뒤 새 시험 47건과 시작을 다루는 두 교차 검증 파일도 다시 실행했다.
- 마지막 수정 뒤 `mvg` 52365765897에서 197건이 통과했다. 예상 실패, 실패, 건너뜀은 모두 0건이다. 대상은 `test_crosscheck_join_recheck_3_2026_12_23.py`, `test_crosscheck_verdict_second_2026_12_19.py`, `test_deleted_reject_2026_12_23.py`, `test_drift_hold_paths.py`, `test_review_verdict_third_2026_12_19.py`, `test_waiting_pass_outputs_2026_12_22.py`, `test_line_inference.py`, `test_v2_model_kinds.py`이다.
- 병합 전 `mvg` 52336591259에서는 62개 파일에서 3,242건 통과, 61건 예상 실패, 2건 실패, 건너뜀 0건이었다. `backend/tests/test_evidence_outlook.py::test_the_design_lists_the_same_sentences`는 설계 문서에 문구가 빠져 실패해 문구를 넣었다. `backend/tests/test_crosscheck_join_3c_2026_12_24.py::test_a_comparison_that_stops_before_the_last_count`는 시험 대역이 새 인수를 받지 못해 실패했다. 두 대역에 인수를 추가하고 검증 조건은 유지했다. 두 파일을 개발 서버에서 다시 실행한 결과는 위 표에 포함했다.
- 병합 뒤 `mvg` 52348690800은 아래 56개 파일에서 2,958건 통과, 48건 기존 예상 실패, 실패와 건너뜀 각 0건이었다. 이 가운데 `test_copy_folders_follow_2026_12_23.py`, `test_deleted_reject_2026_12_23.py`는 새로 추가했다. 첫 62개 파일에만 있던 `test_crosscheck_followup_2026_12_19.py`, `test_crosscheck_join_3c_2026_12_24.py`, `test_evidence_outlook.py`, `test_field_evidence.py`, `test_field_tally_2026_12_24.py`, `test_history_entries_2026_12_24.py`, `test_scale_requests_2026_12_29.py`, `test_start_count_2026_12_29.py`는 위 개발 서버 표에 있다. 같은 시험을 여러 곳에서 실행한 수는 합치지 않았다.

```text
test_answer_of_the_model_2026_12_25.py
test_camera_preview_upgrade.py
test_copy_folders_follow_2026_12_23.py
test_count_of_both_sides_2026_12_25.py
test_crosscheck_drift_2026_12_20.py
test_crosscheck_evalsheet_2026_12_22.py
test_crosscheck_fixes.py
test_crosscheck_join_recheck_3_2026_12_23.py
test_crosscheck_join_recheck_4_2026_12_24.py
test_crosscheck_join_recheck_6_2026_12_24.py
test_crosscheck_mutation_2026_12_17.py
test_crosscheck_resultcounts_2026_12_22.py
test_crosscheck_verdict_round6_2026_12_22.py
test_crosscheck_verdict_second_2026_12_19.py
test_day_one_calibration.py
test_day_one_routing.py
test_deleted_reject_2026_12_23.py
test_drift_watch.py
test_evaluation_orientation_2026_12_22.py
test_evaluation_sheet_basis.py
test_evaluation_sheets.py
test_every_shared_reason_ends_in_a_round_2026_12_25.py
test_first_opinion_reader_2026_12_23.py
test_first_opinion_unseen_2026_12_22.py
test_good_label_change_waits_for_nobody_2026_12_24.py
test_good_label_unread_2026_12_25.py
test_held_files_2026_12_27.py
test_inspection_carry.py
test_legacy_decision_projection.py
test_line_capture_evidence.py
test_line_commissioning.py
test_line_inference.py
test_line_join_2026_12_23.py
test_line_prerequisites_2026_12_22.py
test_missed_evidence.py
test_misses_before_good_label_2026_12_24.py
test_model_without_the_good_class_2026_12_26.py
test_notice_fields_2026_12_23.py
test_one_project_stops_no_start_2026_12_23.py
test_one_verdict_at_every_exit.py
test_only_the_learned_good_class_passes_2026_12_26.py
test_operating_model.py
test_pass_progress.py
test_result_agreement_2026_12_25.py
test_review_claude_guard_2026_12_22.py
test_review_gemini_recheck_guidance_2026_12_22.py
test_review_realdata_fixes_2026_12_18.py
test_review_verdict_fourth_2026_12_19.py
test_review_verdict_third_2026_12_19.py
test_unclear_answers_hold_2026_12_25.py
test_unmatched_records_2026_12_23.py
test_unreadable_action_2026_12_25.py
test_unreadable_files_2026_12_24.py
test_unsupported_good_2026_12_24.py
test_v2_model_kinds.py
test_verdict_enumeration.py
```

- 개발 서버에서 API·웹 API·도우미 적용 범위 생성기 세 개를 각각 `--check`로 확인했다. 모두 일치했다.
- 개발 서버에서 병합 후 웹 형식 검사와 린트, 단위 시험 336개 파일 3,050건이 통과했다. 첫 린트에서 시험의 줄바꿈 한 곳을 지적해 서식을 맞춘 뒤 다시 실행했다. `mvg` 52358386043에서 실제 백엔드와 연결한 브라우저 시험 20건이 모두 통과했다. 실행 파일은 `web/e2e-http`의 `upgrade-check`, `pass-progress`, `routing`, `training-facts`, `site-time`이다.
- 개발 서버에서도 `upgrade-check.spec.ts`를 실행해 1건 통과했다. 시험이 첫 응답을 503으로 고정한 상태에서 1366×768과 1920×1080 화면을 원본 크기로 확인했다. 머리글과 본문의 오류 안내에 같은 문장이 한 줄로 보이며 0/0이나 업그레이드 표시는 없다. 전체 건수가 생기면 진행 표시가 나오고 대조가 끝나면 자동으로 다시 읽었다. 화면 사진은 저장소에 넣지 않았다.

## 병합 전 확인한 범위

- 개발 서버 `mvr`에서 새 파일 `test_start_count_2026_12_29.py` 47건이 통과했다. 처음 33건 중 32건이 기능을 뺀 시험에서 실패했다. 먼저 들어온 표본의 확인을 기다려 요약에 아직 드러나지 않는 1건은 보관 행까지 확인하도록 보완해 33건 모두 실패시켰다. 뒤의 14건은 수정 전 코드에서 실제로 모두 실패했다.
- 첫 `mvg` 실행 52335351235는 265건 통과, 4건 실패, 건너뜀 0건이었다. 시험이 읽기 트랜잭션를 열어 둔 채 쓰기를 기다렸다. 거래가 끝난 뒤에 멈추도록 바꾸고 개발 서버에서 30건을 다시 확인했다. 당시 실패한 항목은 아래 목록의 `test_only_new_passes_wait_and_a_real_closure_is_told`, `test_a_decision_on_either_side_is_counted_once` 두 경우, `test_two_projects_stop_exchange_and_start_again`이다.
- 개발 서버에서 웹 형식 검사와 린트를 통과했고, 단위 시험 336개 파일 3,050건과 브라우저 시험 38건(`evidence`, `field-evidence`, `pass-state`, `routing`)을 통과했다. 임시 시험에서 합성 사진으로 재검 사유를 표시해 브라우저 2건을 추가로 통과했다. 검사한 사진 목록과 한 장씩 확인 화면을 1366×768, 1920×1080 원본 크기로 열었다. 목록에서는 두 줄 또는 한 줄로, 한 장씩 확인에서는 여러 줄로 끝까지 읽히고 판정 단추와 겹치지 않았다.

### 고치기 전 또는 동작을 뺐을 때 실패한 시험

마지막 항목은 별도 기존 시험이다. 그 앞의 47건은 새 시험이다.

```text
backend/tests/test_start_count_2026_12_29.py::test_proof_gives_the_full_count[wrong-unit]
backend/tests/test_start_count_2026_12_29.py::test_proof_gives_the_full_count[deleted]
backend/tests/test_start_count_2026_12_29.py::test_proof_gives_the_full_count[inserted]
backend/tests/test_start_count_2026_12_29.py::test_proof_gives_the_full_count[unit-sums]
backend/tests/test_start_count_2026_12_29.py::test_the_file_changes_between_two_slices
backend/tests/test_start_count_2026_12_29.py::test_inspection_gaps_use_the_partial_index
backend/tests/test_start_count_2026_12_29.py::test_proof_gives_the_full_count[row]
backend/tests/test_start_count_2026_12_29.py::test_proof_gives_the_full_count[lost-unit]
backend/tests/test_start_count_2026_12_29.py::test_proof_gives_the_full_count[history]
backend/tests/test_start_count_2026_12_29.py::test_proof_gives_the_full_count[lost-name]
backend/tests/test_start_count_2026_12_29.py::test_proof_gives_the_full_count[lost]
backend/tests/test_start_count_2026_12_29.py::test_proof_gives_the_full_count[sum]
backend/tests/test_start_count_2026_12_29.py::test_set_aside_removes_the_old_membership_before_ready
backend/tests/test_start_count_2026_12_29.py::test_a_decision_on_either_side_is_counted_once[_slice]
backend/tests/test_start_count_2026_12_29.py::test_exact_record_boundary_and_an_earlier_ledger
backend/tests/test_start_count_2026_12_29.py::test_proof_gives_the_full_count[summary]
backend/tests/test_start_count_2026_12_29.py::test_request_waits_are_bounded_from_the_same_start
backend/tests/test_start_count_2026_12_29.py::test_proof_gives_the_full_count[name]
backend/tests/test_start_count_2026_12_29.py::test_proof_gives_the_full_count[unit]
backend/tests/test_start_count_2026_12_29.py::test_proof_gives_the_full_count[group]
backend/tests/test_start_count_2026_12_29.py::test_proof_gives_the_full_count[place]
backend/tests/test_start_count_2026_12_29.py::test_only_new_passes_wait_and_a_real_closure_is_told
backend/tests/test_start_count_2026_12_29.py::test_proof_gives_the_full_count[unreadable]
backend/tests/test_start_count_2026_12_29.py::test_a_decision_on_either_side_is_counted_once[_sum]
backend/tests/test_start_count_2026_12_29.py::test_proof_gives_the_full_count[hash]
backend/tests/test_start_count_2026_12_29.py::test_inline_reads_no_unassigned_history
backend/tests/test_start_count_2026_12_29.py::test_proof_gives_the_full_count[missing-row]
backend/tests/test_start_count_2026_12_29.py::test_service_announces_the_check_before_ensure
backend/tests/test_start_count_2026_12_29.py::test_proof_gives_the_full_count[verdict]
backend/tests/test_start_count_2026_12_29.py::test_proof_gives_the_full_count[answer]
backend/tests/test_start_count_2026_12_29.py::test_proof_gives_the_full_count[unrelated-name]
backend/tests/test_start_count_2026_12_29.py::test_only_the_start_writes_are_counted_inline
backend/tests/test_start_count_2026_12_29.py::test_two_projects_stop_exchange_and_start_again
backend/tests/test_start_count_2026_12_29.py::test_start_before_the_number_of_inspections_is_known
backend/tests/test_start_count_2026_12_29.py::test_busy_slice_retries_only_that_slice[units]
backend/tests/test_start_count_2026_12_29.py::test_large_audit_times_survive_start_and_proof[huge]
backend/tests/test_start_count_2026_12_29.py::test_rebuilt_rule_restarts_only_the_proof
backend/tests/test_start_count_2026_12_29.py::test_a_busy_commit_repeats_the_same_work[sum]
backend/tests/test_start_count_2026_12_29.py::test_busy_slice_retries_only_that_slice[sum]
backend/tests/test_start_count_2026_12_29.py::test_large_audit_times_survive_start_and_proof[negative]
backend/tests/test_start_count_2026_12_29.py::test_a_busy_commit_repeats_the_same_work[final]
backend/tests/test_start_count_2026_12_29.py::test_a_writer_already_open_when_the_sum_begins
backend/tests/test_start_count_2026_12_29.py::test_large_audit_times_survive_start_and_proof[plus-one]
backend/tests/test_start_count_2026_12_29.py::test_busy_slice_retries_only_that_slice[records]
backend/tests/test_start_count_2026_12_29.py::test_proof_errors_retry_without_closing_the_project
backend/tests/test_start_count_2026_12_29.py::test_a_busy_commit_repeats_the_same_work[repair]
backend/tests/test_start_count_2026_12_29.py::test_large_audit_times_survive_start_and_proof[wide]
backend/tests/test_history_entries_c_2026_12_24.py::test_every_value_in_the_assignment_reads_the_same_everywhere[100]
```


개발 서버에서 이 작업이 시작한 시험, 측정과 브라우저 서버의 종료를 확인했다. 남은 프로세스는 0개였고 작업용 사본을 `mvr --drop`으로 정리했다. 전체 백엔드 시험은 실행하지 않았다. 통합한 코드에서 별도로 실행한다.

## 안내 문안

**업데이트 안내**  
표본 기록이 많은 프로젝트는 서버를 다시 켠 뒤 전체 집계 대조가 끝나기 전에도 검사와 사람의 판정을 받을 수 있습니다.

**사용 설명서의 제한 사항**  
표본 규칙에 해당하는 판정 기록이 5,000건을 넘는 프로젝트에서는 서버를 다시 켠 뒤 표본 집계 대조가 끝날 때까지 자동 합격 후보를 재검으로 보냅니다.
