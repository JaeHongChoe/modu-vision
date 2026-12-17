# 라인 연결 (2026-12-14)

판매 가능성 검토의 격차 3(카메라 직접 연결)과 격차 4(PLC)를 닫는 작업의 장부이다. 계획과 수용 기준은 맨 위에 두고 작업 중에 갱신했다. 실물 카메라와 실물 PLC는 쓰지 않았다. 모든 증명은 개발 서버의 루프백에서 시뮬레이터, 독립 오픈소스 구현, 가짜 GigE 카메라, RTSP 서버로 했다.

이 작업은 중간에 멈춘 이전 작업자의 작업 공간을 이어받았다. 이전 작업자의 주장은 믿지 않고 시험을 다시 돌렸으며, 얕거나 틀린 부분은 다시 만들었다([이전 작업 처리](#이전-작업자의-미완료-작업-처리)).

## 계획

1. 게이트웨이의 PLC 사이클(하트비트, 워치독, 오류 코드, 모르면 재검)을 그대로 두고 MELSEC MC 3E(바이너리·ASCII), XGT FEnet, EtherNet/IP 명시적 메시지, EtherNet/IP 암시적 I/O(클래스 1 어댑터)를 더한다. Modbus TCP와 OPC UA를 강화하고 서명·암호화 OPC UA를 선택으로 둔다. — 완료
2. 부품마다 토큰을 하나 만들어 요청 키와 사진 이름으로 쓴다. 카메라 수집기는 그 토큰에만 사진을 건넨다. — 완료
3. 고장은 실제 소켓 사이의 프록시와 게이트웨이 하위 프로세스로 주입하고, 결과마다 모델의 판정과 대조한다. — 완료
4. 수집기를 실제 스택으로 증명한다: 소스에서 빌드한 Aravis의 가짜 GigE 카메라와 Harvesters, 허용 라이선스 RTSP 서버의 H.264·MJPEG. — 완료
5. 새 PLC 프로토콜을 독립 오픈소스 구현과 바이트 단위로 대조한다. — 완료
6. 측정과 프로토콜별 2시간 지속 실행, 무작위 순서 고장 1시간. — 완료([측정](#측정) 절)
7. 설치: 해시 잠금 휠의 오프라인 설치, systemd 유닛, 점검 명령, 설명서 명령 시험. — 완료
8. 백엔드 전체와 웹 단위 시험을 마지막 커밋에서 실행한다. — [마지막 확인](#마지막-확인) 절

## 수용 기준

| # | 기준 | 상태 | 증명(저장소의 시험 파일과 측정) |
|---|---|---|---|
| 1 | 서명·암호화 OPC UA: 생성한 인증서로 신뢰한 클라이언트만, 만료·미래 인증서, 틀린 암호, 익명, 암호화 없는 채널을 거부 | 충족 | `integrations/tests/test_opcua_security.py` (9건) |
| 2 | GenICam: 소스 빌드 Aravis의 가짜 GigE 카메라를 Harvesters로 열고 발견, 노출, 이득, 픽셀 형식, 소프트웨어 트리거, 자유 촬영, 스트림 정지, 부품 중 카메라 재시작 | 충족 | `integrations/tests/test_gige.py` (10건) |
| 3 | RTSP: 허용 라이선스 서버(MediaMTX, MIT), 샘플 사진의 H.264·MJPEG, 정지·재연결·서버 재시작에서 사진-부품 대응 | 충족 | `integrations/tests/test_rtsp.py` (8건), `integrations/tests/rtsp_publisher.py` |
| 4 | 새 PLC 프로토콜의 바이트 대조: 워드·비트 장치, 바이너리·ASCII, 프레임 한계의 다중 워드, 오류 응답, 나뉜 TCP 조각 | 충족 | `integrations/tests/test_crosscheck.py` (15건), `test_implicit.py::test_independent_scanner_ethernetip_opens_and_exchanges_cyclic_io` |
| 5 | 고장 행렬: 모든 고장을 8가지 방식에서, 양방향 단절, 순서 바뀐 패킷, 늦은 사진, 부품 중 SIGKILL 뒤 재시작 포함. 무작위 순서로 1시간 이상, 시드와 건수 기록 | 충족 | `integrations/tests/test_faults.py` (170건: 19가지 × 8방식, 단절 16, I/O 장시간 단절 2), `integrations/tests/fault_hour.py` |
| 6 | 프로토콜별 p50/p95/p99/최대, 분당 부품. 프로토콜별 2시간, 한 번에 하나, nice | 충족: 8방식 각 2시간, 누락 0, 오판정 0 | `integrations/tests/test_measure.py`, `docs/rebuild/evidence/line-connection-soak.jsonl` |
| 7 | 해시 휠의 오프라인 설치, systemd 유닛 실행, 점검 명령의 정상·이상 상태, 설명서 명령 | 충족(사설 systemd 사용자 관리자는 서버가 허용하지 않아 대체 방법) | `integrations/tests/test_install.py`, `integrations/tests/install_smoke.py`, `integrations/tests/systemd_check.py`, `integrations/tests/test_doctor.py` (32건) |
| 8 | EtherNet/IP 암시적 I/O 클래스 1, 시뮬레이터와 독립 대조 | 충족 | `integrations/gateway/enip_io.py`, `integrations/tests/test_implicit.py` (15건), 고장 행렬의 `ethernet-ip-io` 열 |
| 9 | 백엔드 전체와 웹 단위 시험의 정확한 건수 | [마지막 확인](#마지막-확인) 절 | `scripts/rebuild/run_backend_tests.sh`, 웹 단위 시험 |
| 10 | 합격은 지정한 모델이 그 부품을 검사하고 합격으로 판정했을 때만. 모르면 재검 | 충족 | 아래 [안전 표](#안전-표) |

## 만든 것

| 경로 | 내용 |
|---|---|
| `integrations/gateway/melsec.py`, `xgt.py`, `enip.py`, `families.py` | MC 3E 바이너리·ASCII, XGT FEnet 전용 프로토콜, EtherNet/IP 명시적 메시지(Logix 태그). 응답 대조(MC는 엄격한 교대, XGT는 invoke id, EtherNet/IP는 sender context), 문서화된 오류 코드를 내는 시뮬레이터. 게이트웨이는 PLC의 명령 워드를 쓰지 않는다. |
| `integrations/gateway/enip_io.py` | EtherNet/IP 암시적 I/O. 게이트웨이가 어댑터이고 PLC(스캐너)가 Forward Open으로 클래스 1 연결을 연다. 조립체 150(출력, INT 2), 100(입력, INT 13), 151(구성). UDP 2222, 32비트 순번, Run/Idle 헤더, 연결 시간 제한. |
| `integrations/gateway/gateway.py`, `protocols.py` | 부품 발생마다 토큰(`{실행}-{순번}-{부품}`), 스풀 핸드셰이크(`armed.json`), 단조 시계, 서명·암호화 OPC UA의 세션마다 암호·신뢰 확인, 상태 파일. |
| `integrations/gateway/doctor.py` | 점검 명령 8항목(설정, 키 파일, 서버 인증서, 라인 키, 시계, PLC, 스풀, 카메라). 실행 중인 서비스의 상태 파일을 먼저 읽는다. |
| `integrations/collector/` | 카메라 수집기. GenICam(작업자 프로세스의 GenTL 생산자), RTSP·ONVIF·UVC(별도 ffmpeg 프로그램과 스트림 시각). 하드웨어·소프트웨어·자유 촬영, Bayer·Mono 변환, 감시 폴더 사본. |
| `integrations/gateway/constraints-linux-py313.txt`, `integrations/collector/requirements.txt` | 휠 17개의 판과 SHA-256 잠금. 모든 해시를 PyPI 공개값과 대조했다. |
| `docs/manual/line-connection.md` | 설치, 점검, 수집기와 게이트웨이 설정, 공통 ST, 방식별 주소표, OPC UA 인증서, 오류 코드별 조치, 시운전, 현장 반나절, 측정값. 설명서 목차와 `web/src/messages.help.ts`의 `pages`에 등록되어 있다. |
| `integrations/tests/` | 위 시험 파일과 `linesim.py`(게이트웨이 하위 프로세스, PLC 끝, 고장 프록시, 사다리 프로그램, 감사), `eipscan.py`(시험용 스캐너), `rtsp_publisher.py`, `install_smoke.py`, `systemd_check.py`, `fault_hour.py`. |

## 안전 표

규칙: 어떤 고장에서도, 지정한 모델이 그 부품의 사진을 검사해 합격으로 판정하지 않았다면 PLC가 소비하는 결과는 합격이 아니다. 각 시험은 결과를 하나씩 감사한다(`linesim.audit`): PLC가 소비한 합격·불합격마다 추론 대역의 기록이 있어야 하고, 그 기록의 판정, 부품 번호, 사진의 부품 번호와 토큰, 요청 키, 트리거 이후 수신, 카메라가 실제로 찍은 사진이어야 한다.

아래 표의 칸은 `integrations/tests/test_faults.py::<행>[<열>]` 시험 하나이다(단절은 `[<열>-plc]`와 `[<열>-gateway]` 두 시험). 모든 칸은 마지막 실행에서 통과했다.

| 고장(행) | modbus-server | modbus-client | opcua-server | melsec-3e | melsec-3e-ascii | xgt-fenet | ethernet-ip | ethernet-ip-io |
|---|---|---|---|---|---|---|---|---|
| `test_pass_and_reject_follow_the_model` (대조군) | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `test_server_down_is_recheck` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `test_server_unavailable_503_is_recheck` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `test_server_slow_past_deadline_never_turns_into_pass` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `test_missing_camera_frame_is_recheck` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `test_late_camera_frame_is_recheck` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `test_two_frames_for_one_part_is_recheck` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `test_reused_number_needs_its_own_new_frame` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `test_next_number_without_returning_to_zero_is_recheck` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `test_trigger_pulse_too_short_is_not_a_pass` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `test_trigger_raised_before_gateway_start_is_recheck` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `test_plc_heartbeat_stopped_is_recheck` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `test_cable_pull_mid_part_is_recheck` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `test_partition_in_one_direction_is_recheck` (PLC→게이트웨이, 게이트웨이→PLC) | ✓✓ | ✓✓ | ✓✓ | ✓✓ | ✓✓ | ✓✓ | ✓✓ | ✓✓ (아래 주) |
| `test_duplicated_packets_do_not_invent_a_pass` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `test_reordered_packets_do_not_invent_a_pass` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `test_split_tcp_segments_still_judge_every_part` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `test_gateway_restart_mid_part_is_recheck` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `test_gateway_sigkill_mid_part_then_restart` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `test_wall_clock_jump_changes_nothing` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |

주(`ethernet-ip-io`의 게이트웨이→PLC 방향 단절): 주기 I/O에서는 상태가 UDP로 계속 흐르므로, 연결 시간 제한(이 시험에서 320 ms)보다 짧은 단절 동안 끝난 부품은 올바른 합격·불합격이 PLC에 도착할 수 있다. 이 칸은 "재검 또는 모델의 판정, 감사 통과"를 요구한다. 시간 제한보다 긴 단절은 따로 `test_io_partition_past_the_connection_timeout_is_recheck[plc]`, `[gateway]`가 재검과 게이트웨이 로그의 `I/O connection timed out`을 요구한다. 다른 일곱 방식은 두 방향 모두 재검이어야 한다.

카메라 쪽 고장:

| 고장 | GenICam(가짜 GigE) | RTSP(MediaMTX, H.264·MJPEG) | 수집기 단위(대본 카메라) |
|---|---|---|---|
| 부품 중 카메라 재시작 | `test_gige.py::test_camera_restart_mid_part_never_attaches_an_old_frame` | `test_rtsp.py::test_rtsp_server_killed_and_restarted` | `test_collector.py::test_software_trigger_is_repeated_after_the_camera_reconnects_mid_part` |
| 스트림 정지·재개 | `test_gige.py::test_free_run_stream_stop_and_restart` | `test_rtsp.py::test_publisher_stall_never_hands_an_old_frame_to_a_new_part` | `test_collector.py::test_free_run_refuses_frames_after_a_stall_or_a_burst` |
| 네트워크 단절·리셋 | — | `test_rtsp.py::test_network_cut_and_reset_between_camera_and_collector` | `test_collector.py::test_free_run_refuses_frames_that_waited_in_a_queue_even_when_they_arrive_late` |
| 두 번째 사진 | — | — | `test_collector.py::test_hardware_trigger_takes_the_first_frame_after_arming_and_marks_a_second` |
| 부품 없는 사진 | — | — | `test_collector.py::test_frames_without_an_armed_part_are_dropped` |
| 늦게 닫힌 부품 | — | — | `test_collector.py::test_a_part_closed_before_the_frame_is_written_gets_nothing` |
| 시각 신뢰 전 등록 | — | — | `test_collector.py::test_free_run_needs_the_clock_trusted_before_arming` |
| 실제 수집기로 한 줄 전체 | `test_gige.py::test_whole_line_with_the_real_collector` | `test_rtsp.py::test_every_part_gets_a_frame_made_after_it_was_armed` | — |

RTSP 시험 도구: MediaMTX 1.22.1(MIT)을 루프백 TCP 전용으로 띄우고, 샘플 사진(`backend/api/v2/sample_photos`)을 15 fps로 H.264와 MJPEG로 발행한다. H.264는 수집기 쪽 ffmpeg(BtbN LGPL 빌드 n9.1, x264·x265 없음)의 FFmpeg 자체 `h264` 디코더(libavcodec, LGPL-3.0)가 풀고, 시험 발행자는 OpenH264(BSD-2-Clause)로 인코딩한다.

RTSP 시험은 발행자가 사진마다 번호를 찍고, 받은 사진의 번호로 그 사진이 부품 등록 뒤에 만들어졌는지 확인한다. 마지막 실행의 요약(전달/부품, 지연 최대): 정상 30/30(H.264 0.181초, MJPEG 0.184초), 발행 정지 18/20, 단절 42/48, 서버 재시작 24/28. 전달된 사진은 모두 등록 뒤에 만들어졌고 읽지 못한 번호는 0이다. 전달하지 못한 부품은 기한 초과로 재검이다. 같은 실행에서 도착 시각으로만 판단했다면 정지와 단절에서 각각 1장이 다른 부품에 붙었을 것이다(`naive_wrong`).

## 무작위 순서 고장 1시간

`integrations/tests/fault_hour.py`가 `test_faults.py` 전체를 라운드마다 새 무작위 순서로 돌리고 라운드 시드와 건수를 `rounds.jsonl`에 남긴다. 다른 작업과 공유하는 서버에서 nice 10으로 돌렸다. 두 실행의 `rounds.jsonl`은 `docs/rebuild/evidence/line-connection-fault-hour-1d129380.jsonl`, `…-bf2400e6.jsonl`에 그대로 두었다(라운드마다 시드, 시간, 건수, 처음 다섯 시험의 순서).

| 고정 커밋 | 방식 | 주 시드 | 라운드 | 시간 | 통과 | 실패 | 라운드 시드 |
|---|---|---|---|---|---|---|---|
| `1d129380` | 7가지(`ethernet-ip-io` 전) | 424242 | 7 | 3733.1초 | 1029 | 0 | 973386886, 1365017395, 1160920736, 200781265, … (`rounds.jsonl`) |
| `bf2400e6` | 8가지 | 20261214 | 6 | 3687.9초 | 1020 | 0 | 395260310, 1308681586, 1469547458, 310440288, 163121214, 1024637812 |

## 독립 구현 대조

독립 구현은 개발 서버의 버리는 가상 환경에만 설치했다(`integrations/DEPENDENCIES.md`의 "시험에만 쓰는 도구"). 그쪽 클라이언트가 우리 시뮬레이터와 통신하고, 그 클라이언트가 보낸 요청 바이트를 같은 작업에 대해 우리 게이트웨이 링크가 만드는 바이트와 비교한다. 반대 방향은 우리 클라이언트가 그쪽 서버와 통신한다.

| 대상 | 독립 구현 | 확인한 것 | 시험 |
|---|---|---|---|
| MC 3E | pymcprotocol 0.3.0 (MIT) | 워드·비트 장치, 바이너리·ASCII, 960워드 한계와 끝 코드, 한 바이트씩 나뉜 요청, 16진 장치 번호 표기 차이 | `test_crosscheck.py::test_mc_*`, `test_pymcprotocol_spells_ascii_hex_device_numbers_in_decimal` |
| XGT FEnet | pyXGTClient 0.0.1 (MIT) | 연속·개별 접근, 1400바이트 한계와 NAK, 한 바이트씩 나뉜 요청 | `test_crosscheck.py::test_xgt_*` |
| EtherNet/IP 명시적 | pylogix 1.1.4 (Apache-2.0), pycomm3 1.2.16 (MIT), libplctag ab_server (MPL-2.0, 소스 빌드) | 연결 메시지로 태그 읽기·쓰기, 큰 배열의 조각 읽기, 세션·식별 객체·연결, 우리 클라이언트 대 ab_server(나뉜 조각 포함) | `test_crosscheck.py::test_pylogix_*`, `test_pycomm3_*`, `test_our_gateway_link_against_libplctag_ab_server` |
| EtherNet/IP 암시적 | ethernetip 1.2.0 (MIT, dpkt BSD-3) | 독립 스캐너가 Forward Open을 열고 주기 I/O 교환, 잘못된 조립체는 0x0117, 연결 id 일치, Forward Close | `test_implicit.py::test_independent_scanner_ethernetip_opens_and_exchanges_cyclic_io` |

바이트 순서: MC 바이너리는 리틀 엔디언, MC ASCII는 상위 자리부터 쓴 16진 문자이며 두 코드 모두 대조했다. XGT와 EtherNet/IP는 리틀 엔디언 하나뿐이다.

pymcprotocol은 ASCII 모드에서 16진 장치(X, Y, B, W) 번호를 10진으로 적는다. 우리 구현은 매뉴얼대로 16진을 쓰며, 이 차이를 시험이 고정한다. ethernetip는 TCP 44818과 UDP 2222를 고정으로 쓰므로 그 시험의 어댑터는 127.0.0.2에 둔다.

## 측정

`integrations/tests/test_measure.py`가 실제 소켓으로 게이트웨이 하위 프로세스, PLC 끝, 카메라 대역, 추론 대역을 연결하고 결과마다 감사한다. 추론 대역은 즉시 답하므로 아래 값은 통신과 사이클 지연이며 모델 추론 시간은 들어 있지 않다. 조건: 개발 서버(24코어, 공유, 측정 전후 부하 평균 약 11~12, `ethernet-ip-io` 측정은 약 15~16), 루프백, `poll` 0.01초, `watchdog` 0.5초, `deadline` 1초, nice 10, 시드 20261214.

| 방식 | 커밋 | 시간 | 부품 | p50 ms | p95 ms | p99 ms | 최대 ms | 분당 | 누락 | 오판정 |
|---|---|---|---|---|---|---|---|---|---|---|
| modbus-server | `1d129380` | 120초 | 3694 | 21.14 | 23.44 | 23.93 | 55.65 | 1846.7 | 0 | 0 |
| modbus-client | `1d129380` | 120초 | 3517 | 22.91 | 25.98 | 28.63 | 141.93 | 1758.3 | 0 | 0 |
| opcua-server | `1d129380` | 120초 | 3604 | 20.32 | 23.70 | 30.16 | 143.41 | 1801.9 | 0 | 0 |
| melsec-3e | `1d129380` | 120초 | 3637 | 22.55 | 23.59 | 25.94 | 151.80 | 1818.4 | 0 | 0 |
| melsec-3e-ascii | `1d129380` | 120초 | 3641 | 22.46 | 23.50 | 27.57 | 91.77 | 1820.1 | 0 | 0 |
| xgt-fenet | `1d129380` | 120초 | 3629 | 22.63 | 23.67 | 26.37 | 106.61 | 1814.3 | 0 | 0 |
| ethernet-ip | `1d129380` | 120초 | 3615 | 22.55 | 23.74 | 32.98 | 178.96 | 1807.3 | 0 | 0 |
| ethernet-ip-io (RPI 10 ms) | `5315e4e6` | 120초 | 2153 | 29.07 | 40.09 | 50.85 | 209.88 | 1076.0 | 0 | 0 |

### 2시간 지속 실행

프로토콜마다 7200초, 한 번에 하나씩, nice 10으로 돌린다. 앞의 일곱은 `1d129380`, `ethernet-ip-io`는 `bf2400e6`을 복사한 고정 폴더에서 돈다.

| 방식 | 시작(UTC) | 부품 | p50 ms | p95 ms | p99 ms | 최대 ms | 분당 | 누락 | 오판정 |
|---|---|---|---|---|---|---|---|---|---|
| modbus-server | 08:46 | 219617 | 21.08 | 23.61 | 28.28 | 828.25 | 1830.1 | 0 | 0 |
| modbus-client | 10:46 | 208182 | 22.74 | 26.19 | 58.28 | 365.24 | 1734.8 | 0 | 0 |
| opcua-server | 12:46 | 215613 | 20.78 | 23.91 | 40.40 | 396.47 | 1796.8 | 0 | 0 |
| melsec-3e | 14:46 | 213223 | 22.58 | 24.07 | 45.69 | 379.79 | 1776.9 | 0 | 0 |
| melsec-3e-ascii | 16:46 | 214009 | 22.58 | 24.13 | 39.42 | 317.10 | 1783.4 | 0 | 0 |
| xgt-fenet | 18:46 | 214237 | 22.56 | 23.94 | 41.37 | 480.49 | 1785.3 | 0 | 0 |
| ethernet-ip | 20:46 | 217145 | 22.46 | 25.12 | 27.50 | 488.62 | 1809.5 | 0 | 0 |
| ethernet-ip-io (RPI 10 ms) | 22:47 | 114298 | 29.68 | 58.97 | 98.03 | 454.68 | 952.5 | 0 | 0 |

여덟 방식 모두 7200초 동안 누락 0, 오판정 0, 게이트웨이 역추적 0이다. 모든 부품이 고유한 요청 키로 한 번씩 검사되었다(`distinct_keys` = 부품 수). 최대 지연은 모두 기한 1초 안이며, 기한을 넘은 부품은 재검이 되므로 오판정이 될 수 없다. `ethernet-ip-io`가 느린 까닭은 주기 I/O이기 때문이다. 명령과 상태가 각 방향의 다음 주기 패킷(시험 스캐너 RPI 10 ms)을 기다리므로, 사다리 프로그램의 핸드셰이크 한 바퀴에 주기 여러 번이 든다. 각 실행의 원자료(조건, 시작·끝 부하 포함)는 `docs/rebuild/evidence/line-connection-soak.jsonl`에 있다.

고정 커밋 이후 게이트웨이 경로의 변경은 다음뿐이다(`git diff 1d129380 HEAD -- integrations/gateway`): 서명 OPC UA의 세션 검사(익명 경로는 같음), `ethernet-ip-io` 방식 추가, 부품을 닫을 때 스풀의 떠돌이 사진 정리(`55b98de1`), 재연결 때 상태 파일의 `linkError` 비우기, 점검 명령, 잠금 파일. `bf2400e6` 고장 1시간은 떠돌이 정리와 `ethernet-ip-io`를 포함한다.

## 설치 검증

| 항목 | 방법 | 결과 |
|---|---|---|
| 오프라인 휠 | 휠 17개를 받아 SHA-256을 PyPI 공개값과 대조(17/17 일치). `unshare -rn`으로 루프백만 있는 네임스페이스에서 새 venv에 `--no-index --require-hashes`로 설치 | 17개 설치, 설치된 배포본 = 잠금 파일. 같은 venv로 8가지 방식 각 5부품 감사 통과, 가짜 GigE 카메라 발견(`test_install.py::test_offline_install_with_hashes_in_a_clean_venv_without_network`) |
| systemd 유닛 | 사설 `systemd --user`는 "Failed to create /user.slice/user-…/init.scope control group: Permission denied / Failed to allocate manager object: Permission denied"로 시작하지 못한다(cgroup 위임 없음). 대신 `systemd_check.py`가 두 유닛 파일을 `systemd-analyze --user verify`(오류 없음)로 확인하고, 각 유닛의 [Service] 줄을 그대로 계정의 사용자 관리자에 임시 유닛으로 실행했다. 계정의 유닛 폴더에 아무것도 쓰지 않았고 `daemon-reload` 같은 관리자 전체 명령은 쓰지 않았다 | RTSP 카메라와 PLC 시뮬레이터로 11부품 모두 자기 사진으로 합격, 수집기와 게이트웨이 SIGKILL 뒤 `Restart=on-failure`로 각 1회 재시작 후 정상, 상태 파일 권한 0600(`UMask=0077`), `NoNewPrivileges=yes`, 정지 때 PLC 메모리에 대기 프레임 `[0,0,3,0,1,…]`, 남은 유닛 없음 |
| 점검 명령 | `test_doctor.py` 32건: 정상 상태 8항목 통과(명령 줄, 키 미출력), 설정·키 파일(권한, 키 없음, 따옴표로 감싼 키)·인증서(만료, 이름 불일치, 모르는 발급자, 30일 안 만료, CA 파일 없음, 연결 불가, HTTP)·라인 키(거부, 경로, 429)·시계(±120초, 12초, NTP 꺼짐, 2025년 이전)·PLC(클라이언트 5방식 직접 읽기, 상태 파일의 끊김·하트비트 정체·오래됨, 서버 방식)·스풀·카메라(수집기 상태, ffmpeg 없음, 생산자 없음, 가짜 GigE 발견과 일련번호 불일치, RTSP 한 장과 암호 가림). 실제 게이트웨이 프로세스를 따라 상태가 바뀌는 시험 1건 | 32 통과(`5315e4e6`, 모든 장치 변수, [마지막 확인](#마지막-확인)) |
| 라인 키 계약 | 점검 명령의 요청을 실제 팀 서버 애플리케이션(uvicorn, 루프백)에 보냄 | 유효 키 422·기록 없음, 틀린 키·다른 프로젝트 키·폐기 키 401, 잘못된 경로 401(`X-Session-End`) |
| 설명서 명령 | `test_install.py::test_manual_commands_run_as_written`이 설명서의 설치, 점검, OPC UA 인증서 블록을 그대로 실행(HOME은 시험 폴더) | 설치 파일과 권한, 점검 명령 결과, openssl로 만든 인증서로 서명·암호화 세션 |

## 마지막 확인

모두 개발 서버에서 nice로 돌렸다. 건수는 각 실행의 pytest·vitest 요약 줄 그대로이다. 마지막 코드·증거 커밋은 `5315e4e6`이고, 그 뒤 커밋은 이 장부의 숫자만 바꾼다.

| 범위 | 커밋 | 명령 | 결과 |
|---|---|---|---|
| `integrations/tests` 전체, 모든 장치 변수(가짜 GigE, MediaMTX, ffmpeg, ab_server, 독립 구현 환경, 휠 폴더)를 둔 실행 | `5315e4e6` | `sh integrations/tests/server-test.sh integrations/tests -q -rs` | 346 통과, 0 건너뜀, 0 실패(1122.85초) |
| `ethernet-ip-io` 측정 120초 | `5315e4e6` | `MODU_MEASURE_SECONDS=120 … test_measure.py::test_latency_throughput_and_soak[ethernet-ip-io]` | 1 통과, 위 [측정](#측정) 표 |
| 웹 단위 시험 | `5315e4e6` | `cd web && npx vitest run` | 135 파일 통과, 944건 통과 |
| 백엔드 전체 | `5315e4e6` | `bash scripts/rebuild/run_backend_tests.sh` | 7565 통과, 3 실패, 64 건너뜀(2078초) |

마지막 백엔드 실행의 실패 세 건:

- `backend/tests/test_api_endpoints.py::TestDatasetRoutes::test_dataset_split`
- `backend/tests/test_operating_model.py::test_new_project_designates_nothing_implicitly_and_records_each_designation`
- `backend/tests/test_runtime_budget_publication.py::test_check_waits_for_inflight_cancel_journal_and_preserves_failure[False]`

이 가지는 `backend/`와 `scripts/`를 바꾸지 않았다(`git diff 3c38ae21 HEAD -- backend scripts`는 비어 있다. `integrations/`와 문서 밖의 변경은 `web/src/messages.help.ts`의 `pages` 한 줄뿐이다). 기준 커밋 `3c38ae21`(이 가지의 분기점)과 이 가지에서 같은 시험을 다시 돌렸다.

| 시험 | 이 가지 | 기준 커밋 `3c38ae21` |
|---|---|---|
| `test_api_endpoints.py` 파일 전체(`test_dataset_split`은 같은 클래스의 앞 시험이 만든 폴더를 쓴다) | 3회 중 1회 통과, 2회 `test_dataset_split` 실패(`assert 404 == 200`) | 3회 모두 `test_dataset_split` 실패(`assert 404 == 200`) |
| `test_new_project_designates_nothing_implicitly_and_records_each_designation` 단독 | 3회 통과 | 3회 통과 |
| `test_check_waits_for_inflight_cancel_journal_and_preserves_failure` 단독 | 3회 통과 | 3회 통과 |

세 건 모두 기준 커밋에서도 실패하거나 병렬 부하에서만 실패하는 시험이다. 앞선 실행(`787701bd`, 7565 통과, 3 실패, 64 건너뜀)의 실패는 `test_inspection_region.py::test_inspection_masks_the_model_input_and_sends_outside_findings_to_review`, `test_operating_model.py::test_new_project_designates_nothing_implicitly_and_records_each_designation`, `test_operating_model.py::test_one_off_inspection_with_another_model_is_a_trial_without_field_evidence`였다. 단독 재실행에서는 매번 다른 것이 실패했고(1회차 첫째·셋째, 2회차 셋째), 기준 커밋에서도 셋째가 3회 중 2회 실패했다. 범위 밖이며 시험 기대를 바꾸지 않으므로 고치지 않았다.

앞선 확인: `integrations/tests` 전체 345 통과, 0 건너뜀(`1411d329`). 웹 단위 시험은 `b2d875df`에서 944건 중 1건 실패(`src/manualPhrases.test.ts > 설명서에 인용한 화면 문구 > 모두 제품 문구(messages*.ts)에 있다`)였다. 설명서의 코드 표기 다섯 곳이 한국어 자리 표시를 써서 화면 문구로 읽혔고, ASCII 자리 표시로 고쳤다(`787701bd`).

## 발견해 고친 것

- **OPC UA 암호가 확인되지 않았다.** 이전 코드는 `server.user_manager`에 함수를 넣었는데 asyncua는 이를 쓰지 않아 틀린 암호도 세션을 얻었다. `iserver.set_user_manager`로 세션마다 인증서 신뢰와 암호를 확인한다.
- **암호화 없는 OPC UA 채널이 세션을 얻었다.** 서명 모드에서도 보안 없음 채널로 CreateSession·ActivateSession·쓰기가 받아들여져 명령이 `[9,9]`로 바뀌는 것을 원시 요청으로 확인했다. 지금은 `BadUserAccessDenied`이고 명령은 바뀌지 않는다.
- **RTSP 사진을 도착 시각으로 판단하면 다른 부품에 붙는다.** 한쪽 방향 TCP를 1초 멈추면 오래된 사진이 늦게 도착했다. ffmpeg의 스트림 시각(`-stats_enc_post`)과 최소 지연 기준 시계(`Clock`)로 바꾸었다.
- **MJPEG RTP가 MediaMTX에서 거부되었다.** ffmpeg가 휘도·색차 양자화 표가 같으면 표 하나(64바이트)만 보내서였다. `-huffman default -force_duplicated_matrix 1`로 시험 발행자를 고쳤다(수집기와 무관).
- **RTSP 첫 연결이 끊겼다.** ffmpeg 탐색이 약 2.1초라 2초 무영상 감시가 먼저 끊었다. 첫 사진 유예(`first_frame_s`, 8초)를 두었다.
- **Aravis 생산자가 같은 프로세스에서 두 번째 장치 갱신 때 빈 목록을 내고 멈췄다.** GenTL 생산자를 연결마다 새 작업자 프로세스에서 연다.
- **`ethernet-ip-io` 게이트웨이 방향 단절에서 합격이 나왔다.** 감사는 통과했고 결과도 옳았다(위 주). 시험 기대를 방식에 맞추고, 시간 제한을 넘는 단절 시험을 따로 더했다.
- **오프라인 설치 확인이 거짓 통과할 수 있었다.** 확인 스크립트의 `PYTHONPATH`가 설치 명령에 새면 pip이 "이미 설치됨"으로 보고 venv를 비워 둔다. systemd 확인에서 실제로 일어났고, 설치 단계는 환경을 비워 실행한다.
- **점검 명령의 상태 파일이 재연결 뒤에도 이전 링크 오류를 남겼다.** 게이트웨이가 연결될 때 `linkError`를 비운다.
- **GenICam 발견 작업자의 파이프가 닫히지 않았다.** 발견이 끝나면 닫는다.

이 장부 앞부분 커밋(`121f70cc`~`1d129380`)의 수정: 가족별 링크를 공개 프레임 배치로 다시 만듦(응답 대조, 문서 오류 코드), 부품 발생마다 토큰, 실제 소켓 고장 주입, 독립 구현 대조, 프레임 보존 한도, 측정 하네스, 빈 라운드에서 고장 1시간 중단.

## 이전 작업자의 미완료 작업 처리

이어받을 때 커밋되지 않은 변경이 있었다. 모두 버리고 같은 목적을 다시 만들었다.

| 파일 | 처리 | 이유 |
|---|---|---|
| `_make_streams.py` | 버림 | 사진에 번호가 없어 어느 부품에 붙었는지 증명할 수 없었다. `rtsp_publisher.py`가 사진마다 번호를 찍는다. |
| `test_rtsp_live.py` | 버림 | 실제 RTSP 서버 없이 파일을 읽었다. `test_rtsp.py`가 MediaMTX를 쓴다. |
| `test_fault_hour.py` | 버림 | 시험 하나 안에서 고장을 반복해 라운드 시드와 건수를 남기지 않았다. `fault_hour.py`가 `test_faults.py` 전체를 라운드마다 새 순서로 돈다. |
| `test_install.py`의 추가 시험 | 버림 | 외부 예시 도메인을 가리켰고 옛 점검 API를 시험했다. `test_doctor.py`가 루프백만 쓴다. |
| 장부의 지연 표 | 버림 | 게이트웨이 워드 링크를 메모리에서 구동한 값이라 프로토콜 소켓을 재지 않았다. `test_measure.py`가 실제 소켓으로 잰다. |

## 서버 코드 변경

없다. 라인 요청 서버 코드와 `integrations/` 밖의 서버 코드는 바꾸지 않았다. 새 시험 파일 `integrations/tests/test_doctor.py`는 백엔드 시험의 `team` 고정 장치를 가져와 실제 애플리케이션에 요청한다.

## 실물 확인 상태

| 항목 | 상태 |
|---|---|
| 실물 PLC(어느 제조사든) | 확인하지 않음 |
| 실물 GigE Vision·USB3 Vision 카메라, 하드웨어 트리거 배선 | 확인하지 않음(가짜 GigE 카메라는 트리거 입력선이 없다) |
| 실물 RTSP·ONVIF 카메라 | 확인하지 않음 |
| UVC | 확인하지 않음. 개발 서버에 장치가 없고 v4l2loopback은 root가 필요하다 |
| 배출기, 현장 네트워크, 부팅 시 자동 시작(`enable-linger`) | 확인하지 않음 |

현장 반나절 점검표는 설명서 [9절](../manual/line-connection.md#9-현장-반나절-점검)에 있다. 요약: 점검 명령 8항목, PLC 주소표와 래더의 대기 확인·결과 한 번 소비·재검 분기, 카메라 설정 반영과 하드웨어 트리거 한 번에 사진 한 장, 자유 촬영의 노출~도착 시간으로 `settle_s` 결정, 알려진 부품 20개 대조, 케이블·서비스·PLC 재시작과 키 폐기 때 재검, 목표 택트의 처리량과 배출 여유.

## 소유자 결정

- 실물 카메라와 실물 PLC 구매, 시범 현장, 가격.
- ODVA 제조사 번호 등록과 EtherNet/IP 적합성 시험. 지금 어댑터는 제조사 0으로 응답하고 전자 키를 쓰지 않는다.
- GenTL 생산자(Aravis LGPL 또는 카메라 제조사 GenTL)를 라인 PC에 누가 설치하고 지원하는지.
- ffmpeg 배포본: LGPL 빌드를 권장한다. GPL 빌드(x264)를 쓰면 배포 조건이 달라진다.
- ARM 라인 PC 지원 여부. 잠금 파일은 Linux x86_64, glibc 2.34 이상만 다룬다.

## 조정자에게

화면은 고치지 않았다. 제안 두 가지:

1. **라인 연결 상태 카드.** 위치: `관리` → `라인 연동`, 라인 키 카드 아래. 읽기 전용. 내용: 게이트웨이(방식, 연결 여부, PLC 하트비트 나이, 마지막 오류 코드와 그 뜻), 수집기(카메라 열림 여부, 사진 수, 전달 수, 마지막 오류). 출처는 각 프로그램의 상태 파일(`status_file`)이며, 라인 PC에서 서버로 보내는 경로는 아직 없으므로 먼저 그 경로가 필요하다. 문구는 `web/src/messages.ts` 용어집(합격·불합격·재검, 라인 키)을 따른다.
2. `docs/rebuild/line-gateway.md`의 설치 절차는 이번 설명서로 대체되었다(익명 OPC UA만, SDK를 pip로 빌드). 이 장부 범위 밖 문서라 고치지 않았다. 설명서 [2절](../manual/line-connection.md#2-설치)로 연결하거나 해당 절을 지우기를 제안한다.

## 참조 제품과 견준 연결

2026년 12월 14일에 공개 문서를 다시 읽었다. 제품을 설치하거나 실행하지 않았다. 이전 장부가 인용한 LandingEdge(카메라·PLC 문서)와 Keyence IV4 제품 쪽은 지금 404이고, Cognex 내려받기 쪽은 요청 제한(429)으로 읽지 못해 아래 표에서 뺐다.

| 항목 | MVTec MERLIC 5.8 | Zebra Aurora Vision Studio | 이 제품 |
|---|---|---|---|
| GigE Vision, GenTL | 출시 안내의 이미지 획득 인터페이스 목록(GigEVision2, USB3Vision, GenICamGenTL) | 설명서 절 제목("Working with GigE Vision Devices", "Working with GenICam GenTL Devices") | Harvesters와 GenTL 생산자. 가짜 GigE 카메라로 확인, 실물 미확인 |
| RTSP, UVC | 공개 문서에서 확인하지 못함 | 공개 문서에서 확인하지 못함 | RTSP는 MediaMTX로 확인, UVC 미확인 |
| MELSEC | "MELSEC Communication" 플러그인 | 확인하지 못함 | MC 3E 바이너리·ASCII, 독립 구현 대조 |
| Modbus TCP, OPC UA | OPC UA, MODICON 플러그인 | 설명서 절 제목(Modbus TCP, OPC UA) | 둘 다, OPC UA 서명·암호화 선택 |
| EtherNet/IP | 확인하지 못함 | 확인하지 못함 | 명시적 메시지와 암시적 I/O(클래스 1 어댑터) |
| LS XGT | 확인하지 못함 | 확인하지 못함 | FEnet 전용 프로토콜, 독립 구현 대조 |
| S7, PROFINET, ADS | SIMATIC S7, TwinCAT ADS 플러그인 | Hilscher 장치를 통한 PROFINET 슬레이브 | 없음 |
| 실물 확인 | 공급사 제품 | 공급사 제품 | 없음 |

출처: <https://www.mvtec.com/products/merlic/documentation/release-notes/585>, <https://docs.adaptive-vision.com/current/studio/>. MERLIC 표의 일부는 출시 안내 페이지의 요약에서 읽었으므로 도입 결정 전에는 MERLIC 5.8 설명서로 다시 확인한다. Aurora Vision은 절 제목만 읽었다. 공개 문서에 없는 항목을 "없음"으로 쓰지 않았다.

## 남은 차이

가치 순.

1. 실물 PLC 한 대와 실물 카메라 한 대의 현장 반나절. 판매 문장을 바꾸는 항목이다.
2. 하드웨어 트리거의 실물 확인. 가짜 GigE 카메라에 트리거 입력이 없어 대본 카메라로만 확인했다.
3. 라인 연결 상태를 서버 화면에서 보는 경로와 카드(조정자 절).
4. ODVA 제조사 번호와 적합성 시험(소유자 결정). 그전에는 Generic Ethernet Module로만 연결한다.
5. Siemens S7, PROFINET, TwinCAT ADS. 이번 범위가 아니다.
6. UVC 실물 확인과 ONVIF 실물 카메라의 RTSP 주소 조회.
