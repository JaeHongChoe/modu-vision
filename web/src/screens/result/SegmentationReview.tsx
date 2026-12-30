import { segmentationBasis } from '../../domain/resultBasis';
import { useResultBasis } from './useResultBasis';
import { StoredEvidenceNotice } from './StoredEvidenceNotice';
import { REGION_MATCH_IOU } from '../../api/generated';
import { JudgeError } from './JudgeError';
import { useNamedModel, useResultModel } from './useResultModel';
import { permission } from '../../messages.access';
import { denseReading } from '../../domain/denseReading';
import { heldReason } from '../../domain/heldReason';
import { DenseReadingView } from './DenseReading';
import { weak as W } from '../../messages.weak';
import { useEffect, useMemo, useRef, useState } from 'react';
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
import { MaskCompare, useMaskLayers, type CompareShow } from '../../components/MaskCompare';
import { PhotoLabelRequest, PhotoRequestState, useLabelRequests } from '../access/LabelRequest';
import type { LabelRequestView } from '../../api/labelRequests';
import { PhotoLightbox } from '../../components/PhotoLightbox';
import { record as R } from '../../messages.record';
import { useToast } from '../../components/Toast';
import { VerdictBadge } from '../../components/VerdictBadge';
import { WarningBox } from '../../components/Warning';
import {
  countedAt,
  groupSegmentationPhotos,
  hasDetectedRegion,
  independentCounts,
  missedAreas,
  validationGoodOnly,
  percent,
  segmentationPreview,
  reviewFloor,
  suspensionOf,
  type SegmentationGroup,
} from '../../domain/segmentation';
import { ruleLimit, scorePercentText, thresholdPercent } from '../../domain/thresholdText';
import { ConfirmDialog } from '../../components/Dialogs';
import { useRelease } from '../../api/release';
import { release } from '../../messages.release';
import { app, common, result, segResult as M, server, verdictWord } from '../../messages';
import { mistake as MK } from '../../messages.review';
import { ConfusionCell } from '../../components/ScoreBlock';
import { MistakeNote } from '../../components/MistakeNote';
import { Fold } from '../../components/Fold';
import { usePageTitle } from '../../usePageTitle';
import { PassEvidencePanel } from './PassEvidence';
import type { Results } from '../../api/types';
import { JudgmentNotice, JudgmentPhoto } from './JudgmentPhoto';
import { PredictionRegions } from './PredictionRegions';
import { ApplyBar, ModelRecords } from './ApplyBar';
import { DecisionStrip } from './DecisionStrip';
import { ReviewEstimate } from './RoutingForecast';
import { decisionVerdict } from '../../domain/resultDecision';
import { inspectionBlock, pretrainedForbids, serverTrialOnly } from '../../domain/nextStep';
import { evidenceState } from '../../domain/passEvidence';

const PHOTO_PAGE = 24;

const tone = { OK: 'ok', NG: 'bad', REVIEW: 'recheck' } as const;

