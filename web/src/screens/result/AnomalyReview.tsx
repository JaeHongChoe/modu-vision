import { usePersonName } from '../TeamSession';
import { useEffect, useMemo, useRef, useState } from 'react';
import { record as REC } from '../../messages.record';
import { ApiError, useAnomalyChange, useJudgePhoto, type Photo, type Project } from '../../api';
import type { AnomalyPhoto, AnomalyPrediction, AnomalyResults } from '../../api/anomaly';
import { Button, LinkButton } from '../../components/Button';
import { Card } from '../../components/Card';
import { ConfirmDialog } from '../../components/Dialogs';
import { DropZone } from '../../components/DropZone';
import { pickFiles } from '../../components/files';
import { PageHeading } from '../../components/PageHeading';
import { PhotoLightbox } from '../../components/PhotoLightbox';
import { Tag } from '../../components/Tag';
import { useToast } from '../../components/Toast';
import { VerdictBadge } from '../../components/VerdictBadge';
import { WarningBox } from '../../components/Warning';
import {
  formatScore,
  groupAnomalyPhotos,
  missStatement,
  previewAnomalyCounts,
  scoreDigits,
  thresholdRange,
  type AnomalyGroup,
  type ThresholdRange,
} from '../../domain/anomaly';
import { TASKS } from '../../domain/tasks';
import { formatUnix } from '../../domain/format';
import { evidenceState } from '../../domain/passEvidence';
import { anomaly as M, app, common, result as R } from '../../messages';
import { mistake as MK, shape as SH } from '../../messages.review';
import { MistakeNote } from '../../components/MistakeNote';
import { usePageTitle } from '../../usePageTitle';

import { ApplyBar } from './ApplyBar';
import { PassEvidencePanel } from './PassEvidence';

const PHOTO_PAGE = 24;

/** 4. 확인하고 쓰기 — 양품 사진으로 이상 영역 찾기. 분류 결과 화면과 같은 배치: 요약 → 사진 → 기준·판정. */
export function AnomalyReview({ project, facts }: { project: Project; facts: AnomalyResults }) {
  usePageTitle(app.steps.result, project.name);
  const digits = useMemo(
    () =>
      scoreDigits([
        ...facts.photos.map((p) => p.score).filter((s): s is number => s !== null),
        facts.threshold,
      ]),
    [facts],
  );
  const fmt = (n: number) => formatScore(n, digits);
  // 근거는 지금 목표로 다시 판단한 프로젝트의 값을 쓴다 (같은 모델일 때). 결과의 값은 학습 때 목표의 것이다.
  // 결과의 운영 근거(요청한 모델 + 지금 목표)가 있으면 그것을 쓴다. 이전 서버는 같은 모델일 때 프로젝트의 값.
  const evidence = facts.passEvidenceCurrent
    ? (facts.passEvidence ?? null)
    : project.passEvidence && project.passEvidence.modelId === facts.modelId
      ? project.passEvidence
      : (facts.passEvidence ?? null);
  return (
    <section className="screen anomaly-review">
      <AnomalySummary project={project} facts={facts} fmt={fmt} />
      {evidence ? (
        <PassEvidencePanel project={project} evidence={evidence} />
      ) : (
        <AutoOkNotice project={project} facts={facts} fmt={fmt} />
      )}
      <div className="s4-grid">
        <AnomalyPhotos facts={facts} fmt={fmt} />
        <div className="s4-side">
          <ThresholdCard
            key={`${facts.modelId}:${facts.threshold}`}
            project={project}
            facts={facts}
            digits={digits}
          />
          <AnomalyJudge projectId={project.id} fmt={fmt} />
        </div>
      </div>
      <ApplyBar
        projectId={project.id}
        task="anomaly"
        missed={facts.independent.defects > 0 ? facts.independent.missedDefects : undefined}
        held={!!evidence && evidenceState(evidence) === 'held'}
        quiet={
          !!evidence &&
          (evidenceState(evidence) === 'held' || evidenceState(evidence) === 'goodOnly')
        }
      />
    </section>
  );
}

