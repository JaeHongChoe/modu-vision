import { useState, type SyntheticEvent } from 'react';
import { Button } from '../../components/Button';
import { Pill } from '../../components/Tag';
import { Segmented } from '../../components/Segmented';
import { enhancement as M } from '../../messages.enhancement';

import type { CompareMode, useComparePreferences } from './useComparePreferences';

/** 파생 사진에 늘 붙는 표지 */
export function DerivedMark() {
  return (
    <Pill tone="warn" title={M.derivedTitle}>
      {M.derivedMark}
    </Pill>
  );
}

/**
 * 원본과 보정한 사진(파생)을 비교한다: 나란히, 슬라이더, 번갈아 보기.
 * 어느 방식에서도 보정한 사진에는 파생 표지가 붙고, 원본은 한 번에 볼 수 있다.
 */
export function CompareView({
  originalUrl,
  enhancedUrl,
  name,
  serverLabel,
  preferences,
}: {
  preferences: ReturnType<typeof useComparePreferences>;
  originalUrl: string;
  enhancedUrl: string;
  name: string;
  serverLabel?: string;
}) {
  const { mode, setMode, cut, setCut, showOriginal, setShowOriginal, large, setLarge } =
    preferences;
  // 표지 띠를 포함한 파생 사진의 비율로 두 사진의 표시 폭을 맞춘다.
  const [aspect, setAspect] = useState(0);
  const measure = (event: SyntheticEvent<HTMLImageElement>) => {
    const { naturalWidth, naturalHeight } = event.currentTarget;
    if (naturalHeight) setAspect(naturalWidth / naturalHeight);
  };
  const fit =
    aspect && !large ? { maxWidth: `calc(max(210px, 100dvh - 268px) * ${aspect})` } : undefined;
  return (
    <section className="enh-compare" aria-label={M.compareLabel}>
      <div className="row seg-fit">
        <Segmented<CompareMode>
          label={M.viewMode}
          value={mode}
          onChange={(next) => {
            setMode(next);
            setLarge(false);
          }}
          options={[
            { value: 'side', label: M.sideBySide },
            { value: 'slider', label: M.slider },
            { value: 'toggle', label: `${M.showOriginal} / ${M.showEnhanced}` },
          ]}
        />
        {(mode !== 'side' || large || (aspect > 0 && aspect < 0.8)) && (
          <Button size="sm" onClick={() => setLarge(!large)}>
            {large ? M.fit : M.enlarge}
          </Button>
        )}
      </div>
      {mode === 'side' && (
        <div className="enh-pair">
          <figure className="enh-figure" style={fit}>
            <figcaption>
              <span className="enh-tag orig">{M.originalMark}</span>
            </figcaption>
            <div className="enh-stage">
              <img src={originalUrl} alt={`${name} — ${M.originalFigure}`} />
            </div>
          </figure>
          <figure className="enh-figure" style={fit}>
            <figcaption>
              <span className="enh-tag">{M.derivedMark}</span>
            </figcaption>
            <div className="enh-stage derived">
              <img onLoad={measure} src={enhancedUrl} alt={`${name} — ${M.enhancedFigure}`} />
            </div>
          </figure>
        </div>
      )}
      {mode === 'slider' && (
        <figure className="enh-figure" style={fit}>
          <div className="enh-legends">
            <span className="enh-tag orig">{M.originalMark}</span>
            <span className="enh-tag">{M.derivedMark}</span>
          </div>
          <div className="enh-stage enh-slider-stage derived">
            <img onLoad={measure} src={enhancedUrl} alt={`${name} — ${M.enhancedFigure}`} />
            <img
              className="over"
              src={originalUrl}
              alt={`${name} — ${M.originalFigure}`}
              style={{ clipPath: `inset(0 ${100 - cut}% 0 0)` }}
            />
          </div>
          <input
            className="enh-slider-input"
            type="range"
            min={0}
            max={100}
            step={1}
            value={cut}
            aria-label={M.sliderLabel}
            aria-valuetext={`원본 ${cut}%`}
            onChange={(e) => setCut(Number(e.target.value))}
          />
          <figcaption className="small muted">{M.sliderHelp}</figcaption>
        </figure>
      )}
      {mode === 'toggle' && (
        <figure className="enh-figure" style={fit}>
          <div className="row">
            <Button
              size="sm"
              aria-pressed={showOriginal}
              onClick={() => setShowOriginal((v) => !v)}
            >
              {showOriginal ? M.showEnhanced : M.showOriginal}
            </Button>
            <span className={showOriginal ? 'enh-tag orig' : 'enh-tag'}>
              {showOriginal ? M.originalMark : M.derivedMark}
            </span>
          </div>
          <div className={showOriginal ? 'enh-stage' : 'enh-stage derived'}>
            <img
              onLoad={showOriginal && aspect > 0 ? undefined : measure}
              src={showOriginal ? originalUrl : enhancedUrl}
              alt={`${name} — ${showOriginal ? M.originalFigure : M.enhancedFigure}`}
            />
          </div>
        </figure>
      )}
      <p
        className="small muted"
        title={serverLabel ? M.previewServerLabel(serverLabel) : undefined}
      >
        {M.previewIsDerived} {M.originalNote}
      </p>
    </section>
  );
}
