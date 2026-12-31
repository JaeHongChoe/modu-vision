import { Fragment, useId, useRef, useState } from 'react';
import { registrationHelps } from '../domain/denseReading';
import { candidateTitle } from '../domain/training';
import { trainingRunNumber } from '../domain/modelNames';
import { usePretrainedNeedsText, usePretrainedOnServer } from './PretrainedPath';
import { inspectionNeedsPretrained } from '../messages.weak';
import { Link, useNavigate } from 'react-router-dom';
import { common, train, training, result } from '../messages';
import { Button } from './Button';
import { PageHeading } from './PageHeading';
import { ErrorBlock } from './StateMessage';
import { WarningBox } from './Warning';
import {
  isPatchModel,
  useCanAdminister,
  usePastSearch,
  useTrainingHistory,
  type TrainingDeviceState,
  type TrainingFailure,
  type TrainingRun,
} from '../api';
import { formatClock, formatDateTime } from '../domain/format';
import { failureReason, learnedNothingNext, serverSentence } from '../domain/trainingFailure';
import { LOCATION_PHOTOS_PER_KIND, trainingState as S } from '../messages.trainingState';
import { result2 } from '../messages.result2';
import { usePersonName } from '../screens/TeamSession';
import { Card } from './Card';
import { pretrainedPath as P } from '../messages.adminSetup';
import { pretrainedOnServer as onServer } from '../messages.smallrows';
import { Fold } from './Fold';
import { SavedEvaluation } from '../screens/result/DeletedModel';
import { TrainingPages } from './TrainingPages';
import { RecordedSynthesis } from '../screens/result/SynthesisRecord';

const L = result2.location;

export function TrainingStatusUnknown({
  task,
  message,
  onRetry,
}: {
  task?: string;
  message: string;
  onRetry: () => void;
}) {
  return (
    <section className="screen s3">
      <div>
        {task && <p className="eyebrow">{task}</p>}
        <PageHeading>{train.statusUnknown}</PageHeading>
        <p className="lead" role="status">
          {train.statusRetry}
        </p>
      </div>
      <ErrorBlock message={message} onRetry={onRetry} />
    </section>
  );
}

export function TrainingBlocked({ projectId, reason }: { projectId: string; reason: string }) {
  const navigate = useNavigate();
  return (
    <div role="status">
      <WarningBox tone="warn" title={train.blockedTitle} body={reason}>
        <Button size="sm" onClick={() => navigate(`/p/${projectId}/data`)}>
          {train.backToData}
        </Button>
      </WarningBox>
    </div>
  );
}

/** 실패·중지로 끝난 학습인가 (진행 중·완료는 아니다) */
export function unfinished(
  run: TrainingRun | null | undefined,
): run is TrainingRun & { state: 'failed' | 'stopped' } {
  return run?.state === 'failed' || run?.state === 'stopped';
}

/** 학습이 끝난 시각 (모르면 시작 시각). 둘 다 모르면 null */
export function runTime(run: TrainingRun): string | null {
  return formatDateTime(run.finishedAt ?? run.createdAt);
}

/** 서버가 남긴 원문: 관리자에게만 접힘으로 보인다 (구성원에게는 서버가 원문을 보내지 않는다) */
export function FailureDetail({ detail }: { detail: string | null | undefined }) {
  const admin = useCanAdminister();
  if (!admin) return null;
  return (
    <Fold summary={S.detailSummary} className="training-detail">
      <p className="small mono">{detail ?? S.detailNone}</p>
    </Fold>
  );
}

/** 까닭 한 줄과 할 일 한 줄. 관리자에게는 관리자가 할 일과 서버가 남긴 원문(접힘)을 보인다. */
export function FailureReason({
  failure,
  dataBlocked,
  synthesis,
}: {
  failure: TrainingFailure | null | undefined;
  dataBlocked?: boolean;
  synthesis?: boolean;
}) {
  const admin = useCanAdminister();
  const cause = S.causes[failure?.code ?? 'unknown'];
  const own = failure?.code === 'unknown' ? serverSentence(failure.detail) : null;
  const learned = learnedNothingNext(failure, admin);
  const next = learned
    ? learned
    : own
      ? S.serverReasonNext(own, admin)
      : synthesis && (!failure || failure.code === 'unknown')
        ? S.history.checkSynthesis
        : dataBlocked && (!failure || failure.code === 'unknown')
          ? S.checkDataFirst
          : admin
            ? cause.admin
            : cause.member;
  return (
    <div className="stack-sm training-cause">
      <p>
        <b>{next ? S.causeLabel : S.nextLabel}</b> {failureReason(failure, admin)}
      </p>
      {next && (
        <p>
          <b>{S.nextLabel}</b> {next}
        </p>
      )}
      {learned && <p>{S.sameAgain}</p>}
      {/* 배운 것이 없는 학습은 위의 두 줄이 서버가 보낸 전부다 */}
      {!learned && <FailureDetail detail={failure?.detail} />}
    </div>
  );
}

