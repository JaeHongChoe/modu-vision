import { useEffect, useRef, useState } from 'react';
import {
  ApiError,
  useCapabilities,
  useJudgePhoto,
  useResolveWrongPhoto,
  useTestSamples,
  type Project,
  type Results,
  type WrongAction,
  type WrongPhoto,
} from '../../api';
import { Link } from 'react-router-dom';
import { ApplyBar } from './ApplyBar';
import { PassEvidencePanel } from './PassEvidence';
import { DenseReadingView } from './DenseReading';
import { weak as W } from '../../messages.weak';
import { PhotoLightbox } from '../../components/PhotoLightbox';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { DropZone } from '../../components/DropZone';
import { pickFiles } from '../../components/files';
import { PageHeading } from '../../components/PageHeading';
import { PhotoView } from '../../components/PhotoView';
import { ScoreBlock } from '../../components/ScoreBlock';
import { Pill, Tag } from '../../components/Tag';
import { VerdictBadge } from '../../components/VerdictBadge';
import { confidenceWord } from '../../domain/format';
import { labelTone } from '../../domain/dataset';
import { TASKS } from '../../domain/tasks';
import { groupWrong } from '../../domain/wrong';
import { evidenceState } from '../../domain/passEvidence';
import { usePageTitle } from '../../usePageTitle';
import { OrientedJudgmentView, OrientedMetricsCard } from './OrientedViews';
import { rotated as RM } from '../../messages.rotated';
import { applyBar as AB, mistake as MK } from '../../messages.review';
import { MistakeNote } from '../../components/MistakeNote';
import { common, detection as D, lightbox as LB, result as M, app } from '../../messages';

interface ReviewProps {
  project: Project;
  results: Results;
}

