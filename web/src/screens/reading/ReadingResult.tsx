import { ReportButton } from '../result/ReportButton';
import { permission } from '../../messages.access';
import { modelNumber } from '../../domain/modelNames';
import { useAccount } from '../TeamSession';
import { useEffect, useRef, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import {
  ApiError,
  useImportTranscripts,
  useProject,
  useMarkStep,
  useReadPhoto,
  useReader,
  useReaders,
  useReadingPhotos,
  useSiteApi,
  useTranscript,
  useTranscriptActions,
  type Project,
  type ReaderRecord,
  type ReadingPhoto,
} from '../../api';
import { Button } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { Card } from '../../components/Card';
import { pickFiles } from '../../components/files';
import { PageHeading } from '../../components/PageHeading';
import { ResultHero } from '../../components/ResultHero';
import { heldReason } from '../../domain/heldReason';
import { percent, readerResultPath } from '../../domain/reading';
import { heroes } from '../../messages.review';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { WarningBox } from '../../components/Warning';
import { saveBlob } from '../../domain/download';
import { csvBlob, readCsv, type CsvText } from '../../domain/csvText';
import { common } from '../../messages';
import { reading as M } from '../../messages.reading';
import { transcriptFile } from '../../messages.smallrows';
import { usePageTitle } from '../../usePageTitle';
import { ruleSummary } from './RuleEditor';
import { Readings, VerdictWord } from './Readings';

const R = M.result;
/** 화면에는 서버의 내부 이름(mobile/server) 대신 학습 화면과 같은 이름을 쓴다 */
const engineName = (id: string) =>
  id === 'mobile' ? M.train.mobile : id === 'server' ? M.train.server : id;
const HR = heroes.reading;

/** 4. 확인하고 쓰기 (문자 읽기): 리더의 기준, 사진 읽어 보기, 전사 확정, 폴더 검사·패키지로 */
export function ReadingResult({
  project,
  requestedId,
}: {
  project: Project;
  requestedId?: string;
}) {
  const navigate = useNavigate();
  usePageTitle(R.title, project.name);
  const markStep = useMarkStep(project.id);
  const marked = useRef(false);
  useEffect(() => {
    if (!marked.current) {
      marked.current = true;
      if (!project.reached.includes('result')) markStep.mutate('result');
    }
  }, [project.reached, markStep]);
  const [params] = useSearchParams();
  const requested = requestedId ?? params.get('reader');
  const readers = useReaders(project.id);
  const activeId = readers.data?.activeModelId;
  const selected = requested ?? activeId ?? project.latestModelId ?? null;
  const modelId =
    selected && /^[\w-]+$/.test(selected) && readers.data?.items.some(({ id }) => id === selected)
      ? selected
      : null;
  const reader = useReader(project.id, modelId);
  const photos = useReadingPhotos(project.id);

  if (readers.isError)
    return <ErrorBlock message={M.train.readers.failed} onRetry={() => void readers.refetch()} />;
  if (readers.isPending) return <LoadingBlock text={common.loading} />;
  if (!modelId || (reader.data && reader.data.modelId !== modelId))
    return (
      <section className="screen">
        <PageHeading>{R.title}</PageHeading>
        <WarningBox
          tone="warn"
          title={R.noReader}
          body={selected === null ? R.noReaderBody : R.unavailable}
        >
          <Button size="sm" onClick={() => navigate(`/p/${project.id}/train`)}>
            {R.toTrain}
          </Button>
        </WarningBox>
      </section>
    );
  if (reader.isError)
    return <ErrorBlock message={common.projectLoadFailed} onRetry={() => void reader.refetch()} />;
  if (photos.isError)
    return <ErrorBlock message={M.data.loadFailed} onRetry={() => void photos.refetch()} />;
  if (!reader.data || photos.isPending) return <LoadingBlock text={common.loading} />;
  const rec = reader.data;
  const active = activeId === modelId;
  if (requestedId) {
    return (
      <section className="screen reading-result" key={modelId}>
        <ReadingHero project={project} rec={rec} />
        <ReaderSummary rec={rec} active={active} activeId={activeId} />
        {activeId && (
          <Button onClick={() => navigate(`/p/${project.id}/result`)}>{R.openActive}</Button>
        )}
      </section>
    );
  }

  return (
    <section className="screen reading-result" key={modelId}>
      <ReadingHero project={project} rec={rec} report />
      <Card pad className="stack">
        <h2 className="h3">{R.useTitle}</h2>
        {active ? (
          <>
            <p className="small">{R.useLead}</p>
            <div className="row">
              <Button
                variant="primary"
                onClick={() => navigate(`/p/${project.id}/operate/inspect`)}
              >
                {R.toInspect}
              </Button>
              <Button onClick={() => navigate(`/p/${project.id}/operate/inspect/watch`)}>
                {R.toWatch}
              </Button>
              <Button onClick={() => navigate(`/p/${project.id}/operate/model/package`)}>
                {R.toPackage}
              </Button>
            </div>
            <p className="small muted">{R.packageNote}</p>
          </>
        ) : (
          <>
            <p className="small">{activeId ? R.selectReader : R.noActive}</p>
            <div className="row">
              <Button variant="primary" onClick={() => navigate(`/p/${project.id}/train`)}>
                {R.toTrain}
              </Button>
              {activeId && (
                <Button onClick={() => navigate(readerResultPath(project.id, activeId))}>
                  {R.openActive}
                </Button>
              )}
            </div>
          </>
        )}
      </Card>
      <ReaderSummary rec={rec} active={active} activeId={activeId} />
      <ReadPhoto projectId={project.id} modelId={modelId} rec={rec} />
      <Transcripts projectId={project.id} modelId={modelId} rec={rec} photos={photos.data ?? []} />
    </section>
  );
}

/** 첫 문장과 사실 세 줄. 읽은 정확도는 서버가 리더에 기록한 값만 쓰고, 지어내지 않는다. */
function ReadingHero({
  project,
  rec,
  report = false,
}: {
  project: Project;
  rec: ReaderRecord;
  report?: boolean;
}) {
  const m = rec.metrics?.after?.all ?? rec.metrics?.before?.all;
  const off = rec.regions.filter((r) => r.threshold === null).length;
  const auto = rec.regions.length - off;
  return (
    <ResultHero
      eyebrow={HR.eyebrow(project.name)}
      headline={m ? HR.sentence(m.crops, m.exact) : HR.sentenceNone}
      facts={[
        m ? { text: HR.factChars(percent(m.characterAccuracy)) } : { text: HR.factNoMetrics },
        ...(m ? [{ text: HR.factWhole(percent(m.wholeStringAccuracy)) }] : []),
        off > 0
          ? { text: HR.factOff(off, rec.regions.length), tone: 'bad' as const }
          : { text: HR.factAuto(auto), tone: 'ok' as const },
      ]}
      aside={
        report ? (
          <ReportButton
            key={rec.modelId}
            compact
            projectId={project.id}
            target={{ kind: 'model', modelId: rec.modelId }}
            taskSummary
          />
        ) : undefined
      }
      advice={
        <p>
          {m &&
            rec.regions.length > 0 &&
            m.crops % rec.regions.length === 0 &&
            `시험 사진 ${(m.crops / rec.regions.length).toLocaleString('ko-KR')}장으로 잰 문자 인식률은 자동 합격 근거로 쓰지 않습니다. `}
          {R.lead} {HR.next}
        </p>
      }
    />
  );
}

function ReaderSummary({
  rec,
  active,
  activeId,
}: {
  rec: ReaderRecord;
  active: boolean;
  activeId?: string | null;
}) {
  const off = rec.regions.some((r) => r.threshold === null);
  return (
    <Card pad className="stack" aria-labelledby="reader-title">
      <h2 id="reader-title" className="h3">
        {active ? R.readerTitle : R.selectedTitle}
      </h2>
      <p>
        {R.readerLine(
          modelNumber(rec.modelId),
          engineName(rec.detector),
          engineName(rec.recognizer),
        )}
      </p>
      {!active && (
        <p role="status">{activeId ? R.selectedLead(modelNumber(activeId)) : R.noActive}</p>
      )}
      <p className="small muted">
        {rec.enhanced ? R.enhancedOn : R.enhancedOff} · {rec.automatic ? R.autoLine : R.fixedLine} ·{' '}
        {R.sizeLine(rec.size[0], rec.size[1])}
      </p>
      <table className="data-table">
        <caption className="sr">{R.rulesTitle}</caption>
        <thead>
          <tr>
            <th scope="col">{M.train.calibration.region}</th>
            <th scope="col">{R.rulesTitle}</th>
            <th scope="col">{M.train.calibration.threshold}</th>
          </tr>
        </thead>
        <tbody>
          {rec.regions.map((r, i) => (
            <tr key={i}>
              <th scope="row">{R.regionRow(i + 1)}</th>
              <td>{ruleSummary(r.rule)}</td>
              <td>{r.threshold === null ? <b>{R.thresholdOff}</b> : R.thresholdOn(r.threshold)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {off && <p role="status">{R.suspended}</p>}
    </Card>
  );
}

function ReadPhoto({
  projectId,
  modelId,
  rec,
}: {
  projectId: string;
  modelId: string;
  rec: ReaderRecord;
}) {
  const read = useReadPhoto(projectId, modelId);
  const [name, setName] = useState('');
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => () => void (url && URL.revokeObjectURL(url)), [url]);
  const pick = () =>
    void pickFiles({ directory: false }).then((files) => {
      const f = files[0];
      if (!f) return;
      setName(f.name);
      setUrl(URL.createObjectURL(f));
      read.mutate(f);
    });
  const error = read.error instanceof ApiError ? read.error : null;
  const result = read.data;
  return (
    <Card pad className="stack" aria-labelledby="read-title">
      <h2 id="read-title" className="h3">
        {R.readTitle}
      </h2>
      <p className="small muted">{R.readLead}</p>
      <div>
        <Button size="sm" disabled={read.isPending} onClick={pick}>
          {read.isPending ? R.reading : R.readPick}
        </Button>
      </div>
      {read.isError && <FormError>{error?.message ?? R.readFailed}</FormError>}
      {result && (
        <div className="stack" aria-live="polite">
          <div className="row">
            <h3 className="h4">
              {R.verdictTitle} · <span className="mono">{name}</span>
            </h3>
            <VerdictWord verdict={result.verdict} />
          </div>
          {url && <img className="read-preview" src={result.originalUrl || url} alt={name} />}
          {result.reason && (
            <p className="small">
              {R.reasons[result.reason] ??
                (result.heldModelGood
                  ? [R.held, heldReason(result.reason)].filter(Boolean).join(' ')
                  : R.reasonUnknown)}
            </p>
          )}
          <Readings readings={result.readings} thresholds={rec.regions.map((r) => r.threshold)} />
        </div>
      )}
    </Card>
  );
}

function Transcripts({
  projectId,
  modelId,
  rec,
  photos,
}: {
  projectId: string;
  modelId: string;
  rec: ReaderRecord;
  photos: ReadingPhoto[];
}) {
  const [params, setParams] = useSearchParams();
  const requested = params.get('photo');
  const [chosen, setChosen] = useState<string | null>(null);
  const photoId = requested ?? chosen ?? photos[0]?.id;
  const title = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (requested === null) return;
    const frame = requestAnimationFrame(() => title.current?.scrollIntoView({ block: 'start' }));
    return () => cancelAnimationFrame(frame);
  }, [requested]);
  const select = (id: string) => {
    if (requested === null) setChosen(id);
    else setParams({ reader: modelId, photo: id }, { replace: true });
  };
  const photo = photos.find((p) => p.id === photoId) ?? null;
  return (
    <Card pad className="stack" aria-labelledby="tr-title">
      <h2 ref={title} id="tr-title" className="h3">
        {R.transcriptTitle}
      </h2>
      <p className="small">{R.transcriptLead}</p>
      {!photo && photoId !== undefined && <FormError>{R.transcriptPhotoMissing}</FormError>}
      <div className="field">
        <label htmlFor="tr-photo">{R.transcriptPhoto}</label>
        <select
          id="tr-photo"
          className="select"
          value={photo?.id ?? ''}
          onChange={(e) => select(e.target.value)}
        >
          {!photo && (
            <option value="" disabled>
              {R.transcriptPhotoPick}
            </option>
          )}
          {photos.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
      </div>
      {photo && (
        <TranscriptEditor
          key={`${modelId}:${photo.id}`}
          projectId={projectId}
          modelId={modelId}
          rec={rec}
          photo={photo}
        />
      )}
      <CsvImport projectId={projectId} modelId={modelId} rec={rec} photos={photos} />
    </Card>
  );
}

function TranscriptEditor({
  projectId,
  modelId,
  rec,
  photo,
}: {
  projectId: string;
  modelId: string;
  rec: ReaderRecord;
  photo: ReadingPhoto;
}) {
  const query = useTranscript(projectId, modelId, photo.id);
  const owner = useAccount()?.id;
  const { save, accept, edit, setEdit, busy } = useTranscriptActions(
    projectId,
    modelId,
    photo.id,
    owner,
  );
  const count = rec.regions.length;
  const t = query.data;
  const values = edit?.texts ?? t?.draft ?? t?.accepted ?? [];
  if (!t && !edit)
    return query.isPending ? (
      <LoadingBlock text={common.loading} />
    ) : (
      <ErrorBlock message={R.readFailed} onRetry={() => void query.refetch()} />
    );
  const complete = values.length === count && values.every((v) => v.length > 0 && v.length <= 256);
  const conflict = Boolean(t && edit && edit.revision !== t.revision);
  const error = (save.error ?? accept.error) as ApiError | null;
  const unavailable = query.isError || !t;
  const revision = edit?.revision ?? t?.revision ?? 0;
  const stored = t;
  const corrected = stored?.trainingTexts?.some(
    (text, i) => text !== (stored.draft ?? stored.accepted)?.[i],
  );
  return (
    <div className="stack">
      <img className="read-preview" src={photo.originalUrl} alt={photo.name} />
      {unavailable && <ErrorBlock message={R.readFailed} onRetry={() => void query.refetch()} />}
      {t && !query.isError && (
        <>
          {t.accepted && <p className="small">{R.acceptedValue(t.accepted)}</p>}
          {t.draft && <p className="small">{R.draftValue(t.draft)}</p>}
          {corrected && t.trainingTexts && (
            <div className="small">
              <p>{R.corrected}</p>
              <p>{R.trainingValue(t.trainingTexts)}</p>
            </div>
          )}
          {!t.accepted && !t.draft && <p className="small muted">{R.noTranscript}</p>}
        </>
      )}
      <div className="grid-fields">
        {Array.from({ length: count }, (_, i) => (
          <label key={i} className="field">
            <span>{R.transcriptRegion(i + 1)}</span>
            <input
              className="input mono"
              maxLength={256}
              value={values[i] ?? ''}
              onChange={(e) => {
                setEdit({
                  revision,
                  texts: Array.from({ length: count }, (_, k) =>
                    k === i ? e.target.value : (values[k] ?? ''),
                  ),
                });
              }}
            />
          </label>
        ))}
      </div>
      <div className="row">
        <Button
          size="sm"
          disabled={!complete || busy || unavailable || conflict}
          onClick={() => save.mutate({ texts: values, revision })}
        >
          {save.isPending ? R.saving : R.draft}
        </Button>
        <Button
          size="sm"
          variant="primary"
          disabled={!t?.draft || Boolean(edit) || busy || unavailable}
          onClick={() => accept.mutate(revision)}
        >
          {R.accept}
        </Button>
        {edit && t && !unavailable && (
          <>
            {conflict && (
              <Button
                size="sm"
                disabled={busy}
                onClick={() => setEdit({ ...edit, revision: t.revision })}
              >
                {R.keep}
              </Button>
            )}
            <Button size="sm" disabled={busy} onClick={() => setEdit(null)}>
              {R.discard}
            </Button>
          </>
        )}
      </div>
      <p className="small" role="status">
        {edit
          ? conflict && !unavailable
            ? R.conflict
            : R.unsaved
          : unavailable || busy
            ? ''
            : accept.data?.revision === revision
              ? R.accepted
              : save.data?.revision === revision
                ? R.saved
                : ''}
      </p>
      {error && !conflict && <FormError>{error.message}</FormError>}
    </div>
  );
}

function CsvImport({
  projectId,
  modelId,
  rec,
  photos,
}: {
  projectId: string;
  modelId: string;
  rec: ReaderRecord;
  photos: ReadingPhoto[];
}) {
  const manage = useProject(projectId).data?.access?.actions.includes('manage') ?? true;
  const imp = useImportTranscripts(projectId, modelId);
  const site = useSiteApi();
  const [building, setBuilding] = useState(false);
  const [readAs, setReadAs] = useState<CsvText['encoding'] | 'unreadable' | null>(null);
  // 서식: 사진마다 영역 수만큼 줄을 만들고 수정 번호는 지금 서버의 값을 읽어 채운다.
  const template = async () => {
    setBuilding(true);
    try {
      const lines = ['photoId,region,text,revision'];
      for (const p of photos) {
        const t = await site.getTranscript(projectId, modelId, p.id);
        for (let i = 1; i <= rec.regions.length; i++) lines.push(`${p.id},${i},,${t.revision}`);
      }
      saveBlob(csvBlob(lines), 'transcripts.csv');
    } finally {
      setBuilding(false);
    }
  };
  const error = imp.error instanceof ApiError ? imp.error : null;
  const pick = () =>
    void pickFiles({ directory: false }).then(async (files) => {
      const f = files[0];
      if (!f) return;
      const csv = readCsv(await f.arrayBuffer());
      setReadAs(csv?.encoding ?? 'unreadable');
      if (csv) imp.mutate(csv.text);
      else imp.reset();
    });
  return (
    <div className="stack">
      <h3 className="h4">{R.importTitle}</h3>
      <p className="small muted">{R.importLead}</p>
      <div className="row">
        <Button size="sm" disabled={building} onClick={() => void template()}>
          {R.importTemplate}
        </Button>
        <Button size="sm" disabled={!manage || imp.isPending} onClick={pick}>
          {R.importPick}
        </Button>
      </div>
      <p className="small muted">{R.importTemplateNote}</p>
      {!manage && <p className="small muted">{permission.manage}</p>}
      {imp.data && <p role="status">{R.importDone(imp.data.draftPhotos)}</p>}
      {imp.data && readAs === 'cp949' && <p role="status">{transcriptFile.readAsCp949}</p>}
      {readAs === 'unreadable' && <FormError>{transcriptFile.unreadable}</FormError>}
      {imp.isError && <FormError>{error?.message ?? R.readFailed}</FormError>}
    </div>
  );
}
