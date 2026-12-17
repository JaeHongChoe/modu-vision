import { modelNumber } from '../../domain/modelNames';
import { formatUnix } from '../../domain/format';
import {
  type useRestorationModels,
  useRestorationResults,
  type EnhancementPhoto,
  type RestorationPhotoRow,
  type RestorationSplit,
} from '../../api';
import { Card } from '../../components/Card';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { enhancement as M } from '../../messages.enhancement';
import { heroes } from '../../messages.review';
import { MistakeNote } from '../../components/MistakeNote';

const H = heroes.restoration;

const fmt = (v: number, digits: number) => v.toFixed(digits);

function MetricsTable({
  val,
  test,
}: {
  val: RestorationSplit | null;
  test: RestorationSplit | null;
}) {
  const rows = [
    { id: 'psnrDb', label: M.psnr, note: M.psnrNote, digits: 2 },
    { id: 'ssim', label: M.ssim, note: M.ssimNote, digits: 4 },
    { id: 'laplacianVariance', label: M.sharpness, note: M.sharpnessNote, digits: 1 },
  ] as const;
  const splits = [
    { id: 'val', label: M.validation, data: val },
    { id: 'test', label: M.test, data: test },
  ] as const;
  return (
    <div className="table-scroll">
      <table className="data-table">
        <caption className="sr">{M.beforeAfter}</caption>
        <thead>
          <tr>
            <th scope="col">{M.metric}</th>
            {splits.map((s) => (
              <th scope="colgroup" colSpan={2} key={s.id}>
                {s.label}
                {s.data ? ` · ${M.photosN(s.data.total)}` : ''}
              </th>
            ))}
          </tr>
          <tr>
            <th scope="col" />
            {splits.flatMap((s) => [
              <th scope="col" className="num" key={`${s.id}b`}>
                {M.beforeHeading}
              </th>,
              <th scope="col" className="num" key={`${s.id}a`}>
                {M.afterHeading}
              </th>,
            ])}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <th scope="row">
                {r.label}
                <span className="small muted"> {r.note}</span>
              </th>
              {splits.flatMap((s) => [
                <td className="num" key={`${s.id}b`}>
                  {s.data ? fmt(s.data.before[r.id], r.digits) : '—'}
                </td>,
                <td className="num" key={`${s.id}a`}>
                  {s.data ? fmt(s.data.after[r.id], r.digits) : '—'}
                </td>,
              ])}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** 학습한 복원 모델과 검증·시험의 복원 전후 수치 (PSNR, SSIM, 선명도) */
export function RestorationResults({
  projectId,
  models,
  photos,
  modelId,
  onModelChange,
}: {
  projectId: string;
  models: ReturnType<typeof useRestorationModels>;
  photos: EnhancementPhoto[];
  /** 정하면 모델 선택을 부모가 쥔다 (결과 화면의 첫 문장이 같은 모델의 수치를 말하도록) */
  modelId: string | null;
  onModelChange: (id: string) => void;
}) {
  const items = models.data ?? [];
  const results = useRestorationResults(projectId, modelId);
  const names = new Map(photos.map((p) => [p.id, p.name]));
  return (
    <Card pad role="region" className="stack" aria-labelledby="enh-results">
      <h2 id="enh-results" className="h3">
        {M.resultsTitle}
      </h2>
      {models.isError ? (
        <ErrorBlock message={M.modelsFailed} onRetry={() => void models.refetch()} />
      ) : models.isLoading ? (
        <LoadingBlock text={M.resultsLoading} />
      ) : items.length === 0 ? (
        <p role="status">{M.noModels}</p>
      ) : (
        <>
          <div className="field">
            <label htmlFor="enh-result-model">{M.modelsTitle}</label>
            <select
              id="enh-result-model"
              className="select"
              value={modelId ?? ''}
              onChange={(e) => onModelChange(e.target.value)}
            >
              {items.map((m) => (
                <option key={m.id} value={m.id}>
                  {M.modelLabel(formatUnix(m.createdAt) ?? '', modelNumber(m.id))}
                </option>
              ))}
            </select>
          </div>
          {results.isError ? (
            <ErrorBlock message={M.resultsFailed} onRetry={() => void results.refetch()} />
          ) : !results.data ? (
            <LoadingBlock text={M.resultsLoading} />
          ) : (
            <>
              <p className="small">
                {results.data.degradation ? M.degradationTrained : M.realTrained}
                {results.data.epochs ? ` · ${M.epochsTrained(results.data.epochs)}` : ''}
              </p>
              <MetricsTable val={results.data.val} test={results.data.test} />
              <WorsePhotos rows={results.data.photos} names={names} />
              <p className="small muted">{M.metricsLimit}</p>
              <p className="small muted">{M.trainedOnlyHere}</p>
              {results.data.photos.length > 0 && (
                <details>
                  <summary>{M.perPhotoToggle}</summary>
                  <div className="table-scroll">
                    <table className="data-table">
                      <caption className="sr">{M.perPhoto}</caption>
                      <thead>
                        <tr>
                          <th scope="col">{M.goodPhoto}</th>
                          <th scope="col">
                            {M.validation} / {M.test}
                          </th>
                          <th scope="col" className="num">
                            {M.psnr}
                          </th>
                          <th scope="col" className="num">
                            {M.ssim}
                          </th>
                          <th scope="col" className="num">
                            {M.sharpness}
                          </th>
                        </tr>
                      </thead>
                      <tbody>
                        {results.data.photos.map((p, i) => (
                          <tr key={`${p.highPhotoId}-${i}`}>
                            <td>{names.get(p.highPhotoId) ?? p.highPhotoId}</td>
                            <td>{p.split === 'val' ? M.validation : M.test}</td>
                            <td className="num">
                              {fmt(p.before.psnrDb, 2)} → {fmt(p.after.psnrDb, 2)}
                            </td>
                            <td className="num">
                              {fmt(p.before.ssim, 4)} → {fmt(p.after.ssim, 4)}
                            </td>
                            <td className="num">
                              {fmt(p.before.laplacianVariance, 1)} →{' '}
                              {fmt(p.after.laplacianVariance, 1)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </details>
              )}
            </>
          )}
        </>
      )}
    </Card>
  );
}

/** 복원 뒤 PSNR이 낮아진 사진: 사진마다 이유 한 문장과 바로 할 일 */
export function worsePhotos(rows: readonly RestorationPhotoRow[]): RestorationPhotoRow[] {
  return rows
    .filter((r) => r.after.psnrDb < r.before.psnrDb)
    .sort((a, b) => a.after.psnrDb - a.before.psnrDb - (b.after.psnrDb - b.before.psnrDb));
}

function WorsePhotos({
  rows,
  names,
}: {
  rows: RestorationPhotoRow[];
  names: ReadonlyMap<string, string>;
}) {
  const worse = worsePhotos(rows);
  if (worse.length === 0) return null;
  return (
    <section className="stack" aria-label={H.worseTitle}>
      <h3 className="h4">
        {H.worseTitle} <span className="count">{worse.length}</span>
      </h3>
      <div className="wrongs">
        {worse.slice(0, 6).map((p, i) => (
          <article className="wrong" key={`${p.highPhotoId}-${i}`}>
            <div>
              <p className="mono name">{names.get(p.highPhotoId) ?? p.highPhotoId}</p>
              <MistakeNote
                why={H.worseWhy(fmt(p.before.psnrDb, 2), fmt(p.after.psnrDb, 2))}
                next={H.worseNext}
              />
            </div>
          </article>
        ))}
      </div>
    </section>
  );
}