/** 4. 확인하고 쓰기 — 영역 분할. 요약 → 자동 합격 보류 → 사진(놓친 불량 먼저) → 기준·새 사진 판정 */
export function SegmentationReview({
  project,
  facts: recorded,
  evidence,
  partial,
}: {
  evidence?: Results['passEvidence'];
  /** 저장된 평가의 일부를 읽을 수 없다 */
  partial?: boolean;
  project: Project;
  facts: SegmentationResults;
}) {
  usePageTitle(app.steps.result, project.name);
  const pinned = useNamedModel();
  const facts = useMemo(
    () => countedAt(recorded, project.reviewThreshold ?? recorded.threshold),
    [recorded, project.reviewThreshold],
  );
  const dataset = useDataset(project.id, undefined, !facts.manifestDigest);
  const classes = useMemo(
    () =>
      !facts.manifestDigest && dataset.data?.kind === 'segmentation'
        ? dataset.data.classes
        : Object.keys(facts.perClass),
    [dataset.data, facts.perClass, facts.manifestDigest],
  );
  const pass = evidence ?? project.passEvidence ?? null;
  const held = !!pass && evidenceState(pass) === 'held';
  const { reading } = segmentationReading(facts, pass?.reason);
  const forbidden = inspectionBlock(reading) !== null || pretrainedForbids(reading);
  const maskClasses = (p: SegmentationPhoto): string[] =>
    facts.manifestDigest
      ? (p.truthMaskClasses ?? [])
      : dataset.data?.kind === 'segmentation'
        ? (dataset.data.masks[p.photoId]?.classes ?? [])
        : [];
  const sizeOf = (p: SegmentationPhoto) => {
    if (p.width && p.height) return { width: p.width, height: p.height };
    if (facts.manifestDigest) return undefined;
    const m = dataset.data?.kind === 'segmentation' ? dataset.data.masks[p.photoId] : undefined;
    return m ? { width: m.width, height: m.height } : undefined;
  };
  const onlyGood = validationGoodOnly(facts);
  const segMissed = onlyGood
    ? undefined
    : facts.evaluationFacts === undefined
      ? facts.validationRecall?.object
        ? facts.validationRecall.object.total - facts.validationRecall.object.hit
        : independentCounts(facts.photos).missedDefects
      : facts.evaluationFacts?.missed;
  const split =
    reading?.split ??
    facts.evaluationFacts?.split ??
    (facts.photos.some((p) => p.split === 'test') ? 'test' : 'val');
  const basis = useResultBasis(
    project,
    segmentationBasis(
      split,
      facts.evaluationFacts?.split === split ? facts.evaluationFacts.total : undefined,
      facts.photos.filter((p) => p.split === split).length,
      reading?.photo?.total,
      split === 'val' ? facts.recallFirstSorting?.good : undefined,
    ),
  );
  return (
    <section className="screen anomaly-review segmentation-review">
      <DecisionStrip
        project={project}
        verdict={decisionVerdict({
          forbidden,
          missed: segMissed,
          noDefects: !!onlyGood || facts.evaluationFacts?.defects === 0,
          held,
        })}
        holdReason={pass?.reason}
        basis={basis}
        passCard={!pinned}
        trialOnly={serverTrialOnly(reading)}
        pretraining={reading?.pretrained}
        pretrained={pretrainedForbids(reading) && inspectionBlock(reading) !== 'recall'}
        missed={
          facts.evaluationFacts
            ? {
                missed: facts.evaluationFacts.missed,
                defects: facts.evaluationFacts.defects,
                locations: facts.evaluationFacts.missedLocations,
              }
            : onlyGood || facts.evaluationFacts === null
              ? null
              : reading?.object && reading.object.total > 0
                ? {
                    missed: reading.object.total - reading.object.hit,
                    defects: reading.object.total,
                    unit: W.unit.segmentation,
                  }
                : { missed: segMissed }
        }
        actions={<ApplyBar projectId={project.id} missed={segMissed} reading={reading} />}
      />
      {pinned ? null : evidence ? (
        <PassEvidencePanel project={project} evidence={evidence} />
      ) : (
        <PassNotice facts={facts} />
      )}
      <StoredEvidenceNotice project={project} />
      {facts.stale && <WarningBox tone="info" title={M.eyebrowDone} body={M.staleNote} />}
      <Fold summary={M.detailFold}>
        <SegmentationSummary
          facts={facts}
          partial={partial}
          showLegacyBound={!evidence}
          holdReason={pass?.reason}
        />
        <ReviewEstimate project={project} />
        <div className="s4-grid">
          <div className="stack">
            <ClassTable facts={facts} />
            <Photos
              projectId={project.id}
              facts={facts}
              classes={classes}
              maskClasses={maskClasses}
              sizeOf={sizeOf}
            />
          </div>
          {!pinned && (
            <div className="s4-side">
              <PolicyCard
                key={`${recorded.modelId}:${recorded.threshold}`}
                project={project}
                facts={recorded}
              />
              <Judge project={project} classes={classes} blocked={forbidden} />
            </div>
          )}
        </div>
      </Fold>
      <ModelRecords project={project} />
    </section>
  );
}

