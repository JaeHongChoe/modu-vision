import { MaskRecoveryNotice } from '../data/MaskRecoveryNotice';
import { weak as W } from '../../messages.weak';
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import type { HeldOutOutlook } from '../../api/generated';
import { startChecks as C } from '../../messages.startChecks';
import { HeldOutNote, PassLineNote } from './StartChecks';
import { useLocation } from 'react-router-dom';
import { hasTrainedModel } from '../../domain/tasks';
import {
  ApiError,
  useCanAdminister,
  useDataset,
  isExperimentalModel,
  isOrientedModel,
  useMeasuredTimes,
  useModels,
  usePreflightTraining,
  useTrainingCatalogue,
  type AdvancedOptions,
  type Speed,
  type TrainingPreflight,
  type CatalogueModel,
  type MeasuredTimes,
  type Project,
} from '../../api';
import { Button } from '../../components/Button';
import { Fold } from '../../components/Fold';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { Pill } from '../../components/Tag';
import { TrainingBlocked } from '../../components/TrainingNotices';
import { WarningBox } from '../../components/Warning';
import { formatGiB, formatModelSize } from '../../domain/format';
import { modelName, numberedModelTitle, optionValueLabel } from '../../domain/modelNames';
import { rotated as RM } from '../../messages.rotated';
import {
  FORM_KEYS,
  buildAdvanced,
  weightFields,
  weightNames,
  defaultPatience,
  defaultText,
  settingValue,
  rangeKind,
  extraSetting,
  buildTiles,
  defaultTiles,
  resizeTiles,
  tileOverlapRange,
  shortScratch,
  type FormValues,
  type TileDraft,
} from '../../domain/training';
import { synthesisEntry } from '../../domain/checks';
import { synthesisSpec } from '../../domain/synthesis';
import { synthetic as SY } from '../../messages.synthetic';
import { onePress, training as M } from '../../messages';
import {
  SynthesisTraining,
  synthesisBody,
  synthesisDraftProblem,
  synthesisScope,
  type SynthesisDraft,
} from './SynthesisTraining';
import { timing as TM } from '../../messages.timing';
import { sfTrain as SF } from '../../messages.sfTrain';
import { rounds as RO } from '../../messages.rounds';
import '../../styles/curves.css';
import { RetrySettings } from './RetrySettings';
import { ShortScratchNote } from './StartChecks';

/** 설정해서 학습 화면의 입력 (다른 구역에 갔다 와도 남도록 화면 위에서 쥔다) */
export interface SettingsDraft {
  model: string;
  values: FormValues;
  pretrained?: boolean;
  warm: string;
  /** 결함 생성 학습 (패치·분할 모델). 없으면 쓰지 않는다. */
  synthesis?: SynthesisDraft | null;
  /** 작은 결함용 타일 학습 (검출·분할). 없으면 사진 전체로 학습한다(기본). */
  tiles?: TileDraft | null;
}
const EMPTY_DRAFT: SettingsDraft = { model: '', values: {}, warm: '' };

/**
 * 입력은 구역을 옮기면 화면이 다시 그려져도(주소가 바뀌면 화면 전체가 새로 그려진다) 남아야 한다.
 * 이 브라우저 탭 안에서만, 프로젝트별로 쥔다.
 */
const drafts = new Map<string, SettingsDraft>();
export function useSettingsDraft(projectId: string): [SettingsDraft, (d: SettingsDraft) => void] {
  const [draft, set] = useState<SettingsDraft>(() => drafts.get(projectId) ?? EMPTY_DRAFT);
  return [
    draft,
    (d) => {
      drafts.set(projectId, d);
      set(d);
    },
  ];
}

/**
 * 카탈로그가 알려 준 이 모델의 기본값. 서버가 값을 정해 주면 그 값을, 사진의 모양이나 데이터로 정해져
 * 미리 확정할 수 없어 서버가 null로 준 값은 null(칸에는 "서버가 정함")이다.
 */
function defaultOf(model: CatalogueModel, key: string): string | null {
  return defaultText(key, model.defaults?.[key]);
}

interface Props {
  project: Project;
  draft: SettingsDraft;
  onDraft: (d: SettingsDraft) => void;
  /** 시작 전 점검에 쓰는 속도 (만들기의 시작 버튼과 같다) */
  speed: Speed;
  initializationWarning?: string;
  blockedReason?: string | undefined;
  /** 첫 학습 전, 기본 비율로 시험 사진이 되는 불량 수 */
  heldOutOutlook?: HeldOutOutlook | undefined;
  /** 설정으로 학습을 시작한다 */
  onStart: (advanced: AdvancedOptions) => void;
  starting: boolean;
  startError: Error | null;
  /** 서버가 확인을 요구하며 거절했을 때의 확인 상자. 다른 거절 안내 대신 보인다 */
  refused?: ReactNode;
  /** 학습·시험이 진행 중이다 */
  busy: boolean;
  /** 시작 전에 확인이 필요하다. 점검은 그대로 할 수 있고 시작만 막는다 */
  confirmNeeded?: boolean;
}

