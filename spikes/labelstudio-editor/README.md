# Label Studio 편집기 삽입 실험

**판정은 조건부 채택.** 상자, 다각형, 브러시 마스크를 모두 불러와 편집하고, 기존 영역 ID를 유지한 채 원본 픽셀 JSON으로 추출했다. 모두비전 웹판에는 동일 출처 iframe에 고정 빌드를 싣는 방식이 적합하다. 실제 제품 교체는 한국어 UI 범위, 원본 마스크 보존, 대용량 작업 성능, 오디오 디코더 배포 조건을 확정한 뒤 진행한다.

## 실행

Node.js 24, npm, Bash, curl, tar가 필요하다. 첫 빌드에서 GitHub와 npm/Yarn 레지스트리에 접근한다. 합성 검사 이미지 두 장은 저장소에 포함했다.

```bash
cd spikes/labelstudio-editor
npm ci
npm run prepare-editor
npm run build
npm run preview -- --host 127.0.0.1
```

브라우저에서 `http://127.0.0.1:4173/`을 연다. 기본 화면은 iframe과 1200×900 이미지다. 상단의 **12 MP**는 4000×3000 이미지, **직접 삽입**은 호스트 문서에 편집기를 붙인 비교 화면이다. 상자를 끌어 이동하고, 다각형을 선택해 꼭짓점을 끌 수 있다. 기존 마스크를 수정하려면 오른쪽 영역 목록에서 **마스크 결함**을 선택하고 브러시 도구로 기존 마스크 바깥까지 칠한다. 상단 **JSON 읽기**를 누르면 하단 결과에서 원본 픽셀 JSON과 Label Studio 원본 JSON을 각각 다운로드할 수 있다.

미리보기 서버를 실행한 상태로 다른 터미널에서 재검증한다.

```bash
cd spikes/labelstudio-editor
npx playwright install chromium
npm run verify
```

Playwright는 두 해상도에서 기존 라벨과 원본 마스크를 확인한 뒤 마우스로 편집하고, 호스트의 다운로드 버튼으로 받은 JSON을 검사한다. 결과와 스크린샷은 `.evidence-local/`에 기록한다. 앱의 이미지 편집 경로는 정적 HTTP 파일만 사용했다. 검증 중 브라우저 오류, HTTP 요청 실패와 외부 HTTP 요청은 없었다.

## 소비 방식과 React

