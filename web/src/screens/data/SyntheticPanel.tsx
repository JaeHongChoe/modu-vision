import { useEffect, useMemo, useState } from 'react';
import {
  ApiError,
  useCreateSyntheticPreview,
  useTrainingCatalogue,
  SOURCE_PAGE_SIZE,
  useSyntheticSources,
  type Project,
  type SyntheticPreview,
} from '../../api';
import { Button } from '../../components/Button';
import { ZoomStage } from '../../components/ZoomStage';
import { Pill } from '../../components/Tag';
import { saveBlob } from '../../domain/download';
import { synthesisProblem, synthesisSpec, tintChanges } from '../../domain/synthesis';
import { common } from '../../messages';
import { synthetic as M } from '../../messages.synthetic';
import { SynthesisForm, type FullSynthesis } from './SynthesisForm';

const MAX_SEED = 2147483647;

/** 합성 사진 곁에 늘 붙는 표지. 실제 사진과 헷갈리지 않게 한다. */
export function SyntheticBadge() {
  return (
    <Pill tone="warn" title={M.markLong}>
      {M.mark}
    </Pill>
  );
}

/**
 * 사진과 이름표의 결함 생성: 확인한 양품에 결함을 합성해 미리 본다.
 * 합성 사진은 사진 목록·이름표·내보내기 밖에 있고 어디서도 이름표로 세지 않는다.
 */
export function SyntheticPanel({ project }: { project: Project }) {
  const catalogue = useTrainingCatalogue(project.id, true);
  // 패치와 분할 모델이 결함 생성을 지원한다. 카탈로그의 synthesis 설명에서 종류와 기본값을 읽는다.
  const schema = catalogue.data?.models.find((m) => m.synthesis)?.synthesis;
  const spec = useMemo(() => synthesisSpec(schema), [schema]);
  const [filter, setFilter] = useState('');
  const [{ name, offset }, setPage] = useState({ name: '', offset: 0 });
  const sources = useSyntheticSources(project.id, name, offset);
  const typing = filter.trim() !== name;
  const page = typing ? undefined : sources.data;
  const create = useCreateSyntheticPreview(project.id);
  const [photoId, setPhotoId] = useState('');
  const [seed, setSeed] = useState(42);
  const [value, setValue] = useState<FullSynthesis | null>(null);
  const current = value ?? { ...spec.defaults };
  useEffect(() => {
    if (!typing) return;
    const timer = window.setTimeout(() => setPage({ name: filter.trim(), offset: 0 }), 320);
    return () => window.clearTimeout(timer);
  }, [filter, typing]);
  const selectSource = (id: string) => {
    create.reset();
    setPhotoId(id);
  };
  const changePage = (next: number) => {
    selectSource('');
    setPage({ name, offset: Math.max(0, next) });
  };
  const problem = synthesisProblem(current, spec.perGoodMax);
  const photo = page?.items.find((p) => p.available && (!photoId || p.id === photoId));
  const seedValid = Number.isInteger(seed) && seed >= 0 && seed <= MAX_SEED;
  // 원본이나 설정을 바꾸면 진행 중인 요청에서도 구독을 해제한다.
  // 늦게 도착한 이전 결과에 지금 고른 사진의 이름을 붙이지 않는다.
  const shown = create.data;
  const make = (nextSeed: number) => {
    if (!photo || problem) return;
    create.mutate({
      photoId: photo.id,
      seed: nextSeed,
      options: {
        mode: 'syntheticOnly',
        kinds: current.kinds,
        size: current.size,
        contrast: current.contrast,
        blur: current.blur,
        orientation: current.orientation,
        roiFraction: current.roiFraction,
      },
    });
  };
  return (
    <div className="stack synthetic-panel">
      <p className="small">
        <SyntheticBadge /> {M.panelLead}
      </p>
      <p className="small muted">{M.limits}</p>
      {!page?.normalRequired && (filter || page?.good !== 0) && (
        <div className="field">
          <label htmlFor="synthetic-search">{M.sourceSearch}</label>
          <input
            id="synthetic-search"
            className="input"
            type="search"
            value={filter}
            maxLength={100}
            placeholder={M.sourcePlaceholder}
            onChange={(e) => {
              selectSource('');
              setFilter(e.target.value);
            }}
          />
        </div>
      )}
      {typing || sources.isPending ? (
        <p role="status">{M.sourceLoading}</p>
      ) : sources.isError ? (
        <div className="row">
          <span role="alert">
            {sources.error instanceof ApiError ? sources.error.message : M.sourceFailed}
          </span>
          <Button size="sm" onClick={() => void sources.refetch()}>
            {common.retry}
          </Button>
        </div>
      ) : page?.normalRequired ? (
        <p role="status">{M.normalRequired(project.access?.actions.includes('manage') ?? true)}</p>
      ) : !page?.good ? (
        <p role="status">{M.noGood}</p>
      ) : !page.matched ? (
        <p role="status">{M.sourceEmpty}</p>
      ) : (
        <div className="field">
          <label htmlFor="synthetic-photo">{M.photo}</label>
          <span className="small">
            {M.sourceCount(page.good, page.matched, page.available, !!name)}
          </span>
          <select
            id="synthetic-photo"
            className="input"
            value={photo?.id ?? page.items[0]?.id ?? ''}
            disabled={!photo}
            onChange={(e) => selectSource(e.target.value)}
          >
            {page.items.map((p) => (
              <option key={p.id} value={p.id} disabled={!p.available}>
                {p.available ? p.file : `${p.file} · ${M.sourceHeld}`}
              </option>
            ))}
          </select>
          {(offset > 0 || page.matched > SOURCE_PAGE_SIZE) && (
            <div className="row">
              <Button
                size="sm"
                disabled={offset === 0}
                onClick={() => changePage(offset - SOURCE_PAGE_SIZE)}
              >
                {M.sourcePrevious}
              </Button>
              <span className="small">
                {M.sourceRange(offset + 1, offset + page.items.length, page.matched)}
              </span>
              <Button
                size="sm"
                disabled={offset + page.items.length >= page.matched}
                onClick={() => changePage(offset + SOURCE_PAGE_SIZE)}
              >
                {M.sourceNext}
              </Button>
            </div>
          )}
          {photo ? (
            <span className="hint">{M.goodHelp}</span>
          ) : (
            <span role="status">
              {page.available ? M.heldPage : name ? M.heldSearch : M.heldAll}
            </span>
          )}
        </div>
      )}
      {photo && (
        <>
          <SynthesisForm
            idPrefix="synthetic"
            value={current}
            onChange={(next) => {
              create.reset();
              setValue(next);
            }}
            kinds={spec.kinds}
            problem={problem}
          />
          <div className="field">
            <label htmlFor="synthetic-seed">{M.seed}</label>
            <div className="row">
              <input
                id="synthetic-seed"
                className="input synthetic-seed"
                aria-invalid={!seedValid}
                aria-describedby="synthetic-seed-hint"
                type="number"
                min={0}
                max={MAX_SEED}
                step={1}
                value={Number.isNaN(seed) ? '' : seed}
                onChange={(e) => {
                  create.reset();
                  setSeed(e.target.valueAsNumber);
                }}
              />
              <Button
                size="sm"
                onClick={() => {
                  const next = seedValid && seed < MAX_SEED ? seed + 1 : 0;
                  setSeed(next);
                  make(next);
                }}
                disabled={Boolean(problem) || create.isPending}
              >
                {M.seedNext}
              </Button>
            </div>
            <span id="synthetic-seed-hint" className="hint" role={seedValid ? undefined : 'alert'}>
              {seedValid ? M.seedHint : M.seedInvalid}
            </span>
          </div>
          <div className="row">
            <Button
              variant="primary"
              disabled={Boolean(problem) || !seedValid || create.isPending}
              onClick={() => make(seed)}
            >
              {create.isPending ? M.making : M.make}
            </Button>
          </div>
          {create.isError && (
            <p role="alert">{create.error instanceof ApiError ? create.error.message : M.failed}</p>
          )}
          {shown &&
            (shown.sourcePhotoId === photo.id && shown.seed === seed ? (
              <Preview key={shown.id} preview={shown} source={photo.file} />
            ) : (
              <p role="alert">{M.failed}</p>
            ))}
        </>
      )}
    </div>
  );
}