/** 설정해서 학습: 서버 카탈로그가 알려 준 모델·범위로 설정을 그리고, 그 외 값은 서버 기본값으로 둔다. */
export function SettingsView({
  project,
  draft,
  onDraft,
  speed,
  initializationWarning,
  blockedReason,
  heldOutOutlook,
  onStart,
  starting,
  startError,
  refused,
  busy,
  confirmNeeded = false,
}: Props) {
  const catalogue = useTrainingCatalogue(project.id, true);
  const models = useModels(project.id, true);
  const measuredTimes = useMeasuredTimes(project.id);
  const dataset = useDataset(project.id);
  const controls = useRef<HTMLFieldSetElement>(null);
  const [showErrors, setShowErrors] = useState(false);
  const preflight = usePreflightTraining(project.id);
  const [startAfterCheck, setStartAfterCheck] = useState(false);
  const checkingStart = preflight.isPending && startAfterCheck;
  const checkingOnly = preflight.isPending && !startAfterCheck;
  const { pretrained } = draft;
  const splitFixed = hasTrainedModel(project);
  // 같은 탭의 이전 입력이 다음 학습의 분할이나 시드를 덮어쓰지 않도록 합니다.
  const values = useMemo(() => {
    if (!splitFixed || !draft.values.split) return draft.values;
    const next = { ...draft.values };
    delete next.split;
    return next;
  }, [draft.values, splitFixed]);

  const entries = catalogue.data?.models ?? [];
  const chosen: CatalogueModel | undefined =
    entries.find((m) => m.model === draft.model) ??
    entries.find((m) => m.model === catalogue.data?.default) ??
    entries[0];
  // 분류 모델을 사전 학습 없이 처음부터 학습하는 설정이면 서버가 정하는 회차도 달라진다.
  const fromNothing = Boolean(
    chosen && !(chosen.warmStart && draft.warm) && !(pretrained ?? chosen.defaults?.pretrained),
  );
  const scratch = fromNothing ? chosen?.fromNothing : null;
  const current = useMemo(() => {
    if (!chosen) return chosen;
    const defaults = { ...chosen.defaults };
    if (scratch) defaults.epochs = scratch.rounds;
    if (chosen.patienceWithWeights != null)
      defaults.patience = defaultPatience(chosen, fromNothing, values.epochs) ?? null;
    return { ...chosen, defaults };
  }, [chosen, scratch, fromNothing, values.epochs]);
  const focusSplit = useLocation().state?.focusSplit === true && !splitFixed;
  const focused = useRef(false);
  useEffect(() => {
    if (!focusSplit || focused.current) return;
    const input = controls.current?.querySelector<HTMLInputElement>('#adv-split-0');
    if (!input) return;
    focused.current = true;
    input.focus({ preventScroll: true });
    input.scrollIntoView({ block: 'center' });
  }, [focusSplit, current]);
  const warmCandidates = models.data?.items ?? [];
  const warm = current?.warmStart ? draft.warm : '';
  const synthesis = current?.synthesis && !warm ? draft.synthesis : null;
  const segmentation = project.task === 'segmentation';
  const scope = synthesisScope(
    current?.model,
    segmentation,
    dataset.data?.kind === 'segmentation' &&
      Object.values(dataset.data.readiness.photosPerClass).some((n) => n > 0),
  );
  const target = scope.needTarget ? synthesis?.value.targetClass : null;
  const names = useMemo(() => weightNames(dataset.data, target), [dataset.data, target]);
  const weights = useMemo(() => weightFields(names, values.weights), [names, values.weights]);
  const needsClasses = Boolean(
    current?.ranges.classWeights || (current?.synthesis && project.task === 'segmentation'),
  );
  const missingClasses = needsClasses && (!dataset.data || dataset.isError);
  const inactive = current?.ranges.classWeights && !missingClasses && weights.inactive.length > 0;
  const checkWeights = missingClasses || Boolean(inactive);
  const built = useMemo(
    () =>
      current
        ? buildAdvanced(
            current.ranges.classWeights ? { ...values, weights: weights.fields } : values,
            current.ranges,
          )
        : { options: {}, errors: {} },
    [values, current, weights],
  );
  const options: AdvancedOptions = { ...built.options };
  if (current && current.model !== catalogue.data?.default) options.model = current.model;
  const effectivePretraining = pretrained ?? current?.defaults?.pretrained === true;
  if (current?.pretrainedChoices.includes(true) && pretrained !== undefined && !warm)
    options.pretrained = pretrained;
  if (warm) options.warmStart = warm;
  const short = scratch
    ? shortScratch(options, scratch, dataset.data, preflight.data?.fromNothing)
    : null;
  // 작은 결함용 타일: 서버가 이 모델에 타일 범위를 알려 줄 때만 (회전 모델·패치 모델은 없다)
  const tileable =
    Boolean(current?.ranges.tileSize) &&
    (project.task === 'location' || project.task === 'segmentation');
  const tiles = tileable && draft.tiles && current ? buildTiles(draft.tiles, current.ranges) : null;
  if (tiles) Object.assign(options, tiles.options);
  const defectClasses =
    dataset.data?.kind === 'segmentation'
      ? dataset.data.classes.filter((name) => name !== 'background')
      : null;
  if (current && synthesis) options.synthesis = synthesisBody(synthesis, scope);
  const synthesisProblemCode = current
    ? synthesisDraftProblem(synthesis, current, scope, defectClasses)
    : null;
  // 합성 학습은 불량 예시가 부족해도 시작할 수 있도록 별도의 사전 점검을 거칩니다.
  const blocked = !options.synthesis && blockedReason;
  const changed = Object.keys(options).length;
  // 기본 모델도 설정을 고치면 화면에 선택된 모델로 점검·학습한다. 빈 설정과 분할 비율만 정한 설정은 기본 학습 경로 그대로 둔다.
  if (current && changed > (options.splitRatios ? 1 : 0)) options.model = current.model;
  const hasErrors =
    Object.keys(built.errors).length > 0 || synthesisProblemCode !== null || Boolean(tiles?.error);
  // 모델 교체와 초기화도 설정 변경이다. 앞선 점검이 늦게 끝나도 새 설정의 결과로 보이지 않도록 한다.
  const change = (next: SettingsDraft) => {
    onDraft(next);
    setShowErrors(false);
    preflight.reset();
  };
  const patch = (p: Partial<SettingsDraft>) => change({ ...draft, ...p });
  /** 시작 요청일 때만 메모리 확인에 이어 학습을 접수한다. */
  const check = (then?: () => void) => {
    if (hasErrors) return setShowErrors(true);
    setStartAfterCheck(Boolean(then));
    preflight.mutate(
      { speed, advanced: options },
      { onSuccess: (r) => r.status !== 'insufficient' && then?.() },
    );
  };
  const onlyGood = !dataset.isError && synthesisEntry(project, dataset.data) === 'available';
  const candidate =
    current?.synthesis && current.trainable
      ? current
      : entries.find((entry) => entry.synthesis && entry.trainable);
  const prepareOnly = (model: CatalogueModel) => {
    const same = current?.model === model.model;
    const value = (same && draft.synthesis?.value) || {
      ...synthesisSpec(model.synthesis).defaults,
      targetClass: defectClasses?.[0] ?? null,
    };
    change({
      ...(same ? draft : EMPTY_DRAFT),
      model: model.model,
      warm: '',
      synthesis: { mode: 'syntheticOnly', value: { ...value, pasteFraction: 0 } },
    });
    requestAnimationFrame(() => {
      const selected = controls.current?.querySelector<HTMLInputElement>(
        'input[name="synthesis-mode"]:checked',
      );
      selected?.focus({ preventScroll: true });
      selected?.scrollIntoView({ block: 'center' });
    });
  };
  const refusal =
    startError instanceof ApiError && startError.code !== 'unreachable' ? startError : null;

  return (
    <div className="stack">
      <MaskRecoveryNotice
        projectId={project.id}
        dataset={dataset.data}
        disabled={checkingStart || starting}
      />
      {!onlyGood && (
        <p className="rec-note">
          <Pill tone="ok">{M.recommended}</Pill> {M.recommendedNote}
        </p>
      )}
      {catalogue.isLoading && <LoadingBlock text={M.catalogueLoading} />}
      {catalogue.isError && (
        <ErrorBlock
          message={
            catalogue.error instanceof ApiError ? catalogue.error.message : M.catalogueFailed
          }
          onRetry={() => void catalogue.refetch()}
        />
      )}
      {catalogue.data && entries.length === 0 && <p className="muted">{M.catalogueEmpty}</p>}
      {current && (
        <fieldset
          ref={controls}
          className="stack settings-controls"
          disabled={checkingStart || starting}
        >
          {onlyGood && (
            <WarningBox title={SY.prepareTitle} body={SY.prepareNote} tone="warn">
              {!candidate ? (
                <p>{SY.noModel}</p>
              ) : !synthesis ? (
                <>
                  {candidate !== current && draft.model && (
                    <p className="small">{SY.chooseOther}</p>
                  )}
                  <Button
                    size="sm"
                    disabled={busy || preflight.isPending}
                    onClick={() => prepareOnly(candidate)}
                  >
                    {SY.prepareOnly(modelName(candidate.model, entries).primary)}
                  </Button>
                </>
              ) : null}
            </WarningBox>
          )}
          {project.lastTraining?.kind === 'advanced' &&
            (project.lastTraining.state === 'failed' ||
              project.lastTraining.state === 'stopped') && (
              <RetrySettings
                key={project.lastTraining.id}
                run={project.lastTraining}
                entries={entries}
                defaultModel={catalogue.data?.default}
                models={models.isLoading ? undefined : warmCandidates}
                draft={draft}
                change={change}
              />
            )}
          <ModelChoice
            entries={entries}
            value={current.model}
            defaultModel={catalogue.data?.default ?? ''}
            measured={measuredTimes.data}
            onChange={(model) => change({ ...EMPTY_DRAFT, model })}
          />
          {Object.keys(current.ranges).some((key) => !splitFixed || key !== 'splitRatios') ? (
            <Fold
              summary={M.settingsFold}
              open={focusSplit || Object.keys(values).length > 0 || (showErrors && hasErrors)}
            >
              <p className="small muted">{M.settingsLead}</p>
              <SettingsForm
                model={current}
                values={values}
                errors={showErrors ? built.errors : {}}
                onChange={(v) => patch({ values: { ...values, ...v } })}
                names={names}
                segmentation={segmentation}
                manualWeights={weights.manual}
                splitFixed={splitFixed}
              />
            </Fold>
          ) : (
            <>
              <p className="small muted">{M.fixedSettings}</p>
              {current.ranges.splitRatios && splitFixed && (
                <p className="small muted">{M.splitFixed}</p>
              )}
            </>
          )}
          {tileable && (
            <TiledTraining
              model={current}
              task={project.task}
              draft={draft.tiles ?? null}
              error={tiles?.error ?? null}
              onChange={(t) => patch({ tiles: t })}
            />
          )}
          <SynthesisTraining
            scope={scope}
            model={current}
            draft={draft.synthesis}
            onChange={(s) => patch({ synthesis: s })}
            defectClasses={defectClasses}
            blockedByWarm={Boolean(warm)}
            showProblem={showErrors}
          />
          {!warm &&
            !effectivePretraining &&
            ['yolox_tiny', 'segnext_t'].includes(current.model) && (
              <WarningBox
                tone="warn"
                title={W.scratchTitle}
                body={initializationWarning ?? W.scratchBody}
              />
            )}
          <PretrainedChoice
            model={current}
            checked={effectivePretraining && !warm}
            disabled={Boolean(warm)}
            onChange={(v) => patch({ pretrained: v })}
          />
          <Continue
            supported={current.warmStart}
            entries={entries}
            items={warmCandidates}
            value={warm}
            onChange={(v) => patch({ warm: v })}
            loading={models.isLoading}
            anomaly={project.task === 'anomaly'}
          />
          <div className="stack">
            <p className="small">
              <strong>{M.selectedTrainingModel(modelName(current.model, entries).primary)}</strong>{' '}
              {changed > 0 ? M.startAdvancedSummary(changed) : M.startAdvancedDefault}
            </p>
            {options.splitRatios && (
              <p className="small">
                {M.settings.splitRatios?.label} {settingValue('splitRatios', options.splitRatios)}
              </p>
            )}
            {showErrors && hasErrors && (
              <p role="alert" className="form-error">
                {M.fixErrors}
              </p>
            )}
            {missingClasses &&
              (dataset.isError ? (
                <ErrorBlock message={M.weightsFailed} onRetry={() => void dataset.refetch()} />
              ) : (
                <LoadingBlock text={M.weightsLoading} />
              ))}
            {inactive && (
              <WarningBox
                tone="warn"
                title={M.settings.classWeights!.label}
                body={M.weightsRemoved(weights.inactive)}
              >
                <Button
                  size="sm"
                  onClick={() => patch({ values: { ...values, weights: weights.fields } })}
                >
                  {M.clearRemoved}
                </Button>
              </WarningBox>
            )}
            {short && <ShortScratchNote {...short} />}
            {blocked &&
              (onlyGood && candidate ? (
                <p role="status">{SY.prepareFirst}</p>
              ) : (
                <TrainingBlocked projectId={project.id} reason={blocked} />
              ))}
            {/* 비율을 입력했으면 서버가 그 비율로 계산한 점검 결과의 수만 보인다 */}
            {values.split && !preflight.data ? (
              heldOutOutlook?.changeable && <p className="small">{C.heldOut.checkTyped}</p>
            ) : (
              <HeldOutNote
                outlook={preflight.data ? preflight.data.heldOutOutlook : heldOutOutlook}
                anomaly={project.task === 'anomaly'}
              />
            )}
            <PassLineNote notice={current.passLineNotice} />
            <div className="row">
              <Button
                variant="primary"
                disabled={
                  starting ||
                  busy ||
                  confirmNeeded ||
                  preflight.isPending ||
                  !current.trainable ||
                  checkWeights ||
                  Boolean(blocked)
                }
                aria-busy={starting || checkingStart}
                onClick={() => check(() => onStart(options))}
              >
                {checkingStart
                  ? M.preflightStarting
                  : starting
                    ? M.requestingStart
                    : M.startAdvanced}
              </Button>
              <Button
                disabled={
                  starting || busy || preflight.isPending || !current.trainable || checkWeights
                }
                aria-busy={checkingOnly}
                onClick={() => check()}
              >
                {checkingOnly ? M.preflighting : M.preflightButton}
              </Button>
              <Button
                variant="ghost"
                disabled={changed === 0 && !inactive}
                onClick={() => change(EMPTY_DRAFT)}
              >
                {M.resetSettings}
              </Button>
            </div>
            {!current.trainable && (
              <p className="small muted">
                {current.engineAvailable ? M.weightsMissing : M.engineMissing}
              </p>
            )}
            <p role="status" className="small muted">
              {checkingStart || starting ? M.preflightStartNote : M.memoryNote}
            </p>
            <PreflightResult result={preflight.data ?? null} error={preflight.error} />
            {refused}
            {refusal && !refused && (
              <div role="alert">
                <WarningBox
                  tone="warn"
                  title={
                    refusal.code === 'outcome_unknown' ? onePress.unknownTitle : M.refusedTitle
                  }
                  body={
                    refusal.code === 'outcome_unknown'
                      ? refusal.message
                      : `${refusal.message} ${M.refusedNote}`
                  }
                />
              </div>
            )}
          </div>
        </fieldset>
      )}
    </div>
  );
}