export function ReviewView({ project, results: R }: ReviewProps) {
  const info = TASKS[project.task];
  usePageTitle(app.steps.result, project.name);
  const resolve = useResolveWrongPhoto(project.id);
  const samples = useTestSamples(project.id);
  const judge = useJudgePhoto(project.id);
  const judgeBox = useRef<HTMLDivElement>(null);
  const caps = useCapabilities();
  const judgedUrl = judge.data?.photo.url;
  useEffect(() => {
    if (judgedUrl?.startsWith('blob:')) return () => URL.revokeObjectURL(judgedUrl);
  }, [judgedUrl]);

  // 자동 합격의 근거: 결과 응답의 값(지금 목표로 판단)을 쓰고, 없으면 프로젝트의 값을 쓴다.
  const evidence = R.passEvidence ?? (R.detection ? null : (project.passEvidence ?? null));

  // 놓친 불량: 검출은 사진마다 센 놓친 박스 수, 양품/불량 분류는 불량을 양품으로 본 사진 수.
  // 정상 이름표가 아직 없으면 오판정을 가를 수 없으므로 자동 합격 근거의 놓친 불량 수를 쓴다(첫 문장의 미검과 같은 검증).
  // 검출은 서버의 검증 재현율(정답 박스 기준)이 있으면 그 놓친 수를 쓴다 (오판정 사진 목록은 일부만 온다).
  const missedDefects = R.dense?.object
    ? R.dense.object.total - R.dense.object.hit
    : R.detection
      ? R.detection.mistakes.reduce((n, m) => n + m.missed, 0)
      : project.task === 'goodbad' && project.normalLabel
        ? (groupWrong(R.wrong, project.normalLabel).find((g) => g.kind === 'missed')?.items
            .length ?? 0)
        : project.task === 'goodbad' && evidence?.misses != null
          ? // 현장 확인의 놓침은 검증 사진의 놓침이 아니다 (현장 근거가 있으면 검증 몫만)
            (evidence.validation?.misses ?? evidence.misses)
          : undefined;
  const held = !!evidence && evidenceState(evidence) === 'held';

  return (
    <section className="screen">
      <div
        className={['verdict-hero', R.detection && 'detection-hero', R.weak && 'is-weak']
          .filter(Boolean)
          .join(' ')}
      >
        <div>
          <p className="eyebrow">
            {info.title} · {project.name} · {M.justDone}
          </p>
          <PageHeading>
            {R.headline.before}
            {R.headline.highlight}
            {R.headline.after}
          </PageHeading>
          {R.dense ? (
            <>
              <DenseReadingView reading={R.dense} unit={W.unit.detection} />
              <details className="adv dense-details">
                <summary>{W.detailSummary}</summary>
                <div className="body">
                  <ul className="facts">
                    {R.facts.map((f) => (
                      <li key={f.text} className={f.tone}>
                        {f.text}
                      </li>
                    ))}
                  </ul>
                  <div className="advice">{R.advice}</div>
                </div>
              </details>
            </>
          ) : (
            <>
              <ul className="facts">
                {R.facts.map((f) => (
                  <li key={f.text} className={f.tone}>
                    {f.text}
                  </li>
                ))}
              </ul>
              <div className="advice">{R.advice}</div>
            </>
          )}
        </div>
        {!R.detection && <ScoreBlock results={R} />}
      </div>

      {evidence && <PassEvidencePanel project={project} evidence={evidence} />}

      <div className="s4-grid">
        {R.detection ? (
          // 왼쪽 열은 하나의 묶음이어야 한다. 두 카드가 격자의 직접 자식이면 오른쪽 열이 같은 줄에 갇혀 빈 칸이 생긴다.
          <div className="stack">
            {R.detection.oriented && <OrientedMetricsCard metrics={R.detection.oriented} />}
            <DetectionMistakes
              mistakes={R.detection.mistakes}
              oriented={Boolean(R.detection.oriented)}
            />
          </div>
        ) : (
          <div>
            <WrongList
              wrong={R.wrong}
              task={project.task}
              normalLabel={project.normalLabel}
              projectId={project.id}
              busy={resolve.isPending}
              onAction={(wrongId, action) => resolve.mutate({ wrongId, action })}
            />
            <details className="adv detail-metrics">
              <summary>{M.detailSummary}</summary>
              <div className="body">
                <div className="metrics">
                  {R.metrics.map((m) => (
                    <div key={m.term}>
                      <b>{m.value}</b>
                      <span>
                        {m.description}
                        <br />
                        <span className="muted">({m.term})</span>
                      </span>
                    </div>
                  ))}
                </div>
                {!R.confusion && R.metricsNote && <p className="small muted">{R.metricsNote}</p>}
              </div>
            </details>
          </div>
        )}

        <Card pad className="tester">
          <h2>{M.tester}</h2>
          <DropZone id="testdrop" onFiles={(files) => files[0] && judge.mutate({ file: files[0] })}>
            <p>
              <b>{M.testerDrop}</b>
            </p>
            <p className="muted small">{M.testerNote}</p>
            {caps.readFiles && (
              <Button
                size="sm"
                disabled={judge.isPending}
                onClick={() =>
                  void pickFiles({ directory: false }).then(
                    (files) => files[0] && judge.mutate({ file: files[0] }),
                  )
                }
              >
                {M.testerPick}
              </Button>
            )}
          </DropZone>
          {samples.data && samples.data.length > 0 && (
            <div>
              <span className="small muted">{M.orSample}</span>
              <div className="samples">
                {samples.data?.map((p, i) => (
                  <button
                    type="button"
                    key={p.id}
                    aria-label={M.sampleAria(i + 1)}
                    onClick={() => judge.mutate({ sampleId: p.id })}
                  >
                    <img src={p.url} alt="" className="fill-cover" />
                  </button>
                ))}
              </div>
            </div>
          )}
          <div id="testres" aria-live="polite" ref={judgeBox}>
            {judge.isPending && (
              <div className="result">
                <div className="ph ph-pending" />
                <div>
                  <b>{M.judging}</b>
                </div>
              </div>
            )}
            {judge.isError && (
              <p role="alert">
                {judge.error instanceof ApiError ? judge.error.message : M.judgeFailed}
              </p>
            )}
            {!judge.isPending && judge.data && (
              <div
                className={`result tone-${judge.data.tone}${R.detection ? ' detection-judgment' : ''}`}
              >
                <div className="ph">
                  <PhotoView
                    photo={judge.data.photo}
                    marks={judge.data.marks}
                    label={M.judgedPhoto}
                    fullImage={Boolean(R.detection)}
                  />
                </div>
                <div>
                  <VerdictBadge tone={judge.data.tone}>{judge.data.verdict}</VerdictBadge>
                  <p className="judge-reason">{judge.data.reason}</p>
                  <p className="small muted">
                    {[
                      judge.data.confidence === null
                        ? null
                        : M.confidence(
                            confidenceWord(judge.data.confidence),
                            judge.data.confidence,
                          ),
                      judge.data.seconds === null ? null : M.seconds(judge.data.seconds),
                    ]
                      .filter(Boolean)
                      .join(' · ')}
                  </p>
                  {judge.data.oriented && (
                    <OrientedJudgmentView
                      projectId={project.id}
                      judged={judge.data}
                      input={judge.variables ?? null}
                    />
                  )}
                </div>
              </div>
            )}
          </div>
        </Card>
      </div>

      <ApplyBar projectId={project.id} task={project.task} missed={missedDefects} held={held} />
    </section>
  );
}