/**
 * 마지막 학습이 실패·중지됐다는 상자: 언제, 왜, 무엇을 할지, 이전 모델이 계속 쓰이는지.
 * 다시 학습 단추는 부르는 쪽이 children으로 넣는다 (학습 화면은 바로 시작하고, 오늘 화면은 학습 화면을 연다).
 */
export function LastTrainingNote({
  run,
  modelNote,
  dataBlocked,
  children,
}: {
  run: TrainingRun & { state: 'failed' | 'stopped' };
  modelNote: string;
  dataBlocked?: boolean;
  children?: React.ReactNode;
}) {
  const person = usePersonName();
  const at = runTime(run);
  const failed = run.state === 'failed';
  return (
    <div className={failed ? 'warn training-note' : 'warn info training-note'} role="status">
      <b>{failed ? S.failedTitle : S.stoppedTitle}</b>
      <p className="small">
        {at && (failed ? S.failedAt(at) : S.stoppedAt(at))}
        {run.createdBy && ` · ${S.stoppedBy(person(run.createdBy))}`}
      </p>
      {failed ? (
        <FailureReason failure={run.failure} dataBlocked={dataBlocked} />
      ) : (
        <p>{S.stoppedLead}</p>
      )}
      <p className="small">{modelNote}</p>
      {children ? <div className="acts">{children}</div> : null}
    </div>
  );
}

/** 설정된 GPU를 쓸 수 없다: 관리자에게는 할 일과 GPU 화면 길, 다른 사람에게는 요청할 일 */
export function DeviceProblemNote({
  device,
  link = true,
}: {
  device: TrainingDeviceState;
  /** GPU 화면 자신에서는 같은 화면으로 가는 버튼을 숨긴다 */
  link?: boolean;
}) {
  const admin = useCanAdminister();
  const engine = device.state === 'engine_missing';
  return (
    <div className="warn device-note" role="alert">
      <b>{engine ? S.device.engineTitle : S.device.title}</b>
      <p>{device.message}</p>
      <p>{admin ? device.action : engine ? S.device.engineMember : S.device.member}</p>
      {admin && !engine && (
        <>
          <p className="small muted">
            {S.device.configured(device.preference, device.visibleDevices)}
          </p>
          {link && (
            <div className="acts">
              <Link className="btn sm" to="/admin/gpus">
                {S.device.openGpu}
              </Link>
            </div>
          )}
        </>
      )}
    </div>
  );
}

/** 사전 학습 파일 없이 처음부터 학습하는 검출·영역 분할: 그 사실과 관리자의 다음 할 일 */
export function PretrainedMissingNote({
  reason,
  detection = false,
}: {
  reason: 'file_missing' | 'hash_mismatch' | 'disabled' | 'server_disabled';
  /** 불량 위치 검출: 파일 없이 학습한 모델을 재 본 결과도 말한다 */
  detection?: boolean;
}) {
  const admin = useCanAdminister();
  const advice = usePretrainedNeedsText(inspectionNeedsPretrained, reason);
  return (
    <div className="warn" role="status">
      <b>{S.pretrained.title}</b>
      <p>
        {S.pretrained[reason]} {advice}
      </p>
      {detection && <p>{S.pretrained.detection}</p>}
      {admin && registrationHelps(reason) && (
        <div className="acts">
          <Link className="btn sm" to="/admin/pretrained">
            {P.link}
          </Link>
        </div>
      )}
    </div>
  );
}

/**
 * 불량 위치 검출에 필요한 것과 품질이 모자랄 때 제품이 하는 일. 숫자 세 칸이 먼저이고 문장 전문은 `자세히` 안에 있다.
 */
