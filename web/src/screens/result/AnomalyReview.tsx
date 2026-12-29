import { useResultBasis } from './useResultBasis';
import { ruleLimit } from '../../domain/thresholdText';
import { modelPackage } from '../../messages';
import { StoredEvidenceNotice } from './StoredEvidenceNotice';
import { JudgeError } from './JudgeError';
import { useNamedModel, useResultModel } from './useResultModel';
import { JudgmentNotice, JudgmentPhoto } from './JudgmentPhoto';
import { overview } from '../../messages.operation';
import { permission } from '../../messages.access';
import { usePersonName } from '../TeamSession';
import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import { record as REC } from '../../messages.record';
import { ApiError, useAnomalyChange, useJudgePhoto, type Photo, type Project } from '../../api';
import type { AnomalyPhoto, AnomalyResults } from '../../api/anomaly';
import type { PassEvidence } from '../../api/passEvidence';
import { Button, LinkButton } from '../../components/Button';
import { Card } from '../../components/Card';
import { ConfirmDialog } from '../../components/Dialogs';
import { DropZone } from '../../components/DropZone';
import { pickFiles } from '../../components/files';
import { PageHeading } from '../../components/PageHeading';
import { PhotoLabelRequest, PhotoRequestState, useLabelRequests } from '../access/LabelRequest';
import type { LabelRequestView } from '../../api/labelRequests';
import { PhotoLightbox } from '../../components/PhotoLightbox';
import { HeatmapControls, HeatmapImage } from '../../components/HeatmapOverlay';
import { Tag } from '../../components/Tag';
import { useToast } from '../../components/Toast';
import { VerdictBadge } from '../../components/VerdictBadge';
import { WarningBox } from '../../components/Warning';
import {
  addedPassPhotos,
  automaticPassThreshold,
  formatScore,
  fixedAnomalyThreshold,
  scoredAnomalyCounts,
  judgmentSentence,
  groupAnomalyPhotos,
  missStatement,
  previewAnomalyCounts,
  scoreDigits,
  scoreRelation,
  thresholdRange,
  moveThreshold,
  thresholdFormatter,
  type AnomalyGroup,
  type ThresholdRange,
} from '../../domain/anomaly';
import { heldReason } from '../../domain/heldReason';
import { TASKS } from '../../domain/tasks';
import { formatUnix } from '../../domain/format';
import { evidenceState, folderPassHeld } from '../../domain/passEvidence';
import { anomaly as M, app, common, result as R } from '../../messages';
import { mistake as MK } from '../../messages.review';
import { ConfusionCell } from '../../components/ScoreBlock';
import { MistakeNote } from '../../components/MistakeNote';
import { Fold } from '../../components/Fold';
import { usePageTitle } from '../../usePageTitle';

import { ApplyBar } from './ApplyBar';
import { DecisionStrip, partBound, missedFigure } from './DecisionStrip';
import { decisionVerdict } from '../../domain/resultDecision';
import { PassEvidencePanel } from './PassEvidence';
import { sfResult } from '../../messages.sfResult';

const PHOTO_PAGE = 24;

