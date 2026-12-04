import { useEffect, useMemo, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import {
  ApiError,
  enhancementKeys,
  useCancelRestoration,
  useRestorationJob,
  useStartRestoration,
  type EnhancementPhoto,
} from '../../api';
import type { CatalogueModel } from '../../api/training';
import { Button } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { Card } from '../../components/Card';
import { Fold } from '../../components/Fold';
import { Segmented } from '../../components/Segmented';
import {
  DEFAULT_DEGRADATION,
  pairProblems,
  rangeOf,
  sceneCount,
  sceneFromName,
  type Degradation,
  type PairDraft,
  type PairMode,
} from '../../domain/enhancement';
import { enhancement as M } from '../../messages.enhancement';
import { saveJob, savedJob, usePairDraft } from './usePairDraft';

type Num = number | '';

/** 사진 쌍 학습: 쌍(또는 좋은 사진 + 합성 열화)을 고르고 복원 모델을 학습한다. 진행은 상태만 알려 준다. */
export function PairedTraining({
  projectId,
  photos,
  catalogue,
}: {
  projectId: string;
  photos: EnhancementPhoto[];
  catalogue: CatalogueModel | undefined;
}) {
  const qc = useQueryClient();
  const [draft, setDraft] = usePairDraft(projectId);
  const mode = draft.mode;
  const pairs = draft[mode];
  const setPairs = (next: PairDraft[]) => setDraft({ ...draft, [mode]: next });
  const [good, setGood] = useState('');
  const [bad, setBad] = useState('');
  const [scene, setScene] = useState('');
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [deg, setDeg] = useState<Record<keyof Degradation, Num>>({ ...DEFAULT_DEGRADATION });
  const defaults = catalogue?.defaults ?? {};
  const [epochs, setEpochs] = useState<Num>(Number(defaults.epochs ?? 8));
  const [lr, setLr] = useState<Num>(Number(defaults.learningRate ?? 0.001));
  const [seed, setSeed] = useState<Num>(42);
  const [jobId, setJobId] = useState<string | null>(() => savedJob(projectId));
  const start = useStartRestoration(projectId);
  const cancel = useCancelRestoration(projectId);
  const job = useRestorationJob(projectId, jobId);
  const nameOf = useMemo(() => new Map(photos.map((p) => [p.id, p.name])), [photos]);
  const state = job.data?.state;
  const active = state === 'queued' || state === 'running' || state === 'stopping';
  const engineMissing = catalogue ? !catalogue.trainable : false;

  useEffect(() => {
    if (!good && photos[0]) setGood(photos[0].id);
    if (!bad && photos[1]) setBad(photos[1].id);
  }, [photos, good, bad]);

  // 끝난 학습은 모델 목록을 새로 읽는다.
  useEffect(() => {
    if (state === 'done')
      void qc.invalidateQueries({ queryKey: enhancementKeys.models(projectId) });
  }, [state, qc, projectId]);

  const problems = pairProblems(mode, pairs);
  const epochRange = rangeOf(catalogue, 'epochs') ?? [1, 50];
  const lrRange = rangeOf(catalogue, 'learningRate') ?? [0.00001, 0.01];
  const numbers: string[] = [];
  const bounded = (v: Num, lo: number, hi: number, label: string, integer = false) => {
    if (v === '' || !Number.isFinite(v) || v < lo || v > hi || (integer && !Number.isInteger(v)))
      numbers.push(`${label}: ${lo} ~ ${hi}${integer ? ' (정수)' : ''}`);
  };
  bounded(epochs, epochRange[0], epochRange[1], M.epochs, true);
  bounded(lr, lrRange[0], lrRange[1], M.learningRate);
  bounded(seed, 0, 2147483647, M.seed, true);
  if (mode === 'synthetic') {
    bounded(deg.blurSigma, 0, 5, M.blurSigma);
    bounded(deg.noiseSigma, 0, 30, M.noiseSigma);
    bounded(deg.light, 0.2, 1, M.light);
    bounded(deg.downscale, 1, 4, M.downscale, true);
  }
  const canStart =
    !engineMissing && !active && !start.isPending && problems.length === 0 && numbers.length === 0;

  const addPair = () => {
    if (!good) return;
    const name = scene.trim() || sceneFromName(nameOf.get(good) ?? good);
    setPairs([...pairs, { highPhotoId: good, lowPhotoId: bad || null, scene: name }]);
    setScene('');
  };
  const addPicked = () => {
    const have = new Set(pairs.map((p) => p.highPhotoId));
    const add = photos
      .filter((p) => picked.has(p.id) && !have.has(p.id))
      .map((p) => ({ highPhotoId: p.id, lowPhotoId: null, scene: sceneFromName(p.name) }));
    setPairs([...pairs, ...add]);
    setPicked(new Set());
  };
  const begin = () => {
    start.mutate(
      {
        pairs: pairs.map((p) => ({
          highPhotoId: p.highPhotoId,
          ...(mode === 'real' && p.lowPhotoId ? { lowPhotoId: p.lowPhotoId } : {}),
          scene: p.scene.trim(),
        })),
        ...(mode === 'synthetic'
          ? {
              degradation: {
                blurSigma: Number(deg.blurSigma),
                noiseSigma: Number(deg.noiseSigma),
                light: Number(deg.light),
                downscale: Number(deg.downscale),
              },
            }
          : {}),
        epochs: Number(epochs),
        seed: Number(seed),
        learningRate: Number(lr),
      },
      {
        onSuccess: (j) => {
          setJobId(j.id);
          saveJob(projectId, j.id);
        },
      },
    );
  };
  const numInput = (
    id: string,
    label: string,
    v: Num,
    set: (n: Num) => void,
    hint: string,
    step: string | number = 'any',
  ) => (
    <div className="field" key={id}>
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        className="input angle-input"
        type="number"
        inputMode="decimal"
        step={step}
        value={v}
        onChange={(e) => set(e.target.value === '' ? '' : Number(e.target.value))}
      />
      <span className="hint">{hint}</span>
    </div>
  );

  return (
    <Card pad role="region" className="stack" aria-labelledby="enh-pairs">
      <h2 id="enh-pairs" className="h3">
        {M.pairTitle}
      </h2>
      <p className="small">{M.pairLead}</p>
      <p className="small muted">{M.cpuNote}</p>
      {engineMissing && <FormError>{M.engineMissing}</FormError>}

      <Segmented<PairMode>
        label={M.pairMode}
        value={mode}
        onChange={(m) => setDraft({ ...draft, mode: m })}
        options={[
          { value: 'real', label: M.pairModeReal },
          { value: 'synthetic', label: M.pairModeSynthetic },
        ]}
      />
      {mode === 'synthetic' && <p className="small muted">{M.pairModeSyntheticNote}</p>}

      {photos.length === 0 ? (
        <p role="status">{M.noPhotos}</p>
      ) : mode === 'real' ? (
        <div className="row">
          <div className="field">
            <label htmlFor="enh-good">{M.goodPhoto}</label>
            <select
              id="enh-good"
              className="select"
              value={good}
              onChange={(e) => setGood(e.target.value)}
            >
              {photos.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="enh-bad">{M.badPhoto}</label>
            <select
              id="enh-bad"
              className="select"
              value={bad}
              onChange={(e) => setBad(e.target.value)}
            >
              {photos.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="enh-scene">{M.sceneLabel}</label>
            <input
              id="enh-scene"
              className="input"
              value={scene}
              maxLength={128}
              onChange={(e) => setScene(e.target.value)}
              autoComplete="off"
            />
            <span className="hint">{M.sceneHint}</span>
          </div>
          <Button onClick={addPair} disabled={!good || !bad || good === bad}>
            {M.addPair}
          </Button>
        </div>
      ) : (
        <div className="stack">
          <p className="small muted">{M.pickManyHint}</p>
          <div className="enh-photo-pick" role="group" aria-label={M.pickMany}>
            {photos.map((p) => (
              <label
                key={p.id}
                className={['enh-photo', picked.has(p.id) && 'on'].filter(Boolean).join(' ')}
              >
                <input
                  type="checkbox"
                  checked={picked.has(p.id)}
                  onChange={(e) => {
                    const next = new Set(picked);
                    if (e.target.checked) next.add(p.id);
                    else next.delete(p.id);
                    setPicked(next);
                  }}
                />
                <img src={p.thumbnailUrl} alt="" />
                <span className="n">{p.name}</span>
              </label>
            ))}
          </div>
          <div className="row">
            <Button onClick={addPicked} disabled={picked.size === 0}>
              {M.addSelected(picked.size)}
            </Button>
          </div>
        </div>
      )}

      <section aria-label={M.pairsHeading(pairs.length, sceneCount(pairs))}>
        <h3 className="h4">{M.pairsHeading(pairs.length, sceneCount(pairs))}</h3>
        {pairs.length === 0 ? (
          <p className="small muted">{M.pairsNone}</p>
        ) : (
          <>
            <div className="table-scroll">
              <table className="data-table">
                <caption className="sr">{M.pairTitle}</caption>
                <thead>
                  <tr>
                    <th scope="col">{M.sceneLabel}</th>
                    <th scope="col">{M.goodPhoto}</th>
                    {mode === 'real' && <th scope="col">{M.badPhoto}</th>}
                    <th scope="col" />
                  </tr>
                </thead>
                <tbody>
                  {pairs.map((p, i) => (
                    <tr key={`${p.highPhotoId}-${p.lowPhotoId ?? ''}-${i}`}>
                      <td>{p.scene}</td>
                      <td>{nameOf.get(p.highPhotoId) ?? p.highPhotoId}</td>
                      {mode === 'real' && <td>{nameOf.get(p.lowPhotoId ?? '') ?? p.lowPhotoId}</td>}
                      <td>
                        <Button
                          size="sm"
                          variant="ghost"
                          aria-label={M.removePair(p.scene)}
                          onClick={() => setPairs(pairs.filter((_, j) => j !== i))}
                        >
                          ×
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="row">
              <Button size="sm" onClick={() => setPairs([])}>
                {M.clearPairs}
              </Button>
            </div>
          </>
        )}
        {problems.length > 0 && pairs.length > 0 && (
          <ul className="small" role="status">
            {problems.map((x) => (
              <li key={x}>{x}</li>
            ))}
          </ul>
        )}
      </section>

      {mode === 'synthetic' && (
        <fieldset className="stack">
          <legend>{M.degradationLegend}</legend>
          <div className="enh-params">
            {numInput(
              'deg-blur',
              M.blurSigma,
              deg.blurSigma,
              (n) => setDeg({ ...deg, blurSigma: n }),
              '0 ~ 5',
            )}
            {numInput(
              'deg-noise',
              M.noiseSigma,
              deg.noiseSigma,
              (n) => setDeg({ ...deg, noiseSigma: n }),
              '0 ~ 30',
            )}
            {numInput(
              'deg-light',
              M.light,
              deg.light,
              (n) => setDeg({ ...deg, light: n }),
              '0.2 ~ 1',
            )}
            {numInput(
              'deg-down',
              M.downscale,
              deg.downscale,
              (n) => setDeg({ ...deg, downscale: n }),
              '1 ~ 4',
              1,
            )}
          </div>
        </fieldset>
      )}

      <Fold summary={M.trainSettings}>
        <div className="enh-params">
          {numInput(
            'enh-epochs',
            M.epochs,
            epochs,
            setEpochs,
            `${epochRange[0]} ~ ${epochRange[1]}`,
            1,
          )}
          {numInput('enh-lr', M.learningRate, lr, setLr, `${lrRange[0]} ~ ${lrRange[1]}`)}
          {numInput('enh-seed', M.seed, seed, setSeed, '0 ~ 2147483647', 1)}
        </div>
      </Fold>
      {numbers.length > 0 && (
        <ul className="small" role="status">
          {numbers.map((x) => (
            <li key={x}>{x}</li>
          ))}
        </ul>
      )}

      <div className="row">
        <Button variant="primary" disabled={!canStart} onClick={begin}>
          {start.isPending ? M.starting : M.startTraining}
        </Button>
        {active && (
          <Button
            disabled={state === 'stopping' || cancel.isPending}
            onClick={() => jobId && cancel.mutate(jobId)}
          >
            {state === 'stopping' || cancel.isPending ? M.stopping : M.stop}
          </Button>
        )}
      </div>
      {start.isError && (
        <FormError>
          {start.error instanceof ApiError ? start.error.message : M.startFailed}
        </FormError>
      )}
      {jobId && job.data && (
        <div className="stack" role="status" aria-live="polite">
          <p>
            <b>{M.trainingState[job.data.state] ?? job.data.state}</b>
            {job.data.error ? ` — ${job.data.error}` : ''}
          </p>
          {active && (
            <>
              <div
                className="loading-bar enh-indeterminate"
                role="progressbar"
                aria-label={M.progressLabel}
                aria-valuetext={M.trainingState[state ?? ''] ?? ''}
              >
                <i />
              </div>
              <p className="small muted">{M.progressNote}</p>
            </>
          )}
        </div>
      )}
    </Card>
  );
}
