import { Link } from 'react-router-dom';
import { useRef } from 'react';
import {
  type CatalogueModel,
  type CandidateValidation,
  type ModelComparison,
  type ModelListItem,
  type Project,
} from '../../api';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { Fold } from '../../components/Fold';
import { Pill } from '../../components/Tag';
import { ModelStanding } from '../../components/ModelStanding';
import { WarningBox } from '../../components/Warning';
import { pretrainingBlocks } from '../../domain/denseReading';
import { classificationCounts, comparisonEvidence } from '../../domain/comparePhotos';
import { formatDateTime, formatModelSize } from '../../domain/format';
import { modelNumber, modelTitle } from '../../domain/modelNames';
import {
  type FewestMark,
  comparisonConclusion,
  fewestMarks,
  orderComparison,
  rejectsEveryGood,
} from '../../domain/comparisonOrder';
import { judgesQuality } from '../../domain/tasks';
import { reviewNote, reviewsMost } from '../../domain/reviewCount';
import { differenceFrom } from '../../domain/training';
import { training as M } from '../../messages';
import { record as R } from '../../messages.record';
import { operation as O } from '../../messages.operation';
import { rounds as W } from '../../messages.rounds';
import { classReview } from '../../messages.routing';
import { ComparisonPhotos } from './ComparisonPhotos';
import { TimingCell } from './ModelTimingView';

/**
 * 모델 나란히 보기. 미검(불량을 합격으로 판정)을 첫 칸에 두고, 과검·재검·시간·크기를 이어 보인다.
 * 양품을 모두 불량으로 본 모델은 붉은 표시를 달고 맨 아래에 둔다 (순위를 매기지 않는 비교에서는 표시만 단다).
 * 검증 사진 숫자(모델을 고르는 데 쓰임)와 시험 사진 숫자(고르는 데 쓰지 않음)를 문장과 표지로 구별한다.
 */
