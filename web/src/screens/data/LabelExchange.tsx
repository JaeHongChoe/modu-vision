import { useEffect, useRef, useState } from 'react';
import {
  ApiError,
  useApi,
  useCancelLabelImport,
  useExportLabels,
  useImportLabels,
  useInspectionFolders,
  usePreviewLabels,
  useProject,
  type LabelFormat,
  type LabelImportOptions,
  type LabelImportResult,
  type LabelPreview,
  type LabelSource,
  type TaskKind,
} from '../../api';
import { Button } from '../../components/Button';
import { pickFiles } from '../../components/files';
import { saveBlob } from '../../domain/download';
import {
  exportFormatsFor,
  formatsFor,
  hasHeadCorner,
  mappingOf,
  mergedGroups,
  rowsFromPreview,
  sameOptions,
  type MappingRows,
} from '../../domain/exchange';
import { server } from '../../messages';
import { exchange as M } from '../../messages.site';

export type ExchangeMode = 'import' | 'export';

/**
 * 이름표 가져오기(미리보기 → 매핑 → 가져오기) 또는 내보내기. 사진과 이름표 화면의 도구 메뉴가 서랍 안에 연다.
 * 미리보기는 아무것도 저장하지 않는다.
 */
export function LabelExchange({
  projectId,
  task,
  mode,
}: {
  projectId: string;
  task: TaskKind;
  mode: ExchangeMode;
}) {
  const site = useApi().site;
  if (!site) return null;
  return <Exchange projectId={projectId} task={task} mode={mode} />;
}

