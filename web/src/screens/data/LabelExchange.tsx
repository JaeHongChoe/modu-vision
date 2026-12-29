import { own } from '../../domain/own';
import { FolderSelect } from '../../components/FolderSelect';
import { useEffect, useMemo, useRef, useState } from 'react';
import {
  ApiError,
  useApi,
  useAllowances,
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
  invalidTarget,
  labelUploadLimits,
  mappingOf,
  mergedGroups,
  rowsFromPreview,
  visibleSpelling,
  sameOptions,
  reservedMaskName,
  type MappingRow,
  type MappingRows,
} from '../../domain/exchange';
import { board, server, upload } from '../../messages';
import { selectedFolder } from '../../domain/uploadPlan';
import { formatBytes } from '../../domain/format';
import { exchange as M } from '../../messages.site';
import { recorded as recordedMiss } from '../../messages.labelRequests';
import { photoWork } from '../../messages.photowork';
import { matchLevel } from '../../domain/labelMatch';
import { labelIo as O } from '../../messages.labelio';
import { folderOptions } from '../../domain/exchange';
import { useLabelFolders } from '../../api/siteHooks';

import { FileRows } from './FileRows';
import {
  ExistingPhotos,
  FaultyLines,
  KindChoice,
  PairingNote,
  PhotosWithoutMarks,
} from './LabelImportReport';

const L = photoWork.labelMatch;

export type ExchangeMode = 'import' | 'export';

/**
 * 이름표 가져오기(미리보기 → 매핑 → 가져오기) 또는 내보내기. 사진과 이름표 화면의 도구 메뉴가 서랍 안에 연다.
 * 미리보기에서 올린 원본은 서버에 임시 보관하고 프로젝트 등록은 가져오기에서 한다.
 */
export type LabelFolder = { files: File[]; format: LabelFormat };
type ExchangeProps = {
  projectId: string;
  task: TaskKind;
  mode: ExchangeMode;
  initial: LabelFolder | null;
  onNext: (train: boolean) => void;
  onPhotosOnly: (files: File[]) => void;
  /** 가져오기를 마쳤다. 사진 가장자리에서 자른 도형 수를 이름표 보드 첫 줄에 다시 보이게 넘긴다 */
  onApplied?: (clipped: number) => void;
};

export function LabelExchange(props: ExchangeProps) {
  const site = useApi().site;
  if (!site) return null;
  return <Exchange {...props} />;
}

