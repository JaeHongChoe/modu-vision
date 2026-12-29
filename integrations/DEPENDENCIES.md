# 배포 파일별 외부 구성품

SDK, 게이트웨이, 카메라 수집기를 소스 형태로 배포한다. 추론 가중치나 외부 모델 파일은 포함하지 않는다. Linux 라인 PC에 설치하는 Python 패키지는 모두 `gateway/constraints-linux-py313.txt`에 판과 휠 SHA-256으로 고정되어 있으며, 각 해시는 2026년 12월 14일 PyPI가 공개한 값과 대조했다. 아래 패키지는 어느 것도 사용 통계나 업데이트 확인을 외부로 보내지 않는다(게이트웨이가 여는 연결은 설정한 PLC, 추론 서버, 카메라뿐이다). 클릭 동의가 필요한 제조사 SDK는 쓰지 않는다.

| 파일 | 직접 의존성 | 확인한 배포 조건과 원문 |
|---|---|---|
| python/pyproject.toml | setuptools (빌드) | [MIT](https://github.com/pypa/setuptools/blob/v68.0.0/LICENSE). 라인 PC 설치에는 쓰지 않는다(SDK 폴더를 게이트웨이 폴더에 복사). |
| python/modu_line/__init__.py | Python 표준 라이브러리 | 제3자 런타임 패키지 없음 |
| dotnet/Modu.Line/Client.cs, dotnet/Checks/Program.cs | .NET 8 기본 클래스 라이브러리 | NuGet 패키지 추가 없음 |
| gateway/mqtt_output.py | paho-mqtt 2.1.0 | [EPL-2.0 또는 EDL-1.0](https://github.com/eclipse-paho/paho.mqtt.python/blob/v2.1.0/LICENSE.txt) 중 EDL-1.0(BSD-3-Clause) 적용. 휠의 `LICENSE.txt`는 안내문뿐이며 원문은 [휠에 묶인 제3자 코드](#휠에-묶인-제3자-코드와-고지-원문) 참조 |
| collector/part_code.py | zxing-cpp 3.0.0 | Apache-2.0. 확장 모듈에 pybind11과 Zint 프로젝트의 libzint·libzueci(모두 BSD-3-Clause)가 들어 있다. [휠에 묶인 제3자 코드](#휠에-묶인-제3자-코드와-고지-원문) 참조 |
| gateway/protocols.py, gateway/requirements.txt | pymodbus 3.11.4 | [BSD-3-Clause](https://github.com/pymodbus-dev/pymodbus/blob/v3.11.4/LICENSE) |
| gateway/protocols.py, gateway/requirements.txt | asyncua 1.1.8 | [LGPL-3.0-or-later](https://github.com/FreeOpcUa/opcua-asyncio/blob/v1.1.8/COPYING). 사이트 가상 환경에서 교체 가능한 패키지로 불러온다. 서명·암호화 OPC UA에 cryptography와 pyOpenSSL을 쓴다. |
| gateway/melsec.py, xgt.py, enip.py, enip_io.py, families.py | Python 표준 라이브러리 | MC 3E, XGT FEnet, EtherNet/IP(명시적·암시적)는 공개 규격으로 직접 구현했다. 제3자 패키지 없음. |
| gateway/doctor.py | Python 표준 라이브러리 | 제3자 패키지 없음. 카메라 확인에는 수집기 모듈을 불러온다. |
| collector/sources.py, collector/requirements.txt | harvesters 1.4.3 | [Apache-2.0](https://github.com/genicam/harvesters/blob/1.4.3/LICENSE). GenICam 카메라에만 쓴다. 네트워크 코드는 GenICam XML 주소 해석(`urllib.parse`)뿐이다. |
| collector/sources.py, collector/requirements.txt | genicam 1.6.0 (EMVA GenApi/GenTL 바인딩) | `LicenseRef-GenICam-1.6`: EMVA 저작권의 BSD 계열 조건으로, **수정하지 않은** 소스·바이너리의 재배포를 허용하고 고지 유지를 요구한다. 클릭 동의 없음. 휠에 포함된 시험용 생산자(viky)와 구성품(expat, pcre2, zlib, xxhash 등)의 원문은 `genicam/licenses/`에 있다. |
| collector/sources.py | GenTL 생산자 (Aravis 등) | 운영 체제 또는 통합 업체가 따로 설치하는 동적 라이브러리. Aravis는 LGPL-2.1-or-later(0.9.3 소스 타르볼의 COPYING 확인)이며 저장소와 휠 묶음에 넣지 않는다. 생산자가 없으면 GenICam 장치를 열지 않는다. |
| collector/pixels.py, collector/requirements.txt | numpy 2.5.5 | BSD-3-Clause. 휠에 OpenBLAS·LAPACK(BSD-3-Clause)과 GCC 런타임 libgfortran(GPL-3.0-or-later WITH GCC-exception-3.1)이 포함되어 있다. |
| collector/pixels.py, collector/requirements.txt | pillow 13.0.0 | MIT-CMU. 휠에 포함된 libjpeg-turbo, libpng, zlib 등의 원문은 휠의 `licenses/LICENSE`에 있다. 제품 서버와 같은 판이다. |
| collector/sources.py (RTSP, ONVIF, UVC) | ffmpeg 프로그램 | 운영 체제 또는 통합 업체가 따로 설치하는 실행 파일이며 파이프로만 연결한다. 시험에는 BtbN의 LGPL 빌드 n9.1(LGPL-3.0, x264·x265 없음)을 썼다. H.264는 FFmpeg 자체 디코더(libavcodec `h264`, LGPL)가 푼다. GPL 빌드(x264 포함)를 쓰면 그 배포 조건이 적용된다. |
| cpp/inspect.cpp | libcurl 7.81.0 | [curl 라이선스](https://github.com/curl/curl/blob/curl-7_81_0/COPYING) |
| cpp/inspect.cpp | nlohmann/json 3.10.5 | [MIT](https://github.com/nlohmann/json/blob/v3.10.5/LICENSE.MIT) |
| cpp/inspect.cpp | OpenSSL 3 libcrypto | [Apache-2.0](https://github.com/openssl/openssl/blob/openssl-3.0.2/LICENSE.txt) |

## Windows 10/11 x64

- 일반 CPython 3.13에서 `gateway/constraints-windows-py313.txt`를 `--only-binary=:all: --require-hashes -r`로 설치합니다. Linux와 같은 판 19개입니다. 공통 휠 13개와 Windows 전용 휠 6개(cffi, cryptography, genicam, numpy, pillow, zxing-cpp)의 PyPI SHA-256을 고정했습니다. Windows용 cryptography는 CPython 3.11 이상 호환 ABI 휠입니다. [Windows 전용 휠 6개의 원시 파일 및 고지 목록](windows/WHEEL-NOTICES.md)에 DLL·PYD와 라이선스 파일별 경로와 SHA-256을 기록했습니다. 재배포 때는 각 Windows 휠에 동봉된 고지와 라이선스도 보존하십시오.
- NumPy 휠에는 OpenBLAS와 Microsoft Visual C++ 런타임(`msvcp140`), GenICam 휠에는 VC142용 DLL과 별도 고지 파일이 있습니다. Microsoft 런타임을 묶어 전달하기 전에 배포 주체의 Visual Studio 사용권, 해당 판의 REDIST 목록과 재배포 조건을 [Microsoft의 Visual C++ 재배포 안내](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files?view=msvc-170)와 대조하십시오. 권한이 확인되지 않은 파일은 재배포하지 마십시오.
- 시험 전용 Python 패키지 21개(pytest와 그 의존성, 루프백 MQTT 브로커 amqtt와 그 의존성)는 [시험용 잠금 파일](tests/constraints-windows-py313.txt)에 판과 휠 해시를 고정했습니다. 브로커 시험은 Windows CI에서도 건너뛰지 않습니다. Windows C++ 검증용 curl, OpenSSL, nlohmann-json의 vcpkg 기준 커밋은 [시험용 매니페스트](tests/vcpkg.json)에 고정했습니다. 이 도구들은 라인 PC 설치 프로그램에 포함하지 않습니다.
- 서비스 호스트(`gateway/windows_service.py`)는 Python 표준 라이브러리의 ctypes로 [Windows 서비스 관리자](https://learn.microsoft.com/en-us/windows/win32/api/winsvc/nf-winsvc-startservicectrldispatcherw)에 연결합니다. 설치와 해제는 Windows PowerShell과 sc.exe를 사용합니다. 별도 서비스 도구를 배포하지 않습니다.
- Windows에서 제외한 PLC 프로토콜은 없습니다. GenICam은 장치에 맞는 Windows x64 GenTL 생산자, RTSP와 ONVIF는 FFmpeg, UVC는 DirectShow 입력을 지원하는 FFmpeg가 필요합니다. Linux용 V4L2 장치 경로와 Linux용 생산자 바이너리는 Windows에서 사용할 수 없습니다. 제조사 구성품의 Windows 서비스 실행 지원과 사용 조건은 도입 전에 확인하십시오.

## Python 패키지 원본 대조

Ubuntu x86_64, Python 3.13 시험 환경에 설치한 공식 배포본의 METADATA와 라이선스 파일을 읽었다. 아래 경로는 각 배포본의 dist-info 디렉터리 기준이며 SHA-256은 해당 파일의 바이트에 적용한다. 패키지를 묶어 재배포할 때는 원문의 저작권·고지 파일도 보존한다.

| 배포본 | 원문 파일 | 라이선스 | SHA-256 |
|---|---|---|---|
| [aiofiles 25.1.0](https://pypi.org/project/aiofiles/25.1.0/) | licenses/LICENSE | Apache-2.0 | `cb5e8e7e5f4a3988e1063c142c60dc2df75605f4c46515e776e3aca6df976e14` |
| [aiofiles 25.1.0](https://pypi.org/project/aiofiles/25.1.0/) | licenses/NOTICE | Apache-2.0 | `104c58d1d450bd6474c09d8b64bc0182733a60ac3d8c253e334cde8294520ff1` |
| [aiosqlite 0.22.1](https://pypi.org/project/aiosqlite/0.22.1/) | licenses/LICENSE | MIT | `ab0c171dc3ef8bf325a84bb77d855421f2611335ddf6e08816b2922c4edc0f76` |
| [asyncua 1.1.8](https://pypi.org/project/asyncua/1.1.8/) | licenses/COPYING | GNU Lesser General Public License v3 or later | `da7eabb7bafdf7d3ae5e9f223aa5bdc1eece45ac569dc21b3b037520b4464768` |
| [cffi 2.1.1](https://pypi.org/project/cffi/2.1.1/) | licenses/LICENSE | MIT-0 | `5ba24ddc57067f9249add644c3afc41a5d6dc37e23433ef759d95df370b0af63` |
| [cryptography 51.0.0](https://pypi.org/project/cryptography/51.0.0/) | licenses/LICENSE | Apache-2.0 OR BSD-3-Clause | `3e0c7c091a948b82533ba98fd7cbb40432d6f1a9acbf85f5922d2f99a93ae6bb` |
| [cryptography 51.0.0](https://pypi.org/project/cryptography/51.0.0/) | licenses/LICENSE.APACHE | Apache-2.0 OR BSD-3-Clause | `aac73b3148f6d1d7111dbca32099f68d26c644c6813ae1e4f05f6579aa2663fe` |
| [cryptography 51.0.0](https://pypi.org/project/cryptography/51.0.0/) | licenses/LICENSE.BSD | Apache-2.0 OR BSD-3-Clause | `602c4c7482de6479dd2e9793cda275e5e63d773dacd1eca689232ab7008fb4fb` |
| [genicam 1.6.0](https://pypi.org/project/genicam/1.6.0/) | licenses/LICENSE.txt | LicenseRef-GenICam-1.6 (BSD 계열, 수정 없는 재배포) | `4c6fba200603d1a00fc16b0a8907c467bb2f0ff63b6e83bd56ed791b9033342a` |
| [harvesters 1.4.3](https://pypi.org/project/harvesters/1.4.3/) | LICENSE.txt | Apache-2.0 | `39552b1fcea30903369a4bda9a7d33c7e84b86d800f434ba58ec3daa21e8bd54` |
| [numpy 2.5.5](https://pypi.org/project/numpy/2.5.5/) | licenses/LICENSE.txt | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | `8c3433f4b8b93e30a2b54a376ef8d0576a3e1e8d14b14eb288da0a75e0c99627` |
| [pillow 13.0.0](https://pypi.org/project/pillow/13.0.0/) | licenses/LICENSE | MIT-CMU | `dda12a98c1979cf3d94df1cff45d27a4cb3f04a60c76f76902ac54cac03ec0ce` |
| [pycparser 3.12](https://pypi.org/project/pycparser/3.12/) | licenses/LICENSE | BSD-3-Clause | `0a9e78156ae8b96caf1b4f11ac2df424b83de29736f9e757630548a6272fdf90` |
| [pymodbus 3.11.4](https://pypi.org/project/pymodbus/3.11.4/) | licenses/LICENSE | BSD-3-Clause | `572a4d6fa7541553f70cc6d494fbcbee7eb7d3f2fbd16080d39b20cccda26f0b` |
| [pyopenssl 26.5.1](https://pypi.org/project/pyOpenSSL/26.5.1/) | licenses/LICENSE | Apache-2.0 | `cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30` |
| [python-dateutil 4.0.0](https://pypi.org/project/python-dateutil/4.0.0/) | licenses/LICENSE | BSD-3-Clause | `ba00f51a0d92823b5a1cde27d8b5b9d2321e67ed8da9bc163eff96d5e17e577e` |
| [pytz 2026.6](https://pypi.org/project/pytz/2026.6/) | LICENSE.txt | MIT | `be8b1a37ebe26c592a90f6c0eb33103a7f383ce2f4d7498c0af9a526990a07b8` |
| [sortedcontainers 2.4.0](https://pypi.org/project/sortedcontainers/2.4.0/) | LICENSE | Apache 2.0 | `1db7cae7fce6452e2e608e401a0f953e0133e4c2d75db69fb8ae851d2086f5b6` |
| [typing-extensions 4.16.0](https://pypi.org/project/typing_extensions/4.16.0/) | licenses/LICENSE | PSF-2.0 | `3b2f81fe21d181c499c59a256c8e1968455d6689d269aa85373bfb6af41da3bf` |
| [tzdata 2026.6](https://pypi.org/project/tzdata/2026.6/) | licenses/LICENSE | Apache-2.0 | `df58f69ea88683035d720b5375bcef0cf5aeaa98a1d098d572e0992c378deb46` |
| [tzdata 2026.6](https://pypi.org/project/tzdata/2026.6/) | licenses/licenses/LICENSE_APACHE | Apache-2.0 | `c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4` |
| [paho-mqtt 2.1.0](https://pypi.org/project/paho-mqtt/2.1.0/) | licenses/LICENSE.txt | EPL-2.0 OR EDL-1.0 | `66408b049249c3bdb0ba1ed285f5422ce67e371d40151bebd4d806af454ffe7c` |
| [zxing-cpp 3.0.0](https://pypi.org/project/zxing-cpp/3.0.0/) | licenses/LICENSE | Apache-2.0 | `c6596eb7be8581c18be736c846fb9173b69eccf6ef94c5135893ec56bd92ba08` |

## 휠에 묶인 제3자 코드와 고지 원문

PyPI 휠 안의 라이선스 파일만으로는 고지가 모두 들어 있지 않은 경우다. 개발 서버에서 잠금 파일 해시 그대로 받은 휠의 확장 모듈을 문자열 검색하고, 같은 판의 PyPI 소스 배포본(sdist)에서 원문과 빌드 설정을 확인했다(2026-12-19). 휠을 묶어 재배포할 때는 아래 고지와 라이선스 원문을 함께 넣어야 한다. 라인 PC가 PyPI에서 직접 받는 경우에도 같은 원문을 배포 기록에 보관하십시오.

| 포함된 곳 | 구성품 | 라이선스 | 확인한 근거와 원문 |
|---|---|---|---|
| zxing-cpp 3.0.0 확장 모듈(Linux `zxingcpp.cpython-313-x86_64-linux-gnu.so`, Windows `zxingcpp.cp313-win_amd64.pyd`) | pybind11 | BSD-3-Clause | 두 모듈에 `pybind11` 문자열이 있다. sdist `pyproject.toml`의 빌드 의존성 `pybind11[global]`(판 미고정). 원문: [pybind11 LICENSE](https://github.com/pybind/pybind11/blob/master/LICENSE) |
| 같은 확장 모듈 | libzint(Zint 프로젝트, 바코드 생성) | BSD-3-Clause | sdist `core/src/libzint`, `core/CMakeLists.txt`의 `ZXING_USE_BUNDLED_ZINT`(기본 켜짐). 저작권자 Robin Stuart 외. `common.c`에는 Bjoern Hoehrmann의 UTF-8 해독기 고지, `qr.h`에는 Kentaro Fukuchi의 고지가 있다. SVG 출력용 글꼴 부분집합(Arimo, OCR-B)이 들어 있다. 원문은 각 파일 머리말 |
| 같은 확장 모듈 | libzueci(Zint 프로젝트, 문자 집합 변환) | BSD-3-Clause | sdist `core/src/libzueci`. Linux 모듈에서 `zueci` 문자열을 확인했다. Windows 모듈에는 이름 문자열이 없지만 같은 빌드 설정이므로 고지를 함께 넣는다. `zueci.c`에 Bjoern Hoehrmann의 UTF-8 해독기 고지가 있다 |
| paho-mqtt 2.1.0 | EDL-1.0과 EPL-2.0 원문 | EDL-1.0(BSD-3-Clause) 적용 | 휠에는 156바이트 안내문(`LICENSE.txt`)만 있다. sdist의 `edl-v10`(SHA-256 `e8cf7d54ea46c19aba793983889b7f7425e1ebfcaaccec764a7db091646e203c`), `epl-v20`(`8c349f80764d0648e645f41ef23772a70c995a0924b5235f735f4a3d09df127c`) |

## 시험에만 쓰는 도구

아래 도구는 개발 서버의 개발 폴더, 버리는 가상 환경 또는 CI에만 설치하며 라인 PC 잠금 파일에는 들어 있지 않다. amqtt는 시험 잠금 파일로 설치한다. 나머지 도구가 없으면 해당 시험은 건너뛴다.

| 도구 | 용도 | 라이선스 |
|---|---|---|
| [amqtt 0.11.3](https://pypi.org/project/amqtt/0.11.3/) | 로컬 MQTT 브로커. 의존성까지 [Linux 시험 잠금 파일](tests/constraints-linux-py313.txt)과 [Windows 시험 잠금 파일](tests/constraints-windows-py313.txt)에 휠 해시로 고정 | MIT |
| Aravis 0.9.3 (소스 빌드, `-Dgentl-producer=true`) | 가짜 GigE Vision 카메라와 GenTL 생산자 | LGPL-2.1-or-later |
| MediaMTX 1.22.1 | 루프백 RTSP 서버 | MIT |
| FFmpeg n9.1 LGPL 빌드 (BtbN) | RTSP 시험 영상 발행·수신. 발행 측 H.264 인코더는 OpenH264(BSD-2-Clause) | LGPL-3.0 |
| pymcprotocol 0.3.0 | MC 3E 바이트 대조(독립 클라이언트) | MIT |
| pyXGTClient 0.0.1 | XGT FEnet 바이트 대조 | MIT |
| pylogix 1.1.4 | EtherNet/IP 명시적 메시지 대조 | Apache-2.0 |
| pycomm3 1.2.16 | EtherNet/IP 세션·식별 객체·연결 대조 | MIT |
| libplctag ab_server (소스 빌드) | EtherNet/IP 컨트롤러 측 대조 | MPL-2.0 |
| ethernetip 1.2.0, dpkt 1.9.8 | EtherNet/IP 암시적 I/O(클래스 1) 독립 스캐너 | MIT, BSD-3-Clause |
