import { UnseenComparison } from './UnseenComparison';
import { ModelReading } from '../result/ModelReading';
import { pretrainingBlocks, recordedPretraining } from '../../domain/denseReading';
import { weak as W } from '../../messages.weak';
import { ModelDelete, PendingModelCleanup } from './ModelDelete';
import { Fragment, useCallback, useId, useRef, useState, type ReactNode, type Ref } from 'react';
import { Link, useLocation } from 'react-router-dom';
import type { UseQueryResult } from '@tanstack/react-query';
import {
  ApiError,
  isPatchModel,
  useCompareModels,
  useDeleteModel,
  type CatalogueModel,
  type ModelList,
  type ModelListItem,
  type Project,
  useApi,
  useProject,
} from '../../api';
import { Button } from '../../components/Button';
import { ConfirmDialog } from '../../components/Dialogs';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { Fold } from '../../components/Fold';
import { Pill } from '../../components/Tag';
import { SynthesisRecordView } from '../result/SynthesisRecord';
import { ModelDescriptionForm } from './ModelDescriptionForm';
import { useFieldLimit } from '../operation/useFieldLimit';
import { evidencePath } from '../result/PassEvidence';
import { useModelDescriptions, type ModelEditor } from './useModelDescriptions';
import {
  comparisonIds,
  modelName,
  modelNumber,
  modelTitle,
  numberedModelTitle,
} from '../../domain/modelNames';
import { SupportIds, seesSupportIds } from '../../components/SupportIds';
import { useNarrow } from '../../useNarrow';
import {
  comparable,
  usableModel,
  comparisonGroups,
  hasComparison,
  hasComparisonGroup,
  isFastClassifier,
  isKnownSetting,
  listedFigures,
  metricLine,
  recordedSorting,
  recordedWeights,
  secondsText,
  settingLabel,
  settingValue,
  comparisonTestCount,
  unreportedTestCount,
} from '../../domain/training';
import { useAcceleration } from '../../api/accelerationHooks';
import { formatUnix } from '../../domain/format';
import { standingOf } from '../../domain/standing';
import { sessionReuseText } from '../../domain/sessionReuse';
import { missCounts as MC, result, training as M } from '../../messages';
import { NoInspectionModel } from '../operation/BeforeDesignation';
import { ModelInputHold } from '../result/ModelInputHold';
import { modelInputBlocked } from '../../domain/tasks';
import { ComparisonView } from './ComparisonView';
import { ModelRecord, isLegacyModel, stageText } from '../result/ModelRecord';
import { record as R } from '../../messages.record';
import { result2 } from '../../messages.result2';
import { operation as O } from '../../messages.operation';
import { sfResult } from '../../messages.sfResult';
import { DesignateDialog } from '../operation/DesignateDialog';
import { OperatingPill, operatingStopped } from '../operation/FilesChangedNotice';
import { useDesignationHistory } from '../operation/DesignationHistory';
import { operatePath } from '../operation/paths';
import { ModelTimingDetails } from './ModelTimingView';
import { ModelCurves } from './TrainingCurves';