/** 4. 확인하고 쓰기 — 양품 사진으로 이상 영역 찾기. 분류 결과 화면과 같은 배치: 요약 → 사진 → 기준·판정. */
export function AnomalyReview({
  project,
  facts,
  partial = false,
}: {
  project: Project;
  facts: AnomalyResults;
  /** 저장된 평가의 일부를 읽지 못했다. 수치는 읽은 사진만 센 것이다. */
  partial?: boolean;
}) {
  usePageTitle(app.steps.result, project.name);
  const pinned = useNamedModel();
  const { fmt, digits } = useAnomalyScore(facts);
  // 근거는 지금 목표로 다시 판단한 프로젝트의 값을 쓴다 (같은 모델일 때). 결과의 값은 학습 때 목표의 것이다.
  // 결과의 운영 근거(요청한 모델 + 지금 목표)가 있으면 그것을 쓴다. 이전 서버는 같은 모델일 때 프로젝트의 값.
  const evidence = facts.passEvidenceCurrent
    ? (facts.passEvidence ?? null)
    : project.passEvidence && project.passEvidence.modelId === facts.modelId
      ? project.passEvidence
      : (facts.passEvidence ?? null);
  const held = folderPassHeld(evidence, project.activeModelId);
  const anomalyMissed =
    facts.evaluationFacts === undefined
      ? facts.independent.defects > 0
        ? facts.independent.missedDefects
        : undefined
      : facts.evaluationFacts?.missed;
  const anomalyDefects =
    facts.evaluationFacts === undefined
      ? facts.independent.defects
      : facts.evaluationFacts?.defects;
  const measured = scoredAnomalyCounts(facts.independent, facts.photos);
  const total = measured.defects + measured.good;
  const basis = useResultBasis(
    project,
    total > 0
      ? { split: 'test', total }
      : {
          split: 'val',
          total: facts.calibration.defects + facts.calibration.good,
        },
  );
  return (
    <section className="screen anomaly-review">
      <AnomalySummary
        basis={basis}
        project={project}
        facts={facts}
        threshold={fmt(facts.threshold)}
        partial={partial}
      />
      <DecisionStrip
        project={project}
        verdict={decisionVerdict({
          forbidden: false,
          missed: anomalyMissed,
          held,
          noDefects: anomalyDefects === 0,
        })}
        holdReason={evidence?.reason}
        missed={missedFigure(
          anomalyMissed,
          anomalyDefects,
          '장',
          partBound({
            defects: facts.independentParts.defects,
            misses: facts.independentParts.missedDefects,
            upper95: facts.independentParts.missRateUpper95,
          }) ?? partBound(evidence),
        )}
      />
      {pinned ? null : evidence ? (
        <PassEvidencePanel
          project={project}
          evidence={evidence}
          details={
            <p className="small muted">{M.matrixCaption(fmt(facts.threshold), facts.threshold)}</p>
          }
        />
      ) : (
        <AutoOkNotice project={project} facts={facts} fmt={fmt} />
      )}
      <StoredEvidenceNotice project={project} />
      <Fold summary={M.detailFold}>
        {!evidence && (
          <p className="small muted">{M.matrixCaption(fmt(facts.threshold), facts.threshold)}</p>
        )}
        <div className="s4-grid">
          <AnomalyPhotos projectId={project.id} facts={facts} fmt={fmt} />
          {!pinned && (
            <div className="s4-side">
              <ThresholdCard
                key={`${facts.modelId}:${facts.threshold}`}
                project={project}
                facts={facts}
                digits={digits}
              />
              <AnomalyJudge project={project} fmt={fmt} />
            </div>
          )}
        </div>
      </Fold>
      <ApplyBar
        evaluationFacts={facts.evaluationFacts}
        projectId={project.id}
        task="anomaly"
        missed={
          facts.evaluationFacts === undefined
            ? facts.independent.defects > 0
              ? facts.independent.missedDefects
              : undefined
            : facts.evaluationFacts?.missed
        }
        unit={facts.evaluationFacts ? '장' : undefined}
        held={held}
        unverified={unverified(facts, evidence)}
      />
    </section>
  );
}

/**
 * 불량 검증 없음: 양품만으로 기준을 정해 시험 불량이 0장이거나, 자동 합격 근거가 불량 검증 없음을 말한다.
 * 이때 큰 숫자와 현장 적용은 양품 합격을 성적처럼 보이지 않는다.
 */
function unverified(facts: AnomalyResults, evidence: PassEvidence | null): boolean {
  const state = evidence ? evidenceState(evidence) : null;
  return (
    (facts.independent.defects === 0 && facts.independent.good > 0) ||
    state === 'goodOnly' ||
    state === 'unverified'
  );
}

/* ---------- 요약 ---------- */

function useAnomalyScore(facts: AnomalyResults) {
  const digits = useMemo(
    () =>
      scoreDigits(
        [
          ...facts.photos.map((p) => p.score).filter((s): s is number => s !== null),
          facts.threshold,
        ],
        [facts.threshold, facts.failThreshold],
      ),
    [facts],
  );
  return { digits, fmt: (n: number) => formatScore(n, digits) };
}

export function ReadOnlyAnomaly({ project, facts }: { project: Project; facts: AnomalyResults }) {
  const { fmt } = useAnomalyScore(facts);
  return (
    <AnomalySummary project={project} facts={facts} embedded threshold={fmt(facts.threshold)} />
  );
}