function PreflightResult({
  result,
  error,
}: {
  result: TrainingPreflight | null;
  error: Error | null;
}) {
  if (error)
    return (
      <div role="alert">
        <WarningBox
          tone="warn"
          title={
            error instanceof ApiError && error.code === 'invalid_training_option'
              ? M.preflightInvalid
              : M.preflightFailed
          }
          body={error instanceof ApiError ? error.message : M.preflightFailed}
        />
      </div>
    );
  if (!result) return null;
  const numbers = (mem: NonNullable<TrainingPreflight['memory']>) => {
    const format =
      !mem.fits && formatGiB(mem.estimatedBytes) === formatGiB(mem.limitBytes)
        ? (bytes: number) => `${bytes.toLocaleString('ko-KR')} B`
        : formatGiB;
    return [
      format(mem.estimatedBytes),
      format(mem.availableBytes),
      format(mem.limitBytes),
    ] as const;
  };
  const gpu = result.memory;
  const host = result.serverMemory;
  const text = [
    gpu
      ? (gpu.fits ? M.preflightFits : M.preflightInsufficient)(...numbers(gpu))
      : result.device === 'cpu'
        ? M.preflightCpu(result.device)
        : M.preflightNotEstimated,
    host && M.preflightServer(host.fits, ...numbers(host)),
  ]
    .filter(Boolean)
    .join(' ');
  if (result.status === 'insufficient')
    return (
      <div role="alert">
        <WarningBox tone="warn" title={M.preflightTitle} body={text} />
      </div>
    );
  return (
    <div role="status" className="stack" title={M.preflightDevice(result.device)}>
      <h3>{M.preflightTitle}</h3>
      {result.initializationWarning && <p role="status">{result.initializationWarning}</p>}
      <p className="small">{text}</p>
    </div>
  );
}