const WRONG_PAGE = 24;

/** 오판정 사진: 놓친 불량 → 과검출 → 그 밖 순서. 사진을 누르면 크게 본다. */
function WrongList({
  wrong,
  task,
  normalLabel,
  projectId,
  busy,
  onAction,
}: {
  wrong: WrongPhoto[];
  task: Project['task'];
  normalLabel: string | null;
  projectId: string;
  busy: boolean;
  onAction: (wrongId: string, a: WrongAction) => void;
}) {
  const groups = groupWrong(wrong, normalLabel);
  const flat = groups.flatMap((g) => g.items);
  const [zoom, setZoom] = useState<number | null>(null);
  const [shown, setShown] = useState(WRONG_PAGE);
  let index = 0;
  return (
    <>
      <h2>
        {M.wrongTitle} <span className="count">{common.photoCount(wrong.length)}</span>
      </h2>
      {wrong.length === 0 ? (
        <p className="muted section-lead">{M.noWrong}</p>
      ) : (
        <p className="muted section-lead">{M.wrongLead}</p>
      )}
      {task === 'goodbad' && !normalLabel && wrong.length > 0 && (
        <p className="small wrong-note">
          {M.setNormalForOrder}{' '}
          <Link to={`/p/${projectId}/data`} className="link">
            {M.setNormalLink}
          </Link>
        </p>
      )}
      {groups.map((g) => (
        <section key={g.kind} className={`wrong-group ${g.kind}`} aria-label={M.groupTitle[g.kind]}>
          {g.kind !== 'other' && (
            <div className="wrong-group-head">
              <h3>
                {M.groupTitle[g.kind]}{' '}
                <span className="count">{common.photoCount(g.items.length)}</span>
              </h3>
              <p className="small muted">{M.groupBody[g.kind]}</p>
            </div>
          )}
          <div className="wrongs">
            {g.items.map((w) => {
              const i = index++;
              if (i >= shown) return null;
              return (
                <WrongCard
                  key={w.id}
                  w={w}
                  index={i}
                  normalLabel={normalLabel}
                  busy={busy}
                  onZoom={() => setZoom(i)}
                  onAction={(action) => onAction(w.id, action)}
                />
              );
            })}
          </div>
        </section>
      ))}
      {flat.length > shown && (
        <div className="bin-more">
          <span className="small muted">{M.wrongShown(shown, flat.length)}</span>
          <Button size="sm" onClick={() => setShown(flat.length)}>
            {M.wrongShowAll(flat.length)}
          </Button>
        </div>
      )}
      {zoom !== null && flat[zoom] && (
        <PhotoLightbox
          photos={flat.map((w) => w.photo)}
          index={zoom}
          onIndex={setZoom}
          onClose={() => setZoom(null)}
          marksOf={(p) => flat.find((w) => w.photo === p)?.marks ?? []}
          caption={(p) => {
            const w = flat.find((x) => x.photo === p);
            if (!w) return null;
            return (
              <span className="vs">
                {M.truth}{' '}
                <Tag small tone={labelTone(normalLabel, w.truth.label)}>
                  {w.truth.label}
                </Tag>{' '}
                → {M.model}{' '}
                <Tag small tone={labelTone(normalLabel, w.ai.label)}>
                  {w.ai.label}
                </Tag>
                {w.confidence > 0 && <> {M.confidenceTail(w.confidence)}</>}
              </span>
            );
          }}
        />
      )}
    </>
  );
}