/** 완료한 모델: 만든 때, 분할 기호, 기록된 설정, 운영 모델 지정(확인 창), 비교, 지정 이력 */
export function ModelsPanel({
  project,
  models,
  catalogue,
  sheet,
}: {
  sheet?: ReactNode;
  project: Project;
  models: UseQueryResult<ModelList>;
  catalogue: CatalogueModel[] | undefined;
}) {
  const [designating, setDesignating] = useState<ModelListItem | null>(null);
  const [holdout, setHoldout] = useState<{
    ids: string[];
    pendingNumbers: string[];
    used: boolean;
  } | null>(null);
  const { field, unseen: unseenApi } = useApi();
  const editorFor = useModelDescriptions(project.id);
  const compare = useCompareModels(project.id);
  // 목록을 표와 카드 사이에서 바꿔도 서버 응답과 검사로 가는 링크를 해당 모델에 남깁니다.
  const remove = useDeleteModel(project.id);
  const compareButton = useRef<HTMLButtonElement>(null);
  const firstPick = useRef<HTMLInputElement>(null);
  const designationOrigin = useRef<HTMLElement | null>(null);
  const focusFeedback = useCallback((node: HTMLElement | null) => {
    if (!node) return;
    // 확인 창이 닫힌 뒤 표시합니다. 응답을 기다리며 다른 곳으로 옮긴 초점은 유지합니다.
    requestAnimationFrame(() => {
      if (!node.isConnected) return;
      const active = document.activeElement;
      if (active !== document.body && active !== compareButton.current) return;
      node.focus({ preventScroll: true });
      node.scrollIntoView({ block: 'start' });
    });
  }, []);
  const location = useLocation();
  const linked = comparisonIds(
    new URLSearchParams(location.search).get('compare')?.split(',') ?? [],
  );
  const compareLatest =
    !!linked || (location.state as { compareLatest?: boolean } | null)?.compareLatest;
  // 도우미의 링크는 선택만 복구합니다. 비교를 실행하거나 편집 중인 모델 설명을 지우지 않습니다.
  const [manual, setManual] = useState<{ key: string; ids: string[] }>();
  const manualPick = manual?.key === location.key ? manual.ids : undefined;
  const setPicked = (ids: string[]) => setManual({ key: location.key, ids });
  const [open, setOpen] = useState<string | null>(null);
  const history = useDesignationHistory({
    projectId: project.id,
    canDesignate: !project.access || !!project.access.canDesignate,
  });
  const key = `mv-hide-candidates:${project.id}`;
  const [filter, setFilter] = useState<{ key: string; hide: boolean }>();
  const hideCandidates = filter?.key === key ? filter.hide : savedFilter(key);
  function setHideCandidates(hide: boolean) {
    setFilter({ key, hide });
    try {
      sessionStorage.setItem(key, hide ? '1' : '0');
    } catch {
      // 저장소가 닫혀 있어도 현재 목록에서는 바꿀 수 있다.
    }
  }
  const filterHint = useId();
  const active = models.data?.activeModelId ?? null;
  // 이력이 오기 전에 직전 모델을 숨기거나 되돌리기 단추가 뒤늦게 끼어들지 않게 한다.
  const waitingHistory = !!active && history.loading;
  const all = waitingHistory ? [] : (models.data?.items ?? []);
  const limit = useFieldLimit(project, active);
  // 목록을 연 뒤 다른 사람이 다시 학습하거나 지정해도 비교할 두 모델은 바꾸지 않습니다.
  const [entry] = useState(() => ({
    active: project.activeModelId,
    latest: project.latestModelId,
  }));
  // 두 모델이 목록에 모두 남아 있을 때만 선택한다. 비교 묶음 점검은 직접 고른 때와 같다.
  const pair =
    compareLatest &&
    entry.active &&
    entry.latest &&
    entry.active !== entry.latest &&
    all.some((m) => m.id === entry.active && usableModel(m)) &&
    all.some((m) => m.id === entry.latest && usableModel(m))
      ? [entry.active, entry.latest]
      : [];
  // 삭제하거나 사용이 보류된 모델은 고른 수와 비교 요청 양쪽에서 제외한다.
  const requested = manualPick ?? linked ?? pair;
  const picked = requested.filter((id) => all.some((m) => m.id === id && usableModel(m)));
  const removedPicks = requested.length - picked.length;
  const selected = project.latestAutoModelId;
  // 운영·자동 학습에서 고른 모델이나 직접 비교에 넣은 모델은 후보를 숨겨도 남긴다.
  const isOtherCandidate = (m: ModelListItem) =>
    m.searchId !== null &&
    m.id !== active &&
    m.id !== selected &&
    m.id !== history.previous &&
    m.id !== history.active;
  const filtered = all.filter((m) => !isOtherCandidate(m) || picked.includes(m.id));
  const candidateCount = active && active !== history.active ? 0 : all.length - filtered.length;
  const items = hideCandidates && (!active || active === history.active) ? filtered : all;
  // 같은 분할 기록(digest)에 기호를 붙인다
  const groups = comparisonGroups(all);
  const comparableGroup = hasComparisonGroup(items);
  const hiddenGroup = !comparableGroup && hideCandidates && hasComparisonGroup(all);
  const multiple = items.filter(usableModel).length >= 2;
  const canCompare = comparable(items, picked);
  const missingRecords = items.filter((item) => usableModel(item) && !item.splitDigest?.trim());
  const mixed = picked.length >= 2 && !canCompare && picked.length <= 5;
  let lead: string = M.modelsLead;
  let hint: string = picked.length < 2 ? M.comparePick : '';
  if (!comparableGroup) {
    lead = hiddenGroup
      ? M.showComparisonGroup
      : missingRecords.length
        ? M.compareMissingGroup
        : M.noComparisonGroup;
    hint = hiddenGroup ? '' : M.prepareComparison;
  }
  if (picked.length === 1 && comparableGroup) {
    if (hasComparison(items, picked[0]!)) hint = M.compareOneMore;
    else if (hideCandidates && hasComparison(all, picked[0]!)) hint = M.showComparisonGroup;
    else hint = M.compareNoPartner;
  }
  if (
    !manualPick &&
    !linked &&
    pair.length === 2 &&
    canCompare &&
    active === entry.active &&
    project.latestModelId === entry.latest
  )
    lead = M.compareLatest;
  if (missingRecords.some((item) => picked.includes(item.id))) hint = M.compareMissingRecord;
  else if (mixed) hint = M.compareDifferent;
  // 같은 비교 묶음의 상대가 없을 때: 고정한 평가 사진의 비교는 묶음이 달라도 할 수 있다.
  const fixedPhotos =
    !!field &&
    !canCompare &&
    (mixed || !hasComparisonGroup(all) || (picked.length === 1 && !hasComparison(all, picked[0]!)));
  const latestId = selected ?? all.find((i) => i.searchId === null)?.id ?? null;
  const inList = !!active && all.some((item) => item.id === active);
  const narrow = useNarrow(960);
  const support = seesSupportIds(project);
  const requestDesignation = (model: ModelListItem) => {
    const activeElement = document.activeElement;
    designationOrigin.current = activeElement instanceof HTMLElement ? activeElement : null;
    setDesignating(model);
  };
  const requestComparison = () => {
    const pending = all.filter((item) => picked.includes(item.id) && comparisonTestCount(item));
    if (pending.length)
      setHoldout({
        ids: picked,
        pendingNumbers: pending.map((item) => M.modelNumber(modelNumber(item.id))),
        used: pending.some((item) => item.testPhotoUses?.length),
      });
    else compare.mutate(picked);
  };
  const columns = figureColumns(items);
  const rowProps = (m: ModelListItem): RowProps => ({
    projectId: project.id,
    task: project.task,
    item: m,
    editor: editorFor(m),
    remove,
    group: m.splitDigest ? (groups.get(m.splitDigest) ?? null) : null,
    catalogue,
    support,
    designated: m.id === active,
    previous: m.id === history.previous,
    back: m.id === active && active === history.active ? history.back : null,
    columns,
    stopped: m.id === active && (operatingStopped(project) || !!m.filesUnreadable),
    latest: m.id === latestId,
    checked: picked.includes(m.id),
    pickRef: m.id === picked[0] ? firstPick : null,
    expanded: open === m.id,
    disabledPick:
      !usableModel(m) || compare.isPending || (!picked.includes(m.id) && picked.length >= 5),
    onPick: (on) => {
      compare.reset();
      setPicked(on ? [...picked, m.id] : picked.filter((x) => x !== m.id));
    },
    onToggle: () => setOpen(open === m.id ? null : m.id),
    onActive:
      !project.access || project.access.canDesignate ? () => requestDesignation(m) : undefined,
  });

  if (
    unseenApi &&
    picked.length < 2 &&
    ['goodbad', 'anomaly', 'location', 'segmentation'].includes(project.task)
  ) {
    // 학습 입력 기록이 없는 모델은 무엇을 학습했는지 알 수 없어 서버가 이 비교도 하지 않는다.
    const known = items.filter((m) => usableModel(m) && !isLegacyModel(m));
    const first = known.find((m) => m.id === picked[0]);
    if (known.length >= 2 && (first || !picked.length))
      hint = !first
        ? '학습 사진이 달라도 두 모델을 선택하면 학습하지 않은 사진을 확인할 수 있습니다.'
        : first.splitDigest?.trim()
          ? '기호가 다른 모델을 하나 더 선택하면 두 모델이 학습하지 않은 사진으로 비교할 수 있습니다.'
          : '하나 더 선택하면 두 모델이 학습하지 않은 사진으로 비교할 수 있습니다.';
  }
  const unseen =
    picked.length === 2 &&
    (['location', 'segmentation'].includes(project.task) ||
      !canCompare ||
      (compare.error instanceof ApiError && compare.error.code === 'different_split')) &&
    !!unseenApi;
  const comparison = (
    <>
      {multiple && (
        <div className={picked.length && !compareLatest ? 'row model-pickbar' : 'row'}>
          <Button
            ref={compareButton}
            variant={compareLatest && canCompare && !compare.data ? 'primary' : 'default'}
            disabled={!canCompare || compare.isPending}
            aria-busy={compare.isPending}
            onClick={requestComparison}
          >
            {compare.isPending ? M.comparing : M.compare}
          </Button>
          {picked.length > 0 && (
            <>
              <span className="small" aria-live="polite" aria-atomic="true">
                {M.compareSelected(picked.length)}
              </span>
              <Button
                size="sm"
                variant="ghost"
                disabled={compare.isPending}
                onClick={() => {
                  firstPick.current?.focus({ preventScroll: true });
                  firstPick.current?.scrollIntoView({ block: 'center' });
                  compare.reset();
                  setPicked([]);
                }}
              >
                {M.compareClear}
              </Button>
            </>
          )}
          {hint && !unseen && <span className="small muted">{hint}</span>}
          {fixedPhotos && (
            <span className="small muted" data-testid="compare-fixed-photos">
              <Link to={operatePath(project.id, 'model/field') + '#compare'}>
                {sfResult.fixedPhotos.link}
              </Link>{' '}
              {sfResult.fixedPhotos.note}
            </span>
          )}
        </div>
      )}
      {project.task === 'reading' && !unseen && (
        <p className="small muted">
          문자 읽기는 정답 문자열로 양품과 불량을 구분할 수 없어 학습하지 않은 사진으로 비교하지
          않습니다.
        </p>
      )}
      {unseen && <UnseenComparison projectId={project.id} models={picked} view="models" />}
      {compare.isPending && (
        <p ref={focusFeedback} tabIndex={-1} role="status" className="small muted compare-feedback">
          {compare.stage === 'waiting'
            ? R.compare.waiting
            : compare.stage === 'evaluating'
              ? R.compare.evaluating
              : stageText(null, M.compareSlow)}
        </p>
      )}
      {compare.isError && !unseen && (
        <p ref={focusFeedback} tabIndex={-1} role="alert" className="form-error compare-feedback">
          {compare.error instanceof ApiError ? compare.error.message : M.compareFailed}
        </p>
      )}
      {compare.data &&
        compare.variables?.length === picked.length &&
        compare.variables.every((id) => picked.includes(id) && all.some((m) => m.id === id)) && (
          <ComparisonView
            project={project}
            comparison={compare.data}
            items={all}
            catalogue={catalogue}
            activeModelId={active}
            onDesignate={requestDesignation}
            onReady={focusFeedback}
            onClose={() => {
              compare.reset();
              compareButton.current?.focus({ preventScroll: true });
              compareButton.current?.scrollIntoView({ block: 'center' });
            }}
          />
        )}
    </>
  );
  return (
    <section aria-labelledby="adv-models" className="stack">
      <div className="row between">
        <h2 id="adv-models">{M.sectionModels}</h2>
        <div className="row small">
          {limit && !operatingStopped(project) && (
            <>
              <Pill tone="warn">{M.passHeld}</Pill>
              <Link className="link" to={evidencePath(project.id)}>
                {M.passHeldLink}
              </Link>
            </>
          )}
          {inList && sheet}
        </div>
      </div>
      {Object.entries(models.data?.pendingCleanup ?? {}).map(([modelId, deletedAt]) => (
        <PendingModelCleanup
          key={modelId + deletedAt}
          projectId={project.id}
          modelId={modelId}
          deletedAt={deletedAt}
        />
      ))}
      {modelInputBlocked(project) && <ModelInputHold project={project} list={false} />}
      {(hiddenGroup || (multiple && lead !== M.modelsLead)) && (
        <p className="small muted">{lead}</p>
      )}
      {models.isSuccess && !waitingHistory && removedPicks > 0 && (
        <p role="status" className="small warn-text">
          {M.compareRemoved(removedPicks)}
        </p>
      )}
      {compareLatest && comparison}
      {(models.isLoading || waitingHistory) && <LoadingBlock text={M.modelsLoading} />}
      {models.isError && (
        <ErrorBlock
          message={models.error instanceof ApiError ? models.error.message : M.modelsFailed}
          onRetry={() => void models.refetch()}
        />
      )}
      {models.data && !waitingHistory && all.length === 0 && (
        <NoInspectionModel project={project} />
      )}
      {all.some(isOtherCandidate) && (
        <div className="row small">
          <label className="check">
            <input
              type="checkbox"
              checked={hideCandidates}
              aria-describedby={filterHint}
              onChange={(e) => setHideCandidates(e.target.checked)}
            />
            {M.hideCandidates}
          </label>
          <span id={filterHint} className="muted">
            {M.keepSelected}
          </span>
        </div>
      )}
      {hideCandidates && candidateCount > 0 && (
        <p className="small muted" role="status">
          {M.candidatesHidden(candidateCount)}
        </p>
      )}
      {items.length > 0 && narrow && (
        <ul className="model-cards" aria-label={M.modelsCaption}>
          {items.map((m) => (
            <ModelCard key={m.id} {...rowProps(m)} />
          ))}
        </ul>
      )}
      {items.length > 0 && !narrow && (
        <div className="table-scroll">
          <table className="data-table model-table min-wide">
            <caption className="sr">{M.modelsCaption}</caption>
            <thead>
              <tr>
                <th scope="col">{M.colPick}</th>
                <th scope="col">{M.colModel}</th>
                {columns.map((label) => (
                  <th key={label} scope="col" className="num">
                    {label}
                  </th>
                ))}
                <th scope="col">{M.colState}</th>
                <th scope="col">
                  <span className="sr">{M.colActions}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {items.map((m) => (
                <ModelRow key={m.id} {...rowProps(m)} />
              ))}
            </tbody>
          </table>
        </div>
      )}
      {items.length > 0 && (
        <Fold summary={M.metricNoteTitle}>
          <p className="small muted">{M.metricNote}</p>
          {all.some((i) => i.metrics.val?.missedLocations || i.metrics.test?.missedLocations) && (
            <p className="small muted">{MC.locationsNote}</p>
          )}
        </Fold>
      )}
      {!compareLatest && comparison}
      {holdout && (
        <ConfirmDialog
          open
          title={M.holdout.title}
          body={`${M.holdout.compare(holdout.pendingNumbers, holdout.used)} ${M.holdout.caution}`}
          keepLabel={M.holdout.cancel}
          confirmLabel={M.holdout.runCompare}
          onOpenChange={(open) => {
            if (!open) setHoldout(null);
          }}
          onConfirm={() => {
            if (
              canCompare &&
              holdout.ids.length === picked.length &&
              holdout.ids.every((id) => picked.includes(id))
            ) {
              compare.mutate(holdout.ids);
            }
          }}
        />
      )}
      <DesignateDialog
        origin={designationOrigin}
        projectId={project.id}
        modelId={designating?.id ?? null}
        modelName={designating ? modelTitle(designating, catalogue) : ''}
        onClose={() => {
          if (designating && unreportedTestCount(designating)) void models.refetch();
          setDesignating(null);
        }}
      />
      {history.section}
    </section>
  );
}