function Exchange({
  projectId,
  task,
  mode,
  initial,
  onPhotosOnly,
  onApplied,
  onNext,
}: ExchangeProps) {
  const formats = formatsFor(task);
  const folders = useInspectionFolders(projectId);
  const preview = usePreviewLabels(projectId);
  const importer = useImportLabels(projectId);
  const cancel = useCancelLabelImport(projectId);
  const [omitWorkerNames, omit] = useState(false);
  const exporter = useExportLabels(projectId);

  const [format, setFormat] = useState<LabelFormat>(initial?.format ?? formats[0] ?? 'coco');
  const [reviewed, setReviewed] = useState(false);
  const [reviewEmpty, setReviewEmpty] = useState(false);
  const [duplicatePolicy, setDuplicatePolicy] =
    useState<NonNullable<LabelImportOptions['duplicatePolicy']>>('attach');
  const [replace, setReplace] = useState(false);
  const [replaceConfirmed, setReplaceConfirmed] = useState(false);
  const [leaveOutFaulty, setLeaveOutFaulty] = useState(false);
  const [sourceChanged, setSourceChanged] = useState(false);
  const [headCorner, setHeadCorner] = useState(false);
  const project = useProject(projectId).data;
  const uploads = useAllowances().data?.uploads;
  const directionEnabled = Boolean(project?.directionEnabled);
  const canOperate = project?.access?.actions.includes('operate') ?? true;
  const [files, setFiles] = useState<File[]>(initial?.files ?? []);
  const fromPhotoPicker = initial !== null && files.length > 0;
  const [emptyFolder, setEmptyFolder] = useState(false);
  const sourceName = useMemo(() => selectedFolder(files), [files]);
  const limits = useMemo(() => labelUploadLimits(files), [files]);
  const [folder, setFolder] = useState('');
  const [folderMark, setFolderMark] = useState<string>();
  const [folderError, setFolderError] = useState('');
  const [rows, setRows] = useState<MappingRows>({});
  const [report, setReport] = useState<{
    preview: LabelPreview;
    options: LabelImportOptions;
  } | null>(null);
  const [result, setResult] = useState<{ value: LabelImportResult; late: boolean } | null>(null);
  const [cancelRequested, setCancelRequested] = useState(false);
  const cancelRef = useRef(false);
  const cancelled =
    importer.error instanceof ApiError && importer.error.code === 'import_cancelled';
  const unknown =
    importer.error instanceof ApiError && importer.error.code === 'label_import_unknown';
  // 새 사진만 저장되고 이미 있는 사진의 이름표가 남은 때. 응답이 끊기면 작업 기록이 같은 것을 알린다.
  const unlabelled =
    result?.value.skipped.filter(({ reason }) => reason === 'labels_not_stored').length ?? 0;
  const halfDone = unlabelled
    ? O.halfDone(result?.value.added ?? 0, unlabelled)
    : importer.error instanceof ApiError && importer.error.code === 'label_import_incomplete'
      ? importer.error.message
      : null;
  const rejected = (importer.isError && !cancelled) || halfDone !== null;
  const jobId = useRef<string | null>(null);
  const abort = useRef<AbortController | null>(null);
  const baseline = useRef<LabelPreview | null>(null);

  const source: LabelSource | null = folder
    ? { kind: 'folder', folder, folderMark }
    : files.length
      ? { kind: 'upload', files }
      : null;
  const headOption = directionEnabled && hasHeadCorner(format) && headCorner;
  const options: LabelImportOptions = {
    expectedNormalLabel: project?.normalLabel ?? '',
    format,
    reviewed,
    duplicatePolicy,
    ...(reviewed && reviewEmpty ? { reviewEmpty: true } : {}),
    ...(duplicatePolicy === 'attach' && replace ? { replaceExisting: true } : {}),
    ...(duplicatePolicy === 'attach' && replace && replaceConfirmed
      ? { replaceConfirmed: true }
      : {}),
    ...(leaveOutFaulty ? { leaveOutFaulty: true } : {}),
    mapping: mappingOf(rows),
    ...(headOption ? { firstCornerAtHead: true } : {}),
  };
  const reserved = (row: MappingRow) => !row.skip && reservedMaskName(task, row.target);
  const reservedName = report?.preview.eligiblePhotos !== 0 && Object.values(rows).some(reserved);
  const invalidName = Object.values(rows).some(invalidTarget);
  const invalid = reservedName || invalidName;
  const fresh =
    !invalid &&
    report !== null &&
    !sourceChanged &&
    !preview.isError &&
    !rejected &&
    sameOptions(report.options, options);
  const busy = preview.isPending || importer.isPending;
  const inputFolders = folders.data?.input ?? [];
  // 분류는 하위 폴더의 이름이 종류다: 고르기 전에 하위 폴더가 있는지 알린다.
  const byFolder = task === 'goodbad' || task === 'kinds';
  const folderInfo = useLabelFolders(
    projectId,
    mode === 'import' && byFolder && inputFolders.length > 0,
  ).data;
  const resetExisting = () => {
    setDuplicatePolicy('attach');
    setReplace(false);
    setReplaceConfirmed(false);
    setLeaveOutFaulty(false);
  };

  // 새 출처에 이전 자료의 확인·방향·중복 처리나 미리보기 결과가 남지 않도록 함께 지운다.
  const clearPreview = () => {
    setReport(null);
    setRows({});
    baseline.current = null;
    setReviewEmpty(false);
    resetExisting();
    setSourceChanged(false);
    setResult(null);
    setCancelRequested(false);
    cancel.reset();
    importer.reset();
    preview.reset();
  };

  const chooseSource = (picked: File[], serverFolder = '', empty = false) => {
    // 첫 자료를 고르기 전에 직접 정한 설정은 유지한다.
    if (source || empty) {
      setReviewed(false);
      setHeadCorner(false);
    }
    clearPreview();
    setFiles(picked);
    setFolderError('');
    setFolder(serverFolder);
    setFolderMark(own(folders.data?.inputMarks, serverFolder));
    setEmptyFolder(empty);
  };

  const onError = (error: unknown) => {
    if (error instanceof ApiError && error.code === 'folder_changed') {
      chooseSource([]);
      setFolderError(error.message);
      void folders.refetch();
    }
  };

  const runPreview = (change: Partial<LabelImportOptions> = {}) => {
    if (!source || invalid || limits.blocked) return;
    const asked = { ...options, ...change };
    importer.reset();
    setResult(null);
    setCancelRequested(false);
    cancel.reset();
    preview.mutate(
      { source, options: asked },
      {
        onError,
        onSuccess: (p) => {
          setReport({ preview: p, options: asked });
          const different = Boolean(
            report && report.preview.sourceFingerprint !== p.sourceFingerprint,
          );
          setSourceChanged(different);
          if (different) {
            setReviewed(false);
            resetExisting();
            setHeadCorner(false);
          }
          if (
            different ||
            JSON.stringify(p.emptyRecords) !== JSON.stringify(report?.preview.emptyRecords)
          )
            setReviewEmpty(false);
          // 원본의 개수는 적용한 매핑이나 중복 처리와 무관하다.
          if (!baseline.current || p.sourceLabelsPerClass) {
            baseline.current = p;
            setRows(rowsFromPreview(p, different ? {} : rows));
          }
        },
      },
    );
  };

  const runImport = () => {
    if (!source || !report || !fresh || !eligible) return;
    setResult(null);
    setCancelRequested(false);
    cancel.reset();
    cancelRef.current = false;
    jobId.current = null;
    abort.current = new AbortController();
    importer.mutate(
      {
        source,
        options: report.options,
        previewToken: report.preview.previewToken,
        onJob: (id) => {
          jobId.current = id;
        },
        signal: abort.current.signal,
      },
      {
        onError,
        onSuccess: (value) => setResult({ value, late: cancelRef.current }),
      },
    );
  };

  const requestCancel = () => {
    if (!canOperate || cancelRef.current) return;
    cancelRef.current = true;
    setCancelRequested(true);
    // 작업 번호를 받기 전에는 여기서 멈춘다. 그 뒤에는 서버가 취소나 등록 완료를 확인할 때까지 기다린다.
    if (jobId.current) cancel.mutate(jobId.current);
    else abort.current?.abort();
  };

  const mergedNote = mergedGroups(rows);
  const applied = result?.value.state === 'done' && !unlabelled ? result : null;
  const clippedApplied = applied ? (report?.preview.boxesClipped ?? 0) : null;
  const appliedRef = useRef(onApplied);
  appliedRef.current = onApplied;
  useEffect(() => {
    if (clippedApplied !== null) appliedRef.current?.(clippedApplied);
  }, [clippedApplied]);
  // 적용한 뒤에는 미리보기를 닫는다 (같은 자료를 두 번 가져오는 단추가 남지 않게).
  const p = applied ? undefined : report?.preview;
  // 같게 보이는 철자 중 미리보기 때 매핑하지 않은 것. 사람이 정하기 전에는 가져오지 않는다 (서버도 거절한다).
  const lookalikes = Object.entries(p?.classCollisions ?? {}).filter(
    ([s, e]) => s !== e && !Object.hasOwn(report?.options.mapping ?? {}, s),
  );
  const unknownNames = p?.newLabels ?? [];
  const faulty = (p?.faultyTotal ?? 0) > 0 && !report?.options.leaveOutFaulty;
  const match = p ? matchLevel(p) : 'ok';
  const changed = report !== null && !fresh;
  const mappingChanged =
    report && !sameOptions(report.options, { ...report.options, mapping: options.mapping });
  // 모르는 이름의 답을 듣기 전에는 가져온 뒤의 이름표를 말할 수 없다.
  const resultKnown = !invalid && !mappingChanged && !unknownNames.length;
  const emptyRecords = p?.emptyRecords ?? [];
  const omitted = p?.omittedPhotos ?? [];
  const explained = new Set([
    ...emptyRecords,
    ...omitted,
    ...(p?.boxesOutsideImage ?? []),
    ...(p?.confirmedEmpty ?? []),
    ...(p?.unconfirmedEmpty ?? []),
  ]);
  const missing = (p?.emptyLabels ?? []).filter((name) => !explained.has(name));
  const eligible = p?.eligiblePhotos ?? p?.photos ?? 0;
  const attachedCount =
    report?.options.duplicatePolicy === 'attach' ? (report.preview.attachedPhotos ?? 0) : 0;
  const attached = attachedCount > 0;
  const replacedCount = report?.preview.replacedPhotos?.length ?? 0;
  const clearedCount = report?.preview.clearedPhotos?.length ?? 0;
  const appliedCount = attached
    ? (report?.preview.eligiblePhotos ?? 0)
    : (applied?.value.added ?? 0);
  const appliedMatched = report?.preview.eligibleMatches ?? report?.preview.matchedPhotos;
  const appliedReviewed = report?.preview.reviewedPhotos;
  const skippedDuplicates =
    report?.options.duplicatePolicy === 'skip' ? report.preview.duplicatePhotos.length : 0;
  const appliedLabels = appliedMatched ?? Object.keys(report?.preview.labelsPerClass ?? {}).length;
  // 학습에는 확인한 이름표만 쓰인다. 확인 전인 이름표만 들어왔으면 다음 할 일은 확인이다.
  const toTraining =
    canOperate && (appliedReviewed ?? (report?.options.reviewed ? appliedLabels : 0)) > 0;
  const startOver = () => chooseSource([]);

  return (
    <div className="exchange stack">
      {mode === 'import' && !applied && (
        <p className="small muted">{fromPhotoPicker ? M.mixedFolder : M.importLead}</p>
      )}
      {mode === 'import' && (
        <section className="stack" aria-labelledby="exchange-import">
          <h3 id="exchange-import" className="sr">
            {M.importHeading}
          </h3>
          {!applied && (
            <>
              <fieldset className="exchange-formats">
                <legend className="flabel">{M.formatLabel}</legend>
                <div className="chips" role="radiogroup" aria-label={M.formatLabel}>
                  {formats.map((f) => (
                    <label key={f} className={`chip${format === f ? ' on' : ''}`}>
                      <input
                        type="radio"
                        name="label-format"
                        checked={format === f}
                        onChange={() => {
                          clearPreview();
                          setHeadCorner(false);
                          if (source) setReviewed(false);
                          setFormat(f);
                        }}
                        disabled={busy}
                      />{' '}
                      {M.formats[f]}
                    </label>
                  ))}
                </div>
                <p className="small muted">
                  {task === 'segmentation' && format === 'labelme'
                    ? M.maskFormatHelp
                    : M.formatHelp[format]}
                </p>
                {format === 'coco' && (task === 'location' || task === 'segmentation') && (
                  <details className="small">
                    <summary>{M.geometryDetails}</summary>
                    <p>
                      {M.cocoMask}
                      {task === 'location' && ' ' + M.rotatedImportNote}
                    </p>
                  </details>
                )}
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
                    void pickFiles({
                      directory: true,
                      onEmpty: () => chooseSource([], '', true),
                    }).then((picked) => {
                      if (picked.length) chooseSource(picked);
                    })
                  }
                >
                  {M.pickFolder}
                </Button>
                {inputFolders.length > 0 && (
                  <label className="row">
                    <span className="small">{M.serverFolder}</span>
                    <FolderSelect
                      className="select"
                      value={folder}
                      disabled={busy}
                      onChange={(e) => chooseSource([], e.target.value)}
                    >
                      <option value="">{M.chooseServerFolder}</option>
                      {folderOptions(inputFolders, folderInfo).map((f) => (
                        <option key={f.name} value={f.name}>
                          {f.text}
                        </option>
                      ))}
                    </FolderSelect>
                  </label>
                )}
              </div>
              {byFolder && format === 'folders' && inputFolders.length > 0 && (
                <p className="small muted">{O.folderHint}</p>
              )}
              {folderError && <p role="alert">{folderError}</p>}
              {emptyFolder && <p role="alert">{upload.emptyFolder}</p>}
              {files.length > 0 && (
                <div className="small row">
                  {sourceName && (
                    <strong className="exchange-source">{M.selectedFolder(sourceName)}</strong>
                  )}
                  <span>
                    {M.pickedFiles(limits.files.length)} · {formatBytes(limits.bytes)}
                  </span>
                </div>
              )}

              {limits.hidden > 0 && limits.files.length > 0 && (
                <p className="small muted">{M.hiddenFiles(limits.hidden)}</p>
              )}
              {limits.blocked ? (
                <div role="alert" className="prelabel-note warn">
                  {limits.files.length === 0 && <p>{M.noVisibleFiles}</p>}
                  <FileWarning
                    text={M.oversized(limits.oversized.length)}
                    files={limits.oversized}
                    open={limits.oversized.length <= 3}
                  />
                  {limits.tooMany && <p>{M.tooManyFiles}</p>}
                  {limits.tooLarge && !limits.tooMany && limits.oversized.length === 0 && (
                    <p>{M.uploadLimit}</p>
                  )}
                </div>
              ) : (
                files.length > 0 && (
                  <p className="small muted">
                    {M.staging}
                    {uploads && ' ' + M.quotaHint}
                  </p>
                )
              )}

              <fieldset>
                <legend className="flabel">{M.reviewedLabel}</legend>
                <label className="radio-line">
                  <input
                    type="radio"
                    name="label-reviewed"
                    checked={!reviewed}
                    onChange={() => {
                      setReviewed(false);
                      setReviewEmpty(false);
                    }}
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

              {!report && !canOperate && <p className="small muted">{M.cannotCancel}</p>}
              {!report && (
                <div className="row">
                  <Button
                    variant="primary"
                    disabled={!source || busy || limits.blocked}
                    onClick={() => runPreview()}
                  >
                    {M.preview}
                  </Button>
                  {fromPhotoPicker && (
                    <Button
                      disabled={busy || !limits.hasPhoto}
                      onClick={() => onPhotosOnly(limits.files)}
                    >
                      {M.photosOnly}
                    </Button>
                  )}
                  {!source && !emptyFolder && <span className="small muted">{M.empty_pick}</span>}
                </div>
              )}
            </>
          )}
          {preview.isPending && (
            <p role="status" className="muted exchange-progress">
              {M.previewing}
            </p>
          )}
          {preview.isError && !p && <p role="alert">{preview.error.message}</p>}

          {p && (
            <div className="stack exchange-report" role="group" aria-label={M.previewTitle}>
              <h4 className="h4">{M.previewTitle}</h4>
              <p>
                {M.photos(p.photos)}
                {!unknown && !halfDone && (
                  <>
                    {' '}
                    · <b>{importer.isPending ? M.checkingImport : M.notApplied}</b>
                  </>
                )}
              </p>
              {sourceChanged && <p role="alert">{M.sourceChanged}</p>}
              <FaultyLines
                preview={p}
                leftOut={!faulty}
                busy={busy}
                onLeaveOut={() => {
                  setLeaveOutFaulty(true);
                  runPreview({ leaveOutFaulty: true });
                }}
                onStop={startOver}
              />
              <PairingNote preview={p} />
              <ExistingPhotos
                preview={p}
                policy={duplicatePolicy}
                replace={replace}
                replaceConfirmed={replaceConfirmed}
                changed={changed}
                busy={busy}
                onPolicy={(choice) => {
                  setDuplicatePolicy(choice);
                  setReviewEmpty(false);
                }}
                onReplace={(on) => {
                  setReplace(on);
                  if (!on) setReplaceConfirmed(false);
                }}
                onReplaceConfirmed={setReplaceConfirmed}
              />
              {match === 'none' && (
                <div role="alert" className="exchange-nomatch">
                  <p>
                    <b>{L.noneTitle}</b>
                  </p>
                  <p>{L.noneBody(eligible)}</p>
                </div>
              )}
              {match === 'few' && (
                <p role="alert" className="exchange-fewmatch">
                  {L.few(p.eligibleMatches ?? p.matchedPhotos ?? 0, eligible)}
                </p>
              )}

              {reservedName && (
                <p role="alert" id="exchange-reserved-error">
                  {M.mapReserved}
                </p>
              )}
              {unknownNames.length > 0 && (
                <div role="alert" className="exchange-fewmatch">
                  <p>{O.unknownNames(unknownNames.length)}</p>
                  <p className="small">{O.projectKinds(p.projectLabels ?? [])}</p>
                </div>
              )}
              {eligible > 0 && baseline.current && Object.keys(rows).length > 0 && (
                <table className="exchange-map">
                  <caption className="flabel">{skippedDuplicates ? M.mapAll : M.mapTitle}</caption>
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
                        <th scope="row">{visibleSpelling(name)}</th>
                        <td>
                          {M.mapCount(
                            own(baseline.current?.sourceLabelsPerClass, name) ??
                              own(baseline.current?.labelsPerClass, name) ??
                              0,
                          )}
                        </td>
                        <td>
                          {row.unknown && (
                            <KindChoice
                              name={name}
                              row={row}
                              kinds={baseline.current?.projectLabels ?? []}
                              busy={busy}
                              onChange={(next) => setRows({ ...rows, [name]: next })}
                            />
                          )}
                          <input
                            type="text"
                            hidden={row.unknown && !row.fresh}
                            className="input"
                            value={row.target}
                            disabled={row.skip || busy}
                            aria-invalid={invalidTarget(row) || reserved(row)}
                            aria-describedby={
                              reserved(row)
                                ? 'exchange-reserved-error'
                                : invalidTarget(row)
                                  ? 'exchange-name-error'
                                  : undefined
                            }
                            aria-label={M.mapTarget(visibleSpelling(name))}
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
                            aria-label={M.mapSkipAria(visibleSpelling(name))}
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
              {eligible > 0 && Object.keys(rows).length > 0 && !invalid && (
                <p className="small muted">{unknownNames.length ? O.mapHelp : M.mapHelp}</p>
              )}
              {eligible > 0 && !invalid && Object.keys(mergedNote).length > 0 && (
                <p className="small">
                  {Object.entries(mergedNote)
                    .map(([target, from]) => `${from.map(visibleSpelling).join(', ')} → ${target}`)
                    .join(' · ')}
                </p>
              )}

              {resultKnown && Object.keys(p.labelsPerClass).length > 0 && (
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
              )}

              {lookalikes.length > 0 && (
                <div role="alert">
                  <p className="small">
                    <b>{M.spellingBlocked}</b>
                  </p>
                  {lookalikes.map(([s, e]) => (
                    <p key={s} className="small">
                      {M.spelling(
                        visibleSpelling(s),
                        p.sourceLabelsPerClass?.[s] ?? 0,
                        visibleSpelling(e),
                      )}
                    </p>
                  ))}
                </div>
              )}
              {!mappingChanged &&
                Object.entries(p.classCollisions)
                  .filter(([s, e]) => s === e || Object.hasOwn(report?.options.mapping ?? {}, s))
                  .map(([s, e]) => (
                    <p key={s} className="small">
                      {M.collision(s === e ? e : visibleSpelling(s), e)}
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
              <FileWarning text={M.empty(missing.length)} files={missing} />
              <FileWarning text={M.omitted(omitted.length)} files={omitted} />
              <PhotosWithoutMarks preview={p} reviewed={Boolean(report?.options.reviewed)} />
              {emptyRecords.length > 0 && (
                <div className="exchange-empty">
                  <FileWarning text={M.emptyRecord(emptyRecords.length)} files={emptyRecords} />
                  <p className="small">
                    {reviewed && reviewEmpty ? M.emptyConfirmed : M.emptyPending}
                  </p>
                  {reviewed && (
                    <label className="check">
                      <input
                        type="checkbox"
                        checked={reviewEmpty}
                        onChange={(e) => setReviewEmpty(e.target.checked)}
                        disabled={busy}
                      />
                      {M.emptyChoice(emptyRecords.length)}
                    </label>
                  )}
                </div>
              )}

              {invalidName ? (
                <p role="alert" id="exchange-name-error">
                  {M.mapInvalid}
                </p>
              ) : reservedName ? null : preview.isError ? (
                <p role="alert">{preview.error.message}</p>
              ) : rejected ? (
                <p role="alert">{halfDone ?? importer.error?.message}</p>
              ) : changed ? (
                <p role="status" className="prelabel-note warn">
                  {mappingChanged ? M.mapChanged : M.changedSettings}
                </p>
              ) : (
                eligible > 0 &&
                p.reviewedPhotos !== undefined && (
                  <p>
                    <strong>{M.reviewedCount(p.reviewedPhotos, eligible)}</strong>
                  </p>
                )
              )}
              {eligible > 0 && match !== 'none' && (
                <p className="small muted">
                  {O.origin}
                  {(p.authorsKept ?? 0) > 0 && ` ${O.authorsKept(p.authorsKept ?? 0)}`}
                </p>
              )}
              {!canOperate && eligible > 0 && <p className="small muted">{M.cannotCancel}</p>}
              <div className="row">
                <Button
                  variant={changed ? 'primary' : 'default'}
                  disabled={!source || busy || invalid}
                  onClick={() => runPreview()}
                >
                  {rejected
                    ? M.previewRefresh
                    : mappingChanged
                      ? M.previewAgain
                      : changed
                        ? M.previewSettings
                        : M.previewRefresh}
                </Button>
                <Button
                  variant={match === 'none' || changed || !eligible ? 'default' : 'primary'}
                  disabled={
                    !fresh ||
                    busy ||
                    !eligible ||
                    faulty ||
                    halfDone !== null ||
                    lookalikes.length + unknownNames.length > 0
                  }
                  onClick={runImport}
                >
                  {attached && !p.newPhotos
                    ? M.attachButton
                    : match === 'none'
                      ? L.importWithout
                      : M.importButton}
                </Button>
              </div>
            </div>
          )}

          {importer.isPending && (
            <div role="status" className="exchange-progress">
              <p>{cancelRequested ? M.cancelling : M.importing}</p>
              {canOperate && (
                <div className="row">
                  <Button size="sm" disabled={cancelRequested} onClick={requestCancel}>
                    {M.cancel}
                  </Button>
                </div>
              )}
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
                <b>
                  {attached
                    ? O.applied(attachedCount, appliedCount - attachedCount)
                    : appliedMatched === undefined
                      ? M.imported(appliedCount, options.reviewed)
                      : report?.options.reviewed &&
                          appliedMatched > 0 &&
                          appliedReviewed !== undefined &&
                          (appliedReviewed < appliedCount || fromPhotoPicker)
                        ? M.importSome(appliedCount)
                        : L.done(appliedCount, appliedMatched, options.reviewed)}
                </b>
              </p>
              {attached && replacedCount > 0 && (
                <div>
                  <p>{O.replacedDone(replacedCount, report?.preview.replacedConfirmed ?? 0)}</p>
                  {clearedCount > 0 && <p>{O.clearedDone(clearedCount)}</p>}
                </div>
              )}
              {skippedDuplicates > 0 && <p>{M.duplicateSkipped(skippedDuplicates)}</p>}
              {!!applied.value.recordedDefects && (
                <p>{recordedMiss.imported(applied.value.recordedDefects)}</p>
              )}
              <p className="small">
                {appliedMatched === 0 && !attached
                  ? M.photosOnlySaved
                  : M.appliedWhere(applyTask(task))}
              </p>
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
              {appliedReviewed !== undefined && (
                <>
                  <p>
                    <strong>{M.reviewedCount(appliedReviewed, appliedCount)}</strong>
                  </p>
                  {appliedReviewed < appliedCount &&
                    (attached ||
                      report?.options.reviewed ||
                      !appliedMatched ||
                      appliedMatched < appliedCount) && <p className="small">{M.pendingNote}</p>}
                </>
              )}
              {applied.value.skipped.length > 0 && (
                <details open={applied.value.skipped.length <= 20}>
                  <summary>{M.skippedFiles(applied.value.skipped.length)}</summary>
                  <FileRows
                    files={applied.value.skipped.map(
                      (x) =>
                        x.name +
                        ' — ' +
                        (server.skipReason[x.reason] ?? server.skipReason['other']),
                    )}
                  />
                </details>
              )}
              <p className="small muted">{O.appliedAgain}</p>
              <div className="row">
                <Button variant="primary" onClick={() => onNext(toTraining)}>
                  {toTraining ? board.next : appliedLabels > 0 ? M.toConfirm : M.toLabels}
                </Button>
                <Button onClick={startOver}>{M.another}</Button>
              </div>
            </section>
          )}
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
          <label>
            <input
              type="checkbox"
              checked={omitWorkerNames}
              disabled={exporter.isPending}
              onChange={(e) => omit(e.target.checked)}
            />{' '}
            작업자 이름 제외
          </label>
          <p className="small muted">
            {omitWorkerNames
              ? '제외한 작업자 이름은 이 파일을 다시 가져와도 복원되지 않습니다.'
              : O.exportPeople}
          </p>
          <div className="row">
            {exportFormatsFor(task).map((f) => (
              <Button
                key={f}
                disabled={exporter.isPending}
                onClick={() =>
                  exporter.mutate(
                    { format: f, omitWorkerNames },
                    {
                      onSuccess: ({ blob, filename }) => {
                        saveBlob(blob, filename);
                      },
                    },
                  )
                }
              >
                {M.exportLabel[f]}
              </Button>
            ))}
          </div>
          {exporter.isPending && <p role="status">{M.exporting}</p>}
          {exporter.isError && <p role="alert">{exporter.error.message}</p>}
          {exporter.isSuccess && <p role="status">{M.exported(exporter.data.filename)}</p>}
          {!!exporter.data?.leftOut && (
            <p className="small" role="note">
              {M.exportLeftOut(exporter.data.leftOut)}
            </p>
          )}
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
      <FileRows key={files.length} files={files} />
    </details>
  );
}
