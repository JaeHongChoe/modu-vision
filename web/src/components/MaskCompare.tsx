import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { Button } from './Button';
import type { SegmentationRegion } from '../api/segmentation';
import { comparisonTruth, rasterToRgba, type Raster } from '../domain/mask';
import { segResult as R, segmentation as M } from '../messages';
import { decodeMask, MaskChanged } from './maskImage';

export interface CompareShow {
  /** 정답 마스크 */
  mask: boolean;
  missed: boolean;
  wrong: boolean;
  /** 모델이 찾은 영역(예측 마스크). 없으면 끈 것으로 본다. */
  predicted?: boolean;
  /** 정답과 맞은 예측 영역의 상자 */
  found?: boolean;
}

interface Props {
  src: string;
  alt: string;
  layers: ReturnType<typeof useMaskLayers>;
  classColors?: boolean;
  onlyClass?: string;
  /** 마스크 픽셀 값 n에 해당하는 종류 (사진의 maskClasses) */
  maskClasses?: readonly string[];
  /** 프로젝트의 결함 종류 (색의 순서) */
  classes: readonly string[];
  missed?: readonly SegmentationRegion[];
  wrong?: readonly SegmentationRegion[];
  /** 정답과 대응된 모델의 예측 영역 */
  found?: readonly SegmentationRegion[];
  /** 새 사진 판정에서 사용자가 고른 영역 */
  selected?: SegmentationRegion | null;
  show: CompareShow;
  /** 원본 크기. 마스크를 읽지 못해도 영역 상자를 그릴 수 있다. */
  size?: { width: number; height: number };
  opacity?: number;
  /** 참이면 둘러싼 칸을 가득 채운다(크게 보기). 거짓이면 칸 너비에 맞춰 사진 비율로 늘어난다. */
  fill?: boolean;
}

const STROKE = { missed: '#f5a524', wrong: '#e5484d', found: '#14b8a6' } as const;

/** 이미지와 별도로 오류를 알려 확대하거나 이동한 뒤에도 다시 시도할 수 있게 한다. */
export function useMaskLayers(
  maskUrl?: string,
  predictionUrl?: string | null,
  size?: { width: number; height: number },
  onMaskChanged?: () => void,
) {
  const [attempt, retry] = useState(0);
  const [truth, setTruth] = useState<{
    src: string;
    attempt: number;
    value: Raster | null;
    changed?: boolean;
  }>();
  const [prediction, setPrediction] = useState<{ src: string; attempt: number; loaded: boolean }>();
  const width = size?.width;
  const height = size?.height;
  useEffect(() => {
    if (!maskUrl) {
      // 창을 닫거나 겹침을 끄면 원본 크기의 픽셀 배열을 해제한다.
      setTruth(undefined);
      return;
    }
    let cancelled = false;
    void decodeMask(maskUrl, width, height)
      .then((value) => {
        if (!cancelled) setTruth({ src: maskUrl, attempt, value });
      })
      .catch((err) => {
        if (!cancelled)
          setTruth({ src: maskUrl, attempt, value: null, changed: err instanceof MaskChanged });
      });
    return () => {
      cancelled = true;
    };
  }, [maskUrl, attempt, width, height]);

  const raster =
    maskUrl && truth?.src === maskUrl && truth.attempt === attempt ? truth.value : undefined;
  const loaded =
    predictionUrl && prediction?.src === predictionUrl && prediction.attempt === attempt
      ? prediction.loaded
      : undefined;
  const changed = raster === null && truth?.changed;
  const failed = raster === null || loaded === false;
  const pending = (maskUrl && raster === undefined) || (predictionUrl && loaded === undefined);
  return {
    raster,
    prediction:
      predictionUrl && loaded !== false
        ? {
            src: predictionUrl,
            attempt,
            loaded,
            update: (value: boolean) =>
              setPrediction({ src: predictionUrl, attempt, loaded: value }),
          }
        : null,
    notice: failed ? (
      <div role="alert" className="row small mask-error">
        {raster === null && (
          <span>{changed ? M.maskChanged : onMaskChanged ? M.maskFailed : R.maskMissing}</span>
        )}
        {loaded === false && <span>{R.predictionFailed}</span>}
        <Button
          size="sm"
          onClick={changed && onMaskChanged ? onMaskChanged : () => retry((n) => n + 1)}
        >
          {R.maskRetry}
        </Button>
      </div>
    ) : pending ? (
      <span className="small muted" role="status">
        {maskUrl && raster === undefined
          ? onMaskChanged
            ? M.maskLoading
            : R.truthLoading
          : R.predictionLoading}
      </span>
    ) : null,
  };
}

