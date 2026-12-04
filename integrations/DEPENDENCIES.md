# 배포 파일별 외부 구성품

SDK와 게이트웨이를 소스 형태로 배포한다. 새 추론 가중치나 외부 모델 파일은 포함하지 않는다. 장시간 시험용 분류기는 프로젝트의 CPU smoke 학습으로 시험 폴더에서 생성한다.

| 파일 | 직접 의존성 | 확인한 배포 조건과 원문 |
|---|---|---|
| python/pyproject.toml | setuptools (빌드) | [MIT](https://github.com/pypa/setuptools/blob/v68.0.0/LICENSE) |
| python/modu_line/__init__.py | Python 표준 라이브러리 | 제3자 런타임 패키지 없음 |
| dotnet/Modu.Line/Client.cs, dotnet/Checks/Program.cs | .NET 8 기본 클래스 라이브러리 | NuGet 패키지 추가 없음 |
| gateway/protocols.py, gateway/requirements.txt | pymodbus 3.11.4 | [BSD-3-Clause](https://github.com/pymodbus-dev/pymodbus/blob/v3.11.4/LICENSE) |
| gateway/protocols.py, gateway/requirements.txt | asyncua 1.1.8 | [LGPL-3.0-or-later](https://github.com/FreeOpcUa/opcua-asyncio/blob/v1.1.8/COPYING). 사이트 가상 환경에서 교체 가능한 패키지로 불러온다. |
| cpp/inspect.cpp | libcurl 7.81.0 | [curl 라이선스](https://github.com/curl/curl/blob/curl-7_81_0/COPYING) |
| cpp/inspect.cpp | nlohmann/json 3.10.5 | [MIT](https://github.com/nlohmann/json/blob/v3.10.5/LICENSE.MIT) |
| cpp/inspect.cpp | OpenSSL 3 libcrypto | [Apache-2.0](https://github.com/openssl/openssl/blob/openssl-3.0.2/LICENSE.txt) |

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
| [pycparser 3.12](https://pypi.org/project/pycparser/3.12/) | licenses/LICENSE | BSD-3-Clause | `0a9e78156ae8b96caf1b4f11ac2df424b83de29736f9e757630548a6272fdf90` |
| [pymodbus 3.11.4](https://pypi.org/project/pymodbus/3.11.4/) | licenses/LICENSE | BSD-3-Clause | `572a4d6fa7541553f70cc6d494fbcbee7eb7d3f2fbd16080d39b20cccda26f0b` |
| [pyOpenSSL 26.5.1](https://pypi.org/project/pyOpenSSL/26.5.1/) | licenses/LICENSE | Apache-2.0 | `cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30` |
| [python-dateutil 4.0.0](https://pypi.org/project/python-dateutil/4.0.0/) | licenses/LICENSE | BSD-3-Clause | `ba00f51a0d92823b5a1cde27d8b5b9d2321e67ed8da9bc163eff96d5e17e577e` |
| [pytz 2026.6](https://pypi.org/project/pytz/2026.6/) | LICENSE.txt | MIT | `be8b1a37ebe26c592a90f6c0eb33103a7f383ce2f4d7498c0af9a526990a07b8` |
| [sortedcontainers 2.4.0](https://pypi.org/project/sortedcontainers/2.4.0/) | LICENSE | Apache 2.0 | `1db7cae7fce6452e2e608e401a0f953e0133e4c2d75db69fb8ae851d2086f5b6` |
| [typing_extensions 4.16.0](https://pypi.org/project/typing_extensions/4.16.0/) | licenses/LICENSE | PSF-2.0 | `3b2f81fe21d181c499c59a256c8e1968455d6689d269aa85373bfb6af41da3bf` |
| [tzdata 2026.6](https://pypi.org/project/tzdata/2026.6/) | licenses/LICENSE | Apache-2.0 | `df58f69ea88683035d720b5375bcef0cf5aeaa98a1d098d572e0992c378deb46` |
| [tzdata 2026.6](https://pypi.org/project/tzdata/2026.6/) | licenses/licenses/LICENSE_APACHE | Apache-2.0 | `c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4` |