function AnomalySummary({
  basis,
  project,
  facts,
  threshold,
  embedded = false,
  partial = false,
}: {
  basis?: string | null;
  project: Project;
  facts: AnomalyResults;
  threshold: string;
  embedded?: boolean;
  partial?: boolean;
}) {
  const t = scoredAnomalyCounts(facts.independent, facts.photos);
  const caught = t.defects - t.missedDefects;
  const passedGood = t.good - t.flaggedGood;
  const headline =
    t.defects > 0
      ? (partial ? M.headlinePartial : M.headline)(t.defects, caught)
      : t.good > 0
        ? M.headlineUnverified(t.good)
        : M.headlineNoTest;
  const statement = missStatement(facts.independentParts);
  const uncertainty =
    statement.kind === 'none'
      ? M.missNone
      : statement.kind === 'unbounded'
        ? M.missUnbounded(statement.parts)
        : statement.kind === 'caught'
          ? M.missCaught(statement.parts, statement.upper)
          : M.missMissed(statement.parts, statement.missed, statement.upper);
  // 불량 시험이 없으면 양품 합격 수를 큰 숫자로 두지 않는다 (불량을 확인한 성적처럼 읽힌다)
  const bigValue = t.defects > 0 ? `${caught} / ${t.defects}` : '–';
  return (
    <div className="verdict-hero">
      <div>
        {embedded ? (
          <h3>{headline}</h3>
        ) : (
          <>
            {' '}
            <p className="eyebrow">
              {TASKS.anomaly.title} · {project.name} · {M.eyebrowDone}
            </p>
            <PageHeading>{headline}</PageHeading>
            {basis && <p className="small muted">{basis}</p>}
          </>
        )}
        {facts.failThreshold !== undefined && <p className="small muted">{M.assessmentLead}</p>}
        <ul className="facts">
          {t.defects > 0 ? (
            <li className={t.missedDefects > 0 ? 'bad' : partial ? undefined : 'ok'}>
              {t.missedDefects > 0
                ? M.factMissed(t.defects, t.missedDefects, partial)
                : M.factMissedNone(t.defects, partial)}
            </li>
          ) : (
            <li className="bad">
              {facts.independent.defects > 0 ? M.factNoDefectScores : M.factNoDefects}
            </li>
          )}
          {t.good > 0 && (
            <li className={t.flaggedGood > 0 ? 'bad' : partial ? undefined : 'ok'}>
              {t.flaggedGood > 0
                ? M.factFlagged(t.good, t.flaggedGood, partial)
                : M.factFlaggedNone(t.good, partial)}
            </li>
          )}
          {t.processingFailures > 0 && <li>{M.factFailures(t.processingFailures)}</li>}
        </ul>
        <div className="advice">
          <div>
            {t.defects > 0 && <p>{uncertainty}</p>}
            {facts.calibration.warning && (
              <p>
                {facts.calibration.warningCode === 'no_valid_defect_scores' &&
                facts.calibration.defects === 0
                  ? M.noCalibrationDefect
                  : facts.calibration.warning}
              </p>
            )}
            <p>{M.limitation}</p>
            <p className="small muted">{M.retrainNote}</p>
          </div>
        </div>
      </div>
      <div className="score">
        <span className="num">{bigValue}</span>
        <span className="cap">{t.defects > 0 ? M.bigCaption : M.bigCaptionUnverified}</span>
        {t.good + t.defects > 0 && (
          <div className="table-scroll">
            <table className="cm">
              <caption className="small muted">
                {M.matrixCaption(threshold, facts.threshold)}
              </caption>
              <thead>
                <tr>
                  <th scope="col">{M.assessmentCorner}</th>
                  <th scope="col">{M.below}</th>
                  <th scope="col">{M.above}</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <th scope="row">{M.good}</th>
                  <ConfusionCell count={passedGood} hit />
                  <ConfusionCell count={t.flaggedGood} hit={false} />
                </tr>
                <tr>
                  <th scope="row">{M.defect}</th>
                  <ConfusionCell count={t.missedDefects} hit={false} />
                  <ConfusionCell count={caught} hit />
                </tr>
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

/* ---------- 자동 합격 보류·허용 ---------- */

function AutoOkNotice({
  project,
  facts,
  fmt,
}: {
  project: Project;
  facts: AnomalyResults;
  fmt: (n: number) => string;
}) {
  const person = usePersonName();
  const change = useAnomalyChange(project.id);
  const toast = useToast();
  const [confirming, setConfirming] = useState(false);
  const [writtenReason, setWrittenReason] = useState('');
  const trigger = useRef<HTMLButtonElement>(null);
  // 보류 이유와 허용 기록은 지금 기준의 것(프로젝트)을 읽는다. 결과의 값은 학습 때 기준이다.
  const policy = project.anomalyPolicy;
  const reason = (policy ? policy.reason : facts.reason) as AnomalyResults['reason'];
  const override = (policy ? policy.autoOkOverride : facts.autoOkOverride) as
    AnomalyResults['autoOkOverride'] | null;
  if (!reason || !M.reasons[reason]) return null;
  const manage = project.access?.canDesignate ?? true;
  const locked = !manage || change.isPending || project.status === 'training';
  const save = (enabled: boolean) =>
    change.mutate(
      {
        modelId: facts.modelId,
        // 허용은 지금 기준에 대한 결정이다 (결과의 기준은 학습 때 값으로 고정되어 있다)
        override: {
          enabled,
          writtenReason: writtenReason.trim(),
          releaseRevision: project.passEvidence?.releaseRevision ?? policy?.releaseRevision,
          expectedRegionRevision: project.passEvidence?.regionRevision,
          reason,
          threshold:
            typeof project.reviewThreshold === 'number' ? project.reviewThreshold : facts.threshold,
        },
      },
      { onError: (e) => toast(e instanceof ApiError ? e.message : M.saveFailed) },
    );
  return (
    <>
      <WarningBox
        tone="warn"
        title={override ? M.overridden : M.suspended}
        body={override ? M.overriddenBody(M.reasons[reason]) : M.suspendedBody(M.reasons[reason])}
      >
        {override && (
          <p className="small">
            {
              overview.passCriterion[
                override.writtenReason ? 'manager_exception' : 'legacy_allowance'
              ]
            }{' '}
            · {M.recorded(person(override.actor), formatUnix(override.at) ?? '—')}
            {override.writtenReason && ` · ${override.writtenReason}`}
          </p>
        )}
        {!override && manage && (
          <label className="field">
            <span className="flabel">자동 합격 예외 허용 사유</span>
            <textarea
              className="input"
              required
              maxLength={500}
              value={writtenReason}
              onChange={(event) => setWrittenReason(event.target.value)}
            />
          </label>
        )}
        <Button
          size="sm"
          ref={trigger}
          disabled={locked || (!override && !writtenReason.trim())}
          onClick={() => (override ? save(false) : setConfirming(true))}
        >
          {override ? M.disable : M.enable}
        </Button>
      </WarningBox>
      <ConfirmDialog
        open={confirming}
        onOpenChange={(open) => {
          if (!open) {
            setConfirming(false);
            requestAnimationFrame(() => trigger.current?.focus());
          }
        }}
        title={M.confirmTitle}
        body={M.confirmation(
          M.reasons[reason],
          fmt(
            typeof project.reviewThreshold === 'number' ? project.reviewThreshold : facts.threshold,
          ),
        )}
        keepLabel={common.cancel}
        confirmLabel={M.confirm}
        onConfirm={() => !locked && writtenReason.trim() && save(true)}
      />
    </>
  );
}

/* ---------- 사진 ---------- */

function photoOf(p: AnomalyPhoto): Photo | null {
  const preview = p.previewUrl ?? p.originalUrl;
  if (!preview) return null;
  return { id: p.photoId, file: p.name, url: p.thumbnailUrl ?? preview, preview };
}

function PhotoCounts({ photos }: { photos: AnomalyPhoto[] }) {
  const test = photos.reduce((count, photo) => count + Number(photo.split === 'test'), 0);
  return (
    <>
      <span className="count">{common.photoCount(photos.length)}</span>{' '}
      <span className="small muted">{M.splitCounts(test, photos.length - test)}</span>
    </>
  );
}

function AnomalyPhotos({
  projectId,
  facts,
  fmt,
}: {
  projectId: string;
  facts: AnomalyResults;
  fmt: (n: number) => string;
}) {
  const pinned = useNamedModel();
  const { latest } = useLabelRequests(projectId);
  const groups = groupAnomalyPhotos(facts.photos, facts.threshold);
  const flat = groups.flatMap((g) => g.items);
  const openable = flat.filter((p) => photoOf(p) !== null);
  const photos = openable.map((p) => photoOf(p) as Photo);
  const [zoom, setZoom] = useState<number | null>(null);
  const [shown, setShown] = useState(PHOTO_PAGE);
  const [overlay, setOverlay] = useState(true);
  const [opacity, setOpacity] = useState(60);
  const row = zoom === null ? undefined : openable[zoom];
  let index = 0;
  return (
    <div>
      <h2>
        {M.photosTitle} <PhotoCounts photos={flat} />
      </h2>
      <p className="muted section-lead">{flat.length === 0 ? M.noPhotos : M.photosLead}</p>
      {groups.map((g) => (
        <PhotoGroup
          key={g.kind}
          group={g}
          fmt={fmt}
          threshold={facts.threshold}
          startIndex={((index += g.items.length), index - g.items.length)}
          shown={shown}
          requests={latest}
          onZoom={(p) => {
            const i = openable.indexOf(p);
            if (i >= 0) setZoom(i);
          }}
        />
      ))}
      {flat.length > shown && (
        <div className="bin-more">
          <span className="small muted">{M.shown(shown, flat.length)}</span>
          <Button size="sm" onClick={() => setShown(flat.length)}>
            {M.showAll(flat.length)}
          </Button>
        </div>
      )}
      {row && zoom !== null && (
        <PhotoLightbox
          photos={photos}
          index={zoom}
          onIndex={setZoom}
          onClose={() => setZoom(null)}
          caption={() => <PhotoFacts p={row} fmt={fmt} threshold={facts.threshold} inline />}
          controls={() => (
            <>
              {!pinned && (
                <PhotoLabelRequest
                  projectId={projectId}
                  photoId={row.photoId}
                  mistake={groups.some((g) => g.kind !== 'correct' && g.items.includes(row))}
                />
              )}
              {row.heatmapUrl && (
                <HeatmapControls
                  overlay={overlay}
                  opacity={opacity}
                  onOverlay={setOverlay}
                  onOpacity={setOpacity}
                />
              )}
            </>
          )}
          image={(photo) => (
            <HeatmapImage
              src={photo.preview ?? photo.url}
              name={photo.file}
              heatmap={
                overlay && row.heatmapUrl ? `${row.heatmapUrl}?threshold=${facts.threshold}` : null
              }
              outline={
                overlay && row.heatmapUrl?.startsWith('/api/')
                  ? `${row.heatmapUrl}/flagged.png?threshold=${facts.threshold}`
                  : null
              }
              opacity={opacity}
              fill
            />
          )}
        />
      )}
    </div>
  );
}

function PhotoGroup({
  group,
  fmt,
  threshold,
  startIndex,
  shown,
  requests,
  onZoom,
}: {
  group: AnomalyGroup;
  requests: ReadonlyMap<string, LabelRequestView>;
  fmt: (n: number) => string;
  threshold: number;
  startIndex: number;
  shown: number;
  onZoom: (p: AnomalyPhoto) => void;
}) {
  const visible = group.items.slice(0, Math.max(0, shown - startIndex));
  if (visible.length === 0) return null;
  const compact = group.kind === 'correct';
  return (
    <section className={`wrong-group ${group.kind}`} aria-label={M.groupTitle[group.kind]}>
      <div className="wrong-group-head">
        <h3>
          {M.groupTitle[group.kind]} <PhotoCounts photos={group.items} />
        </h3>
        {M.groupBody[group.kind] && <p className="small muted">{M.groupBody[group.kind]}</p>}
        {/* 이유와 다음 할 일은 묶음마다 한 번 (사진마다 되풀이하지 않는다) */}
        {(group.kind === 'missed' || group.kind === 'falseAlarm') && (
          <MistakeNote why={MK.anomaly[group.kind].why} next={MK.anomaly[group.kind].next} />
        )}
      </div>
      <div className={compact ? 'anomaly-grid' : 'wrongs'}>
        {visible.map((p) => {
          const photo = photoOf(p);
          const relation = scoreRelation(p.score, threshold, fmt);
          const thumb = (
            <button
              type="button"
              className="ph ph-zoom"
              aria-label={M.photoAria(p.name)}
              data-photo={p.photoId}
              disabled={!photo}
              onClick={() => onZoom(p)}
            >
              {photo ? (
                <img src={photo.url} alt="" loading="lazy" draggable={false} />
              ) : (
                <span className="ph-missing small muted">{M.originalMissing}</span>
              )}
            </button>
          );
          return compact ? (
            <figure key={p.photoId} className="anomaly-tile">
              {thumb}
              <figcaption className="small">
                <span className="mono name">{p.name}</span>
                <span className="muted">
                  {p.score === null ? M.scoreMissing : fmt(p.score)} ·{' '}
                  {p.split === 'test' ? M.splitTest : M.splitVal}
                  {relation && ` · ${relation}`}
                </span>
              </figcaption>
            </figure>
          ) : (
            <article key={p.photoId} className="wrong">
              {thumb}
              <div>
                <p className="mono name">{p.name}</p>
                <PhotoFacts p={p} fmt={fmt} threshold={threshold} />
                <PhotoRequestState request={requests.get(p.photoId)} />
              </div>
            </article>
          );
        })}
      </div>
    </section>
  );
}

/** 정답 → 판정 · 이상 점수 (기준) · 시험/검증 */
function PhotoFacts({
  p,
  fmt,
  threshold,
  inline = false,
}: {
  p: AnomalyPhoto;
  fmt: (n: number) => string;
  threshold: number;
  inline?: boolean;
}) {
  const verdict =
    p.verdictAtThreshold === 'OK'
      ? M.below
      : p.verdictAtThreshold === 'NG'
        ? M.above
        : M.scoreMissing;
  const parts = (
    <>
      <span>{M.truth}</span>
      <Tag small tone={p.label === 'good' ? 'ok' : 'bad'}>
        {p.label === 'good' ? M.good : M.defect}
      </Tag>
      <span aria-hidden="true">→</span>
      <span>{M.verdictLabel}</span>
      <VerdictBadge
        tone={
          p.verdict === 'REVIEW'
            ? 'recheck'
            : p.verdictAtThreshold === 'OK'
              ? 'ok'
              : p.verdictAtThreshold === 'NG'
                ? 'bad'
                : 'recheck'
        }
      >
        {verdict}
      </VerdictBadge>
    </>
  );
  const relation = scoreRelation(p.score, threshold, fmt);
  const score =
    p.score === null ? (
      M.scoreMissing
    ) : (
      <span title={M.scoreLine(String(p.score), String(threshold))}>
        {M.scoreLine(fmt(p.score), fmt(threshold))}
        {relation && ` · ${relation}`}
      </span>
    );
  const split = p.split === 'test' ? M.splitTest : M.splitVal;
  if (inline)
    return (
      <span className="vs">
        {parts}
        <span>
          · {score} · {split}
        </span>
      </span>
    );
  return (
    <>
      <div className="vs">{parts}</div>
      <p className="why">
        {score} · {split}
      </p>
    </>
  );
}

/* ---------- 판정 기준 ---------- */

function ThresholdCard({
  project,
  facts,
  digits,
}: {
  project: Project;
  facts: AnomalyResults;
  digits: number;
}) {
  const change = useAnomalyChange(project.id);
  const toast = useToast();
  const frozen = fixedAnomalyThreshold(facts);
  const banded = facts.failThreshold !== undefined;
  // 3판의 검증 불량 최솟값은 합격 후보 기준이 아니다. 다른 운영 모델의 기준을 시험 사진에 섞지 않는다.
  const auto = facts.calibration.threshold;
  const current = frozen ? facts.threshold : (project.reviewThreshold ?? facts.threshold);
  const range = useMemo(
    () =>
      thresholdRange(
        facts.photos.flatMap((p) => (p.score === null ? [] : [p.score])),
        current,
        banded ? (facts.failThreshold ?? current) : auto,
      ),
    [facts, banded, current, auto],
  );
  // 화면의 반올림 표시와 구별해 편집 칸에는 서버 기준의 모든 자릿수를 유지한다.
  const initial = String(current);
  const [draft, setDraft] = useState(initial);
  /** 두 번째 확인을 기다리는 기준. threshold가 null이면 자동 값으로 되돌리기 */
  const [asked, setAsked] = useState<{ threshold: number | null } | null>(null);
  useEffect(() => {
    setDraft(initial);
    setAsked(null);
  }, [initial, project.settingsRevision]);
  const value = draft.trim() === '' ? NaN : Number(draft);
  const valid = Number.isFinite(value) && value >= 0 && value <= 1;
  const dirty = valid && value !== current;
  const outsideRange = valid && (value < range.min || value > range.max);
  const manage = project.access?.actions.includes('manage') ?? true;
  const locked = frozen || !manage || change.isPending || project.status === 'training';
  const preview = valid
    ? scoredAnomalyCounts(previewAnomalyCounts(facts.photos, 'test', value), facts.photos)
    : null;
  const fmt = thresholdFormatter(digits, [
    current,
    facts.threshold,
    banded ? facts.failThreshold : auto,
    project.defaultReviewThreshold,
  ]);
  const bound = banded ? facts.failThreshold : auto;
  const rounded = [current, facts.threshold, bound].some((t) => t != null && Number(fmt(t)) !== t);
  const describe = (format: (score: number) => string) => {
    if (!banded)
      return current === auto
        ? M.thresholdAuto(format(current))
        : M.thresholdManual(format(current), format(auto));
    if (format !== String && rounded)
      return modelPackage.anomalyLimits(
        ruleLimit(current, '미만'),
        facts.failThreshold == null ? null : ruleLimit(facts.failThreshold, '이상'),
      );
    return current === facts.failThreshold
      ? M.equalBand(format(current))
      : M.band(format(current), facts.failThreshold == null ? null : format(facts.failThreshold));
  };
  const onStep = (event: KeyboardEvent<HTMLInputElement>) => {
    const slider = event.currentTarget.type === 'range';
    const up = event.key === 'ArrowUp' || (slider && event.key === 'ArrowRight');
    const down = event.key === 'ArrowDown' || (slider && event.key === 'ArrowLeft');
    if (!valid || (!up && !down)) return;
    event.preventDefault();
    const next = moveThreshold(draft, range.step, up ? 1 : -1);
    if (slider && Number(next) < range.min) setDraft(String(range.min));
    else if (slider && Number(next) > range.max) setDraft(String(range.max));
    else setDraft(next);
  };
  const submit = (threshold: number | null) =>
    change.mutate(
      { threshold, expectedRevision: project.settingsRevision },
      {
        onSuccess: () => toast(M.applied),
        onError: (e) => toast(e instanceof ApiError ? e.message : M.saveFailed),
      },
    );
  // 합격이 쉬워지는지는 지금 검사가 쓰는 기준과 견준다. 정한 값이 없으면 자동 값이 지금 기준이다.
  const automatic = automaticPassThreshold(facts);
  const operating = project.reviewThreshold ?? Math.min(current, automatic ?? current);
  /** 되돌리면 쓰이는 값. 서버가 말한 값이 먼저이고, 없으면 이 결과에서 같은 식으로 계산한 값이다. */
  const byDefault = project.defaultReviewThreshold ?? automatic;
  const resetLabel = M.resetAuto(byDefault === null ? null : fmt(byDefault));
  /** 합격이 쉬워지는 값과 자동 값은 한 번 더 확인한 뒤에 저장한다 */
  const request = (threshold: number | null) => {
    if (locked) return;
    if (threshold !== null && threshold <= operating) submit(threshold);
    else setAsked({ threshold });
  };
  return (
    <Card pad className="threshold-card">
      <h2>{M.threshold}</h2>
      <ConfirmDialog
        open={asked !== null}
        onOpenChange={(open) => !open && setAsked(null)}
        title={asked?.threshold === null ? sfResult.looser.resetTitle : sfResult.looser.title}
        body={looserText(facts, operating, asked?.threshold ?? byDefault, digits)}
        keepLabel={common.cancel}
        confirmLabel={asked?.threshold === null ? resetLabel : sfResult.looser.accept}
        onConfirm={() => asked && !locked && submit(asked.threshold)}
      />
      {banded ? (
        <>
          <p>{describe(fmt)}</p>
          <p className="small muted">{frozen ? M.thresholdFrozen : M.previewEdit}</p>
        </>
      ) : (
        <>
          <p className="small muted">{M.thresholdLead}</p>
          <p className="small">{describe(fmt)}</p>
        </>
      )}
      {rounded && (
        <Fold summary={M.thresholdExact}>
          <p>{describe(String)}</p>
          {current !== facts.threshold && (
            <p>{REC.thresholdFrozen(String(facts.threshold), String(current))}</p>
          )}
          <p className="small muted">{M.judgeRounded}</p>
        </Fold>
      )}
      {!manage && !frozen && <p className="small muted">{permission.manage}</p>}
      {current !== facts.threshold && (
        <p className="small" role="note">
          {REC.thresholdFrozen(fmt(facts.threshold), fmt(current))}
        </p>
      )}
      <form
        className="threshold-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (dirty) request(value);
        }}
      >
        {banded && <h3>{M.previewTitle}</h3>}
        <ScoreStrip
          photos={facts.photos}
          range={range}
          threshold={valid && !outsideRange ? value : null}
        />
        <div className="threshold-inputs">
          <input
            type="range"
            aria-label={M.threshold}
            min={range.min}
            max={range.max}
            step="any"
            aria-valuetext={valid && !outsideRange ? draft : undefined}
            onKeyDown={onStep}
            value={valid ? Math.min(range.max, Math.max(range.min, value)) : current}
            onChange={(e) => setDraft(e.target.valueAsNumber.toFixed(digits))}
          />
          <input
            className="input threshold-number"
            type="number"
            inputMode="decimal"
            aria-label={M.thresholdInput}
            min={0}
            max={1}
            step="any"
            onKeyDown={onStep}
            value={draft}
            aria-invalid={!valid}
            onChange={(e) => setDraft(e.target.value)}
          />
        </div>
        <div aria-live="polite" className="threshold-preview">
          {outsideRange && <p className="small muted">{M.outsideRange}</p>}
          {!valid ? (
            <p className="small form-error">{M.outOfRange}</p>
          ) : preview && preview.good + preview.defects > 0 ? (
            <>
              <p>
                {preview.defects > 0
                  ? M.aboveCount(M.defect, preview.defects, preview.defects - preview.missedDefects)
                  : M.noTestDefects}
              </p>
              <p>
                {preview.good > 0
                  ? M.aboveCount(M.good, preview.good, preview.flaggedGood)
                  : M.noTestGood}
              </p>
            </>
          ) : (
            <p className="small muted">{M.previewNoTest}</p>
          )}
          {preview && preview.missedDefects > 0 && (
            <p className="form-error">{M.previewRisk(preview.missedDefects)}</p>
          )}
          {preview && preview.processingFailures > 0 && (
            <p className="small muted">{M.factFailures(preview.processingFailures)}</p>
          )}
        </div>
        <div className="threshold-acts">
          {frozen ? (
            <Button type="button" disabled={draft === initial} onClick={() => setDraft(initial)}>
              {M.previewReset}
            </Button>
          ) : (
            <>
              <Button type="submit" disabled={locked || !dirty} aria-busy={change.isPending}>
                {change.isPending ? M.applying : M.apply}
              </Button>
              {(banded || current !== auto) && (
                <LinkButton disabled={locked} onClick={() => request(null)}>
                  {resetLabel}
                </LinkButton>
              )}
            </>
          )}
        </div>
      </form>
    </Card>
  );
}

/** 확인 창의 내용: 기준이 어떻게 바뀌고, 저장된 사진 중 합격 후보가 몇 장 늘어나는지 */
function looserText(facts: AnomalyResults, from: number, to: number | null, digits: number) {
  const L = sfResult.looser;
  if (to === null) return L.unknown;
  const fmt = thresholdFormatter(digits, [from, to]);
  const added = addedPassPhotos(facts.photos, from, to);
  return [
    L.change(fmt(from), fmt(to)),
    added.photos ? L.more(added.photos, added.total) : L.none(added.total),
    added.defects ? L.defects(added.defects) : '',
    to > from ? L.risk : '',
  ]
    .filter(Boolean)
    .join(' ');
}

/** 사진별 점수를 한 줄에 점으로: 위는 양품, 아래는 불량. 세로선이 지금 기준이다. */
function ScoreStrip({
  photos,
  range,
  threshold,
}: {
  photos: readonly AnomalyPhoto[];
  range: ThresholdRange;
  threshold: number | null;
}) {
  const W = 300;
  const x = (s: number) =>
    8 +
    ((Math.min(range.max, Math.max(range.min, s)) - range.min) / (range.max - range.min || 1)) *
      (W - 16);
  const lane = { good: 14, defect: 38 } as const;
  return (
    <figure className="score-strip">
      <div className="strip-lanes" aria-hidden="true">
        <span>{M.stripGood}</span>
        <span>{M.stripDefect}</span>
      </div>
      <svg viewBox={`0 0 ${W} 52`} preserveAspectRatio="none" aria-hidden="true">
        <line x1="0" x2={W} y1={lane.good} y2={lane.good} className="strip-axis" />
        <line x1="0" x2={W} y1={lane.defect} y2={lane.defect} className="strip-axis" />
        {photos.map((p) =>
          p.score === null ? null : (
            <circle
              key={p.photoId}
              cx={x(p.score)}
              cy={lane[p.label]}
              r={4}
              vectorEffect="non-scaling-stroke"
              className={`strip-dot ${p.label} ${p.split}`}
            />
          ),
        )}
        {threshold !== null && (
          <line
            x1={x(threshold)}
            x2={x(threshold)}
            y1={2}
            y2={50}
            className="strip-threshold"
            vectorEffect="non-scaling-stroke"
          />
        )}
      </svg>
      <figcaption className="small muted">
        {M.stripLegend}
        <br />
        {M.stripRange(range.min, range.max)}
      </figcaption>
    </figure>
  );
}

/* ---------- 단일 사진 판정 ---------- */

function AnomalyJudge({ project, fmt }: { project: Project; fmt: (n: number) => string }) {
  const person = usePersonName();
  const judge = useJudgePhoto(project.id, useResultModel(project).choice);
  const [overlay, setOverlay] = useState(true);
  const [opacity, setOpacity] = useState(60);
  const url = judge.data?.photo.url;
  useEffect(() => {
    if (url?.startsWith('blob:')) return () => URL.revokeObjectURL(url);
  }, [url]);
  const box = useRef<HTMLDivElement>(null);
  const prediction = judge.data?.anomaly;
  useEffect(() => {
    if (prediction) box.current?.scrollIntoView({ block: 'start', behavior: 'instant' });
  }, [prediction]);
  const controls = prediction?.heatmapUrl && (
    <HeatmapControls
      overlay={overlay}
      opacity={opacity}
      onOverlay={setOverlay}
      onOpacity={setOpacity}
    />
  );
  const send = (files: File[]) => {
    if (files[0] && !judge.isPending) judge.mutate({ file: files[0] });
  };
  return (
    <Card pad className="tester">
      <h2>{R.tester}</h2>
      <DropZone id="testdrop" onFiles={send}>
        <p>
          <b>{R.testerDrop}</b>
        </p>
        <p className="muted small">{R.testerNote}</p>
        <Button
          size="sm"
          disabled={judge.isPending}
          onClick={() => void pickFiles({ directory: false, multiple: false }).then(send)}
        >
          {R.testerPick}
        </Button>
      </DropZone>
      <div id="testres" aria-live="polite" ref={box}>
        {judge.isPending && <p className="muted">{R.judging}</p>}
        <JudgeError projectId={project.id} judge={judge} />
        {!judge.isPending && judge.data && prediction && url && (
          <div className={`anomaly-judgment tone-${judge.data.tone}`}>
            <div className="judgment-head">
              <VerdictBadge
                tone={judge.data.tone}
                trial={judge.data.trial ?? !project.activeModelId}
              >
                {judge.data.verdict}
              </VerdictBadge>
              <span className="small muted">
                {M.regions(prediction.regions.length)}
                {judge.data.seconds !== null &&
                  ` · ${R.seconds(judge.data.seconds, judge.data.roundTrip)}`}
              </span>
            </div>
            <p>{judgmentSentence(prediction, fmt)}</p>
            {prediction.verdict === 'REVIEW' &&
              prediction.score !== null &&
              prediction.threshold !== null &&
              prediction.score < (prediction.passThreshold ?? prediction.threshold) &&
              heldReason(prediction.reason) && (
                <p className="small muted">{heldReason(prediction.reason)}</p>
              )}
            {prediction.autoOkOverride && (
              <p className="small muted">
                {
                  overview.passCriterion[
                    prediction.autoOkOverride.writtenReason
                      ? 'manager_exception'
                      : 'legacy_allowance'
                  ]
                }{' '}
                ·{' '}
                {M.recorded(
                  person(prediction.autoOkOverride.actor),
                  formatUnix(prediction.autoOkOverride.at) ?? '—',
                )}
              </p>
            )}
            <JudgmentNotice judged={judge.data} project={project} />
            <p className="small muted judged-name">{judge.data.photo.file}</p>
            <JudgmentPhoto
              key={url}
              judged={judge.data}
              trial={judge.data.trial ?? !project.activeModelId}
              image={
                <HeatmapImage
                  src={url}
                  name={judge.data.photo.file}
                  heatmap={overlay ? prediction.heatmapUrl : null}
                  opacity={opacity}
                  prediction={prediction}
                />
              }
              controls={controls}
            />
            {controls}
          </div>
        )}
      </div>
    </Card>
  );
}