/** 원본 사진 위에 정답 마스크와 모델이 놓친·잘못 표시한 영역을 겹쳐 보인다. 좌표는 원본 픽셀이다. */
export function MaskCompare({
  src,
  alt,
  layers: { raster, prediction },
  classColors = false,
  onlyClass,
  maskClasses = [],
  classes,
  missed = [],
  wrong = [],
  found = [],
  selected,
  show,
  size,
  opacity = 60,
  fill = true,
}: Props) {
  const [natural, setNatural] = useState<{ width: number; height: number } | null>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const tint = useId();

  useLayoutEffect(() => {
    const c = canvas.current;
    if (!c || !raster) return;
    const ctx = c.getContext('2d');
    if (!ctx) return;
    const rgba = classColors
      ? rasterToRgba(raster, maskClasses, classes, 1, onlyClass ? new Set([onlyClass]) : undefined)
      : comparisonTruth(raster);
    ctx.putImageData(
      new ImageData(rgba as Uint8ClampedArray<ArrayBuffer>, raster.width, raster.height),
      0,
      0,
    );
  }, [raster, maskClasses, classes, classColors, onlyClass]);

  const dims = raster ?? size ?? natural;
  const ratio = dims ? dims.width / dims.height : 1;
  return (
    <div className={fill ? 'mask-frame' : 'mask-flow'}>
      <div className="mask-compare" style={{ ['--ratio' as string]: String(ratio) }}>
        <img
          src={src}
          alt={alt}
          draggable={false}
          onLoad={(e) =>
            setNatural({
              width: e.currentTarget.naturalWidth,
              height: e.currentTarget.naturalHeight,
            })
          }
        />
        {raster && (
          <canvas
            ref={canvas}
            width={raster.width}
            height={raster.height}
            style={{ opacity: show.mask ? opacity / 100 : 0 }}
          />
        )}
        {prediction && (
          <img
            key={`${prediction.src}:${prediction.attempt}`}
            className={classColors ? 'mask-overlay' : 'mask-overlay striped'}
            src={prediction.src}
            alt=""
            onLoad={() => prediction.update(true)}
            onError={() => prediction.update(false)}
            style={{
              opacity: opacity / 100,
              visibility: prediction.loaded ? 'visible' : 'hidden',
              filter: classColors ? 'none' : `url(#${tint})`,
            }}
          />
        )}
        {dims && (
          <svg
            viewBox={`0 0 ${dims.width} ${dims.height}`}
            preserveAspectRatio="none"
            aria-hidden="true"
          >
            {!classColors && prediction && (
              <defs>
                <filter id={tint} colorInterpolationFilters="sRGB">
                  {/* 예측 PNG의 채운 픽셀은 알파 155다. 100%로 복원한 뒤 사용자가 고른 진하기를 한 번만 적용한다. */}
                  <feComponentTransfer in="SourceAlpha" result="filled">
                    <feFuncA type="linear" slope={255 / 155} />
                  </feComponentTransfer>
                  <feFlood floodColor="var(--mask-prediction)" />
                  <feComposite in2="filled" operator="in" />
                </filter>
              </defs>
            )}
            {show.missed &&
              missed.map((r, i) => (
                <rect
                  key={`m${i}`}
                  x={r.x}
                  y={r.y}
                  width={r.w}
                  height={r.h}
                  fill="none"
                  stroke={STROKE.missed}
                  strokeWidth={3}
                  strokeDasharray="8 5"
                  vectorEffect="non-scaling-stroke"
                />
              ))}
            {show.found &&
              found.map((r, i) => (
                <rect
                  key={`f${i}`}
                  x={r.x}
                  y={r.y}
                  width={r.w}
                  height={r.h}
                  fill="none"
                  stroke={STROKE.found}
                  strokeWidth={3}
                  vectorEffect="non-scaling-stroke"
                />
              ))}
            {show.wrong &&
              wrong.map((r, i) => (
                <rect
                  key={`w${i}`}
                  x={r.x}
                  y={r.y}
                  width={r.w}
                  height={r.h}
                  fill="none"
                  stroke={STROKE.wrong}
                  strokeWidth={3}
                  strokeDasharray="1 5"
                  strokeLinecap="round"
                  vectorEffect="non-scaling-stroke"
                />
              ))}
          </svg>
        )}
        {dims && selected && (
          <svg
            className="zs-outlines"
            viewBox={`0 0 ${dims.width} ${dims.height}`}
            preserveAspectRatio="none"
            aria-hidden="true"
          >
            <g data-highlighted>
              <rect
                className="halo"
                x={selected.x}
                y={selected.y}
                width={selected.w}
                height={selected.h}
              />
              <rect
                className="line"
                x={selected.x}
                y={selected.y}
                width={selected.w}
                height={selected.h}
              />
            </g>
          </svg>
        )}
      </div>
    </div>
  );
}