/* ---------- 요약 ---------- */

function AnomalySummary({
  project,
  facts,
  fmt,
}: {
  project: Project;
  facts: AnomalyResults;
  fmt: (n: number) => string;
}) {
  const t = facts.independent;
  const caught = t.defects - t.missedDefects;
  const passedGood = t.good - t.flaggedGood;
  const headline =
    t.defects > 0
      ? M.headline(t.defects, caught)
      : t.good > 0
        ? M.headlineNoDefects(t.good)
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
  const bigValue =
    t.defects > 0 ? `${caught} / ${t.defects}` : t.good > 0 ? `${passedGood} / ${t.good}` : '–';
  return (
    <div className="verdict-hero">
      <div>
        <p className="eyebrow">
          {TASKS.anomaly.title} · {project.name} · {M.eyebrowDone}
        </p>
        <PageHeading>{headline}</PageHeading>
        <ul className="facts">
          {t.defects > 0 ? (
            <li className={t.missedDefects > 0 ? 'bad' : 'ok'}>
              {t.missedDefects > 0
                ? M.factMissed(t.defects, t.missedDefects)
                : M.factMissedNone(t.defects)}
            </li>
          ) : (
            <li className="bad">{M.factNoDefects}</li>
          )}
          {t.good > 0 && (
            <li className={t.flaggedGood > 0 ? 'bad' : 'ok'}>
              {t.flaggedGood > 0 ? M.factFlagged(t.good, t.flaggedGood) : M.factFlaggedNone(t.good)}
            </li>
          )}
          {t.processingFailures > 0 && <li>{M.factFailures(t.processingFailures)}</li>}
        </ul>
        <div className="advice">
          <div>
            <p>{uncertainty}</p>
            {facts.calibration.warning && <p>{facts.calibration.warning}</p>}
            <p>{M.limitation}</p>
            <p className="small muted">{M.retrainNote}</p>
          </div>
        </div>
      </div>
      <div className="score">
        <span className="num">{bigValue}</span>
        <span className="cap">{t.defects > 0 ? M.bigCaption : M.bigCaptionGood}</span>
        {t.good + t.defects > 0 && (
          <div className="table-scroll">
            <table className="cm">
              <caption className="small muted">{M.matrixCaption(fmt(facts.threshold))}</caption>
              <thead>
                <tr>
                  <th scope="col">{M.matrixCorner}</th>
                  <th scope="col">{M.matrixPass}</th>
                  <th scope="col">{M.matrixFail}</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <th scope="row">{M.good}</th>
                  <td className="hit">
                    {passedGood}
                    <small className="cm-tag">{SH.confusionHit}</small>
                  </td>
                  <td className={t.flaggedGood ? 'miss' : ''}>
                    {t.flaggedGood}
                    {t.flaggedGood > 0 && <small className="cm-tag">{SH.confusionMiss}</small>}
                  </td>
                </tr>
                <tr>
                  <th scope="row">{M.defect}</th>
                  <td className={t.missedDefects ? 'miss' : ''}>
                    {t.missedDefects}
                    {t.missedDefects > 0 && <small className="cm-tag">{SH.confusionMiss}</small>}
                  </td>
                  <td className="hit">
                    {caught}
                    <small className="cm-tag">{SH.confusionHit}</small>
                  </td>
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
  const trigger = useRef<HTMLButtonElement>(null);
  // 보류 이유와 허용 기록은 지금 기준의 것(프로젝트)을 읽는다. 결과의 값은 학습 때 기준이다.
  const policy = project.anomalyPolicy;
  const reason = (policy ? policy.reason : facts.reason) as AnomalyResults['reason'];
  const override = (policy ? policy.autoOkOverride : facts.autoOkOverride) as
    AnomalyResults['autoOkOverride'] | null;
  if (!reason || !M.reasons[reason]) return null;
  const locked = change.isPending || project.status === 'training';
  const save = (enabled: boolean) =>
    change.mutate(
      {
        modelId: facts.modelId,
        // 허용은 지금 기준에 대한 결정이다 (결과의 기준은 학습 때 값으로 고정되어 있다)
        override: {
          enabled,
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
            {M.recorded(person(override.actor), formatUnix(override.at) ?? '—')}
          </p>
        )}
        <Button
          size="sm"
          ref={trigger}
          disabled={locked}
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
        onConfirm={() => !locked && save(true)}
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

function AnomalyPhotos({ facts, fmt }: { facts: AnomalyResults; fmt: (n: number) => string }) {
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
        {M.photosTitle} <span className="count">{common.photoCount(flat.length)}</span>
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
          controls={() =>
            row.heatmapUrl ? (
              <HeatmapControls
                overlay={overlay}
                opacity={opacity}
                onOverlay={setOverlay}
                onOpacity={setOpacity}
              />
            ) : null
          }
          image={(photo) => (
            <HeatmapImage
              src={photo.preview ?? photo.url}
              name={photo.file}
              heatmap={
                overlay && row.heatmapUrl ? `${row.heatmapUrl}?threshold=${facts.threshold}` : null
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
  onZoom,
}: {
  group: AnomalyGroup;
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
          {M.groupTitle[group.kind]}{' '}
          <span className="count">{common.photoCount(group.items.length)}</span>
        </h3>
        {M.groupBody[group.kind] && <p className="small muted">{M.groupBody[group.kind]}</p>}
      </div>
      <div className={compact ? 'anomaly-grid' : 'wrongs'}>
        {visible.map((p) => {
          const photo = photoOf(p);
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
                </span>
              </figcaption>
            </figure>
          ) : (
            <article key={p.photoId} className="wrong">
              {thumb}
              <div>
                <p className="mono name">{p.name}</p>
                <PhotoFacts p={p} fmt={fmt} threshold={threshold} />
                {group.kind !== 'correct' && (
                  <MistakeNote
                    why={MK.anomaly[group.kind].why}
                    next={MK.anomaly[group.kind].next}
                  />
                )}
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
  const verdict = M.verdict[p.verdictAtThreshold];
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
          p.verdictAtThreshold === 'OK' ? 'ok' : p.verdictAtThreshold === 'NG' ? 'bad' : 'recheck'
        }
      >
        {verdict}
      </VerdictBadge>
    </>
  );
  const score = p.score === null ? M.scoreMissing : M.scoreLine(fmt(p.score), fmt(threshold));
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

function HeatmapControls({
  overlay,
  opacity,
  onOverlay,
  onOpacity,
}: {
  overlay: boolean;
  opacity: number;
  onOverlay: (v: boolean) => void;
  onOpacity: (v: number) => void;
}) {
  return (
    <div className="heatmap-controls">
      <label className="check">
        <input type="checkbox" checked={overlay} onChange={(e) => onOverlay(e.target.checked)} />
        {M.heatmap}
      </label>
      <label className="range-field">
        {M.opacity}
        <input
          type="range"
          min={10}
          max={100}
          step={5}
          value={opacity}
          disabled={!overlay}
          onChange={(e) => onOpacity(e.target.valueAsNumber)}
        />
        <span className="small muted">{opacity}%</span>
      </label>
      <span className="small muted">{M.heatmapHint}</span>
    </div>
  );
}

/** 원본(또는 크게 보기용) 사진 위에 같은 크기의 이상 영역 PNG를 겹친다. 사진 비율을 지켜 두 장이 어긋나지 않는다. */
function HeatmapImage({
  src,
  name,
  heatmap,
  opacity,
  prediction,
  fill = false,
}: {
  src: string;
  name: string;
  heatmap: string | null;
  opacity: number;
  prediction?: AnomalyPrediction;
  fill?: boolean;
}) {
  const [ratio, setRatio] = useState<number | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const { width, height, regions } = prediction ?? {};
  const r = ratio ?? (width && height ? width / height : 1);
  return (
    <div
      className={fill ? 'heat-frame fill' : 'heat-frame'}
      style={{ ['--ratio' as string]: String(r) }}
    >
      <div className="heat-image">
        <img
          src={src}
          alt={name}
          draggable={false}
          onLoad={(e) => setRatio(e.currentTarget.naturalWidth / e.currentTarget.naturalHeight)}
        />
        {heatmap && failed !== heatmap && (
          <img
            className="heat-overlay"
            src={heatmap}
            alt={M.heatmap}
            style={{ opacity: opacity / 100 }}
            onError={() => setFailed(heatmap)}
          />
        )}
        {heatmap && width && height && regions && (
          <svg
            className="heat-overlay"
            viewBox={`0 0 ${width} ${height}`}
            preserveAspectRatio="none"
            aria-hidden="true"
          >
            {regions.map(({ x, y, w, h }, i) => (
              <rect
                key={i}
                x={x}
                y={y}
                width={w}
                height={h}
                fill="none"
                stroke="#fff"
                strokeWidth="1.5"
                vectorEffect="non-scaling-stroke"
              />
            ))}
          </svg>
        )}
        {heatmap && failed === heatmap && (
          <span className="heatmap-error small" role="status">
            {M.heatmapFailed}
          </span>
        )}
      </div>
    </div>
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
  const auto = facts.calibration.threshold;
  // 결과의 기준은 학습 때 값이다. 고치는 칸과 "현재 기준"은 프로젝트의 지금 기준(없으면 자동 값)을 읽는다.
  const current =
    project.reviewThreshold !== undefined ? (project.reviewThreshold ?? auto) : facts.threshold;
  const scores = facts.photos.map((p) => p.score).filter((s): s is number => s !== null);
  const range = useMemo(
    () => thresholdRange(scores, current, auto),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [facts],
  );
  const [draft, setDraft] = useState(current.toFixed(digits));
  // 저장한 뒤 서버가 준 지금 기준으로 칸을 맞춘다 (카드를 다시 만들지 않아 저장 알림이 남는다)
  useEffect(() => {
    setDraft(current.toFixed(digits));
  }, [current, digits]);
  const value = draft.trim() === '' ? NaN : Number(draft);
  const valid = Number.isFinite(value) && value >= 0 && value <= 1;
  const dirty = valid && Math.abs(value - current) > 1e-9;
  const locked = change.isPending || project.status === 'training';
  const preview = valid ? previewAnomalyCounts(facts.photos, 'test', value) : null;
  const fmt = (n: number) => formatScore(n, digits);
  const submit = (threshold: number | null) =>
    change.mutate(
      { threshold },
      {
        onSuccess: () => toast(M.applied),
        onError: (e) => toast(e instanceof ApiError ? e.message : M.saveFailed),
      },
    );
  return (
    <Card pad className="threshold-card">
      <h2>{M.threshold}</h2>
      <p className="small muted">{M.thresholdLead}</p>
      <p className="small">
        {Math.abs(current - auto) < 1e-9
          ? M.thresholdAuto(fmt(current))
          : M.thresholdManual(fmt(current), fmt(auto))}
      </p>
      {Math.abs(current - facts.threshold) > 1e-9 && (
        <p className="small" role="note">
          {REC.thresholdFrozen(fmt(facts.threshold), fmt(current))}
        </p>
      )}
      <form
        className="threshold-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (dirty && !locked) submit(value);
        }}
      >
        <ScoreStrip photos={facts.photos} range={range} threshold={valid ? value : null} />
        <div className="threshold-inputs">
          <input
            type="range"
            aria-label={M.threshold}
            min={range.min}
            max={range.max}
            step={range.step}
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
            step={range.step}
            value={draft}
            aria-invalid={!valid}
            onChange={(e) => setDraft(e.target.value)}
          />
        </div>
        <div aria-live="polite" className="threshold-preview">
          {!valid ? (
            <p className="small form-error">{M.outOfRange}</p>
          ) : preview && preview.good + preview.defects > 0 ? (
            <p>
              {M.preview(
                preview.defects,
                preview.defects - preview.missedDefects,
                preview.good,
                preview.flaggedGood,
              ).map((part, i) =>
                part.strong ? <b key={i}>{part.text}</b> : <span key={i}>{part.text}</span>,
              )}
            </p>
          ) : (
            <p className="small muted">{M.previewNoTest}</p>
          )}
        </div>
        <div className="threshold-acts">
          <Button type="submit" disabled={locked || !dirty} aria-busy={change.isPending}>
            {change.isPending ? M.applying : M.apply}
          </Button>
          {Math.abs(current - auto) > 1e-9 && (
            <LinkButton disabled={locked} onClick={() => submit(null)}>
              {M.resetAuto}
            </LinkButton>
          )}
        </div>
      </form>
    </Card>
  );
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
      <figcaption className="small muted">{M.stripLegend}</figcaption>
    </figure>
  );
}

/* ---------- 단일 사진 판정 ---------- */

function AnomalyJudge({ projectId, fmt }: { projectId: string; fmt: (n: number) => string }) {
  const person = usePersonName();
  const judge = useJudgePhoto(projectId);
  const [overlay, setOverlay] = useState(true);
  const [opacity, setOpacity] = useState(60);
  const url = judge.data?.photo.url;
  useEffect(() => {
    if (url?.startsWith('blob:')) return () => URL.revokeObjectURL(url);
  }, [url]);
  const prediction = judge.data?.anomaly;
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
      <div id="testres" aria-live="polite">
        {judge.isPending && <p className="muted">{R.judging}</p>}
        {judge.isError && (
          <p role="alert" className="form-error">
            {judge.error instanceof ApiError ? judge.error.message : R.judgeFailed}
          </p>
        )}
        {!judge.isPending && judge.data && prediction && url && (
          <div className={`anomaly-judgment tone-${judge.data.tone}`}>
            <div className="judgment-head">
              <VerdictBadge tone={judge.data.tone}>{judge.data.verdict}</VerdictBadge>
              <span className="small muted">
                {M.regions(prediction.regions.length)}
                {judge.data.seconds !== null &&
                  judge.data.seconds >= 0.1 &&
                  ` · ${R.seconds(judge.data.seconds)}`}
              </span>
            </div>
            <p>{judgmentSentence(prediction, fmt)}</p>
            {prediction.reason && prediction.reason !== 'model_evidence_unavailable' && (
              <p className="small muted">{M.reasons[prediction.reason]}</p>
            )}
            {prediction.autoOkOverride && (
              <p className="small muted">
                {M.recorded(
                  person(prediction.autoOkOverride.actor),
                  formatUnix(prediction.autoOkOverride.at) ?? '—',
                )}
              </p>
            )}
            <HeatmapImage
              src={url}
              name={judge.data.photo.file}
              heatmap={overlay ? prediction.heatmapUrl : null}
              opacity={opacity}
              prediction={prediction}
            />
            {prediction.heatmapUrl && (
              <HeatmapControls
                overlay={overlay}
                opacity={opacity}
                onOverlay={setOverlay}
                onOpacity={setOpacity}
              />
            )}
          </div>
        )}
      </div>
    </Card>
  );
}

function judgmentSentence(p: AnomalyPrediction, fmt: (n: number) => string): string {
  if (p.processingError || p.score === null) return M.processingFailed;
  if (p.threshold === null) return M.judgeNoThreshold;
  const score = fmt(p.score);
  const t = fmt(p.threshold);
  if (p.verdict === 'NG') return M.judgeNg(score, t);
  if (p.verdict === 'REVIEW') return M.judgeReview(score, t);
  return M.judgeOk(score, t);
}