function savedFilter(key: string) {
  try {
    return sessionStorage.getItem(key) === '1';
  } catch {
    return false;
  }
}

interface RowProps {
  /** 이 목록에 둘 숫자 칸의 이름 */
  columns: string[];
  previous: boolean;
  back: ReactNode;
  editor: ModelEditor;
  remove: ReturnType<typeof useDeleteModel>;
  projectId: string;
  task: Project['task'];
  item: ModelListItem;
  catalogue: CatalogueModel[] | undefined;
  group: string | null;
  /** 관리자: 지원 문의용 식별자 접힘을 본다 */
  support: boolean;
  designated: boolean;
  /** 지정한 뒤에 파일이 바뀌어 판정을 멈춘 운영 모델 */
  stopped: boolean;
  latest: boolean;
  checked: boolean;
  pickRef: Ref<HTMLInputElement>;
  expanded: boolean;
  disabledPick: boolean;
  onPick: (on: boolean) => void;
  onToggle: () => void;
  onActive: (() => void) | undefined;
}

/** 이어서 판정할 수 없는 운영 모델은 사진마다 새로 준비한다. */
function FreshSessionNote({ projectId, modelId }: { projectId: string; modelId: string }) {
  const reuse = useAcceleration(projectId, modelId).data?.sessionReuse;
  if (reuse?.state !== 'differs' && reuse?.state !== 'not_shown') return null;
  return <p className="small muted">{sessionReuseText(reuse)}</p>;
}