function Exchange({
  projectId,
  task,
  mode,
}: {
  projectId: string;
  task: TaskKind;
  mode: ExchangeMode;
}) {
  const formats = formatsFor(task);
  const folders = useInspectionFolders(projectId);
  const preview = usePreviewLabels(projectId);
  const importer = useImportLabels(projectId);
  const cancel = useCancelLabelImport(projectId);
  const exporter = useExportLabels(projectId);

  const [format, setFormat] = useState<LabelFormat>(formats[0] ?? 'coco');
  const [reviewed, setReviewed] = useState(false);
  const [headCorner, setHeadCorner] = useState(false);
  const directionEnabled = Boolean(useProject(projectId).data?.directionEnabled);
  const [files, setFiles] = useState<File[]>([]);
  const [folder, setFolder] = useState('');
  const [rows, setRows] = useState<MappingRows>({});
  const [report, setReport] = useState<{
    preview: LabelPreview;
    options: LabelImportOptions;
  } | null>(null);
  const [result, setResult] = useState<{ value: LabelImportResult; late: boolean } | null>(null);
  const [cancelled, setCancelled] = useState(false);
  const [exported, setExported] = useState<string | null>(null);
  const jobId = useRef<string | null>(null);
  const abort = useRef<AbortController | null>(null);
  const baseline = useRef<LabelPreview | null>(null);

  const source: LabelSource | null = folder
    ? { kind: 'folder', folder }
    : files.length
      ? { kind: 'upload', files }
      : null;
  const headOption = directionEnabled && hasHeadCorner(format) && headCorner;
  const options: LabelImportOptions = {
    format,
    reviewed,
    mapping: mappingOf(rows),
    ...(headOption ? { firstCornerAtHead: true } : {}),
  };
  const fresh = report !== null && sameOptions(report.options, options);
  const busy = preview.isPending || importer.isPending;
  const inputFolders = folders.data?.input ?? [];

  // 형식·파일·상태를 바꾸면 이전 미리보기는 더 이상 맞지 않는다.
  useEffect(() => {
    setReport(null);
    setRows({});
    baseline.current = null;
    setResult(null);
    setCancelled(false);
  }, [format, files, folder]);

  const runPreview = () => {
    if (!source) return;
    setResult(null);
    setCancelled(false);
    preview.mutate(
      { source, options },
      {
        onSuccess: (p) => {
          setReport({ preview: p, options });
          // 처음 미리보기(매핑 없음)의 이름표가 정리할 목록이다.
          if (!baseline.current) {
            baseline.current = p;
            setRows(rowsFromPreview(p));
          }
        },
      },
    );
  };

  const runImport = () => {
    if (!source || !report || !fresh) return;
    setResult(null);
    setCancelled(false);
    abort.current = new AbortController();
    importer.mutate(
      {
        source,
        options,
        previewToken: report.preview.previewToken,
        onJob: (id) => {
          jobId.current = id;
        },
        signal: abort.current.signal,
      },
      {
        onSuccess: (value) => setResult({ value, late: cancelledRef.current }),
        onError: (e) => {
          if (cancelledRef.current || (e instanceof ApiError && e.code === 'aborted'))
            setCancelled(true);
        },
      },
    );
  };
  const cancelledRef = useRef(false);
  cancelledRef.current = cancelled;

  const requestCancel = () => {
    setCancelled(true);
    if (jobId.current) cancel.mutate(jobId.current);
  };

  const mergedNote = mergedGroups(rows);
  const applied = result?.value.state === 'done' ? result : null;
  // 적용한 뒤에는 미리보기를 닫는다 (같은 자료를 두 번 가져오는 단추가 남지 않게).
  const p = applied ? undefined : report?.preview;
  const changed = report !== null && !fresh;
  const startOver = () => {
    setFiles([]);
    setFolder('');
    setReport(null);
    setRows({});
    baseline.current = null;
    setResult(null);
    setCancelled(false);
    importer.reset();
    preview.reset();
  };

  return (
    <div className="exchange stack">
      {mode === 'import' && <p className="small muted">{M.importLead}</p>}
      {mode === 'import' && (
        <section className="stack" aria-labelledby="exchange-import">
          <h3 id="exchange-import" className="sr">
            {M.importHeading}
          </h3>
          <fieldset className="exchange-formats">
            <legend className="flabel">{M.formatLabel}</legend>
            <div className="chips" role="radiogroup" aria-label={M.formatLabel}>
              {formats.map((f) => (
                <label key={f} className={`chip${format === f ? ' on' : ''}`}>
                  <input
                    type="radio"
                    name="label-format"
                    checked={format === f}
                    onChange={() => setFormat(f)}
                    disabled={busy}
                  />{' '}
                  {M.formats[f]}
                </label>
              ))}
            </div>
            <p className="small muted">{M.formatHelp[format]}</p>
            {task === 'location' && <p className="small muted">{M.rotatedImportNote}</p>}
            {hasHeadCorner(format) &&
              (directionEnabled ? (
                <label className="check">
                  <input
                    type="checkbox"
                    checked={headCorner}
                    disabled={busy}
                    onChange={(e) => setHeadCorner(e.target.checked)}
                  />
                  {M.firstCornerAtHead}
                </label>
              ) : (
                <p className="small muted">{M.headCornerOff}</p>
              ))}
            {directionEnabled && task === 'location' && (
              <p className="small muted">{M.directionRestore}</p>
            )}
          </fieldset>

          <div className="row">
            <Button
              disabled={busy}
              onClick={() =>
                void pickFiles({ directory: true }).then((picked) => {
                  if (picked.length) {
                    setFolder('');
                    setFiles(picked);
                  }
                })
              }
            >
              {M.pickFolder}
            </Button>
            {inputFolders.length > 0 && (
              <label className="row">
                <span className="small">{M.serverFolder}</span>
                <select
                  className="select"
                  value={folder}
                  disabled={busy}
                  onChange={(e) => {
                    setFolder(e.target.value);
                    if (e.target.value) setFiles([]);
                  }}
                >
                  <option value="">{M.chooseServerFolder}</option>
                  {inputFolders.map((f) => (
                    <option key={f} value={f}>
                      {f}
                    </option>
                  ))}
                </select>
              </label>
            )}
          </div>
          {files.length > 0 && <p className="small">{M.pickedFiles(files.length)}</p>}

          <fieldset>
            <legend className="flabel">{M.reviewedLabel}</legend>
            <label className="radio-line">
              <input
                type="radio"
                name="label-reviewed"
                checked={!reviewed}
                onChange={() => setReviewed(false)}
                disabled={busy}
              />{' '}
              <b>{M.unreviewed}</b>
              <span className="small muted"> {M.unreviewedHelp}</span>
            </label>
            <label className="radio-line">
              <input
                type="radio"
                name="label-reviewed"
                checked={reviewed}
                onChange={() => setReviewed(true)}
                disabled={busy}
              />{' '}
              <b>{M.reviewed}</b>
              <span className="small muted"> {M.reviewedHelp}</span>
            </label>
          </fieldset>

          <div className="row">
            <Button disabled={!source || busy} onClick={runPreview}>
              {report ? M.previewAgain : M.preview}
            </Button>
            {!source && <span className="small muted">{M.empty_pick}</span>}
          </div>
          {preview.isPending && (
            <p role="status" className="muted">
              {M.previewing}
            </p>
          )}
          {preview.isError && <p role="alert">{preview.error.message}</p>}

          {p && (
            <div className="stack exchange-report" role="group" aria-label={M.previewTitle}>
              <h4 className="h4">{M.previewTitle}</h4>
              <p>
                {M.photos(p.photos)} · <b>{M.nothingSaved}</b>
              </p>

              {baseline.current && Object.keys(rows).length > 0 && (
                <table className="exchange-map">
                  <caption className="flabel">{M.mapTitle}</caption>
                  <thead>
                    <tr>
                      <th scope="col">원래 이름표</th>
                      <th scope="col">개수</th>
                      <th scope="col">새 이름</th>
                      <th scope="col">{M.mapSkip}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(rows).map(([name, row]) => (
                      <tr key={name}>
                        <th scope="row">{name}</th>
                        <td>{M.mapCount(baseline.current?.labelsPerClass[name] ?? 0)}</td>
                        <td>
                          <input
                            type="text"
                            value={row.target}
                            disabled={row.skip || busy}
                            aria-label={M.mapTarget(name)}
                            onChange={(e) =>
                              setRows({ ...rows, [name]: { ...row, target: e.target.value } })
                            }
                          />
                        </td>
                        <td>
                          <input
                            type="checkbox"
                            checked={row.skip}
                            disabled={busy}
                            aria-label={M.mapSkipAria(name)}
                            onChange={(e) =>
                              setRows({ ...rows, [name]: { ...row, skip: e.target.checked } })
                            }
                          />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              <p className="small muted">{M.mapHelp}</p>
              {Object.keys(mergedNote).length > 0 && (
                <p className="small">
                  {Object.entries(mergedNote)
                    .map(([target, from]) => `${from.join(', ')} → ${target}`)
                    .join(' · ')}
                </p>
              )}
              {changed && (
                <p role="status" className="prelabel-note warn">
                  {M.mapChanged}
                </p>
              )}

              <div>
                <span className="flabel">{M.resultTitle}</span>
                <ul className="exchange-result">
                  {Object.entries(p.labelsPerClass).map(([name, n]) => (
                    <li key={name}>
                      {name} · {M.mapCount(n)}
                    </li>
                  ))}
                </ul>
              </div>

              {Object.entries(p.classCollisions).map(([s, e]) => (
                <p key={s} className="small">
                  {M.collision(s, e)}
                </p>
              ))}
              <FileWarning text={M.unmatched(p.unmatchedFiles.length)} files={p.unmatchedFiles} />
              {(p.boxesClipped > 0 || p.boxesDropped > 0) && (
                <div className="exchange-geometry" role="note">
                  <p className="small">
                    <b>{M.geometryBefore}</b>
                  </p>
                  <FileWarning
                    text={M.clipped(p.boxesClipped, p.clippedFiles.length)}
                    files={p.clippedFiles}
                    open={p.clippedFiles.length <= 5}
                  />
                  <FileWarning
                    text={M.outside(p.boxesDropped, p.boxesOutsideImage.length)}
                    files={p.boxesOutsideImage}
                    open={p.boxesOutsideImage.length <= 5}
                  />
                </div>
              )}
              <FileWarning text={M.empty(p.emptyLabels.length)} files={p.emptyLabels} />
              <FileWarning
                text={M.duplicates(p.duplicatePhotos.length)}
                files={p.duplicatePhotos}
              />

              <div className="row">
                <Button variant="primary" disabled={!fresh || busy} onClick={runImport}>
                  {M.importButton}
                </Button>
              </div>
            </div>
          )}

          {importer.isPending && (
            <div role="status" className="stack">
              <p>{cancelled ? M.cancelling : M.importing}</p>
              <div className="row">
                <Button size="sm" disabled={cancelled} onClick={requestCancel}>
                  {M.cancel}
                </Button>
              </div>
            </div>
          )}
          {cancelled && !importer.isPending && !result && <p role="status">{M.cancelled}</p>}
          {result && result.value.state !== 'done' && (
            <div role="status">
              {result.late && <p>{M.cancelledLate}</p>}
              <p>
                {M.failed}
                {result.value.skipped.length > 0 && ` ${M.skipped(result.value.skipped.length)}`}
              </p>
            </div>
          )}
          {applied && (
            <section className="stack exchange-applied" role="status" aria-label={M.appliedTitle}>
              {applied.late && <p>{M.cancelledLate}</p>}
              <h4 className="h4">{M.appliedTitle}</h4>
              <p>
                <b>{M.imported(applied.value.added, options.reviewed)}</b>
              </p>
              <p className="small">{M.appliedWhere(applyTask(task))}</p>
              {report && Object.keys(report.preview.labelsPerClass).length > 0 && (
                <div>
                  <span className="flabel">{M.appliedLabels}</span>
                  <ul className="exchange-result">
                    {Object.entries(report.preview.labelsPerClass).map(([name, n]) => (
                      <li key={name}>
                        {name} · {M.mapCount(n)}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              <p className="small">{options.reviewed ? M.appliedReviewed : M.appliedUnreviewed}</p>
              {applied.value.skipped.length > 0 && (
                <details open={applied.value.skipped.length <= 20}>
                  <summary>{M.skippedFiles(applied.value.skipped.length)}</summary>
                  <ul className="small">
                    {applied.value.skipped.slice(0, 50).map((x) => (
                      <li key={x.name}>
                        <span className="mono">{x.name}</span> —{' '}
                        {server.skipReason[x.reason] ?? server.skipReason['other']}
                      </li>
                    ))}
                  </ul>
                </details>
              )}
              <p className="small muted">{M.appliedAgain}</p>
              <div className="row">
                <Button onClick={startOver}>{M.another}</Button>
              </div>
            </section>
          )}
          {importer.isError && !cancelled && <p role="alert">{importer.error.message}</p>}
        </section>
      )}
      {mode === 'export' && (
        <section className="stack" aria-labelledby="exchange-export">
          <h3 id="exchange-export" className="sr">
            {M.exportHeading}
          </h3>
          <p className="small muted">{M.exportLead}</p>
          <p className="small muted">
            {
              M.exportNote[
                task === 'goodbad' || task === 'kinds'
                  ? 'classification'
                  : task === 'location'
                    ? 'detection'
                    : 'segmentation'
              ]
            }
          </p>
          {task === 'location' && <p className="small muted">{M.rotatedExportNote}</p>}
          <div className="row">
            {exportFormatsFor(task).map((f) => (
              <Button
                key={f}
                disabled={exporter.isPending}
                onClick={() =>
                  exporter.mutate(f, {
                    onSuccess: ({ blob, filename }) => {
                      saveBlob(blob, filename);
                      setExported(filename);
                    },
                  })
                }
              >
                {M.exportLabel[f]}
              </Button>
            ))}
          </div>
          {exporter.isPending && <p role="status">{M.exporting}</p>}
          {exporter.isError && <p role="alert">{exporter.error.message}</p>}
          {exported && !exporter.isPending && <p role="status">{M.exported(exported)}</p>}
        </section>
      )}
    </div>
  );
}

function applyTask(task: TaskKind): 'classification' | 'detection' | 'segmentation' {
  return task === 'goodbad' || task === 'kinds'
    ? 'classification'
    : task === 'location'
      ? 'detection'
      : 'segmentation';
}

function FileWarning({
  text,
  files,
  open = false,
}: {
  text: string;
  files: string[];
  /** 파일이 몇 개뿐이면 펼친 채로 보인다 */
  open?: boolean;
}) {
  if (!files.length) return null;
  return (
    <details className="exchange-warn" open={open}>
      <summary>{text}</summary>
      <ul className="small">
        {files.slice(0, 50).map((f) => (
          <li key={f}>{f}</li>
        ))}
        {files.length > 50 && <li>…</li>}
      </ul>
    </details>
  );
}