function WrongCard({
  w,
  index,
  normalLabel,
  busy,
  onZoom,
  onAction,
}: {
  w: WrongPhoto;
  index: number;
  normalLabel: string | null;
  busy: boolean;
  onZoom: () => void;
  onAction: (a: WrongPhoto['actions'][number]['action']) => void;
}) {
  return (
    <article className={['wrong', w.resolution && 'fixed'].filter(Boolean).join(' ')}>
      <button
        type="button"
        className="ph ph-zoom"
        aria-label={`${M.wrongAria(index + 1)} · ${LB.zoom(w.photo.file)}`}
        onClick={onZoom}
        data-photo={w.photo.id}
      >
        <PhotoView photo={w.photo} marks={w.marks} />
      </button>
      <div>
        <div className="vs">
          {w.suspectLabel && <Pill tone="warn">{M.suspect}</Pill>}
          <span>{M.truth}</span>
          <Tag small tone={labelTone(normalLabel, w.truth.label)}>
            {w.truth.label}
          </Tag>
          <span aria-hidden="true">→</span>
          <span>{M.model}</span>
          <Tag small tone={labelTone(normalLabel, w.ai.label)}>
            {w.ai.label}
          </Tag>
          {w.confidence > 0 && <span>{M.confidenceTail(w.confidence)}</span>}
        </div>
        <p className="why">{w.reason}</p>
        <div className="acts">
          {w.resolution ? (
            <Pill>{w.resolution}</Pill>
          ) : (
            w.actions
              .filter((a) => a.action === 'relabel')
              .map((a) => (
                <Button key={a.action} size="sm" disabled={busy} onClick={() => onAction(a.action)}>
                  {AB.relabelOnly}
                </Button>
              ))
          )}
        </div>
      </div>
    </article>
  );
}

const detectionLegend = [
  { tone: 'accent', label: D.legendTruth },
  { tone: 'warn', label: D.legendMissed },
  { tone: 'bad', label: D.legendFalse },
] as const;

function DetectionMistakes({
  mistakes,
  oriented = false,
}: Pick<NonNullable<Results['detection']>, 'mistakes'> & { oriented?: boolean }) {
  const [visible, setVisible] = useState({ accent: true, warn: true, bad: true });
  return (
    <div>
      <h2>
        {D.mistakes} <span className="count">{common.photoCount(mistakes.length)}</span>
      </h2>
      {mistakes.length > 0 && (
        <ul className="detection-legend">
          {detectionLegend.map(({ tone, label }) => (
            <li key={tone}>
              <label>
                <input
                  type="checkbox"
                  checked={visible[tone]}
                  onChange={(e) => setVisible({ ...visible, [tone]: e.target.checked })}
                />
                <span className="legend-line" aria-hidden="true" />
                {label}
              </label>
            </li>
          ))}
        </ul>
      )}
      {oriented && mistakes.length > 0 && <p className="small muted">{RM.overlayLegend}</p>}
      <div className="wrongs">
        {mistakes.map(({ photo, marks, missed, false: falseCount }) => (
          <Card key={photo.id} pad>
            <h3>{photo.file}</h3>
            <p className="small muted">{D.mistakeCounts(missed, falseCount)}</p>
            <MistakeNote
              why={
                missed > 0 && falseCount > 0
                  ? MK.detection.both(missed, falseCount)
                  : missed > 0
                    ? MK.detection.missed(missed)
                    : MK.detection.false(falseCount)
              }
              next={missed > 0 ? MK.detection.nextMissed : MK.detection.nextFalse}
            />
            {photo.original ? (
              <PhotoView
                photo={photo}
                marks={marks.filter((m) => visible[m.tone])}
                fullImage
                lazy
              />
            ) : (
              <p>{D.unavailablePhoto}</p>
            )}
          </Card>
        ))}
      </div>
    </div>
  );
}
