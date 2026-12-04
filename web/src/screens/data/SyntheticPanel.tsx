import { useEffect, useMemo, useState } from 'react';
import {
  ApiError,
  useCreateSyntheticPreview,
  useTrainingCatalogue,
  type Dataset,
  type Project,
  type SyntheticPreview,
} from '../../api';
import { Button } from '../../components/Button';
import { Pill } from '../../components/Tag';
import { saveBlob } from '../../domain/download';
import { synthesisProblem, synthesisSpec } from '../../domain/synthesis';
import { synthetic as M } from '../../messages.synthetic';
import { SynthesisForm, type FullSynthesis } from './SynthesisForm';

interface GoodPhoto {
  id: string;
  file: string;
}

/** 확인한 양품: 분류는 정상 이름표, 검출은 박스 없이 확인한 사진, 분할은 결함 없이 확인한 사진 */
export function goodPhotos(dataset: Dataset, project: Project): GoodPhoto[] {
  if (dataset.kind === 'classification') {
    const normal = project.normalLabel;
    const label = dataset.labels.find((l) => l.name === normal);
    return (label?.photoIds ?? [])
      .map((id) => dataset.photos[id])
      .filter((p): p is NonNullable<typeof p> => Boolean(p))
      .map((p) => ({ id: p.id, file: p.file }));
  }
  if (dataset.kind === 'detection')
    return dataset.photos
      .filter((p) => {
        const a = dataset.annotations[p.id];
        return a?.reviewed && a.boxes.length === 0;
      })
      .map((p) => ({ id: p.id, file: p.file }));
  return dataset.photos
    .filter((p) => {
      const m = dataset.masks[p.id];
      return m?.reviewed && m.classes.length === 0;
    })
    .map((p) => ({ id: p.id, file: p.file }));
}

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
export function SyntheticPanel({ project, dataset }: { project: Project; dataset: Dataset }) {
  const catalogue = useTrainingCatalogue(project.id, true);
  // 패치와 분할 모델이 결함 생성을 지원한다. 카탈로그의 synthesis 설명에서 종류와 기본값을 읽는다.
  const schema = catalogue.data?.models.find((m) => m.synthesis)?.synthesis;
  const spec = useMemo(() => synthesisSpec(schema), [schema]);
  const good = useMemo(() => goodPhotos(dataset, project), [dataset, project]);
  const create = useCreateSyntheticPreview(project.id);
  const [photoId, setPhotoId] = useState('');
  const [seed, setSeed] = useState(42);
  const [value, setValue] = useState<FullSynthesis | null>(null);
  const [shown, setShown] = useState<SyntheticPreview | null>(null);
  const current = value ?? { ...spec.defaults };
  useEffect(() => {
    if (!photoId && good[0]) setPhotoId(good[0].id);
  }, [good, photoId]);
  const problem = synthesisProblem(current, spec.perGoodMax);
  const photo = good.find((p) => p.id === photoId);
  const make = (nextSeed = seed) => {
    if (!photoId || problem) return;
    create.mutate(
      {
        photoId,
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
      },
      { onSuccess: setShown },
    );
  };
  return (
    <div className="stack synthetic-panel">
      <p className="small">
        <SyntheticBadge /> {M.panelLead}
      </p>
      <p className="small muted">{M.limits}</p>
      {good.length === 0 ? (
        <p role="status">{M.noGood}</p>
      ) : (
        <>
          <div className="field">
            <label htmlFor="synthetic-photo">{M.photo}</label>
            <select
              id="synthetic-photo"
              className="input"
              value={photoId}
              onChange={(e) => setPhotoId(e.target.value)}
            >
              {good.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.file}
                </option>
              ))}
            </select>
            <span className="hint">{M.goodHelp}</span>
          </div>
          <SynthesisForm
            idPrefix="synthetic"
            value={current}
            onChange={setValue}
            kinds={spec.kinds}
            problem={problem}
          />
          <div className="field">
            <label htmlFor="synthetic-seed">{M.seed}</label>
            <div className="row">
              <input
                id="synthetic-seed"
                className="input angle-input"
                type="number"
                min={0}
                step={1}
                value={Number.isNaN(seed) ? '' : seed}
                onChange={(e) => setSeed(e.target.value === '' ? NaN : Number(e.target.value))}
              />
              <Button
                size="sm"
                onClick={() => {
                  const next = (Number.isFinite(seed) ? seed : 0) + 1;
                  setSeed(next);
                  make(next);
                }}
                disabled={!photoId || Boolean(problem) || create.isPending}
              >
                {M.seedNext}
              </Button>
            </div>
            <span className="hint">{M.seedHint}</span>
          </div>
          <div className="row">
            <Button
              variant="primary"
              disabled={!photoId || Boolean(problem) || !Number.isInteger(seed) || create.isPending}
              onClick={() => make()}
            >
              {create.isPending ? M.making : M.make}
            </Button>
          </div>
          {create.isError && (
            <p role="alert">{create.error instanceof ApiError ? create.error.message : M.failed}</p>
          )}
          {shown && <Preview preview={shown} source={photo?.file ?? ''} />}
        </>
      )}
    </div>
  );
}