/** 미리보기 PNG(SYNTHETIC 표시)와, 켜면 달라진 픽셀을 붉게 겹쳐 보이는 마스크 */
function Preview({ preview, source }: { preview: SyntheticPreview; source: string }) {
  const [mask, setMask] = useState(false);
  const [overlay, setOverlay] = useState<Awaited<ReturnType<typeof paintMask>> | null>(null);
  const [zoomed, setZoomed] = useState(false);
  const [state, setState] = useState<'idle' | 'loading' | 'ready' | 'failed'>('idle');
  const showingMask = mask && state === 'ready';
  const [imageState, setImageState] = useState<'loading' | 'ready' | 'failed'>('loading');
  const [fileState, setFileState] = useState<'idle' | 'loading' | 'failed'>('idle');
  useEffect(() => {
    if (!mask || overlay || imageState !== 'ready') return;
    let alive = true;
    setState('loading');
    void paintMask(preview.maskUrl).then(
      (layer) => {
        if (!alive) return;
        setOverlay(layer);
      },
      () => alive && setState('failed'),
    );
    return () => {
      alive = false;
    };
  }, [mask, overlay, imageState, preview.maskUrl]);
  const maskFailed = () => {
    setZoomed(false);
    setMask(true);
    setState('failed');
  };
  const download = async (url: string, name: string) => {
    setFileState('loading');
    try {
      saveBlob(await readPng(url), name);
      setFileState('idle');
    } catch {
      setFileState('failed');
    }
  };
  return (
    <section className="stack synthetic-preview" aria-label={M.previewTitle}>
      <h3 className="h4">
        {M.previewTitle} <SyntheticBadge />
      </h3>
      <figure className="synthetic-figure">
        {imageState === 'failed' ? (
          <div className="row">
            <span role="alert">{M.imageFailed}</span>
            <Button size="sm" onClick={() => setImageState('loading')}>
              {common.retry}
            </Button>
          </div>
        ) : zoomed && overlay?.bounds ? (
          <div className="synthetic-zoom">
            <ZoomStage
              src={preview.imageUrl}
              name={source}
              alt={showingMask ? M.maskAlt : M.previewTitle}
              image={overlay.size}
              initialFrame={overlay.bounds}
              adjustScope="synthetic"
              fill
              onImageError={maskFailed}
            >
              {showingMask && (
                <img
                  className="synthetic-mask"
                  src={overlay.url}
                  onError={maskFailed}
                  alt=""
                  aria-hidden
                  draggable={false}
                />
              )}
            </ZoomStage>
          </div>
        ) : (
          <div className="synthetic-frame">
            <div className="synthetic-stage">
              <img
                src={preview.previewUrl}
                alt={M.previewAlt}
                aria-hidden={showingMask}
                onLoad={() => setImageState('ready')}
                onError={() => setImageState('failed')}
              />
              {/* 표지 아래의 픽셀도 보이도록 마스크와 같은 크기의 합성 사진을 사용한다. */}
              {mask && overlay && state !== 'failed' && (
                <img
                  className="synthetic-detail"
                  src={preview.imageUrl}
                  alt={M.maskAlt}
                  aria-hidden={!showingMask}
                  onLoad={({ currentTarget: img }) =>
                    setState(
                      img.naturalWidth === overlay.size.width &&
                        img.naturalHeight === overlay.size.height
                        ? 'ready'
                        : 'failed',
                    )
                  }
                  onError={() => setState('failed')}
                />
              )}
              {showingMask && overlay && (
                <img
                  className="synthetic-mask"
                  src={overlay.url}
                  onError={maskFailed}
                  alt=""
                  aria-hidden
                />
              )}
            </div>
          </div>
        )}
        <figcaption className="small muted">
          {source} · {preview.pasted ? M.pasted : M.notPasted}
          {overlay && <> · {M.resolution(overlay.size.width, overlay.size.height)}</>}
        </figcaption>
      </figure>
      <div className="row">
        <label className="check">
          <input
            type="checkbox"
            disabled={imageState !== 'ready'}
            checked={mask}
            onChange={(e) => {
              if (!zoomed) setState(e.target.checked ? 'loading' : 'idle');
              setMask(e.target.checked);
            }}
          />
          {M.showMask}
        </label>
        {state === 'ready' && overlay && (
          <>
            <span className="small muted">{M.changed(overlay.count)}</span>
            {overlay.bounds && (
              <Button size="sm" onClick={() => setZoomed(!zoomed)}>
                {zoomed ? M.showWhole : M.zoomChanged}
              </Button>
            )}
          </>
        )}
      </div>
      {showingMask && overlay?.count !== 0 && <p className="small muted">{M.maskNote}</p>}
      {mask && state === 'loading' && <p role="status">{M.maskLoading}</p>}
      {mask && state === 'failed' && <p role="alert">{M.maskFailed}</p>}
      <div className="row">
        <Button
          size="sm"
          disabled={fileState === 'loading'}
          onClick={() => void download(preview.imageUrl, `synthetic-${preview.id}-image.png`)}
        >
          {M.downloadImage}
        </Button>
        <Button
          size="sm"
          disabled={fileState === 'loading'}
          onClick={() => void download(preview.maskUrl, `synthetic-${preview.id}-mask.png`)}
        >
          {M.downloadMask}
        </Button>
      </div>
      {fileState === 'failed' && <p role="alert">{M.downloadFailed}</p>}
      <p className="small muted">{M.provenance}</p>
      <p className="small">{M.notCounted}</p>
    </section>
  );
}

async function readPng(url: string) {
  const response = await fetch(url);
  if (!response.ok) throw new Error('download');
  const blob = await response.blob();
  if (blob.type !== 'image/png' || blob.size === 0) throw new Error('png');
  return blob;
}

/** 달라진 픽셀만 붉게 칠한 PNG와 원본 좌표의 확대 영역 */
async function paintMask(url: string) {
  const blob = await readPng(url);
  const bitmap = await createImageBitmap(blob);
  const canvas = document.createElement('canvas');
  canvas.width = bitmap.width;
  canvas.height = bitmap.height;
  const ctx = canvas.getContext('2d');
  try {
    if (!ctx) throw new Error('canvas');
    ctx.drawImage(bitmap, 0, 0);
  } finally {
    bitmap.close();
  }
  const img = ctx.getImageData(0, 0, canvas.width, canvas.height);
  const changes = tintChanges(img.data, canvas.width);
  ctx.putImageData(img, 0, 0);
  const urlData = canvas.toDataURL('image/png');
  if (!urlData.startsWith('data:image/png;')) throw new Error('mask');
  return { ...changes, size: { width: canvas.width, height: canvas.height }, url: urlData };
}