/** 모델 이름 칸: 결과로 가는 이름 한 줄과 번호·묶음·평가 사진·꼬리표 한 줄. 나머지는 펼친 칸에 둔다. */
function NameCell({
  projectId,
  task,
  item,
  catalogue,
  group,
  designated,
  previous,
  latest,
}: Pick<
  RowProps,
  'projectId' | 'task' | 'item' | 'catalogue' | 'group' | 'designated' | 'previous' | 'latest'
>) {
  const title = modelTitle(item, catalogue);
  const when = formatUnix(item.createdAt);
  const figures = listedFigures(item);
  return (
    <>
      <Link
        className="link model-result-link"
        to={`/p/${projectId}/result/model/${encodeURIComponent(item.id)}`}
      >
        <span className="model-title">
          {when && title.endsWith(when) ? (
            <>
              {title.slice(0, -when.length)}
              <span className="model-stamp">{when}</span>
            </>
          ) : (
            title
          )}
        </span>
        <span className="sr"> {M.openResult}</span>
      </Link>
      <div className="small muted model-facts">
        <span className="model-fact">{M.modelNumber(modelNumber(item.id))}</span>
        {!title.endsWith(when ?? '') && <span className="model-fact">{when}</span>}
        <span className="model-fact">{group ? M.splitGroup(group) : M.splitUnknown}</span>
        {figures && !item.evaluationRequired && (
          <span className="model-fact">{M.evaluatedOn(figures.split, figures.total)}</span>
        )}
        {previous && !designated && <span className="model-fact">{M.previousOperating}</span>}
        {designated && item.learningCheckFailed && (
          <span className="model-fact warn-text" title={R.learningCheckFailed}>
            {M.state.unchecked}
          </span>
        )}
        {latest && <span className="model-fact">{item.searchId ? O.autoSelected : M.latest}</span>}
        {item.searchId !== null && !designated && (
          <span className="model-fact" title={M.candidateTagNote}>
            {M.candidateTag}
          </span>
        )}
        {/* 시험 사진을 이미 썼다는 사실은 이 모델의 시험 성적을 읽는 조건이다. 펼치지 않아도 보인다. */}
        {!!item.testPhotoUses?.length && (
          <span className="model-fact warn-text">{M.holdout.uses(item.testPhotoUses)}</span>
        )}
      </div>
      {item.note && <span className="small muted note-line">{item.note}</span>}
      {!item.filesUnreadable && (
        <ModelReading projectId={projectId} modelId={item.id} task={task} warningOnly />
      )}
    </>
  );
}