export function LocationNotice({
  counts,
  creating,
}: {
  creating?: boolean;
  counts?: { label: string; count: number }[];
}) {
  const short = counts?.filter((item) => item.count < LOCATION_PHOTOS_PER_KIND) ?? [];
  const shortKinds = short.length;
  const shortLine = short.map(({ label, count }) => S.location.count(label, count)).join(' · ');
  const file = usePretrainedOnServer('detection');
  const lacksFile = !creating && file !== null && file !== 'approved';
  return (
    <div className="warn info location-notice" role="note">
      <b>{S.location.title}</b>
      <dl className="notice-figures">
        <div className={lacksFile ? 'is-short' : undefined}>
          <dt>{L.figurePretrained}</dt>
          <dd>
            {L.figurePretrainedValue}
            {/* 모자란 상태의 span에는 `.notice-figures .is-short`가 색을 준다 */}
            {file === 'approved' ? (
              <div className="small">{onServer.state.approved}</div>
            ) : (
              lacksFile && <span className="small">{onServer.state[file]}</span>
            )}
          </dd>
        </div>
        <div className={shortKinds ? 'is-short' : undefined}>
          <dt>{L.figurePhotos}</dt>
          <dd>
            {L.figurePhotosValue(LOCATION_PHOTOS_PER_KIND)}
            {shortKinds ? (
              <span className="small">
                {shortKinds <= 3 ? shortLine : L.figurePhotosShort(shortKinds)}
              </span>
            ) : null}
          </dd>
        </div>
        <div>
          <dt>{L.figureGuard}</dt>
          <dd>{L.figureGuardValue}</dd>
        </div>
      </dl>
      <Fold summary={L.details}>
        <ul className="small notice-list">
          <li>{S.location.pretrained}</li>
          <li>
            {S.location.photos}
            {shortKinds ? ` ${S.location.perKind(shortKinds)}` : ''}
          </li>
          <li>{S.location.boards}</li>
          <li>{S.location.oneLabel}</li>
          {shortKinds > 3 && <li>{shortLine}</li>}
          {shortKinds > 0 && <li>{S.location.countHint}</li>}
          <li>{S.location.guard}</li>
        </ul>
      </Fold>
    </div>
  );
}

function FailedCandidates({ projectId, run }: { projectId: string; run: TrainingRun }) {
  const search = usePastSearch(projectId, run.id);
  if (search.isError)
    return (
      <div className="row" role="alert">
        <span>{S.history.candidateError}</span>
        <Button
          size="sm"
          disabled={search.isFetching}
          onClick={(event) => {
            event.currentTarget
              .closest<HTMLElement>('[role="region"]')
              ?.focus({ preventScroll: true });
            void search.refetch();
          }}
        >
          {common.retry}
        </Button>
      </div>
    );
  if (!search.data) return <p role="status">{S.history.loadingCandidates}</p>;
  const failed = search.data.candidates.flatMap((row, i) =>
    row.state === 'failed' ? [{ row, number: i + 1 }] : [],
  );
  return (
    <div className="stack">
      {failed.length !== run.failedCandidates && <p role="status">{S.history.missingCandidates}</p>}
      {failed.map(({ row, number }) => (
        <div className="stack-sm" key={number}>
          <div>
            <b>{training.candidateRow(number)}</b> {candidateTitle(row.options)}
          </div>
          <FailureReason
            failure={row.failure ?? { code: 'unknown', detail: row.error ?? null }}
            synthesis={Boolean(row.options.synthesis)}
          />
          {row.options.synthesis && (
            <RecordedSynthesis
              patch={isPatchModel(row.options.model)}
              failedCandidate
              synthesis={row.options.synthesis}
              counts={null}
            />
          )}
        </div>
      ))}
    </div>
  );
}