function ModelChoice({
  entries,
  value,
  defaultModel,
  measured = {},
  onChange,
}: {
  entries: CatalogueModel[];
  value: string;
  defaultModel: string;
  /** 이 서버에서 잰 처리 시간 (모델 종류별). 없는 종류는 카탈로그의 참고 값을 보인다 */
  measured?: MeasuredTimes | undefined;
  onChange: (m: string) => void;
}) {
  const basic = entries.filter((m) => !isExperimentalModel(m.model));
  const experimental = entries.filter((m) => isExperimentalModel(m.model));
  // 허락이 확정되지 않았다는 안내는 구역에 한 번만 말하고, 모델마다는 표시만 붙인다.
  // 이용 허락은 관리자가 확인할 일이라 관리자에게만 보인다 (단일 설치의 사용자는 관리자다).
  const admin = useCanAdminister();
  const needsLicence = (m: CatalogueModel) =>
    m.weightLicence.status !== 'approved' && m.weightLicence.status !== 'unused';
  const unresolved = admin && entries.some(needsLicence);
  const card = (m: CatalogueModel) => {
    const weight = m.weightLicence;
    const time = measured[m.model];
    const n = modelName(m.model, entries);
    // 이용 허락과 출처는 지원 문의용이라 말풍선으로만 둔다.
    const support = [
      M.licenceCode(m.codeLicence.name, m.codeLicence.status),
      weight.source ? M.licenceSource(weight.source) : null,
    ]
      .filter(Boolean)
      .join('\n');
    return (
      <label
        key={m.model}
        title={support}
        className={['model-card', value === m.model && 'sel'].filter(Boolean).join(' ')}
      >
        <input
          type="radio"
          name="catalogue-model"
          checked={value === m.model}
          onChange={() => onChange(m.model)}
        />
        <span className="t">
          <b>
            {isExperimentalModel(m.model) ? n.primary.replace(/\s*\(실험용\)$/, '') : n.primary}
          </b>{' '}
          {m.model === defaultModel && <Pill tone="ok">{M.modelDefault}</Pill>}
          {isExperimentalModel(m.model) && <Pill tone="warn">{M.experimentalTag}</Pill>}
          {m.passLineNotice && <Pill tone="warn">{M.noPassLine}</Pill>}
        </span>
        <span className="small">{M.modelUse(m.typicalUse)}</span>
        <span className="small" data-testid="pretrained-file">
          {m.weightLicence.status === 'unused'
            ? RO.installed.file.unused
            : m.pretrainedAvailable
              ? RO.installed.file.yes
              : RO.installed.file.no}
        </span>
        {!m.trainable && (
          <span className="small warn-text">
            {m.engineAvailable
              ? M.weightsMissing
              : m.model === 'rfdetr_nano_obb'
                ? RM.rfdetrMissing
                : M.engineMissing}
          </span>
        )}
        {isOrientedModel(m.model) && (
          <span className="small muted">
            {RM.modelLimits[m.model as 'oriented_yolox_tiny' | 'rfdetr_nano_obb']}
          </span>
        )}
        {admin && needsLicence(m) && (
          <span className="row small">
            <span>{M.licenceWeight.whenUsed}</span>
            <Pill tone="warn">{M.licenceWeight.unresolved}</Pill>
          </span>
        )}
        <span className="small muted">
          {time ? (
            <>
              {SF.measured(
                time.medianMs,
                m.measurement ? formatModelSize(m.measurement.sizeBytes) : null,
              )}
              <br />
              {SF.measuredBasis(time)}
            </>
          ) : m.measurement ? (
            <>
              {TM.catalogue(m.measurement.msPerPhoto, formatModelSize(m.measurement.sizeBytes))}
              <br />
              {TM.catalogueBasis(
                m.measurement.inputSize,
                m.measurement.device,
                m.measurement.photoSize,
              )}
            </>
          ) : (
            M.measurementNone
          )}
        </span>
      </label>
    );
  };
  return (
    <fieldset className="model-choice">
      <legend className="flabel">{M.modelChoice}</legend>
      <div className="model-cards">{basic.map(card)}</div>
      {unresolved && <p className="small muted">{M.licenceNotice}</p>}
      {entries.some((m) => measured[m.model]) && (
        <p className="small muted measured-note">{SF.measuredLeftOut}</p>
      )}
      {experimental.length > 0 && (
        <Fold
          summary={M.experimentalFold(experimental.length)}
          open={experimental.some((m) => m.model === value)}
        >
          <div className="model-cards">{experimental.map(card)}</div>
        </Fold>
      )}
    </fieldset>
  );
}