/**
 * 한 모델의 상태는 하나만 보인다. 결과 화면의 첫 카드와 같은 순서(domain/standing)로 가장 무거운 것이 이기고,
 * 이유와 할 일은 펼친 칸에 둔다. 파일이나 사진 형식 때문에 판단할 것이 없는 모델은 그 사실만 말한다.
 */
function ModelState({
  item,
  designated,
  stopped,
}: Pick<RowProps, 'item' | 'designated' | 'stopped'>) {
  if (item.inputFormatBlocked)
    return (
      <Pill tone="warn" title={result.inputHold.reason}>
        {result.inputHold.tag}
      </Pill>
    );
  if (designated && stopped) return <OperatingPill stopped />;
  const use = item.modelUse;
  const refusal = item.inspectionRefusal;
  // 읽지 못한 평가는 모델이 약하다는 뜻이 아니다.
  const forbidden =
    use?.code === 'not_usable'
      ? { text: use.name, title: use.sentence }
      : refusal && {
          text:
            refusal.reason === 'evaluation_unreadable'
              ? M.state.refused
              : result2.decision.badge.improve,
          title: refusal.message,
        };
  if (designated)
    return forbidden ? (
      <Pill tone="warn" title={forbidden.title}>
        {M.state.replace}
      </Pill>
    ) : (
      <OperatingPill stopped={false} />
    );
  if (item.filesUnreadable) return <Pill tone="bad">{M.state.unreadable}</Pill>;
  const { reason } = standingOf<{ text: string; title?: string }>({
    forbidden,
    held: item.evaluationRequired && { text: R.reevaluateFirst(item.evaluationRequired) },
    limited: pretrainingBlocks(item) && {
      text: M.state.refused,
      title: `${result2.decision.trialOnly}.`,
    },
    warned: item.learningCheckFailed
      ? { text: M.state.unchecked, title: R.learningCheckFailed }
      : use && use.code !== 'usable' && { text: use.name, title: use.sentence },
  });
  if (reason)
    return (
      <Pill tone="warn" {...(reason.title ? { title: reason.title } : {})}>
        {reason.text}
      </Pill>
    );
  // 서버가 사용 판단을 내지 않은 것과 평가한 기록이 없는 것은 다르다.
  if (!use)
    return (
      <span className="small muted">{listedFigures(item) ? M.state.unjudged : M.state.none}</span>
    );
  return <Pill title={use.sentence}>{use.name}</Pill>;
}