/** 프로젝트의 학습 기록: 시작 시각, 종류, 결과, 걸린 시간, 시작한 사람 */
export function TrainingHistory({
  projectId,
  hidden = false,
}: {
  projectId: string;
  hidden?: boolean;
}) {
  const history = useTrainingHistory(projectId, !hidden);
  const [expanded, setExpanded] = useState<string | null>(null);
  const panelId = useId();
  const [summary, setSummary] = useState<string | null>(null);
  const summaryId = useId();
  const [advice, setAdvice] = useState<string | null>(null);
  const adviceId = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  const person = usePersonName();
  if (!history.data && !history.isLoading && !history.isError && !history.newer) return null;
  const runs = history.data ?? [];
  return (
    <Card
      pad
      className="stack-sm training-history"
      aria-labelledby="training-history"
      style={hidden ? { display: 'none' } : undefined}
    >
      <h2 id="training-history" className="h4" ref={heading} tabIndex={-1}>
        {S.history.title}
      </h2>
      <TrainingPages history={history} heading={heading} />
      {history.isError || !history.data ? null : runs.length === 0 ? (
        <p className="small muted">{S.history.empty}</p>
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">{S.history.time}</th>
                <th scope="col">{S.history.kind}</th>
                <th scope="col">{S.history.result}</th>
                <th scope="col" className="num">
                  {S.history.duration}
                </th>
                <th scope="col">{S.history.who}</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((run) => (
                <Fragment key={run.id}>
                  <tr>
                    <td>{formatDateTime(run.createdAt) ?? S.history.unknown}</td>
                    <td>
                      {S.history.kinds[run.kind]}
                      {run.speed && training.speedWord[run.speed] && (
                        <> · 학습 강도 {training.speedWord[run.speed]}</>
                      )}
                      <div className="small muted">
                        {S.history.number(trainingRunNumber(run.id))}
                      </div>
                    </td>
                    <td className="history-result">
                      <span className={run.state === 'failed' ? 'pill warn' : 'pill'}>
                        {S.history.states[run.state ?? ''] ?? S.history.unknown}
                      </span>
                      {run.deletedModelId && (
                        <div>
                          <Button
                            variant="ghost"
                            size="sm"
                            aria-expanded={summary === run.id}
                            aria-controls={summary === run.id ? summaryId : undefined}
                            onClick={() => setSummary(summary === run.id ? null : run.id)}
                          >
                            {summary === run.id
                              ? result.deletedModel.hide
                              : result.deletedModel.history}
                          </Button>
                        </div>
                      )}
                      {run.state === 'failed' && run.failure && (
                        <span className="muted"> {failureReason(run.failure)}</span>
                      )}
                      {/* 좁은 칸에는 원인만 둔다 (S359). 후보가 있는 학습은 아래의 후보 목록이 할 일을 보인다. */}
                      {run.state === 'failed' && run.failure && !run.failedCandidates && (
                        <div>
                          <Button
                            variant="ghost"
                            size="sm"
                            aria-expanded={advice === run.id}
                            aria-controls={advice === run.id ? adviceId : undefined}
                            onClick={() => setAdvice(advice === run.id ? null : run.id)}
                          >
                            {advice === run.id ? S.history.hideNext : S.history.showNext}
                          </Button>
                        </div>
                      )}
                      {run.state === 'done' && run.failedCandidates ? (
                        <span className="muted">
                          {' '}
                          {S.partial(run.failedCandidates, run.candidates ?? 0)}
                        </span>
                      ) : null}
                      {run.failedCandidates &&
                      (run.kind === 'automatic' || run.kind === 'search') ? (
                        <div>
                          <Button
                            variant="ghost"
                            size="sm"
                            aria-expanded={expanded === run.id}
                            aria-controls={expanded === run.id ? panelId : undefined}
                            onClick={() => setExpanded(expanded === run.id ? null : run.id)}
                          >
                            {expanded === run.id ? S.history.hideFailures : S.history.showFailures}
                          </Button>
                        </div>
                      ) : null}
                    </td>
                    <td className="num">
                      {run.durationSeconds != null
                        ? formatClock(run.durationSeconds)
                        : S.history.unknown}
                    </td>
                    <td>{run.createdBy ? person(run.createdBy) : S.history.unknown}</td>
                  </tr>
                  {summary === run.id && run.deletedModelId && (
                    <tr>
                      <td colSpan={5} className="history-candidates">
                        <div role="region" id={summaryId} aria-label={result.deletedModel.history}>
                          <SavedEvaluation projectId={projectId} modelId={run.deletedModelId} />
                        </div>
                      </td>
                    </tr>
                  )}
                  {advice === run.id && run.failure && (
                    <tr>
                      <td colSpan={5} className="history-candidates">
                        <div
                          id={adviceId}
                          role="region"
                          aria-label={S.history.nextOf(trainingRunNumber(run.id))}
                        >
                          <FailureReason failure={run.failure} />
                        </div>
                      </td>
                    </tr>
                  )}
                  {expanded === run.id && (
                    <tr>
                      <td colSpan={5} className="history-candidates">
                        <div
                          id={panelId}
                          role="region"
                          tabIndex={-1}
                          aria-label={S.history.failedCandidates}
                        >
                          <FailedCandidates projectId={projectId} run={run} />
                        </div>
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