- 공식 문서는 **1.11.0부터 별도 standalone 배포 지원을 종료**했다고 명시한다. npm에서 조회한 과거 패키지는 `@heartexlabs/label-studio@1.8.0`(2023-06), `label-studio@1.0.1`(2021-03), 별도 게시자의 `label-studio-frontend@1.7.1`(2023-04)이었다. 이번 릴리스 소스의 `@humansignal/editor`는 `private: true`이고 공개 npm 조회는 404였다. [공식 프런트엔드 문서](https://labelstud.io/guide/frontend) · [편집기 패키지](https://github.com/HumanSignal/label-studio/blob/1.23.2/web/libs/editor/package.json)
- Label Studio Community **1.23.2**의 커밋 `df96d79183156e556d91825d15fa7721f1145e1a`를 고정하고, 상류 Yarn 잠금 파일과 `NODE_ENV=production MODE=standalone yarn nx run editor:build:production`을 사용했다. Nx가 생성한 `main.js`는 `import.meta.url`을 쓰므로 `type="module"`로 로드하고, 편집기 CSS와 런타임 자산을 같은 경로에 둔다. `new window.LabelStudio(element, options)`로 시작한다. 상류 코드는 수정하지 않았다. 모노레포의 standalone 빌드 타깃은 동작했고, 제품에서 쓸 삽입·저장 API의 호환성은 릴리스마다 직접 검증해야 한다. [상류 README](https://github.com/HumanSignal/label-studio/blob/1.23.2/web/libs/editor/README.md) · [Nx 빌드 설정](https://github.com/HumanSignal/label-studio/blob/1.23.2/web/libs/editor/project.json)
- 편집기 빌드에 **React/React DOM 18.3.1**이 들어간다. 이 실험은 `instanceOptions.reactVersion: "v18"`로 `createRoot` 경로를 사용했다. 소스에 React 17 방식의 렌더링 경로도 있지만 실제 번들 의존성은 18.3.1이다. 호스트도 React 18.3.1을 썼으며 양쪽이 별도 React 런타임을 사용한다. iframe은 메시지로만 연결하므로 호스트에서 편집기용 React를 공급할 필요가 없다. React 컴포넌트 직접 import, 버전 중복 제거와 React 19 조합은 미검증이다. Yarn은 몇몇 상류 의존성의 React peer 경고를 출력했으나 이미지 편집은 통과했다. [상류 마운트 코드](https://github.com/HumanSignal/label-studio/blob/1.23.2/web/libs/editor/src/LabelStudio.tsx)

## 좌표와 마스크 왕복

[annotations.js](annotations.js)에서 초기 픽셀 좌표를 `x_pct = 100 × x_px / original_width`, `y_pct = 100 × y_px / original_height`로 변환해 `task.annotations[].result`에 넣는다. 너비·높이와 다각형 꼭짓점도 축별로 계산한다. [mount.js](mount.js)에서 `annotationStore.selected.serializeAnnotation()`을 호출하고 `x_px = x_pct × original_width / 100`, `y_px = y_pct × original_height / 100`으로 되돌린다. 서브픽셀 좌표는 그대로 보존한다. 이 샘플은 이미지 회전 0°만 처리하며 결과의 원본 크기와 회전 값을 검사한다. [Label Studio 좌표 형식](https://labelstud.io/guide/export#Units-of-image-annotations)

실제 1200×900 내보내기에서 상자의 X는 **192 → 252.3279 px**, 다각형의 첫 꼭짓점은 **(564, 207) → (533.8361, 180.7609) px**였다. 예를 들어 상자의 Label Studio 원본 `x: 21.027322404371585`는 `21.027322404371585 × 1200 / 100 = 252.32786885245903`이다. 아래는 [픽셀 JSON](evidence/pixels-1200.json)에서 RLE 배열만 생략한 발췌다.

```json
{
  "width": 1200,
  "height": 900,
  "regions": [
    {
      "id": "seed-box", "type": "rectanglelabels", "label": "상자 결함",
      "x": 252.32786885245903, "y": 243.73469387755102,
      "width": 168.00000000000003, "height": 153, "rotation": 0
    },
    {
      "id": "seed-poly", "type": "polygonlabels", "label": "다각형 결함",
      "points": [[533.8360655737704, 180.76093294460642], [744, 252], [624, 396]]
    },
    {
      "id": "seed-mask", "type": "brushlabels", "label": "마스크 결함",
      "format": "ls-rle-rgba", "rleBytes": 857, "rleJsonBytes": 3018,
      "decodedRgbaBytes": 4320000, "nonzeroAlphaPixels": 4937,
      "inclusiveBounds": [660, 594, 825, 648]
    }
  ]
}
```

브러시의 원본 결과는 `type: "brushlabels"`, `value.format: "rle"`, `value.rle: number[]`다. RLE를 상류와 같은 `@thi.ng/rle-pack@3.1.117`로 풀면 행 우선 RGBA 바이트 배열이다. 픽셀 `(x,y)`의 알파는 `rgba[4 × (y × width + x) + 3]`에 있다. 기준값 0보다 큰 알파 픽셀 수와 포함 경계도 계산했다. JSON 바이트는 `JSON.stringify(rle)`로 RLE 배열만 압축 없이 직렬화한 길이다. 실제 제품에서 반투명 경계를 이진 마스크로 바꿀 때 쓸 임곗값은 별도 결정이 필요하다. [상류 브러시 직렬화](https://github.com/HumanSignal/label-studio/blob/1.23.2/web/libs/editor/src/regions/BrushRegion.jsx) · [상류 캔버스 구현](https://github.com/HumanSignal/label-studio/blob/1.23.2/web/libs/editor/src/utils/canvas.js)

| 원본 이미지 | RLE 바이트, 초기 → 편집 | 편집 RLE 배열 JSON | 디코딩 RGBA | 알파 > 0, 초기 → 편집 |
| --- | ---: | ---: | ---: | ---: |
| 1200×900 | 463 → 857 B | 3,018 B | 4,320,000 B | 3,456 → 4,937 |
| 4000×3000 | 3,190 → 4,571 B | 16,378 B | 48,000,000 B | 38,400 → 54,234 |

**원본 마스크 보존에 플래그가 필요했다.** 기본 standalone 설정에서 손대지 않은 1200×900 샘플을 직렬화했을 때 첫 행이 Y=594에서 593으로 밀리고 알파 픽셀이 3,456에서 3,552로 늘었다. Label Studio Community가 활성화하는 `fflag_feat_front_lsdv_4583_multi_image_segmentation_short`를 켜면 화면 크기에서 다시 래스터화하는 경로 대신 원본 크기의 캔버스를 사용한다. 이 설정에서 두 이미지 모두 초기 마스크의 **RLE 배열 전체가 가져오기 전과 일치**했고, 편집한 뒤에도 기존 마스크 ID가 유지됐다. 압축 크기는 마스크 모양과 복잡도에 따라 달라진다. [Community 플래그 설정](https://github.com/HumanSignal/label-studio/blob/1.23.2/label_studio/core/feature_flags/stale_feature_flags.py)

전체 파일은 [1200×900 원본 JSON](evidence/label-studio-1200.json) · [4000×3000 원본 JSON](evidence/label-studio-4000.json) · [4000×3000 픽셀 JSON](evidence/pixels-4000.json)에 있다.

## 번들 크기

Node 24.23.0에서 생성한 `dist/label-studio/`의 파일 크기다. gzip은 파일별 Node zlib 기본 압축 크기이며, Vite 미리보기에서 측정한 전송량과는 별개다. Vite 빌드 로그의 호스트 JS는 144.40 kB(gzip 47.62 kB), 공용 변환·마운트 모듈은 7.68 kB(gzip 3.48 kB)였다.

| 파일 | 원본 바이트 | gzip 바이트 |
| --- | ---: | ---: |
| `main.css` | 1,521,562 | 204,438 |
| `main.js` | 4,809,873 | 1,407,801 |
| `603.js` | 5,276 | 2,113 |
| `710.js` | 128,471 | 47,981 |
| `715.js` | 1,928 | 759 |
| `743.js` | 2,098 | 941 |
| `911.js` | 6,188 | 2,144 |
| JS·CSS 합계 | 6,475,396 | 1,666,177 |

폰트·SVG·WASM·고지까지 포함한 편집기 디렉터리는 **9,066,539 B**다. 호스트와 두 샘플 JPEG는 별도다.

빌드 스크립트는 Webpack의 런타임 자산과 고지 파일을 복사한다. 원본 소스맵과 상류 데모 이미지는 복사 대상에서 제외했다. 별도 Webpack 빌드에서 Node 24 기준 peer 및 Sass 사용 중단 경고가 있었고 빌드는 성공했다. [Playwright 실측 파일](evidence/measurements.json)

## 브라우저 동작

- **CSS**. 직접 삽입에서는 상류 전역 규칙이 호스트 `body` 배경을 `rgb(238, 241, 244)`에서 `rgb(253, 253, 252)`로 바꿨다. 반대 방향으로 호스트의 `.editor button` 규칙이 편집기 버튼을 `Georgia, serif`로 바꿨다. iframe에서는 호스트의 원래 배경과 편집기의 `Figtree, sans-serif`가 함께 유지됐다. iframe 메시지는 송신 창과 출처를 확인한다. [상류 전역 스타일](https://github.com/HumanSignal/label-studio/blob/1.23.2/web/libs/ui/src/tailwind.css)
- **한국어**. 한국어 호스트, XML 라벨, 브라우저 로캘 `ko-KR`, 문서 `lang="ko"`까지 적용했다. 라벨명은 한국어로 보였고 편집기의 `Regions`, `Relations`, `History` 등은 영어로 남았다. 이 릴리스의 standalone 옵션과 편집기 소스에서는 내장 한국어 메시지 카탈로그나 UI 로캘 전환 옵션을 찾지 못했다. 전체 UI 한국어가 필수라면 번역할 상류 컴포넌트 범위를 정하고 패치를 유지해야 한다. [실제 편집 화면](evidence/editor-4000.png)
- **단축키**. 상자 단축키 `1`로 새 영역을 만들고 `Backspace`로 그 영역을 삭제했다. macOS에서 `⌘Z`와 `⌘⇧Z`로 상자 이동을 취소하고 복원했다. `Shift+2`로 실제 크기 보기, `Shift+1`로 맞춤 보기 복귀 후 좌표와 마스크의 일치를 확인했다. `2`와 `3`은 설정에서 각각 다각형과 브러시에 할당했다. 단축키 작업은 iframe에 초점을 둔 상태에서 수행했다. Linux의 Ctrl 조합과 호스트의 제품 단축키 충돌은 별도 검증이 필요하다. [상류 키맵](https://github.com/HumanSignal/label-studio/blob/1.23.2/web/libs/editor/src/core/settings/keymap.json)
- **12 MP**. Apple M3 Pro, macOS arm64, Playwright Chromium 159, 1440×960 뷰포트에서 4000×3000 JPEG를 불러와 915×686으로 맞춰 표시했다. 상자와 다각형 이동, 기존 마스크 추가 칠하기, 새 상자 생성·삭제, 실제 크기 전환이 동작했다. 1200×900에서는 다각형 꼭짓점 한 개만 바뀌었고, 4000×3000 맞춤 화면에서 같은 포인터 동작은 다각형 전체를 이동시켰다. 현장 화면에서 보기 배율과 꼭짓점 히트 영역을 확인해야 한다. 아래 시간은 로컬 단일 실행이며 초기 이동부터 이미지 디코딩과 편집 화면 확인까지, 그리고 편집 후 버튼 클릭부터 JSON 두 개 다운로드까지 각각 측정했다. [전체 실측](evidence/measurements.json)

| 원본 | 이동 → 이미지/편집기 확인 | 편집 후 JSON 두 개 받기 |
| --- | ---: | ---: |
| 1200×900 | 1,923 ms | 162 ms |
| 4000×3000 | 1,328 ms | 715 ms |

![Playwright에서 4000×3000 원본의 세 영역을 편집한 화면](evidence/editor-4000.png)

[1200×900 편집 화면](evidence/editor-1200.png)

## 배포 고지와 남은 일

- Label Studio Community에는 저장소 루트 `LICENSE`, `NOTICE`, 편집기 자체 `web/libs/editor/LICENSE`가 있다. 빌드 스크립트는 이 파일들과 Webpack이 추출한 `3rdpartylicenses.txt`, Figtree의 SIL OFL 1.1, 호스트 React 및 RLE 의존성의 라이선스 원문을 정적 산출물에 포함한다. 상류 소스를 수정해 배포하는 경우 Apache-2.0에 따라 해당 파일에 변경 사실을 표시하고 기존 고지를 보존한다. [저장소 LICENSE](https://github.com/HumanSignal/label-studio/blob/1.23.2/LICENSE) · [저장소 NOTICE](https://github.com/HumanSignal/label-studio/blob/1.23.2/NOTICE) · [편집기 LICENSE](https://github.com/HumanSignal/label-studio/blob/1.23.2/web/libs/editor/LICENSE) · [Figtree OFL](https://github.com/google/fonts/blob/59f428d689f570e2929fbcaa59eeb15012deb460/ofl/figtree/OFL.txt)
- **Apache-2.0 고지로 끝나지 않는다.** 이미지 세 종류만 설정해도 상류 빌드에 `@humansignal/audio-file-decoder@0.1.5` (**LGPL-2.1-or-later**)와 `decode-audio.wasm` 1,214,176 B가 들어간다. 패키지의 라이선스 원문도 복사했다. 제품 배포는 이미지 전용 빌드로 JS와 WASM 모두에서 오디오 의존성을 제거해 다시 검증하거나, 대응 소스·교체/재링크 방식 등 실제 배포 형태의 LGPL 의무를 확인하는 조건이다. LGPL 준수 패키징과 자산별 전체 라이선스 검토는 이번 범위에 포함되지 않았다. [오디오 디코더 소스](https://github.com/HumanSignal/audio-file-decoder) · [LGPL 2.1](https://www.gnu.org/licenses/old-licenses/lgpl-2.1.html)
- **모두비전에서 구현할 것**. 이미지·프로젝트·라벨 ID 매핑, 저장 API와 버전/동시 수정 처리, 작업 전환 시 미저장 변경 처리, SAM 2 마스크 초안의 생성·승인·취소, 기존 데이터 변환과 내보내기(현재 캔버스의 `mask_rle` 필드는 이미지 소스로 읽히므로 Label Studio의 RLE 숫자 배열과 변환 필요), 현장용 한국어 UI와 표시 단축키를 맡아야 한다. 현재 페이지의 저장 동작은 다운로드다.
- **미검증**. Linux 서버 배포 및 Chrome 이외 브라우저, 현장 원본·EXIF 회전·회전된 상자·홀/분리 마스크에서의 기존 포맷 왕복, 여러 마스크·45 MP·연속 이미지 전환 시 메모리와 지연, 확대 상태에서의 픽셀 단위 브러시/꼭짓점 편집, 브러시 지우개, 전체 단축키·접근성, CSP, 번들 장기 유지보수와 업데이트 검증이 남았다. Annotorious 전환 조건은 Label Studio 구동 실패였으므로 이번에는 실행하지 않았다.