interface FigureCell {
  label: string;
  value: number | null;
  of: number | null;
  warn?: boolean;
  /** 숫자만 보면 놓치는 사실: 위치를 못 찾은 사진, 이전 평가에서 놓친 불량 */
  note?: string | null;
}

/**
 * 목록에 둘 숫자 칸. 종류 분류에는 놓친 불량이 없으므로 오분류 한 칸이다. 과검출은 서버가 어느 모델에도 주지 않으면
 * 칸을 두지 않는다. 평가한 모델마다 미측정이라고 하면 사실과 다르다.
 */
function figureColumns(items: ModelListItem[]) {
  if (items.length > 0 && items.every(recordedSorting)) return [M.colWrong];
  const overcalls = items.some((item) => listedFigures(item)?.falseRejects != null);
  return [MC.missed, ...(overcalls ? [M.colOvercalls] : []), M.colReview];
}

function figureCells(item: ModelListItem, columns: string[]): FigureCell[] {
  const f = listedFigures(item);
  const note = f?.earlierMissed
    ? `${M.earlierMetric} · ${M.countOf(f.earlierMissed)}`
    : f?.missedLocations
      ? MC.locationsShort(f.missedLocations)
      : null;
  const cells: FigureCell[] = [
    { label: M.colWrong, value: f?.wrong ?? null, of: f?.total ?? null },
    { label: MC.missed, value: f?.missed ?? null, of: f?.missedOf ?? null, warn: true, note },
    { label: M.colOvercalls, value: f?.falseRejects ?? null, of: f?.falseOf ?? null },
    { label: M.colReview, value: f?.review ?? null, of: f?.total ?? null },
  ];
  return cells.filter((cell) => columns.includes(cell.label));
}

/** 숫자 칸. 아는 분모를 함께 적고, 기록이 없으면 0이 아니라 미측정이라고 한다. */
function Figure({ value, of, warn, note }: Omit<FigureCell, 'label'>) {
  return (
    <>
      {value === null ? (
        <span className="small muted">{M.compareNoEvidence}</span>
      ) : (
        <span className={warn && value ? 'miss' : undefined}>
          <b>{of === null ? M.countOf(value) : value.toLocaleString('ko-KR')}</b>
          {of !== null && <span className="small muted"> / {M.countOf(of)}</span>}
        </span>
      )}
      {note && <div className="small warn-text">{note}</div>}
    </>
  );
}

/** 장수는 그 앞의 항목과, 사용 목적은 한 구절씩 같이 넘긴다. */
function MetricLine({ children, warn = false }: { children: string; warn?: boolean }) {
  return (
    <span className={warn ? 'metric-line small warn-text' : 'metric-line'}>
      {children.split(/(?<=:|·) /).map((part, index) => (
        <Fragment key={index}>
          {index > 0 && ' '}
          <span className="metric-part">{part}</span>
        </Fragment>
      ))}
    </span>
  );
}

