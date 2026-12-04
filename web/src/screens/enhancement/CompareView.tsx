import { useState } from 'react';
import { Button } from '../../components/Button';
import { Pill } from '../../components/Tag';
import { Segmented } from '../../components/Segmented';
import { enhancement as M } from '../../messages.enhancement';

type Mode = 'side' | 'slider' | 'toggle';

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
}: {
  originalUrl: string;
  enhancedUrl: string;
  name: string;
  serverLabel?: string;
}) {
  const [mode, setMode] = useState<Mode>('side');
  const [cut, setCut] = useState(50);
  const [showOriginal, setShowOriginal] = useState(false);
  return (
    <section className="enh-compare" aria-label={M.compareLabel}>
      <div className="row">
        <Segmented<Mode>
          label={M.viewMode}
          value={mode}
          onChange={setMode}
          options={[
            { value: 'side', label: M.sideBySide },
            { value: 'slider', label: M.slider },
            { value: 'toggle', label: `${M.showOriginal} / ${M.showEnhanced}` },
          ]}
        />
      </div>
      {mode === 'side' && (
        <div className="enh-pair">
          <figure className="enh-figure">
            <div className="enh-stage">
              <img src={originalUrl} alt={`${name} — ${M.originalFigure}`} />
              <span className="enh-tag orig">{M.originalMark}</span>
            </div>
            <figcaption className="small muted">{M.originalFigure}</figcaption>
          </figure>
          <figure className="enh-figure">
            <div className="enh-stage derived">
              <img src={enhancedUrl} alt={`${name} — ${M.enhancedFigure}`} />
              <span className="enh-tag">{M.derivedMark}</span>
            </div>
            <figcaption className="small muted">{M.enhancedFigure}</figcaption>
          </figure>
        </div>
      )}
      {mode === 'slider' && (
        <figure className="enh-figure">
          <div className="enh-stage enh-slider-stage derived">
            <img src={enhancedUrl} alt={`${name} — ${M.enhancedFigure}`} />
            <img
              className="over"
              src={originalUrl}
              alt={`${name} — ${M.originalFigure}`}
              style={{ clipPath: `inset(0 ${100 - cut}% 0 0)` }}
            />
            <span className="enh-tag orig" style={{ left: 6, right: 'auto' }}>
              {M.originalMark}
            </span>
            <span className="enh-tag" style={{ left: 'auto', right: 6 }}>
              {M.derivedMark}
            </span>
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
        <figure className="enh-figure">
          <div className={showOriginal ? 'enh-stage' : 'enh-stage derived'}>
            <img
              src={showOriginal ? originalUrl : enhancedUrl}
              alt={`${name} — ${showOriginal ? M.originalFigure : M.enhancedFigure}`}
            />
            <span className={showOriginal ? 'enh-tag orig' : 'enh-tag'}>
              {showOriginal ? M.originalMark : M.derivedMark}
            </span>
          </div>
          <div className="row">
            <Button
              size="sm"
              aria-pressed={showOriginal}
              onClick={() => setShowOriginal((v) => !v)}
            >
              {showOriginal ? M.showEnhanced : M.showOriginal}
            </Button>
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