/** 미리보기 PNG(SYNTHETIC 표시)와, 켜면 달라진 픽셀을 붉게 겹쳐 보이는 마스크 */
function Preview({ preview, source }: { preview: SyntheticPreview; source: string }) {
  const [mask, setMask] = useState(false);
  const [overlay, setOverlay] = useState<string | null>(null);
  const [state, setState] = useState<'idle' | 'loading' | 'failed'>('idle');
  useEffect(() => {
    setMask(false);
    setOverlay(null);
    setState('idle');
  }, [preview.id]);
  useEffect(() => {
    if (!mask || overlay) return;
    let alive = true;
    setState('loading');
    void paintMask(preview.maskUrl).then(
      (url) => {
        if (!alive) return;
        setOverlay(url);
        setState('idle');
      },
      () => alive && setState('failed'),
    );
    return () => {
      alive = false;
    };
  }, [mask, overlay, preview.maskUrl]);
  const download = async (url: string, name: string) =>
    saveBlob(await (await fetch(url)).blob(), name);
  return (
    <section className="stack synthetic-preview" aria-label={M.previewTitle}>
      <h3 className="h4">
        {M.previewTitle} <SyntheticBadge />
      </h3>
      <figure className="synthetic-figure">
        <div className="synthetic-stage">
          <img src={preview.previewUrl} alt={M.previewAlt} />
          {mask && overlay && <img className="synthetic-mask" src={overlay} alt="" aria-hidden />}
          <span className="synthetic-tag" aria-hidden="true">
            {M.mark}
          </span>
        </div>
        <figcaption className="small muted">
          {source} · {preview.pasted ? M.pasted : M.notPasted}
        </figcaption>
      </figure>
      <label className="check">
        <input type="checkbox" checked={mask} onChange={(e) => setMask(e.target.checked)} />
        {M.showMask}
      </label>
      {mask && <p className="small muted">{M.maskNote}</p>}
      {state === 'loading' && <p role="status">{M.maskLoading}</p>}
      {state === 'failed' && <p role="alert">{M.maskFailed}</p>}
      <div className="row">
        <Button
          size="sm"
          onClick={() => void download(preview.imageUrl, `synthetic-${preview.id}-image.png`)}
        >
          {M.downloadImage}
        </Button>
        <Button
          size="sm"
          onClick={() => void download(preview.maskUrl, `synthetic-${preview.id}-mask.png`)}
        >
          {M.downloadMask}
        </Button>
      </div>
      <p className="small muted">{M.provenance}</p>
      <p className="small">{M.notCounted}</p>
    </section>
  );
}

/** 흰색(달라진) 픽셀만 붉은 반투명으로 칠한 PNG 주소 */
async function paintMask(url: string): Promise<string> {
  const blob = await (await fetch(url)).blob();
  const bitmap = await createImageBitmap(blob);
  const canvas = document.createElement('canvas');
  canvas.width = bitmap.width;
  canvas.height = bitmap.height;
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('canvas');
  ctx.drawImage(bitmap, 0, 0);
  const img = ctx.getImageData(0, 0, canvas.width, canvas.height);
  for (let i = 0; i < img.data.length; i += 4) {
    const on = (img.data[i] ?? 0) > 127;
    img.data[i] = 229;
    img.data[i + 1] = 72;
    img.data[i + 2] = 77;
    img.data[i + 3] = on ? 190 : 0;
  }
  ctx.putImageData(img, 0, 0);
  return canvas.toDataURL('image/png');
}