export function Metrics({ item }: { item: ModelListItem }) {
  if (item.inspectionRefusal?.reason === 'evaluation_unreadable')
    return <MetricLine warn>{item.inspectionRefusal.message}</MetricLine>;
  if (item.filesUnreadable) return <span className="muted">{M.metricUnmeasured}</span>;
  if (item.currentEvaluation)
    return <MetricLine>{R.currentEvaluation(item.currentEvaluation)}</MetricLine>;
  const again = item.evaluationRequired;
  const val = metricLine('val', item.metrics.val);
  const test = metricLine('test', item.metrics.test);
  const testFirst = (item.metrics.test?.missed ?? -1) >= (item.metrics.val?.missed ?? -1);
  const unreported = comparisonTestCount(item);
  const measured = item.metrics.val?.missed != null || item.metrics.test?.missed != null;
  return (
    <>
      {again && (
        <MetricLine warn>{`${R.reevaluateFirst(again)}: ${R.reevaluateWhy(again)}`}</MetricLine>
      )}
      {(testFirst ? [test, val] : [val, test]).map((line) =>
        line ? <MetricLine key={line}>{line}</MetricLine> : null,
      )}
      {unreported > 0 && (
        <MetricLine warn>{M.holdout.record(unreported, !!item.testPhotoUses?.length)}</MetricLine>
      )}
      {!measured && !again && (
        <span className="metric-line muted">
          {recordedSorting(item) ? M.metricSorting : M.metricUnmeasured}
        </span>
      )}
    </>
  );
}

/** 지정 단추(권한이 없으면 그 까닭)와 펼치기 */
function RowActions({
  item,
  editor,
  designated,
  back,
  expanded,
  onToggle,
  onActive,
}: Pick<
  RowProps,
  'editor' | 'item' | 'designated' | 'back' | 'expanded' | 'onToggle' | 'onActive'
>) {
  return (
    <div className="row model-actions">
      {back}
      {usableModel(item) && !designated && !onActive && (
        <span className="small muted">{O.designationLimited}</span>
      )}
      {usableModel(item) && !designated && onActive && (
        <Button size="sm" onClick={onActive}>
          {pretrainingBlocks(item) || item.inspectionRefusal ? O.checkRestriction : O.designate}
        </Button>
      )}
      {!expanded && editor.draft && (
        <Pill tone="warn">{editor.saving ? M.renameSaving : M.renameDraft}</Pill>
      )}
      <Button size="sm" variant="ghost" aria-expanded={expanded} onClick={onToggle}>
        {expanded ? M.hideSettings : M.showSettings}
      </Button>
    </div>
  );
}

/** 좁은 화면의 모델 하나: 표의 한 줄과 같은 내용을 위에서 아래로 */
function ModelCard(props: RowProps) {
  const { item, catalogue, designated, checked, disabledPick, onPick, expanded } = props;
  const name = numberedModelTitle(item, catalogue);
  return (
    <li className={designated ? 'model-card in-use' : 'model-card'}>
      <div className="model-card-head">
        <NameCell {...props} />
      </div>
      <dl className="facts-list small">
        <dt>{M.colState}</dt>
        <dd>
          <ModelState {...props} />
        </dd>
        {figureCells(item, props.columns).map((cell) => (
          <Fragment key={cell.label}>
            <dt>{cell.label}</dt>
            <dd>
              <Figure {...cell} />
            </dd>
          </Fragment>
        ))}
      </dl>
      {item.filesUnreadable && (
        <p role="status" className="small warn-text">
          {result.filesUnreadable}
        </p>
      )}
      <RowActions {...props} />
      <label className="check small">
        <input
          type="checkbox"
          aria-label={M.modelAria(name)}
          ref={props.pickRef}
          checked={checked}
          disabled={disabledPick}
          onChange={(e) => onPick(e.target.checked)}
        />
        {M.pickForCompare}
      </label>
      {expanded && (
        <Recorded
          projectId={props.projectId}
          item={item}
          editor={props.editor}
          remove={props.remove}
          catalogue={catalogue}
          support={props.support}
          inUse={designated}
        />
      )}
    </li>
  );
}

function ModelRow(props: RowProps) {
  const { projectId, editor, remove, item, catalogue, support, designated } = props;
  const { checked, pickRef, expanded, disabledPick, onPick } = props;
  const name = numberedModelTitle(item, catalogue);
  return (
    <>
      <tr className={designated ? 'in-use' : undefined}>
        <td>
          <input
            type="checkbox"
            aria-label={M.modelAria(name)}
            ref={pickRef}
            checked={checked}
            disabled={disabledPick}
            onChange={(e) => onPick(e.target.checked)}
          />
        </td>
        <th scope="row">
          <NameCell {...props} />
        </th>
        {figureCells(item, props.columns).map((cell) => (
          <td key={cell.label} className="num">
            <Figure {...cell} />
          </td>
        ))}
        <td>
          <ModelState {...props} />
          {item.filesUnreadable && (
            <p role="status" className="small warn-text">
              {result.filesUnreadable}
            </p>
          )}
        </td>
        <td>
          <RowActions {...props} />
        </td>
      </tr>
      {expanded && (
        <tr>
          <td colSpan={4 + props.columns.length}>
            <Recorded
              remove={remove}
              editor={editor}
              projectId={projectId}
              item={item}
              catalogue={catalogue}
              support={support}
              inUse={designated}
            />
          </td>
        </tr>
      )}
    </>
  );
}

