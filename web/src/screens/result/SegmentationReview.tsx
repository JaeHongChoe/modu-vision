import { denseReading } from '../../domain/denseReading';
import { DenseReadingView } from './DenseReading';
import { weak as W } from '../../messages.weak';
import { useEffect, useMemo, useState } from 'react';
import {
  ApiError,
  useDataset,
  useJudgePhoto,
  useReviewThreshold,
  type JudgeResult,
  type Photo,
  type Project,
} from '../../api';
import type {
  SegmentationPhoto,
  SegmentationRegion,
  SegmentationResults,
} from '../../api/segmentation';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { DropZone } from '../../components/DropZone';
import { pickFiles } from '../../components/files';
import { MaskCompare, type CompareShow } from '../../components/MaskCompare';
import { PageHeading } from '../../components/PageHeading';
import { PhotoLightbox } from '../../components/PhotoLightbox';
import { record as R } from '../../messages.record';
import { useToast } from '../../components/Toast';
import { VerdictBadge } from '../../components/VerdictBadge';
import { WarningBox } from '../../components/Warning';
import {
  groupSegmentationPhotos,
  independentCounts,
  percent,
  reassess,
  reviewFloor,
  suspensionOf,
  type SegmentationGroup,
} from '../../domain/segmentation';
import { TASKS } from '../../domain/tasks';
import { app, common, segResult as M, verdictWord } from '../../messages';
import { mistake as MK, shape as SH } from '../../messages.review';
import { MistakeNote } from '../../components/MistakeNote';
import { usePageTitle } from '../../usePageTitle';
import { PassEvidencePanel } from './PassEvidence';
import type { Results } from '../../api/types';
import { ApplyBar } from './ApplyBar';

const PHOTO_PAGE = 24;

const tone = { OK: 'ok', NG: 'bad', REVIEW: 'recheck' } as const;

/** 4. 확인하고 쓰기 — 영역 분할. 요약 → 자동 합격 보류 → 사진(놓친 불량 먼저) → 기준·새 사진 판정 */
export function SegmentationReview({
  project,
  facts,
  evidence,
}: {
  evidence?: Results['passEvidence'];
  project: Project;
  facts: SegmentationResults;
}) {
  usePageTitle(app.steps.result, project.name);
  const dataset = useDataset(project.id);
  const classes = useMemo(
    () =>
      dataset.data?.kind === 'segmentation' ? dataset.data.classes : Object.keys(facts.perClass),
    [dataset.data, facts.perClass],
  );
  const maskClasses = (id: string): string[] =>
    dataset.data?.kind === 'segmentation' ? (dataset.data.masks[id]?.classes ?? []) : [];
  const sizeOf = (id: string) => {
    const m = dataset.data?.kind === 'segmentation' ? dataset.data.masks[id] : undefined;
    return m ? { width: m.width, height: m.height } : undefined;
  };
  return (
    <section className="screen anomaly-review segmentation-review">
      <Summary
        project={project}
        facts={facts}
        showLegacyBound={!evidence}
        holdReason={(evidence ?? project.passEvidence)?.reason}
      />
      {evidence ? (
        <PassEvidencePanel project={project} evidence={evidence} />
      ) : (
        <PassNotice facts={facts} />
      )}
      {facts.stale && <WarningBox tone="info" title={M.eyebrowDone} body={M.staleNote} />}
      <div className="s4-grid">
        <div className="stack">
          <ClassTable facts={facts} />
          <Photos facts={facts} classes={classes} maskClasses={maskClasses} sizeOf={sizeOf} />
        </div>
        <div className="s4-side">
          <PolicyCard key={`${facts.modelId}:${facts.threshold}`} project={project} facts={facts} />
          <Judge projectId={project.id} classes={classes} />
        </div>
      </div>
      <ApplyBar
        projectId={project.id}
        task="segmentation"
        missed={
          facts.validationRecall?.object
            ? facts.validationRecall.object.total - facts.validationRecall.object.hit
            : independentCounts(facts.photos).missedDefects
        }
      />
    </section>
  );
}

/* ---------- 요약 ---------- */

