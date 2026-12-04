import { useEffect, useRef, useState } from 'react';
import type { SegmentationRegion } from '../api/segmentation';
import { rasterToRgba, type Raster } from '../domain/mask';
import { segResult as R } from '../messages';
import { decodeMask } from './maskImage';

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
  /** 정답 마스크 PNG. 없으면 영역 상자만 그린다. */
  maskUrl?: string;
  /** 마스크 픽셀 값 n에 해당하는 종류 (사진의 maskClasses) */
  maskClasses?: readonly string[];
  /** 프로젝트의 결함 종류 (색의 순서) */
  classes: readonly string[];
  missed?: readonly SegmentationRegion[];
  wrong?: readonly SegmentationRegion[];
  /** 정답과 대응된 모델의 예측 영역 */
  found?: readonly SegmentationRegion[];
  /** 모델이 찾은 영역의 투명 PNG (사진별 예측 마스크) */
  predictionUrl?: string;
  show: CompareShow;
  /** 원본 크기. 마스크를 읽지 못해도 영역 상자를 그릴 수 있다. */
  size?: { width: number; height: number };
  /** 모델이 찾은 영역의 투명 PNG (새 사진 판정) */
  overlayUrl?: string;
  opacity?: number;
  /** 참이면 둘러싼 칸을 가득 채운다(크게 보기). 거짓이면 칸 너비에 맞춰 사진 비율로 늘어난다. */
  fill?: boolean;
}

const STROKE = { missed: '#f5a524', wrong: '#e5484d', found: '#14b8a6' } as const;

/** 원본 사진 위에 정답 마스크와 모델이 놓친·잘못 표시한 영역을 겹쳐 보인다. 좌표는 원본 픽셀이다. */
export function MaskCompare({
  src,
  alt,
  maskUrl,
  maskClasses = [],
  classes,
  missed = [],
  wrong = [],
  found = [],
  predictionUrl,
  show,
  size,
  overlayUrl,
  opacity = 60,
  fill = true,
}: Props) {
  const [raster, setRaster] = useState<Raster | null>(null);
  const [failed, setFailed] = useState(false);
  const [natural, setNatural] = useState<{ width: number; height: number } | null>(null);
  const canvas = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    if (!maskUrl) return;
    let cancelled = false;
    decodeMask(maskUrl)
      .then((r) => {
        if (!cancelled) {
          setRaster(r);
          setFailed(false);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setRaster(null);
          setFailed(true);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [maskUrl]);

  useEffect(() => {
    const c = canvas.current;
    if (!c || !raster) return;
    const ctx = c.getContext('2d');
    if (!ctx) return;
    const rgba = rasterToRgba(raster, maskClasses, classes, 1);
    ctx.putImageData(
      new ImageData(rgba as Uint8ClampedArray<ArrayBuffer>, raster.width, raster.height),
      0,
      0,
    );
  }, [raster, maskClasses, classes]);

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
        {overlayUrl && (
          <img
            className="mask-overlay"
            src={overlayUrl}
            alt=""
            style={{ opacity: opacity / 100 }}
          />
        )}
        {predictionUrl && show.predicted && (
          <img
            className="mask-overlay"
            src={predictionUrl}
            alt=""
            style={{ opacity: opacity / 100 }}
          />
        )}
        {dims && (
          <svg
            viewBox={`0 0 ${dims.width} ${dims.height}`}
            preserveAspectRatio="none"
            aria-hidden="true"
          >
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
        {failed && (
          <span className="mask-failed small" role="status">
            {R.maskMissing}
          </span>
        )}
      </div>
    </div>
  );
}
