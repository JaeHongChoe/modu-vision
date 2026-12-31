import { useEffect, useMemo, useState } from 'react';
import { modelNumber } from '../../domain/modelNames';
import { useNavigate } from 'react-router-dom';
import {
  ApiError,
  useCreateReader,
  useMarkStep,
  useReaderCatalogue,
  useReader,
  useTranscript,
  useReaders,
  useReadingPhotos,
  type Project,
  type ReaderRecord,
} from '../../api';
import type { ReadingBox, ReadingPhoto } from '../../api/reading';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { Fold } from '../../components/Fold';
import { PageHeading } from '../../components/PageHeading';
import { Segmented } from '../../components/Segmented';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { WarningBox } from '../../components/Warning';
import {
  answersFor,
  cleanRule,
  draftProblems,
  readerResultPath,
  sortReadingOrder,
} from '../../domain/reading';
import { common } from '../../messages';
import { reading as M } from '../../messages.reading';
import { usePageTitle } from '../../usePageTitle';
import { DraftSaveLine } from './DraftSaveLine';
import { ReaderTools } from './ReaderTools';
import { ruleSummary } from './RuleEditor';
import { useDraft } from './useDraft';
import { isLocked } from './windowDraft';
import { readingDraftSync as RS } from '../../messages.editorFrame';

const T = M.train;