function PretrainedChoice({
  model,
  checked,
  disabled,
  onChange,
}: {
  model: CatalogueModel;
  checked: boolean;
  disabled: boolean;
  onChange: (v: boolean) => void;
}) {
  const choices = model.pretrainedChoices;
  if (disabled) return <p className="small muted">{M.pretrainedContinue}</p>;
  if (choices.length === 1 && choices[0] === true)
    return <p className="small muted">{M.pretrainedOnly}</p>;
  if (!choices.includes(true)) return <p className="small muted">{M.pretrainedOff}</p>;
  return (
    <label className="check">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span>
        {M.pretrained} <span className="small muted">— {M.pretrainedHelp}</span>
      </span>
    </label>
  );
}

function SettingsForm({
  model,
  values,
  errors,
  onChange,
  names,
  segmentation,
  manualWeights,
  splitFixed,
}: {
  model: CatalogueModel;
  values: FormValues;
  errors: Record<string, string>;
  onChange: (patch: Partial<FormValues>) => void;
  names: string[];
  segmentation: boolean;
  manualWeights: boolean;
  splitFixed: boolean;
}) {
  const ranges = model.ranges;
  // 서버가 이 모델에 알려 준 설정만 그린다 (모르는 항목이 생겨도 그대로 보인다).
  const keys = FORM_KEYS.filter((k) => ranges[k]);
  const extra = Object.keys(ranges).filter(
    (k) =>
      !(FORM_KEYS as readonly string[]).includes(k) && k !== 'splitRatios' && k !== 'classWeights',
  );
  return (
    <div className="settings-grid">
      {keys.map((key) => {
        const spec = rangeKind(key, ranges[key] as never);
        const def = defaultOf(model, key);
        return (
          <Field key={key} id={`adv-${key}`} name={key} error={errors[key]}>
            {spec.kind === 'choice' ? (
              <>
                <select
                  id={`adv-${key}`}
                  className="select"
                  value={values[key] ?? ''}
                  onChange={(e) => onChange({ [key]: e.target.value })}
                  aria-describedby={`adv-${key}-help`}
                >
                  <option value="">{def ? M.defaultIs(def) : M.defaultUnknown}</option>
                  {spec.values.map((v) => (
                    <option key={String(v)} value={String(v)}>
                      {key === 'augmentation' && model.augmentationLevels?.[String(v)]
                        ? `${optionValueLabel(key, v)} — ${model.augmentationLevels[String(v)]}`
                        : key === 'inputMode' && M.inputModeHints[String(v)]
                          ? `${optionValueLabel(key, v)} — ${M.inputModeHints[String(v)]}`
                          : optionValueLabel(key, v)}
                    </option>
                  ))}
                </select>
                {def && <span className="hint">{M.defaultBeside(def)}</span>}
              </>
            ) : (
              <>
                <input
                  id={`adv-${key}`}
                  className="input"
                  inputMode="decimal"
                  value={values[key] ?? ''}
                  placeholder={def ?? M.defaultUnknown}
                  onChange={(e) => onChange({ [key]: e.target.value })}
                  aria-describedby={`adv-${key}-help`}
                  aria-invalid={Boolean(errors[key])}
                />
                <span className="hint">
                  {def ? `${M.defaultBeside(def)} · ` : ''}
                  {M.rangeNote(spec.min, spec.max)}
                </span>
              </>
            )}
          </Field>
        );
      })}
      {ranges.splitRatios && splitFixed && (
        <div className="field wide">
          <span className="flabel">{M.settings.splitRatios?.label}</span>
          {defaultOf(model, 'splitRatios') && (
            <span className="hint">
              {M.defaultBeside(defaultOf(model, 'splitRatios') as string)}
            </span>
          )}
          <span className="hint">{M.splitFixed}</span>
        </div>
      )}
      {ranges.splitRatios && !splitFixed && (
        <Field id="adv-split-0" name="splitRatios" error={errors.split} wide>
          <div className="row split-row">
            {M.splitLabel.map((label, i) => (
              <label key={label} className="split-cell">
                <span className="small">{label}</span>
                <input
                  id={`adv-split-${i}`}
                  className="input"
                  inputMode="decimal"
                  aria-label={`${label} ${M.splitUnit}`}
                  value={values.split?.[i] ?? ''}
                  placeholder="–"
                  onChange={(e) => {
                    const next: [string, string, string] = [...(values.split ?? ['', '', ''])] as [
                      string,
                      string,
                      string,
                    ];
                    next[i] = e.target.value;
                    onChange({ split: next });
                  }}
                />
                <span className="small muted">{M.splitUnit}</span>
              </label>
            ))}
          </div>
          <span className="hint">{M.splitExample}</span>
          {defaultOf(model, 'splitRatios') && (
            <span className="hint">
              {M.defaultBeside(defaultOf(model, 'splitRatios') as string)}
            </span>
          )}
        </Field>
      )}
      {ranges.classWeights && names.length > 0 && (
        <Field id="adv-weight-0" name="classWeights" error={errors.classWeights} wide>
          <div className="row">
            {names.map((name, i) => (
              <label key={name} className="split-cell">
                <span className="small">
                  {segmentation && name === 'background' ? M.backgroundWeight : M.weightFor(name)}
                </span>
                <input
                  id={`adv-weight-${i}`}
                  className="input"
                  inputMode="decimal"
                  placeholder={manualWeights ? '1' : M.weightAutoPlaceholder}
                  value={
                    values.weights && Object.hasOwn(values.weights, name)
                      ? values.weights[name]
                      : ''
                  }
                  onChange={(e) =>
                    onChange({
                      weights: {
                        ...values.weights,
                        [name]: e.target.value,
                      },
                    })
                  }
                />
              </label>
            ))}
          </div>
          <span className="hint">
            {segmentation ? M.maskWeightsAuto : M.weightsAuto} {M.weightsOther}{' '}
            {M.rangeNote(
              (ranges.classWeights[0] as number) ?? 0,
              (ranges.classWeights[1] as number) ?? 0,
            )}
          </span>
        </Field>
      )}
      {extra.length > 0 && (
        <div className="small muted wide">
          {extra.map((k) => (
            <p key={k}>{extraSetting(k, ranges[k]!)}</p>
          ))}
        </div>
      )}
    </div>
  );
}