function RecordedValue({
  option,
  value,
  names,
  segmentation,
}: {
  option: string;
  value: unknown;
  names: unknown;
  segmentation: boolean;
}) {
  const weights = option === 'classWeights' && recordedWeights(value, names, segmentation);
  if (!weights) return <dd>{settingValue(option, value)}</dd>;
  return (
    <dd>
      {weights.summary}
      {weights.exact && (
        <details className="small">
          <summary>{M.weightsExact}</summary>
          {weights.exact}
        </details>
      )}
    </dd>
  );
}

function Recorded({
  editor,
  remove,
  projectId,
  item,
  catalogue,
  support,
  inUse,
}: {
  projectId: string;
  item: ModelListItem;
  catalogue: CatalogueModel[] | undefined;
  support: boolean;
  inUse: boolean;
  editor: ModelEditor;
  remove: RowProps['remove'];
}) {
  const project = useProject(projectId).data;
  const entries = Object.entries(item.trainingOptions ?? {}).filter(([k]) => isKnownSetting(k));
  const seconds = item.trainingOptions?.trainingSeconds;
  const blocked = item.modelUse?.code !== 'usable';
  return (
    <div className="stack recorded">
      <h3>{M.evaluationTitle}</h3>
      {item.modelUse && !item.filesUnreadable && (
        <p className={blocked ? 'small warn-text' : 'small'} data-model-use={item.modelUse.code}>
          <strong>{item.modelUse.name}</strong> · {item.modelUse.sentence} {item.modelUse.action}
        </p>
      )}
      {item.learningCheckFailed && <p className="small warn-text">{R.learningCheckFailed}</p>}
      <div className="small">
        <Metrics item={item} />
      </div>
      {!item.filesUnreadable && (
        <p>
          <ModelReading projectId={projectId} modelId={item.id} task={project?.task} />
        </p>
      )}
      {inUse && !item.filesUnreadable && (
        <FreshSessionNote projectId={projectId} modelId={item.id} />
      )}
      <h3>{M.recordedTitle}</h3>
      <p className="small muted model-facts">
        {item.name && item.model && (
          <span className="model-fact">{modelName(item.model, catalogue).primary}</span>
        )}
        {item.speed && M.speedWord[item.speed] && (
          <span className="model-fact">학습 강도 {M.speedWord[item.speed]}</span>
        )}
        {typeof seconds === 'number' && (
          <span className="model-fact">{M.trainedIn(secondsText(seconds))}</span>
        )}
        {item.warmStart && <span className="model-fact">{M.canContinue}</span>}
        {item.manifestDigest !== undefined && isLegacyModel(item) && (
          <span className="model-fact" title={R.legacyTagNote}>
            {R.legacyTag}
          </span>
        )}
      </p>
      {item.inputFormatBlocked && <p className="small">{result.inputHold.reason}</p>}
      {item.pretrainedWeights && <p>{W.pretrainedFact[recordedPretraining(item) ?? 'off']}</p>}
      {!item.pretrainedWeights && typeof item.trainingOptions?.initialization === 'string' && (
        <p>
          초기화 ·{' '}
          {item.trainingOptions.initialization === 'pretrained'
            ? '사전 학습'
            : item.trainingOptions.initialization === 'warm_start'
              ? '이전 모델'
              : '처음부터 학습'}
          {typeof item.trainingOptions.weightsSha256 === 'string' && (
            <>
              {' '}
              · SHA-256 <code>{item.trainingOptions.weightsSha256}</code>
            </>
          )}
        </p>
      )}
      {isFastClassifier(item.model) && <p className="small">{M.engineFast}</p>}
      {entries.length === 0 ? (
        <p className="small muted">{M.settingsUnknown}</p>
      ) : (
        <dl className="facts-list">
          {entries.map(([k, v]) => (
            <div key={k} className="contents">
              <dt>{settingLabel(k)}</dt>
              <RecordedValue
                option={k}
                value={v}
                names={item.trainingOptions?.classWeightNames}
                segmentation={project?.task === 'segmentation'}
              />
            </div>
          ))}
        </dl>
      )}
      {item.trainingOptions?.synthesis != null && (
        <SynthesisRecordView
          patch={isPatchModel(item.model)}
          projectId={projectId}
          modelId={item.id}
        />
      )}
      <p className="small muted">
        {item.splitCounts
          ? M.splitCounts(item.splitCounts.train, item.splitCounts.val, item.splitCounts.test)
          : M.splitCountsUnknown}
      </p>
      <ModelRecord
        projectId={projectId}
        model={item}
        compact
        anomaly={project?.task === 'anomaly'}
      />
      {usableModel(item) && (
        <ModelTimingDetails project={project ?? { id: projectId }} modelId={item.id} />
      )}
      <ModelCurves projectId={projectId} modelId={item.id} />
      <ModelDescriptionForm item={item} editor={editor} />
      <ModelDelete
        remove={remove}
        projectId={projectId}
        modelId={item.id}
        name={numberedModelTitle(item, catalogue)}
        description={{ name: item.name, note: item.note }}
        inUse={inUse}
      />
      <SupportIds
        show={support}
        items={[
          [M.supportModelId, item.id],
          [M.supportRecipe, item.model],
        ]}
      />
    </div>
  );
}