/** 3. 만들기 (문자 읽기): 읽는 방식과 정답을 정하고 리더를 만든다. 아래에 리더 목록, 추가 학습, 비교. */
export function ReadingTrain({ project }: { project: Project }) {
  const navigate = useNavigate();
  usePageTitle(T.title, project.name);
  const photos = useReadingPhotos(project.id);
  const readers = useReaders(project.id);
  const catalogue = useReaderCatalogue(project.id);
  const create = useCreateReader(project.id);
  const markStep = useMarkStep(project.id);
  const [stored, update, draftSync] = useDraft(project.id);
  const [source, setSource] = useState<'direct' | 'transcripts'>('direct');
  const [transcriptModel, setTranscriptModel] = useState('');
  const [created, setCreated] = useState<ReaderRecord | null>(null);

  useEffect(() => {
    if (!project.reached.includes('train')) markStep.mutate('train');
  }, [project.reached, markStep]);

  const list = photos.data ?? [];
  const reference = list.find((p) => p.id === stored.referencePhotoId) ?? null;
  const regions = useMemo(() => sortReadingOrder(stored.regions), [stored.regions]);
  const draft = { ...stored, ...answersFor(stored, regions) };
  const choice = catalogue.data?.models.find((m) => m.id === 'korean_PP-OCRv5_mobile_rec');
  const server = catalogue.data?.models.find((m) => m.id === 'PP-OCRv5_server_rec');
  const selected = draft.recognizer === 'mobile' ? choice : server;
  const engineMissing = catalogue.data
    ? !catalogue.data.models.some((m) => m.engineAvailable)
    : false;
  const detectors = {
    mobile: catalogue.data?.models.some((m) => m.detectors.mobile) ?? true,
    server: catalogue.data?.models.some((m) => m.detectors.server) ?? true,
  };
  // 글자 인식도 검출처럼 설치되지 않은 쪽을 표시한다 (서버 인식 파일은 따로 설치한다)
  const recognizers = {
    mobile: choice?.engineAvailable ?? true,
    server: server?.engineAvailable ?? true,
  };
  const engineProblem = catalogue.isPending
    ? T.engineChecking
    : catalogue.isError
      ? T.engineUnknown
      : engineMissing
        ? T.engineMissing
        : !selected?.engineAvailable || !selected.detectors[draft.detector]
          ? T.pairMissing
          : '';
  const transcriptChoices = readers.data?.items ?? [];
  const active = readers.data?.activeModelId;
  const createdKnown =
    created &&
    !readers.isError &&
    !readers.isFetching &&
    transcriptChoices.some((reader) => reader.id === created.modelId);
  const useTranscripts = source === 'transcripts';
  const chosen = useTranscripts && transcriptChoices.some((r) => r.id === transcriptModel);
  const previous = useReader(project.id, chosen ? transcriptModel : null);
  const transcript = useTranscript(
    project.id,
    transcriptModel,
    chosen ? (reference?.id ?? null) : null,
  );
  const accepted = transcript.data?.accepted ?? [];
  const available = accepted.filter(Boolean).length;
  const record = previous.data;
  const sourceProblem = checkSource();

  function checkSource() {
    if (!useTranscripts) return draft.checkAnswers ? T.oldAnswers : '';
    if (readers.isError) return T.readers.failed;
    if (readers.isPending) return T.readers.loading;
    if (!chosen) return transcriptChoices.length ? T.pickReader : T.transcriptNone;
    if (transcript.isError || previous.isError) return T.transcriptFailed;
    if (!record || !transcript.data || transcript.isFetching) return common.loading;
    if (
      record.automatic !== draft.automatic ||
      record.size[0] !== reference?.width ||
      record.size[1] !== reference?.height ||
      (draft.automatic && record.detector !== draft.detector) ||
      JSON.stringify(record.regions.map((r) => r.box)) !==
        JSON.stringify(regions.map((r) => (draft.automatic ? null : r.box)))
    )
      return T.differentRegions;
    return available !== regions.length || accepted.length !== regions.length ? T.incomplete : '';
  }

  const problems = draftProblems(
    { ...draft, regions },
    reference ? { width: reference.width, height: reference.height } : null,
    { transcriptModelId: useTranscripts ? transcriptModel : null },
  );
  const error = create.error instanceof ApiError ? create.error : null;

  const submit = () => {
    if (locked || !draft.referencePhotoId || sourceProblem || problems.length || engineProblem)
      return;
    create.mutate(
      {
        referencePhotoId: draft.referencePhotoId,
        detector: draft.detector,
        recognizer: draft.recognizer,
        enhanced: draft.enhanced,
        automatic: draft.automatic,
        regions: regions.map((r) => ({
          box: draft.automatic ? null : r.box,
          rule: cleanRule(r.rule),
        })),
        ...(useTranscripts
          ? { transcriptModelId: transcriptModel }
          : {
              calibration: draft.calibration.map((c) => ({ photoId: c.photoId, texts: c.texts })),
            }),
      },
      { onSuccess: (r) => setCreated(r) },
    );
  };

  const setAnswer = (photoId: string, regionId: string, value: string) =>
    update((d) => {
      const aligned = answersFor(d, sortReadingOrder(d.regions));
      const row = aligned.calibration.find((c) => c.photoId === photoId);
      const index = aligned.answerRegionIds.indexOf(regionId);
      if (row && index >= 0) row.texts[index] = value;
      return { ...d, ...aligned };
    });
  const addPhoto = (photoId: string) =>
    update((d) => {
      const aligned = answersFor(d, sortReadingOrder(d.regions));
      if (!aligned.calibration.some((c) => c.photoId === photoId))
        aligned.calibration.push({ photoId, texts: aligned.regions.map(() => '') });
      return { ...d, ...aligned };
    });

  // 저장 상태는 ‘사진과 이름표’와 같은 줄로 알린다. 고르는 동안에는 이 화면에서도 고칠 수 없다
  const { state } = draftSync.sync;
  const locked = isLocked(draftSync.sync);
  const hold = locked ? { inert: '' } : {};
  const line = <DraftSaveLine {...draftSync} />;

  if (photos.isError)
    return <ErrorBlock message={M.data.loadFailed} onRetry={() => void photos.refetch()} />;
  if (photos.isPending || state === 'reading')
    return <LoadingBlock text={photos.isPending ? common.loading : RS.reading} />;
  if (regions.length === 0 || !reference)
    return (
      <section className="screen">
        <PageHeading>{T.title}</PageHeading>
        {state !== 'unread' && <p className="lead">{T.noDraft}</p>}
        {line}
        <div>
          <Button variant="primary" onClick={() => navigate(`/p/${project.id}/data`)}>
            {T.toData}
          </Button>
        </div>
        <ReaderTools project={project} />
      </section>
    );

  return (
    <section className="screen s3 reading-train">
      <div>
        <p className="eyebrow">{project.name}</p>
        <PageHeading>{T.title}</PageHeading>
        <p className="lead">{T.lead}</p>
        {line}
      </div>

      <Card pad className="stack">
        <h2 className="h3">{T.summary}</h2>
        <ol className="small keylist">
          {regions.map((r, i) => (
            <li key={r.id}>
              {M.data.regionLabel(i + 1)}: {ruleSummary(r.rule)}
              {r.box && !draft.automatic && (
                <span className="muted mono"> · {r.box.join(', ')}</span>
              )}
            </li>
          ))}
        </ol>
        <p className="small muted">
          {M.data.sizeNote(reference.width, reference.height)} · {reference.name}
        </p>
        <div>
          <Button size="sm" onClick={() => navigate(`/p/${project.id}/data`)}>
            {T.toData}
          </Button>
        </div>
      </Card>

      <Card {...hold} pad className="stack">
        <h2 className="h3">{T.optionsTitle}</h2>
        {catalogue.isPending && <p className="muted">{T.engineChecking}</p>}
        {engineProblem && !catalogue.isPending && (
          <div role="alert">
            <WarningBox tone="warn" title={T.engineTitle} body={engineProblem} />
            {catalogue.isError && (
              <Button size="sm" onClick={() => void catalogue.refetch()}>
                {common.retry}
              </Button>
            )}
          </div>
        )}
        <div className="field">
          <span id="det-label">{T.detector}</span>
          <Segmented
            label={T.detector}
            value={draft.detector}
            options={[
              {
                value: 'mobile',
                label: `${T.mobile}${detectors.mobile ? '' : ` · ${T.unavailable}`}`,
              },
              {
                value: 'server',
                label: `${T.server}${detectors.server ? '' : ` · ${T.unavailable}`}`,
              },
            ]}
            onChange={(v) => update({ detector: v })}
          />
        </div>
        <div className="field">
          <span id="rec-label">{T.recognizer}</span>
          <Segmented
            label={T.recognizer}
            value={draft.recognizer}
            options={[
              {
                value: 'mobile',
                label: `${T.mobile}${recognizers.mobile ? '' : ` · ${T.unavailable}`}`,
              },
              {
                value: 'server',
                label: `${T.server}${recognizers.server ? '' : ` · ${T.unavailable}`}`,
              },
            ]}
            onChange={(v) => update({ recognizer: v })}
          />
          <span className="hint">
            {draft.recognizer === 'mobile' ? T.mobileNote : T.serverNote}
          </span>
          {!engineProblem && (draft.automatic || draft.recognizer === 'server') && (
            <span className="hint">{T.tune.unsupported}</span>
          )}
          {!engineProblem &&
            !draft.automatic &&
            draft.recognizer === 'mobile' &&
            !choice?.trainable && <span className="hint">{T.tune.missing}</span>}
        </div>
        <Fold summary={T.detailTitle} open={draft.automatic || !draft.enhanced}>
          <label className="check">
            <input
              type="checkbox"
              checked={draft.enhanced}
              onChange={(e) => update({ enhanced: e.target.checked })}
            />
            {T.enhanced}
          </label>
          <p className="small muted">{T.enhancedNote}</p>
          <label className="check">
            <input
              type="checkbox"
              checked={draft.automatic}
              onChange={(e) => update({ automatic: e.target.checked })}
            />
            {T.automatic}
          </label>
          <p className="small muted">{T.automaticNote}</p>
        </Fold>
      </Card>

      <Card {...hold} pad className="stack">
        <h2 className="h3">{T.calibrationTitle}</h2>
        <p className="small">{T.calibrationLead}</p>
        <Segmented
          label={T.sourceGroup}
          value={source}
          options={[
            { value: 'direct', label: T.sourceDirect },
            { value: 'transcripts', label: T.sourceTranscripts },
          ]}
          onChange={setSource}
        />
        {source === 'transcripts' ? (
          <div className="stack">
            {readers.isError ? (
              <ErrorBlock message={T.readers.failed} onRetry={() => void readers.refetch()} />
            ) : readers.isPending ? (
              <LoadingBlock text={T.readers.loading} />
            ) : transcriptChoices.length === 0 ? (
              <p className="muted">{T.transcriptNone}</p>
            ) : (
              <div className="field">
                <label htmlFor="transcript-model">{T.transcriptModel}</label>
                <select
                  id="transcript-model"
                  className="select"
                  value={transcriptModel}
                  onChange={(e) => setTranscriptModel(e.target.value)}
                >
                  <option value="">{T.pickReader}</option>
                  {transcriptChoices.map((m) => (
                    <option key={m.id} value={m.id}>
                      {M.train.readers.id(modelNumber(m.id))}
                    </option>
                  ))}
                </select>
                <span className="hint">{T.transcriptNote}</span>
                {chosen && transcript.isSuccess && !transcript.isFetching && reference && (
                  <p>{T.available(reference.name, available, regions.length)}</p>
                )}
                {chosen && (transcript.isError || previous.isError) && (
                  <Button
                    onClick={() => {
                      void transcript.refetch();
                      void previous.refetch();
                    }}
                  >
                    {common.retry}
                  </Button>
                )}
              </div>
            )}
          </div>
        ) : (
          <div className="stack">
            <p className="small muted">{T.answerHint}</p>
            {draft.checkAnswers && <p role="alert">{T.oldAnswers}</p>}
            <p className="small">{T.answers(draft.calibration.length)}</p>
            {draft.calibration.map((c) => {
              const photo = list.find((p) => p.id === c.photoId);
              return (
                <div key={c.photoId} className="region-rule">
                  <div className="row between">
                    <span className="mono">{photo?.name ?? c.photoId}</span>
                    <Button
                      size="sm"
                      onClick={() =>
                        update((d) => ({
                          ...d,
                          calibration: d.calibration.filter((x) => x.photoId !== c.photoId),
                        }))
                      }
                    >
                      {T.removeAnswer}
                    </Button>
                  </div>
                  {c.texts.length > regions.length && (
                    <p>{T.unmatched(c.texts.slice(regions.length))}</p>
                  )}
                  <div className="grid-fields">
                    {regions.map((r, i) => (
                      <label key={r.id} className="field">
                        <span className="sr">{T.answerFor(photo?.name ?? c.photoId, i + 1)}</span>
                        <span className="small">{M.data.regionLabel(i + 1)}</span>
                        {photo && <AnswerCrop photo={photo} box={draft.automatic ? null : r.box} />}
                        <input
                          className="input mono"
                          maxLength={256}
                          aria-label={T.answerFor(photo?.name ?? c.photoId, i + 1)}
                          value={c.texts[i] ?? ''}
                          onChange={(e) => setAnswer(c.photoId, r.id, e.target.value)}
                        />
                      </label>
                    ))}
                  </div>
                </div>
              );
            })}
            {draft.checkAnswers && (
              <Button
                onClick={() =>
                  update({
                    ...answersFor(draft, regions),
                    checkAnswers: false,
                    calibration: draft.calibration.map((c) => ({
                      ...c,
                      texts: c.texts.slice(0, regions.length),
                    })),
                  })
                }
              >
                {draft.calibration.some((c) => c.texts.length > regions.length)
                  ? T.dropUnmatched
                  : T.checked}
              </Button>
            )}
            <div className="field">
              <label htmlFor="add-answer">{T.addPhotos}</label>
              <select
                id="add-answer"
                className="select"
                value=""
                onChange={(e) => e.target.value && addPhoto(e.target.value)}
              >
                <option value="">{T.pickPhoto}</option>
                {list
                  .filter((p) => !draft.calibration.some((c) => c.photoId === p.id))
                  .map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
              </select>
            </div>
          </div>
        )}
      </Card>

      {create.isError && (
        <div role="alert">
          <WarningBox tone="warn" title={T.createFailed} body={error?.message ?? T.createFailed} />
        </div>
      )}

      {created && (
        <CreatedReader
          record={created}
          active={createdKnown ? active : undefined}
          onNext={() => navigate(readerResultPath(project.id, created.modelId))}
        />
      )}

      <div className="footbar">
        <span className="why" role="status">
          {(state === 'question' && RS.chooseFirst) ||
            (locked && RS.signingOut) ||
            engineProblem ||
            sourceProblem ||
            (problems.length > 0
              ? problems.map((p) => T.problems[p]).join(' ')
              : created
                ? ''
                : active
                  ? T.keepReader(modelNumber(active))
                  : T.createHint)}
        </span>
        <Button
          variant="primary"
          size="big"
          disabled={
            locked ||
            Boolean(sourceProblem) ||
            problems.length > 0 ||
            Boolean(engineProblem) ||
            create.isPending
          }
          aria-busy={create.isPending}
          onClick={submit}
        >
          {create.isPending ? T.creating : T.create}
        </Button>
      </div>

      <ReaderTools project={project} />
    </section>
  );
}

function CreatedReader({
  record,
  active,
  onNext,
}: {
  record: ReaderRecord;
  active: string | null | undefined;
  onNext: () => void;
}) {
  const C = T.calibration;
  const id = modelNumber(record.modelId);
  const allOff = record.regions.every((r) => r.threshold === null);
  return (
    <Card pad className="stack" aria-labelledby="created-title">
      <h2 id="created-title" className="h3">
        {T.createdTitle}
      </h2>
      <p role="status">
        {active === undefined
          ? T.createdUnknown(id)
          : active === record.modelId
            ? T.createdActive(id)
            : active
              ? T.createdOther(id, modelNumber(active))
              : T.createdInactive(id)}
      </p>
      <h3 className="h4">{C.title}</h3>
      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th scope="col">{C.region}</th>
              <th scope="col">{C.threshold}</th>
              <th scope="col">{C.fit}</th>
              <th scope="col">{C.audit}</th>
            </tr>
          </thead>
          <tbody>
            {record.regions.map((r, i) => {
              const c = record.calibration?.[i];
              return (
                <tr key={i}>
                  <th scope="row">{M.data.regionLabel(i + 1)}</th>
                  <td>{r.threshold === null ? <b>{C.off}</b> : C.on(r.threshold)}</td>
                  <td>{c?.fit ?? '–'}</td>
                  <td>
                    {c ? C.auditResult(c.auditPassed, c.requiredAuditPasses, c.auditWrong) : '–'}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {record.regions.some((r) => r.threshold === null) && (
        <p role="status">{allOff ? C.allOff : C.offWhy}</p>
      )}
      <p className="small muted">{C.note}</p>
      <div>
        <Button variant="primary" onClick={onNext}>
          {T.toResult}
        </Button>
      </div>
    </Card>
  );
}

/**
 * 정답을 적는 칸 위에 그 사진의 영역을 원본에서 잘라 보여 준다. 사진을 보지 않고 정답을 적게 하지 않는다.
 * 영역이 없으면(자동 검출) 사진 전체를 작게 보인다.
 */
function AnswerCrop({ photo, box }: { photo: ReadingPhoto; box: ReadingBox | null }) {
  if (!box || !photo.width || !photo.height)
    return <img className="answer-crop" src={photo.thumbnailUrl} alt="" />;
  const bw = Math.max(1, box[2] - box[0]);
  const bh = Math.max(1, box[3] - box[1]);
  const scale = Math.min(1, 360 / bw, 96 / bh);
  return (
    <span
      className="answer-crop"
      aria-hidden="true"
      style={{
        width: Math.round(bw * scale),
        height: Math.round(bh * scale),
        backgroundImage: `url("${photo.originalUrl}")`,
        backgroundSize: `${photo.width * scale}px ${photo.height * scale}px`,
        backgroundPosition: `${-box[0] * scale}px ${-box[1] * scale}px`,
      }}
    />
  );
}