export function ComparisonView({
  project,
  comparison: c,
  items,
  catalogue,
  activeModelId,
  onDesignate,
  onReady,
  onClose,
}: {
  project: Project;
  comparison: ModelComparison;
  items: ModelListItem[];
  catalogue: CatalogueModel[] | undefined;
  activeModelId: string | null;
  onDesignate: (model: ModelListItem) => void;
  onReady: (node: HTMLHeadingElement | null) => void;
  onClose: () => void;
}) {
  const inspect = useRef<(modelId: string) => void>(null);
  const showWrong = c.models.some((r) => r.wrong != null);
  const incomplete = c.models.some((r) => !!r.failed);
  const showInspection = incomplete || c.models.some((r) => r.missed != null);
  // 놓친 불량을 재지 않았다고 종류 분류가 되지는 않는다.
  const sorting = showWrong && !showInspection && !judgesQuality(project);
  const classification =
    showInspection && c.models.some((m) => m.photos?.some((p) => p.prediction));
  const sameSet =
    Boolean(c.photoIdsHash) &&
    c.models.every(
      (r) =>
        (r.total ?? c.total) === c.total && (r.photoIdsHash ?? c.photoIdsHash) === c.photoIdsHash,
    );
  const sameTruth =
    sameSet && (incomplete || c.rankingAllowed !== false) && !c.differentLabelPhotos;
  const {
    noDefects,
    noGood,
    ranked: eligible,
  } = comparisonEvidence(c.photos, c.total, showInspection, sameTruth);
  const ranked = eligible && !incomplete;
  const everyGood = showInspection
    ? rejectsEveryGood(c.models, sameTruth ? c.photos : null, c.total)
    : new Map<string, number>();
  const rows = ranked ? orderComparison(c.models, everyGood, sorting) : c.models;
  // 첫 칸이 같은 모델이 여럿이면 "공동 최소"로 함께 표시한다 (첫 행만 낫다고 읽히지 않게).
  // 순서와 차이는 유지하되, 오분류한 불량이 있거나 장수를 모를 때 '최소'를 강조하지 않는다.
  const highlight =
    !classification || rows.every((r) => classificationCounts(r, c.total)?.errors === 0);
  const marks =
    ranked && highlight ? fewestMarks(rows, everyGood, sorting) : new Map<string, FewestMark>();
  const paired = rows.filter((r) => r.photos?.length).length >= 2;
  const byWrong = !showInspection;
  const basis =
    c.differentLabelPhotos && c.differentLabelPhotos > 0
      ? R.compare.differentLabels(c.differentLabelPhotos, c.usedForSelection, classification)
      : c.comparability === 'same_manifest'
        ? R.compare.sameManifest
        : c.comparability === 'same_photos'
          ? R.compare.samePhotos(c.usedForSelection)
          : null;
  const totals = rows.map((r) => `${r.total ?? c.total}장`).join(' · ');
  const name = (id: string) => {
    const item = items.find((i) => i.id === id);
    return item ? modelTitle(item, catalogue) : M.modelByNumber(modelNumber(id));
  };
  const numbered = (id: string) => `${name(id)} · ${M.modelNumber(modelNumber(id))}`;
  const mostlyReview =
    noDefects || sorting ? [] : rows.filter((r) => reviewsMost(r, r.total ?? c.total));
  // 차이는 운영 모델이 비교에 들어 있을 때만 참고로 보인다.
  const base = ranked ? rows.find((r) => r.modelId === activeModelId) : undefined;
  const diff = (
    row: CandidateValidation,
    pick: (m: CandidateValidation) => number | null,
  ): string | null => {
    const value = pick(row);
    if (!base || row.modelId === base.modelId || value === null) return null;
    const d = differenceFrom(value, pick(base));
    if (d === null) return null;
    return d === 0 ? M.diffSame : d < 0 ? M.diffLess(-d) : M.diffMore(d);
  };
  // 모든 모델에 같은 불량 장수는 표 머리에 한 번만 적는다.
  const facts = classification ? rows.map((r) => classificationCounts(r, c.total)?.defects) : [];
  const defects = facts[0] && facts.every((n) => n === facts[0]) ? facts[0] : null;
  const ending = noDefects
    ? M.compareNoDefects
    : noGood
      ? M.compareNoGood
      : ranked
        ? comparisonConclusion(rows, everyGood, numbered, defects, sorting)
        : M.conclusionNone;
  return (
    <Card pad className="stack comparison">
      <div className="row between">
        <h3 ref={onReady} tabIndex={-1} className="compare-feedback">
          {M.compareTitle}{' '}
          <Pill {...(c.usedForSelection ? { tone: 'warn' as const } : {})}>
            {c.usedForSelection ? M.badgeVal : M.badgeTest}
          </Pill>
        </h3>
        <Button size="sm" onClick={onClose}>
          {M.compareClose}
        </Button>
      </div>
      <p data-testid="compare-conclusion">
        <strong>{ending}</strong>
      </p>
      {c.usedForSelection && <p className="small warn-text">{M.compareSplitVal(c.total)}</p>}
      {basis && (c.rankingAllowed === false || !!c.differentLabelPhotos) && (
        <p className="small warn-text" role="note">
          {basis}
        </p>
      )}
      {!c.photoIdsHash ? (
        <p className="small muted">{M.compareNoHash}</p>
      ) : !sameSet ? (
        <WarningBox tone="warn" title={M.compareDifferentSet(totals)} body="" />
      ) : null}
      <div className="table-scroll">
        <table className="data-table comparison-summary">
          <caption className="sr">{M.compareCaption}</caption>
          <thead>
            <tr>
              <th scope="col">{M.colModel}</th>
              {showInspection && (
                <th scope="col" className="num">
                  {classification ? M.compareClassificationHead : M.colMissed}
                  {defects && <div>{M.compareDefects(defects, c.usedForSelection)}</div>}
                </th>
              )}
              {showInspection && (
                <th scope="col" className="num">
                  {M.colFalse}
                </th>
              )}
              {!sorting && (
                <th scope="col" className="num">
                  {M.colPersonReview}
                </th>
              )}
              {showWrong && (
                <th scope="col" className="num">
                  {M.colWrong}
                </th>
              )}
              <th scope="col" className="num">
                {M.colMs}
              </th>
              <th scope="col" className="num">
                {M.colSize}
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const item = items.find((i) => i.id === r.modelId);
              const mark = marks.get(r.modelId);
              const rejected = everyGood.get(r.modelId);
              return (
                <tr key={r.modelId} className={marks.has(r.modelId) ? 'best' : undefined}>
                  <th scope="row">
                    <Link
                      className="link"
                      to={`/p/${project.id}/result/model/${encodeURIComponent(r.modelId)}`}
                    >
                      {name(r.modelId)}
                      <span className="sr"> 결과 보기</span>
                    </Link>
                    <br />
                    <span className="small muted">{M.modelNumber(modelNumber(r.modelId))}</span>
                    <div>
                      {r.modelId === activeModelId && (
                        <ModelStanding
                          project={project}
                          modelId={r.modelId}
                          item={item}
                          operating
                        />
                      )}
                      {r.modelId !== activeModelId &&
                        project.access &&
                        !project.access.canDesignate &&
                        O.designationLimited}
                      {r.modelId !== activeModelId &&
                        (!project.access || project.access.canDesignate) && (
                          <Button
                            size="sm"
                            onClick={() => item && onDesignate(item)}
                            disabled={!item}
                          >
                            {pretrainingBlocks(item) || item?.inspectionRefusal
                              ? O.checkRestriction
                              : O.designate}
                          </Button>
                        )}
                    </div>
                    {!!r.failed && (
                      <div className="small warn-text">{M.boxLimitUnscored(r.failed)}</div>
                    )}
                    {rejected !== undefined && (
                      <>
                        {' '}
                        <Pill tone="bad">{W.compare.everyGood(rejected)}</Pill>
                      </>
                    )}
                    {mark && (
                      <>
                        {' '}
                        <Pill>
                          {mark.first === 'alone'
                            ? byWrong
                              ? M.rowBestWrong
                              : M.rowBest
                            : byWrong
                              ? M.rowTiedWrong
                              : M.rowTied}
                        </Pill>
                      </>
                    )}
                    {mark?.tieBreak && !mark.partial && (
                      <>
                        {' '}
                        <Pill>
                          {mark.tieBreak === 'rejects'
                            ? W.compare.fewestRejects
                            : mark.tieBreak === 'work'
                              ? M.rowTieBrokenWork
                              : M.rowTieBroken}
                        </Pill>
                      </>
                    )}
                  </th>
                  {classification ? (
                    <ClassificationCount
                      row={r}
                      comparison={c}
                      shared={defects !== null}
                      diff={noDefects ? null : diff(r, (m) => m.missed)}
                      onInspect={
                        paired && c.photos?.length ? () => inspect.current?.(r.modelId) : null
                      }
                    />
                  ) : (
                    showInspection && (
                      <Count
                        value={noDefects ? null : r.missed}
                        miss
                        diff={noDefects ? null : diff(r, (m) => m.missed)}
                      />
                    )
                  )}
                  {showInspection && (
                    <Count
                      value={noGood ? null : r.falseRejects}
                      diff={noGood ? null : diff(r, (m) => m.falseRejects)}
                    />
                  )}
                  {!sorting && (
                    <Count
                      value={r.review}
                      note={reviewNote(r, r.total ?? c.total)}
                      diff={diff(r, (m) => m.review)}
                    />
                  )}
                  {showWrong && <Count value={r.wrong} diff={diff(r, (m) => m.wrong)} />}
                  <td className="num">
                    {/* 잰 장치·사진 크기가 없는 시간은 보이지 않는다 */}
                    <div className="comparison-timing">
                      {r.timing ? (
                        <>
                          <TimingCell timing={r.timing} />
                          <span className="small muted">
                            {M.comparisonTimed} ·{' '}
                            <time dateTime={r.timing.measuredAt}>
                              {formatDateTime(r.timing.measuredAt) ?? r.timing.measuredAt}
                            </time>
                          </span>
                        </>
                      ) : (
                        <span className="small muted">{M.msNone}</span>
                      )}
                      {item?.timing &&
                        (item.timing.measuredAt !== r.timing?.measuredAt ||
                          item.timing.source !== r.timing?.source ||
                          item.timing.medianMs !== r.timing?.medianMs) && (
                          <details className="small">
                            <summary>{M.otherTiming}</summary>
                            <TimingCell timing={item.timing} archived />
                            <span className="muted">
                              {formatDateTime(item.timing.measuredAt) ?? item.timing.measuredAt}
                            </span>
                          </details>
                        )}
                    </div>
                  </td>
                  <td className="num">{formatModelSize(r.sizeBytes)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <Fold summary={M.compareNotes}>
        <div className="stack small muted">
          <p>
            {c.usedForSelection ? M.bannerVal : M.bannerTest}{' '}
            {!c.usedForSelection && `${M.compareSplitTest(c.total)} ${M.compareAfterChoice}`}
          </p>
          {basis && c.rankingAllowed !== false && !c.differentLabelPhotos && <p>{basis}</p>}
          {c.usedForPassPolicy && !c.usedForSelection && <p>{M.comparePolicy}</p>}
          <p>
            {sameSet && M.compareOwn(c.total)}{' '}
            {ranked
              ? sorting
                ? M.compareClassificationOrder
                : classification
                  ? W.compare.criterionOrder
                  : W.compare.order
              : ''}
            {ranked && everyGood.size > 0 && ` ${W.compare.lastPlace}`}
          </p>
          {classification && !noDefects && <p>{M.compareClassificationMiss}</p>}
          {base && rows.length > 1 && <p>{M.diffBaseNote}</p>}
          {mostlyReview.length > 0 && (
            <p>
              {mostlyReview
                .map((r) =>
                  W.compare.reviewMostly(numbered(r.modelId), r.review, r.total ?? c.total),
                )
                .join(' ')}{' '}
              {W.compare.reviewAdvice}
            </p>
          )}
          <p>{M.timeNote}</p>
        </div>
      </Fold>
      {c.photos && c.photos.length > 0 && (
        <ComparisonPhotos
          inspect={inspect}
          photos={c.photos}
          sorting={sorting}
          anomaly={project.task === 'anomaly'}
          {...(!sameTruth && c.models[0]
            ? { truthSource: M.modelByNumber(modelNumber(c.models[0].modelId)) }
            : {})}
          models={rows.map((r) => ({
            id: r.modelId,
            name: `${M.modelNumber(modelNumber(r.modelId))} · ${name(r.modelId)}`,
            calls: r.photos,
          }))}
        />
      )}
    </Card>
  );
}

function ClassificationCount({
  row,
  comparison,
  shared,
  diff,
  onInspect,
}: {
  row: CandidateValidation;
  comparison: ModelComparison;
  /** 불량 장수가 모든 모델에 같아 표 머리에 이미 있다 */
  shared: boolean;
  diff: string | null;
  onInspect: (() => void) | null;
}) {
  const facts = classificationCounts(row, comparison.total);
  if (!facts)
    return (
      <td className="small warn-text">
        {classReview.count(null)}
        <br />
        {classReview.criterion} {M.compareNoEvidence}
      </td>
    );
  const available = row.photos?.filter((p) => p.misclassifiedDefect).length === facts.errors;
  return (
    <td>
      <div className={`compare-class-count small${facts.errors ? ' warn-text' : ''}`}>
        {!shared && <span>{M.compareDefects(facts.defects, comparison.usedForSelection)}</span>}
        <strong>{classReview.count(facts.errors)}</strong>
        <span>
          {classReview.criterion} {M.countOf(facts.missed)}
        </span>
        {diff && <span className="diff">{diff}</span>}
        {!!facts.errors &&
          (available && onInspect ? (
            <Button size="sm" onClick={onInspect}>
              {classReview.inspect}
            </Button>
          ) : (
            <span>{classReview.unavailable}</span>
          ))}
        {!!facts.errors && facts.missed === 0 && <span>{classReview.reviewed}</span>}
      </div>
    </td>
  );
}

/** 모델 자신의 개수(큰 숫자, 0 이상)와, 있으면 운영 모델과의 차이(작은 참고 글자) */
function Count({
  value,
  miss,
  note,
  diff,
}: {
  value: number | null;
  miss?: boolean;
  note?: string | null;
  diff: string | null;
}) {
  return (
    <td className={`num${miss && value ? ' miss' : ''}`}>
      {value === null ? (
        <span className="small muted">{M.compareNoEvidence}</span>
      ) : (
        M.countOf(value)
      )}
      {note && (
        <>
          <br />
          <span className="small muted">{note}</span>
        </>
      )}
      {diff && (
        <>
          <br />
          <span className="small muted diff">{diff}</span>
        </>
      )}
    </td>
  );
}