/* ---------- 요약 ---------- */

/**
 * 영역 분할 결과의 10초 판단 (제목, 검증에서 확인한 점과 추가로 확인할 점, 다음 할 일). 결과 화면과 검사 시작 화면이 같이 쓴다.
 * 시험 사진이 있으면 시험 사진으로, 없으면 검증 사진으로 센다 (서버의 validationRecall과 같은 사진).
 * 다만 검증 사진에서 위치를 거의 찾지 못한 모델은 시험 사진의 수와 관계없이 서버가 보류하므로
 * (localization_gate.weaker_segmentation_counts) 그때는 검증 사진의 수를 보인다.
 * 숫자는 서버의 재현율이고, 이전 서버만 사진 행에서 센다.
 */
export function segmentationReading(facts: SegmentationResults, holdReason?: string | null) {
  const cohort = (split: 'val' | 'test') => {
    const photos = facts.photos.filter((p) => p.split === split);
    const defects = photos.filter((p) => p.defective);
    const perClass: Record<string, { found: number; missed: number; false: number }> =
      Object.create(null);
    for (const photo of photos)
      for (const [cls, c] of Object.entries(photo.perClass)) {
        const sum = (perClass[cls] ??= { found: 0, missed: 0, false: 0 });
        sum.found += c.found;
        sum.missed += c.missed;
        sum.false += c.false;
      }
    const found = Object.values(perClass).reduce((n, c) => n + c.found, 0);
    const total = Object.values(perClass).reduce((n, c) => n + c.found + c.missed, 0);
    return {
      split,
      photos,
      defects,
      perClass,
      localized: defects.filter((p) => Object.values(p.perClass).some((c) => c.found > 0)).length,
      // 서버의 sufficient_localization과 같은 경계
      insufficient: total > 0 && found <= total * 0.1,
    };
  };
  const validation = cohort('val');
  const test = cohort('test');
  const shown = test.photos.length > 0 && !validation.insufficient ? test : validation;
  const reading = denseReading({
    split: shown.split,
    // 서버의 재현율은 시험 사진이 있으면 시험 사진의 값이다.
    validationRecall:
      shown === validation && test.photos.length > 0 ? null : facts.validationRecall,
    validationGood:
      shown === test ? test.photos.length - test.defects.length : facts.recallFirstSorting?.good,
    pretrainedWeights: facts.pretrainedWeights,
    pretrainedRequired: facts.pretrainedRequired,
    inspectionRefusal: facts.inspectionRefusal,
    ...(holdReason !== undefined
      ? { insufficientLocalization: holdReason === 'insufficient_localization' }
      : {}),
    perClass: shown.defects.length > 0 ? shown.perClass : facts.perClass,
    legacyPhoto:
      shown.defects.length > 0 ? { hit: shown.localized, total: shown.defects.length } : null,
  });
  return { reading, validationDefects: validation.defects, localized: validation.localized };
}