function Field({
  id,
  name,
  error,
  wide,
  children,
}: {
  id: string;
  name: string;
  error: string | undefined;
  wide?: boolean;
  children: React.ReactNode;
}) {
  const text = M.settings[name];
  return (
    <div className={['field', wide && 'wide'].filter(Boolean).join(' ')}>
      <label htmlFor={id}>{text?.label ?? name}</label>
      {children}
      {text?.help && (
        <span className="hint" id={`adv-${name}-help`}>
          {text.help}
        </span>
      )}
      {error && (
        <span role="alert" className="form-error">
          {error}
        </span>
      )}
    </div>
  );
}

function Continue({
  supported,
  entries,
  items,
  value,
  onChange,
  loading,
  anomaly,
}: {
  supported: boolean;
  entries: CatalogueModel[];
  items: { id: string; model: string | null; createdAt: number; warmStart: boolean }[];
  value: string;
  onChange: (v: string) => void;
  loading: boolean;
  anomaly: boolean;
}) {
  // 이어 학습할 가중치가 없는 모델(빠른 분류 등)은 고를 수 없으므로 목록에서 빼고 한 줄로 이유를 말한다.
  const usable = items.filter((i) => i.warmStart);
  if (!supported && !anomaly)
    return (
      <Fold summary={M.sectionContinue}>
        <p className="small muted">{M.continueUnavailable}</p>
        {!loading && usable.length === 0 && (
          <p className="small">{items.length > 0 ? M.continueUnsupported : M.continueNone}</p>
        )}
      </Fold>
    );
  const hidden = items.length - usable.length;
  return (
    <Fold summary={M.sectionContinue} open={Boolean(value)}>
      <p className="small muted">{anomaly ? M.continueAnomaly : M.continueLead}</p>
      {!anomaly && !loading && usable.length === 0 && (
        <p className="small">{items.length > 0 ? M.continueUnsupported : M.continueNone}</p>
      )}
      {!anomaly && usable.length > 0 && hidden > 0 && (
        <p className="small muted">{M.continueHidden(hidden)}</p>
      )}
      {!anomaly && usable.length > 0 && (
        <div className="field">
          <label htmlFor="adv-warm">{M.continuePick}</label>
          <select
            id="adv-warm"
            className="select"
            value={value}
            onChange={(e) => onChange(e.target.value)}
          >
            <option value="">{M.continueOff}</option>
            {usable.map((i) => (
              <option key={i.id} value={i.id}>
                {numberedModelTitle(i, entries)}
              </option>
            ))}
          </select>
          {value && (
            <span className="hint">
              {M.continueSelected(
                modelName(items.find((i) => i.id === value)?.model, entries).primary,
              )}
            </span>
          )}
        </div>
      )}
    </Fold>
  );
}