function Summary({
  project,
  facts,
  showLegacyBound,
  holdReason,
}: {
  project: Project;
  facts: SegmentationResults;
  showLegacyBound: boolean;
  /** 자동 합격 근거의 보류 사유. insufficient_localization이면 서버가 위치 부족을 판단했다 */
  holdReason?: string | null;
}) {
  const t = independentCounts(facts.photos);
  const caught = t.defects - t.missedDefects;
  // 새 기본 학습은 시험 사진을 따로 두지 않는다. 서버의 자동 합격 판정과 같이 검증 불량 사진의 영역 수로 센다.
  const validationDefects = facts.photos.filter((p) => p.split === 'val' && p.defective);
  const validation: Record<string, { found: number; missed: number; false: number }> = {};
  for (const photo of facts.photos.filter((p) => p.split === 'val'))
    for (const [cls, c] of Object.entries(photo.perClass)) {
      const sum = (validation[cls] ??= { found: 0, missed: 0, false: 0 });
      sum.found += c.found;
      sum.missed += c.missed;
      sum.false += c.false;
    }
  const localized = validationDefects.filter((p) =>
    Object.values(p.perClass).some((c) => c.found > 0),
  ).length;
  // 영역을 거의 찾지 못했으면 사진 단위의 검출 수 대신 그 사실을 제목으로 말한다 (0 위에 중립 제목을 두지 않는다).
  // 숫자는 서버의 검증 재현율이고, 이전 서버만 검증 행에서 센다.
  const w = denseReading({
    validationRecall: facts.validationRecall,
    pretrainedWeights: facts.pretrainedWeights,
    ...(holdReason !== undefined
      ? { insufficientLocalization: holdReason === 'insufficient_localization' }
      : {}),
    perClass: validationDefects.length > 0 ? validation : facts.perClass,
    legacyPhoto:
      validationDefects.length > 0 ? { hit: localized, total: validationDefects.length } : null,
  });
  const scratchHeadline =
    w?.weak && w.pretrained && w.pretrained !== 'used' ? W.headline.pretrained[w.pretrained] : null;
  const headline =
    w?.recall === 'zero' && w.object
      ? W.headline.zero(w.object.total, W.unit.segmentation)
      : w?.recall === 'low' && w.object
        ? W.headline.low(w.object.total, w.object.hit, W.unit.segmentation)
        : scratchHeadline
          ? scratchHeadline
          : t.defects > 0
            ? M.headline(t.defects, caught)
            : t.good > 0
              ? M.headlineNoDefects(t.good)
              : w?.photo && w.photo.total > 0
                ? M.headlineValidation(w.photo.total, w.photo.hit)
                : validationDefects.length > 0
                  ? M.headlineValidation(validationDefects.length, localized)
                  : M.headlineNoTest;
  const e = facts.passEvidence;
  const bigValue =
    t.defects > 0
      ? `${caught} / ${t.defects}`
      : t.good > 0
        ? `${t.passedGood} / ${t.good}`
        : w?.photo && w.photo.total > 0
          ? `${w.photo.hit} / ${w.photo.total}`
          : validationDefects.length
            ? `${localized} / ${validationDefects.length}`
            : '–';
  const details = (
    <>
      <ul className="facts">
        {validationDefects.length > 0 && (
          <li className={localized < validationDefects.length ? 'bad' : 'ok'}>
            {M.factValidation(validationDefects.length, localized)}
          </li>
        )}
        {t.defects > 0 && (
          <li className={t.missedDefects > 0 ? 'bad' : 'ok'}>
            {t.missedDefects > 0
              ? M.factMissed(t.defects, t.missedDefects)
              : M.factMissedNone(t.defects)}
          </li>
        )}
        {t.heldDefects > 0 && <li>{M.factHeld(t.heldDefects)}</li>}
        {t.good > 0 && (
          <li className={t.flaggedGood > 0 ? 'bad' : 'ok'}>
            {t.flaggedGood > 0 ? M.factFlagged(t.good, t.flaggedGood) : M.factFlaggedNone(t.good)}
          </li>
        )}
        {t.reviewDefects + t.reviewGood > 0 && (
          <li>{M.factReview(t.reviewDefects + t.reviewGood)}</li>
        )}
      </ul>
      <div className="advice">
        <div>
          {validationDefects.length > 0 && <p>{M.validationNote}</p>}
          <p>{M.limitation}</p>
          {showLegacyBound && e.zeroMissUpper95AtFixedThreshold !== null && (
            <p>{M.zeroMiss(Math.ceil(e.zeroMissUpper95AtFixedThreshold * 100))}</p>
          )}
          <p className="small muted">{M.retrainNote}</p>
        </div>
      </div>
    </>
  );
  return (
    <div className={w?.weak ? 'verdict-hero is-weak' : 'verdict-hero'}>
      <div>
        <p className="eyebrow">
          {TASKS.segmentation.title} · {project.name} · {M.eyebrowDone}
        </p>
        <PageHeading>{headline}</PageHeading>
        {w ? (
          <>
            <DenseReadingView reading={w} unit={W.unit.segmentation} />
            <details className="adv dense-details">
              <summary>{W.detailSummary}</summary>
              <div className="body">{details}</div>
            </details>
          </>
        ) : (
          details
        )}
      </div>
      <div className="score">
        <span className="num">{bigValue}</span>
        <span className="cap">
          {t.defects > 0 ? M.bigCaption : t.good > 0 ? M.bigCaptionGood : M.bigCaptionValidation}
        </span>
        {t.good + t.defects > 0 && (
          <div className="table-scroll">
            <table className="cm">
              <caption className="small muted">
                {M.matrixCaption(`${percent(facts.threshold)}%`)}
              </caption>
              <thead>
                <tr>
                  <th scope="col">{M.matrixCorner}</th>
                  <th scope="col">{M.matrixPass}</th>
                  <th scope="col">{M.matrixReview}</th>
                  <th scope="col">{M.matrixFail}</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <th scope="row">{M.good}</th>
                  <td className="hit">
                    {t.passedGood}
                    <small className="cm-tag">{SH.confusionHit}</small>
                  </td>
                  <td>{t.reviewGood}</td>
                  <td className={t.flaggedGood ? 'miss' : ''}>
                    {t.flaggedGood}
                    {t.flaggedGood > 0 && <small className="cm-tag">{SH.confusionMiss}</small>}
                  </td>
                </tr>
                <tr>
                  <th scope="row">{M.defect}</th>
                  <td className={t.passedDefects ? 'miss' : ''}>
                    {t.passedDefects}
                    {t.passedDefects > 0 && <small className="cm-tag">{SH.confusionMiss}</small>}
                  </td>
                  <td>{t.reviewDefects}</td>
                  <td className="hit">
                    {t.failedDefects}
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

/* ---------- 자동 합격 보류 (서버가 알려 준 그대로) ---------- */

function PassNotice({ facts }: { facts: SegmentationResults }) {
  const reason = suspensionOf(facts);
  const e = facts.passEvidence;
  if (!reason)
    return (
      <WarningBox
        tone="info"
        title={M.policyTitle}
        body={M.automaticPassOk(e.defectiveValidationPhotos)}
      />
    );
  const body =
    reason === 'noValidationDefects'
      ? M.suspendedReasons.noValidationDefects
      : reason === 'validationMissed'
        ? M.suspendedReasons.validationMissed(e.falsePasses)
        : M.suspendedReasons.independentMissed;
  return (
    <div role="status">
      <WarningBox tone="warn" title={M.suspended} body={`${body} ${M.suspendedHow}`} />
    </div>
  );
}

/* ---------- 결함 종류별 ---------- */

function ClassTable({ facts }: { facts: SegmentationResults }) {
  const rows = Object.entries(facts.perClass);
  const independent = facts.photos.some((p) => p.split === 'test');
  if (rows.length === 0) return null;
  return (
    <div>
      <h2>{M.classTitle}</h2>
      <p className="muted section-lead">{independent ? M.classLead : M.classLeadValidation}</p>
      <div className="table-scroll">
        <table className="data-table">
          <caption className="sr">
            {independent ? M.classCaption : M.classCaptionValidation}
          </caption>
          <thead>
            <tr>
              <th scope="col">{M.colClass}</th>
              <th scope="col" className="num">
                {M.colFound}
              </th>
              <th scope="col" className="num">
                {M.colMissed}
              </th>
              <th scope="col" className="num">
                {M.colFalse}
              </th>
              <th scope="col" className="num">
                {M.colIoU}
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([cls, v]) => (
              <tr key={cls}>
                <th scope="row">{cls}</th>
                <td className="num">{v.found}</td>
                <td className="num">{v.missed}</td>
                <td className="num">{v.false}</td>
                <td className="num">{v.pixelIoU === null ? M.iouNone : v.pixelIoU.toFixed(2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="small muted">{M.iouHelp}</p>
    </div>
  );
}

/* ---------- 사진 ---------- */

function photoOf(p: SegmentationPhoto): Photo {
  const preview = p.previewUrl ?? p.thumbnailUrl ?? '';
  return { id: p.photoId, file: p.name, url: p.thumbnailUrl ?? preview, preview };
}

function Photos({
  facts,
  classes,
  maskClasses,
  sizeOf,
}: {
  facts: SegmentationResults;
  classes: readonly string[];
  maskClasses: (id: string) => string[];
  sizeOf: (id: string) => { width: number; height: number } | undefined;
}) {
  const groups = groupSegmentationPhotos(facts.photos);
  const flat = groups.flatMap((g) => g.items);
  const photos = flat.map(photoOf);
  const [zoom, setZoom] = useState<number | null>(null);
  const [shown, setShown] = useState(PHOTO_PAGE);
  const [show, setShow] = useState<CompareShow>({
    mask: true,
    missed: true,
    wrong: true,
    predicted: false,
    found: false,
  });
  const [opacity, setOpacity] = useState(60);
  const row = zoom === null ? undefined : flat[zoom];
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
          startIndex={((index += g.items.length), index - g.items.length)}
          shown={shown}
          onZoom={(p) => setZoom(flat.indexOf(p))}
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
          caption={() => <PhotoFacts p={row} />}
          controls={() => (
            <CompareControls
              hasPrediction={Boolean(row.predictionUrl)}
              hasFound={Boolean(row.foundRegions)}
              show={show}
              opacity={opacity}
              onShow={setShow}
              onOpacity={setOpacity}
            />
          )}
          image={(photo) => {
            const p = flat.find((x) => x.photoId === photo.id) ?? row;
            return (
              <MaskCompare
                src={photo.preview ?? photo.url}
                alt={photo.file}
                {...(p.maskUrl ? { maskUrl: p.maskUrl } : {})}
                maskClasses={maskClasses(p.photoId)}
                classes={classes}
                missed={p.missedRegions}
                wrong={p.falseRegions}
                {...(p.foundRegions ? { found: p.foundRegions } : {})}
                {...(p.predictionUrl ? { predictionUrl: p.predictionUrl } : {})}
                show={show}
                {...(sizeOf(p.photoId)
                  ? { size: sizeOf(p.photoId) as { width: number; height: number } }
                  : {})}
                opacity={opacity}
              />
            );
          }}
        />
      )}
    </div>
  );
}

function PhotoGroup({
  group,
  startIndex,
  shown,
  onZoom,
}: {
  group: SegmentationGroup;
  startIndex: number;
  shown: number;
  onZoom: (p: SegmentationPhoto) => void;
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
          const thumb = (
            <button
              type="button"
              className="ph ph-zoom"
              aria-label={M.photoAria(p.name)}
              data-photo={p.photoId}
              onClick={() => onZoom(p)}
            >
              <img src={p.thumbnailUrl} alt="" loading="lazy" draggable={false} />
            </button>
          );
          return compact ? (
            <figure key={p.photoId} className="anomaly-tile">
              {thumb}
              <figcaption className="small">
                <span className="mono name">{p.name}</span>
                <span className="muted">
                  {verdictWord[p.verdict]} · {p.split === 'test' ? M.splitTest : M.splitVal}
                </span>
              </figcaption>
            </figure>
          ) : (
            <article key={p.photoId} className="wrong">
              {thumb}
              <div>
                <p className="mono name">{p.name}</p>
                <PhotoFacts p={p} />
                {group.kind !== 'correct' && (
                  <MistakeNote
                    why={MK.segmentation[group.kind].why}
                    next={MK.segmentation[group.kind].next}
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

/** 정답 → 판정 · 영역 확률 · 시험/검증 · 놓친·잘못 표시한 영역 수 */
function PhotoFacts({ p }: { p: SegmentationPhoto }) {
  const held = p.verdict !== p.verdictAtThreshold;
  return (
    <div className="stack">
      <div className="vs">
        <span>{p.defective ? M.truthDefect : M.truthGood}</span>
        <span aria-hidden="true">→</span>
        <VerdictBadge tone={tone[p.verdict]}>{verdictWord[p.verdict]}</VerdictBadge>
        <span className="small muted">
          {M.scoreLine(percent(p.score))} · {p.split === 'test' ? M.splitTest : M.splitVal}
        </span>
      </div>
      {held && (
        <p className="small">
          {M.verdictHeld(verdictWord[p.verdictAtThreshold], verdictWord[p.verdict])}
        </p>
      )}
      {(p.missedRegions.length > 0 || p.falseRegions.length > 0) && (
        <p className="small muted">
          {M.regionCounts(p.missedRegions.length, p.falseRegions.length)}
        </p>
      )}
    </div>
  );
}

const legend = [
  { key: 'mask', cls: 'truth', label: M.legendTruth },
  { key: 'missed', cls: 'missed', label: M.legendMissed },
  { key: 'wrong', cls: 'false', label: M.legendFalse },
  { key: 'predicted', cls: 'predicted', label: M.legendPredictedMask },
  { key: 'found', cls: 'found', label: M.legendFound },
] as const;

function CompareControls({
  hasPrediction,
  hasFound,
  show,
  opacity,
  onShow,
  onOpacity,
}: {
  /** 이 사진에 서버가 준 예측 마스크·맞은 영역이 있다 (이전 학습은 기록이 없다) */
  hasPrediction: boolean;
  hasFound: boolean;
  show: CompareShow;
  opacity: number;
  onShow: (s: CompareShow) => void;
  onOpacity: (v: number) => void;
}) {
  return (
    <div className="stack">
      <ul className="mask-legend">
        {legend
          .filter(
            ({ key }) => (key !== 'predicted' || hasPrediction) && (key !== 'found' || hasFound),
          )
          .map(({ key, cls, label }) => (
            <li key={key} className={cls}>
              <label>
                <input
                  type="checkbox"
                  checked={show[key] ?? false}
                  onChange={(e) => onShow({ ...show, [key]: e.target.checked })}
                />
                <span className="legend-line" aria-hidden="true" />
                {label}
              </label>
            </li>
          ))}
        <li>
          <label className="range-field">
            {M.opacity}
            <input
              type="range"
              min={10}
              max={100}
              step={5}
              value={opacity}
              disabled={!show.mask}
              onChange={(e) => onOpacity(e.target.valueAsNumber)}
            />
          </label>
        </li>
      </ul>
      <div className="row">
        <Button
          size="sm"
          onClick={() =>
            onShow({ mask: false, missed: false, wrong: false, predicted: false, found: false })
          }
        >
          {M.originalOnly}
        </Button>
        <Button
          size="sm"
          onClick={() =>
            onShow({
              mask: true,
              missed: true,
              wrong: true,
              predicted: hasPrediction,
              found: hasFound,
            })
          }
        >
          {M.overlaysAll}
        </Button>
      </div>
      <p className="small muted">{M.overlayHint}</p>
      {!hasPrediction && <p className="small muted">{M.predictionMissing}</p>}
    </div>
  );
}

/* ---------- 판정 기준 ---------- */

function PolicyCard({ project, facts }: { project: Project; facts: SegmentationResults }) {
  const save = useReviewThreshold(project.id);
  const toast = useToast();
  // 결과의 기준은 학습 때 값이다. 고치는 칸은 프로젝트의 지금 기준을 읽는다.
  const current = project.reviewThreshold ?? facts.threshold;
  const [draft, setDraft] = useState(percent(current));
  // 저장한 뒤 서버가 준 지금 기준으로 칸을 맞춘다 (카드를 다시 만들지 않아 저장 알림이 남는다)
  useEffect(() => {
    setDraft(percent(current));
  }, [current]);
  const t = draft / 100;
  const after = useMemo(() => reassess(facts.photos, t), [facts.photos, t]);
  const c = after.counts;
  const changed = draft !== percent(current);
  const busy = save.isPending || project.status === 'training';
  return (
    <Card pad className="threshold-card">
      <h2>{M.policyTitle}</h2>
      <p className="small muted">{M.policyLead}</p>
      {percent(current) !== percent(facts.threshold) && (
        <p className="small" role="note">
          {R.thresholdFrozen(`${percent(facts.threshold)}%`, `${percent(current)}%`)}
        </p>
      )}
      <label className="threshold-form">
        <span className="flabel">{M.policyValue}</span>
        <div className="row">
          <input
            type="range"
            className="range"
            min={30}
            max={95}
            step={1}
            value={draft}
            aria-label={M.policyAria}
            onChange={(e) => setDraft(e.target.valueAsNumber)}
          />
          <b className="mono">{draft}%</b>
        </div>
      </label>
      <p className="small" aria-live="polite">
        {M.policyBar(`${draft}%`, `${percent(reviewFloor(t))}%`)}
      </p>
      <p className="small" aria-live="polite">
        {c.defects + c.good > 0
          ? M.policyPreview(c.defects, c.defects - c.missedDefects, c.good, c.flaggedGood)
          : M.policyPreviewNone}
      </p>
      <div className="row">
        <Button
          size="sm"
          variant="primary"
          disabled={!changed || busy}
          onClick={() =>
            save.mutate(t, {
              onSuccess: () => toast(M.policySaved),
              onError: (e) => toast(e instanceof ApiError ? e.message : M.policySaveFailed),
            })
          }
        >
          {M.policySave}
        </Button>
        {changed && (
          <Button size="sm" variant="ghost" onClick={() => setDraft(percent(current))}>
            {common.cancel}
          </Button>
        )}
      </div>
    </Card>
  );
}

/* ---------- 새 사진 판정 ---------- */

function Judge({ projectId, classes }: { projectId: string; classes: readonly string[] }) {
  const judge = useJudgePhoto(projectId);
  const result = judge.data;
  const judgedUrl = result?.photo.url;
  useEffect(() => {
    if (judgedUrl?.startsWith('blob:')) return () => URL.revokeObjectURL(judgedUrl);
  }, [judgedUrl]);
  const run = (files: File[]) => {
    const f = files[0];
    if (f) judge.mutate({ file: f });
  };
  return (
    <Card pad className="tester">
      <h2>{M.tester}</h2>
      <DropZone id="testdrop" onFiles={run}>
        <p>
          <b>{M.testerDrop}</b>
        </p>
        <p className="muted small">{M.testerNote}</p>
        <Button
          size="sm"
          disabled={judge.isPending}
          onClick={() => void pickFiles({ directory: false }).then(run)}
        >
          {M.testerPick}
        </Button>
      </DropZone>
      <div id="testres" aria-live="polite">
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
        {!judge.isPending && result?.segmentation && (
          <JudgeResultView result={result} classes={classes} />
        )}
      </div>
    </Card>
  );
}

function JudgeResultView({ result, classes }: { result: JudgeResult; classes: readonly string[] }) {
  const p = result.segmentation;
  const [show, setShow] = useState(true);
  if (!p) return null;
  return (
    <div className={`result tone-${result.tone} detection-judgment`}>
      <div className="ph">
        <MaskCompare
          src={result.photo.url}
          alt={M.judgedPhoto}
          classes={classes}
          fill={false}
          size={{ width: p.width, height: p.height }}
          show={{ mask: false, missed: false, wrong: false }}
          {...(show ? { overlayUrl: p.overlayUrl } : {})}
        />
      </div>
      <div>
        <VerdictBadge tone={result.tone}>{result.verdict}</VerdictBadge>
        <p className="judge-reason">
          {p.regions.length === 0 ? M.judgeNone : M.judgeRegions(p.regions.length)}
        </p>
        {p.verdict !== p.verdictAtThreshold && (
          <p className="small">
            {M.verdictHeld(verdictWord[p.verdictAtThreshold], verdictWord[p.verdict])}
          </p>
        )}
        <ul className="small muted keylist">
          {p.regions.slice(0, 5).map((r: SegmentationRegion, i) => (
            <li key={i}>{M.judgeRegion(r.cls, percent(r.confidence ?? 0), r.area)}</li>
          ))}
        </ul>
        <label className="check small">
          <input type="checkbox" checked={show} onChange={(e) => setShow(e.target.checked)} />
          {M.predictedOverlay}
        </label>
      </div>
    </div>
  );
}