export function SegmentationSummary({
  facts,
  partial = false,
  showLegacyBound,
  holdReason,
}: {
  facts: SegmentationResults;
  partial?: boolean;
  showLegacyBound: boolean;
  /** 자동 합격 근거의 보류 사유. insufficient_localization이면 서버가 위치 부족을 판단했다 */
  holdReason?: string | null;
}) {
  const t = independentCounts(facts.photos);
  const onlyGood = validationGoodOnly(facts);
  const caught = t.defects - t.missedDefects;
  const { reading: w, validationDefects, localized } = segmentationReading(facts, holdReason);
  const scratchHeadline =
    w?.weak && w.pretrained && w.pretrained !== 'used' ? W.headline.pretrained[w.pretrained] : null;
  const headline =
    w?.recall === 'zero' && w.object
      ? W.headline.zero(w.object.total, W.unit.segmentation, server.splitWord(w.split))
      : w?.recall === 'low' && w.object
        ? W.headline.low(
            w.object.total,
            w.object.hit,
            W.unit.segmentation,
            server.splitWord(w.split),
          )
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
                  : onlyGood
                    ? M.validationOnlyTitle(onlyGood.good)
                    : M.headlineNoTest;
  const e = facts.passEvidence;
  const hasTest = t.defects + t.good > 0;
  const bigValue =
    t.defects > 0
      ? `${M.found} ${caught} / ${t.defects}`
      : t.good > 0
        ? `${M.passed} ${t.passedGood} / ${t.good}`
        : w?.photo && w.photo.total > 0
          ? `${M.found} ${w.photo.hit} / ${w.photo.total}`
          : validationDefects.length
            ? `${M.found} ${localized} / ${validationDefects.length}`
            : onlyGood
              ? M.validationOvercalls(onlyGood.rejected)
              : '–';
  const details = (
    <>
      <ul className="facts">
        {onlyGood && (
          <li className={onlyGood.rejected > 0 ? 'bad' : undefined}>
            {M.validationOnlyLine(onlyGood.good, onlyGood.rejected, onlyGood.review)}
          </li>
        )}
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
          <p>{onlyGood ? M.validationOnlyNote : M.limitation}</p>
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
        <h3>
          {partial && result.readableOnly}
          {headline}
        </h3>
        <p className="small muted">{M.regionMatch(REGION_MATCH_IOU * 100)}</p>
        {!w && facts.recallFirstSorting && (
          <p>{W.sorting(facts.recallFirstSorting, 'segmentation')}</p>
        )}
        {!w && localized * 2 < validationDefects.length && <p>{W.unreliableLocation}</p>}
        {w ? (
          <>
            <DenseReadingView reading={w} unit={W.unit.segmentation} />
            <details className="adv dense-details">
              <summary>{W.detailSummary}</summary>
              <div className="body">
                <p className="small muted">{W.readingGuide}</p>
                {facts.recallFirstSorting && (
                  <p>{W.sorting(facts.recallFirstSorting, 'segmentation')}</p>
                )}
                {details}
              </div>
            </details>
          </>
        ) : (
          details
        )}
      </div>
      {(hasTest || !w?.photo?.total) && (
        <div className="score">
          <span className="num">{bigValue}</span>
          <span className="cap">
            {t.defects > 0
              ? M.bigCaption
              : t.good > 0
                ? M.bigCaptionGood
                : onlyGood
                  ? M.validationOvercallScope(onlyGood.good)
                  : M.bigCaptionValidation}
          </span>
          {onlyGood && scratchHeadline && (
            <p className="small">
              {M.validationOnlyTitle(onlyGood.good)}. {M.validationNoReal}
            </p>
          )}
          {hasTest && (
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
                    <ConfusionCell count={t.passedGood} hit />
                    <td>{t.reviewGood}</td>
                    <ConfusionCell count={t.flaggedGood} hit={false} />
                  </tr>
                  <tr>
                    <th scope="row">{M.defect}</th>
                    <ConfusionCell count={t.passedDefects} hit={false} />
                    <td>{t.reviewDefects}</td>
                    <ConfusionCell count={t.failedDefects} hit />
                  </tr>
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/* ---------- 자동 합격 보류 (서버가 알려 준 그대로) ---------- */

function PassNotice({ facts }: { facts: SegmentationResults }) {
  const reason = suspensionOf(facts);
  const e = facts.passEvidence;
  const { automaticPass } = useRelease();
  // 이 버전에서는 근거를 갖춘 모델도 보류다. 시험 사진에 놓친 불량이 있을 때만 그 이유를 말한다.
  if (
    !automaticPass &&
    (!reason || (reason === 'independentMissed' && !independentCounts(facts.photos).missedDefects))
  )
    return (
      <div role="status">
        <WarningBox tone="warn" title={M.suspended} body={release.automaticPass} />
      </div>
    );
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
      <WarningBox
        tone="warn"
        title={M.suspended}
        body={`${body} ${automaticPass ? M.suspendedHow : release.automaticPass}`}
      />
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
  return {
    id: p.photoId,
    file: p.name,
    url: p.thumbnailUrl ?? preview,
    preview,
    ...(p.width && p.height && p.originalUrl
      ? { original: { url: p.originalUrl, width: p.width, height: p.height } }
      : {}),
  };
}

function Photos({
  projectId,
  facts,
  classes,
  maskClasses,
  sizeOf,
}: {
  projectId: string;
  facts: SegmentationResults;
  classes: readonly string[];
  maskClasses: (p: SegmentationPhoto) => string[];
  sizeOf: (p: SegmentationPhoto) => { width: number; height: number } | undefined;
}) {
  const pinned = useNamedModel();
  const { latest } = useLabelRequests(projectId);
  const groups = groupSegmentationPhotos(facts.photos);
  const flat = groups.flatMap((g) => g.items);
  const testCount = flat.filter((p) => p.split === 'test').length;
  const validationCount = flat.length - testCount;
  const photos = flat.map(photoOf);
  const [zoom, setZoom] = useState<number | null>(null);
  const [shown, setShown] = useState(PHOTO_PAGE);
  const legacy = Boolean(facts.legacyModel || (!facts.manifestDigest && facts.stale));
  const [show, setShow] = useState<CompareShow>({
    mask: !legacy,
    missed: true,
    wrong: true,
    predicted: false,
    found: false,
  });
  const [opacity, setOpacity] = useState(60);
  const [classColors, setClassColors] = useState(false);
  const row = zoom === null ? undefined : flat[zoom];
  const size = row ? sizeOf(row) : undefined;
  const layers = useMaskLayers(
    show.mask ? row?.maskUrl : undefined,
    show.predicted ? row?.predictionUrl : undefined,
    size,
  );
  let index = 0;
  return (
    <div>
      <h2>
        {M.photosTitle(testCount, validationCount)}{' '}
        <span className="count">
          {testCount && validationCount
            ? M.photosBySplit(testCount, validationCount)
            : common.photoCount(flat.length)}
        </span>
      </h2>
      <p className="muted section-lead">{flat.length === 0 ? M.noPhotos : M.photosLead}</p>
      {groups.map((g) => (
        <PhotoGroup
          key={g.kind}
          group={g}
          startIndex={((index += g.items.length), index - g.items.length)}
          shown={shown}
          requests={latest}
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
          controls={(_, ready) => (
            <>
              {!pinned && (
                <PhotoLabelRequest
                  projectId={projectId}
                  photoId={row.photoId}
                  mistake={groups.some((g) => g.kind !== 'correct' && g.items.includes(row))}
                />
              )}
              <CompareControls
                hasMask={Boolean(row.maskUrl)}
                legacy={legacy}
                classColors={classColors}
                onClassColors={setClassColors}
                ready={ready}
                noAreas={
                  row.defective === false &&
                  row.score === 0 &&
                  row.foundRegions?.length === 0 &&
                  row.falseRegions.length === 0 &&
                  row.missedRegions.length === 0
                }
                notice={ready ? layers.notice : null}
                hasPrediction={Boolean(row.predictionUrl)}
                hasFound={Boolean(row.foundRegions)}
                show={show}
                opacity={opacity}
                onShow={setShow}
                onOpacity={setOpacity}
              />
            </>
          )}
          image={(photo) => {
            const p = row;
            return (
              <MaskCompare
                src={photo.preview ?? photo.url}
                alt={photo.file}
                layers={layers}
                classColors={classColors}
                maskClasses={maskClasses(p)}
                classes={classes}
                missed={p.missedRegions}
                wrong={p.falseRegions}
                {...(p.foundRegions ? { found: p.foundRegions } : {})}
                show={show}
                {...(size ? { size } : {})}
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
  requests,
  onZoom,
}: {
  group: SegmentationGroup;
  requests: ReadonlyMap<string, LabelRequestView>;
  startIndex: number;
  shown: number;
  onZoom: (p: SegmentationPhoto) => void;
}) {
  const visible = group.items.slice(0, Math.max(0, shown - startIndex));
  if (visible.length === 0) return null;
  const held =
    group.kind === 'review' ? group.items.filter((p) => p.verdictAtThreshold === 'OK').length : 0;
  const compact = group.kind === 'correct';
  return (
    <section className={`wrong-group ${group.kind}`} aria-label={M.groupTitle[group.kind]}>
      <div className="wrong-group-head">
        <h3>
          {M.groupTitle[group.kind]}{' '}
          <span className="count">{common.photoCount(group.items.length)}</span>
        </h3>
        {M.groupBody[group.kind] && <p className="small muted">{M.groupBody[group.kind]}</p>}
        {/* 이유와 다음 할 일은 묶음마다 한 번 (사진마다 되풀이하지 않는다) */}
        {group.kind !== 'correct' && (
          <MistakeNote
            why={
              group.kind === 'review'
                ? MK.segmentation.review.why(held, group.items.length - held)
                : MK.segmentation[group.kind].why
            }
            next={MK.segmentation[group.kind].next}
          />
        )}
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
                <PhotoRequestState request={requests.get(p.photoId)} />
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
  const detected = hasDetectedRegion(p);
  return (
    <div className="stack">
      <div className="vs">
        <span>{p.defective ? M.truthDefect : M.truthGood}</span>
        <span aria-hidden="true">→</span>
        <VerdictBadge tone={tone[p.verdict]}>{verdictWord[p.verdict]}</VerdictBadge>
        <span className="small muted">
          {detected === null
            ? M.scoreUnknown
            : detected
              ? M.scoreLine(scorePercentText(p.score))
              : M.scoreNoRegion}{' '}
          · {p.split === 'test' ? M.splitTest : M.splitVal}
        </span>
      </div>
      {held && (
        <p className="small">
          {M.verdictHeld(verdictWord[p.verdictAtThreshold], verdictWord[p.verdict])}
        </p>
      )}
      {(missedAreas(p) > 0 || p.falseRegions.length > 0) && (
        <p className="small muted">{M.regionCounts(missedAreas(p), p.falseRegions.length)}</p>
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
  ready,
  noAreas,
  hasMask,
  legacy,
  classColors,
  onClassColors,
  notice,
  hasPrediction,
  hasFound,
  show,
  opacity,
  onShow,
  onOpacity,
}: {
  ready: boolean;
  noAreas: boolean;
  /** 이 사진에 서버가 준 예측 마스크·맞은 영역이 있다 (이전 학습은 기록이 없다) */
  hasMask: boolean;
  legacy: boolean;
  classColors: boolean;
  onClassColors: (v: boolean) => void;
  notice: ReturnType<typeof useMaskLayers>['notice'];
  hasPrediction: boolean;
  hasFound: boolean;
  show: CompareShow;
  opacity: number;
  onShow: (s: CompareShow) => void;
  onOpacity: (v: number) => void;
}) {
  function overlayHint() {
    if (!show.mask && !show.predicted) return M.masksHidden;
    if (!show.mask) return M.predictionOnly;
    if (!show.predicted) return M.truthOnly;
    if (noAreas) return M.emptyMasks;
    return classColors ? M.classHint : M.overlayHint;
  }
  return (
    <div className="stack">
      <ul className={classColors ? 'mask-legend palette' : 'mask-legend'}>
        {legend
          .filter(
            ({ key }) =>
              (key !== 'mask' || hasMask) &&
              (key !== 'predicted' || hasPrediction) &&
              (key !== 'found' || hasFound),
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
                {key === 'mask' && legacy ? M.currentMask : label}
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
              disabled={!(hasMask && show.mask) && !(hasPrediction && show.predicted)}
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
        <label className="check small">
          <input
            type="checkbox"
            checked={classColors}
            onChange={(e) => onClassColors(e.target.checked)}
          />
          {M.classColors}
        </label>
        {notice}
      </div>
      {legacy ? (
        <p className="small warn">{M.currentMaskHint}</p>
      ) : !hasMask ? (
        <p className="small muted">{M.truthUnavailable}</p>
      ) : (
        ready && !notice && hasPrediction && <p className="small muted">{overlayHint()}</p>
      )}
      {!hasPrediction && <p className="small muted">{M.predictionMissing}</p>}
    </div>
  );
}

/* ---------- 판정 기준 ---------- */

function PolicyCard({ project, facts }: { project: Project; facts: SegmentationResults }) {
  const toast = useToast();
  const save = useReviewThreshold(project.id, project.settingsRevision, {
    saved: (_, refusal) => toast(refusal ? `${M.policySaved} ${refusal}` : M.policySaved),
    failed: (e) => toast(e instanceof ApiError ? e.message : M.policySaveFailed),
  });
  const [confirm, setConfirm] = useState(false);
  // 저장된 평가의 기준은 학습 때 값이다. 고치는 칸은 프로젝트의 지금 기준을 읽는다.
  const current = project.reviewThreshold ?? facts.threshold;
  const [draft, setDraft] = useState(percent(current));
  // 저장한 뒤 서버가 준 지금 기준으로 칸을 맞춘다 (카드를 다시 만들지 않아 저장 알림이 남는다)
  useEffect(() => {
    setDraft(percent(current));
    setConfirm(false);
  }, [current, project.settingsRevision]);
  const t = draft / 100;
  const c = useMemo(() => segmentationPreview(facts.photos, t), [facts.photos, t]);
  const changed = draft !== percent(current);
  const manage = project.access?.actions.includes('manage') ?? true;
  const busy = !manage || save.isPending || project.status === 'training';
  const wider = reviewFloor(t) > reviewFloor(current);
  const submit = () => {
    if (busy || !changed) return;
    save.mutate(t);
  };
  return (
    <Card pad className="threshold-card">
      <h2>{M.policyTitle}</h2>
      <p className="small muted">{M.policyLead}</p>
      {!manage && <p className="small muted">{permission.manage}</p>}
      {percent(current) !== percent(facts.threshold) && (
        <p className="small" role="note">
          {R.countedAgain(`${percent(facts.threshold)}%`, `${percent(current)}%`)}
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
            disabled={save.isPending}
            aria-label={M.policyAria}
            onChange={(e) => setDraft(e.target.valueAsNumber)}
          />
          <b className="mono">{draft}%</b>
        </div>
      </label>
      <p className="small" aria-live="polite">
        {M.policyBar(
          `${draft}%`,
          `${ruleLimit(reviewFloor(t), '이상', true)}%`,
          `${ruleLimit(reviewFloor(t), '미만', true)}%`,
        )}
      </p>
      <p className="small muted">{M.policyHeld}</p>
      <p className="small" aria-live="polite">
        {c.defects + c.good > 0
          ? M.policyPreview(c.split, c.defects, c.missedDefects, c.good, c.flaggedGood)
          : M.policyPreviewNone}
        {c.missedDefects > 0 && <strong> {M.policyRisk}</strong>}
      </p>
      <ConfirmDialog
        open={confirm}
        onOpenChange={setConfirm}
        title={M.policyConfirm}
        body={[
          M.policyChange(thresholdPercent(current), thresholdPercent(t), wider),
          c.missedDefects > 0
            ? M.policyPreview(c.split, c.defects, c.missedDefects, c.good, c.flaggedGood)
            : '',
        ]
          .filter(Boolean)
          .join(' ')}
        keepLabel={common.cancel}
        confirmLabel={M.policyAccept}
        onConfirm={submit}
      />
      <div className="row">
        <Button
          size="sm"
          variant="primary"
          disabled={!changed || busy}
          onClick={() => (wider || c.missedDefects > 0 ? setConfirm(true) : submit())}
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

type JudgeProps = { project: Project; classes: readonly string[]; blocked: boolean };
function Judge({ project, classes, blocked }: JudgeProps) {
  const judge = useJudgePhoto(project.id, useResultModel(project).choice);
  const result = judge.data;
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (result) box.current?.scrollIntoView({ block: 'start', behavior: 'instant' });
  }, [result]);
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
      <div id="testres" aria-live="polite" ref={box}>
        {judge.isPending && (
          <div className="result">
            <div className="ph ph-pending" />
            <div>
              <b>{M.judging}</b>
            </div>
          </div>
        )}
        <JudgeError projectId={project.id} judge={judge} />
        {!judge.isPending && result?.segmentation && (
          <JudgeResultView
            key={result.photo.url}
            result={result}
            classes={classes}
            project={project}
            blocked={blocked}
          />
        )}
      </div>
    </Card>
  );
}

function JudgeResultView({
  result,
  classes,
  project,
  blocked,
}: JudgeProps & { result: JudgeResult }) {
  const trial = result.trial ?? !project.activeModelId;
  const p = result.segmentation;
  const [show, setShow] = useState(true);
  const [selected, setSelected] = useState<SegmentationRegion | null>(null);
  const layers = useMaskLayers(undefined, show ? p?.overlayUrl : undefined);
  if (!p) return null;
  const image = (
    <MaskCompare
      src={result.photo.url}
      alt={M.judgedPhoto}
      classes={classes}
      fill={false}
      size={{ width: p.width, height: p.height }}
      selected={selected}
      show={{ mask: false, missed: false, wrong: false }}
      layers={layers}
      classColors
    />
  );
  const toggle = (
    <>
      <label className="check small">
        <input
          type="checkbox"
          checked={show}
          onChange={(e) => {
            setShow(e.target.checked);
            setSelected(null);
          }}
        />
        {M.predictedOverlay}
      </label>
      {!p.regions.length && show && !layers.notice && (
        <p className="small muted">{M.emptyOverlay}</p>
      )}
      {layers.notice}
    </>
  );
  return (
    <div className={`result tone-${result.tone} detection-judgment`}>
      <div>
        <VerdictBadge tone={result.tone} trial={trial}>
          {result.verdict}
        </VerdictBadge>
        <p className="small muted judged-name">{result.photo.file}</p>
        <p className="judge-reason">
          {p.regions.length === 0 ? M.judgeNone : M.judgeRegions(p.regions.length)}
        </p>
        {p.verdict !== p.verdictAtThreshold && (
          <p className="small">
            {M.verdictHeld(verdictWord[p.verdictAtThreshold], verdictWord[p.verdict])}
          </p>
        )}
        {heldReason(p.reason) && <p className="small">{heldReason(p.reason)}</p>}
        <JudgmentNotice judged={result} project={project} blocked={blocked} />
      </div>
      <JudgmentPhoto
        judged={result}
        trial={trial}
        image={image}
        controls={toggle}
        selection={
          selected ? M.judgeRegion(selected.cls, selected.confidence, selected.area) : undefined
        }
      />
      <div>
        {toggle}
        <PredictionRegions
          regions={p.regions}
          selected={selected}
          onSelect={(region) => {
            setSelected(region);
            if (region) setShow(true);
          }}
        />
      </div>
    </div>
  );
}