/**
 * 작은 결함용 타일 학습 (검출·분할, 기본 끔). 실제 데이터 두 가지로 잰 결과(docs/rebuild/tiled-training.md)를
 * 그대로 말한다: 일부 데이터에서만 도움이 되었고 시간이 더 든다. 켜면 끈 모델과 비교해 보라고 한다.
 */
function TiledTraining({
  model,
  task,
  draft,
  error,
  onChange,
}: {
  model: CatalogueModel;
  task: string;
  draft: TileDraft | null;
  error: string | null;
  onChange: (t: TileDraft | null) => void;
}) {
  const T = M.tiles;
  const sizes = (model.ranges.tileSize ?? []).filter((v) => typeof v === 'number' && v > 0);
  const range = draft && tileOverlapRange(Number(draft.size), model.ranges);
  return (
    <Fold
      summary={`${T.fold} — ${draft ? T.foldOn(draft.size, draft.overlap) : T.foldOff}`}
      open={Boolean(draft) || Boolean(error)}
    >
      <p className="small">{T.lead}</p>
      <ul className="small muted tile-notes">
        <li>{T.helps}</li>
        <li>{T.costs}</li>
        <li>{T.how}</li>
      </ul>
      <label className="check">
        <input
          type="checkbox"
          checked={Boolean(draft)}
          onChange={(e) => onChange(e.target.checked ? defaultTiles(task, model.ranges) : null)}
        />
        {T.toggle}
      </label>
      {draft && (
        <div className="tile-fields">
          <div className="field">
            <label htmlFor="adv-tile-size">{T.size}</label>
            <select
              id="adv-tile-size"
              className="select"
              value={draft.size}
              aria-describedby="adv-tile-size-help"
              onChange={(e) => onChange(resizeTiles(e.target.value, model.ranges, draft))}
            >
              {sizes.map((v) => (
                <option key={String(v)} value={String(v)}>
                  {String(v)}
                </option>
              ))}
            </select>
            <span className="hint" id="adv-tile-size-help">
              {T.sizeHelp}
            </span>
          </div>
          {range && (
            <div className="field">
              <label htmlFor="adv-tile-overlap">{T.overlap}</label>
              <input
                id="adv-tile-overlap"
                className="input"
                inputMode="numeric"
                value={draft.overlap}
                aria-describedby="adv-tile-overlap-help"
                aria-invalid={Boolean(error)}
                onChange={(e) =>
                  onChange({ ...draft, overlap: e.target.value, overlapEdited: true })
                }
              />
              <span className="hint" id="adv-tile-overlap-help">
                {T.overlapHelp(range.max, range.min)}
              </span>
            </div>
          )}
        </div>
      )}
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
    </Fold>
  );
}
