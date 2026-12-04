import { weak as W } from '../../messages.weak';
import { useMemo, useState } from 'react';
import {
  ApiError,
  useDataset,
  isExperimentalModel,
  isOrientedModel,
  useModels,
  usePreflightTraining,
  useTrainingCatalogue,
  type AdvancedOptions,
  type Speed,
  type TrainingPreflight,
  type CatalogueModel,
  type Dataset,
  type Project,
} from '../../api';
import { Button } from '../../components/Button';
import { Fold } from '../../components/Fold';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { Pill } from '../../components/Tag';
import { WarningBox } from '../../components/Warning';
import { formatGiB, formatUnix } from '../../domain/format';
import { modelName, optionValueLabel } from '../../domain/modelNames';
import { rotated as RM } from '../../messages.rotated';
import {
  FORM_KEYS,
  buildAdvanced,
  defaultText,
  isMemoryRefusal,
  megabytes,
  rangeKind,
  buildTiles,
  defaultTiles,
  type FormValues,
  type TileDraft,
} from '../../domain/training';
import { training as M } from '../../messages';
import {
  SynthesisTraining,
  synthesisBody,
  synthesisDraftProblem,
  type SynthesisDraft,
} from './SynthesisTraining';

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

/** 서버가 가중치를 요구하는 종류 이름 (분할은 배경도 하나의 종류다) */
function classNames(ds: Dataset | undefined): string[] {
  if (!ds) return [];
  if (ds.kind === 'classification') return ds.labels.map((l) => l.name);
  if (ds.kind === 'segmentation') return ['background', ...ds.classes];
  return ds.classes;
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
  /** 설정으로 학습을 시작한다 */
  onStart: (advanced: AdvancedOptions) => void;
  starting: boolean;
  startError: Error | null;
  /** 학습·시험이 진행 중이다 */
  busy: boolean;
}

/** 설정해서 학습: 서버 카탈로그가 알려 준 모델·범위로 설정을 그리고, 그 외 값은 서버 기본값으로 둔다. */
export function SettingsView({
  project,
  draft,
  onDraft,
  speed,
  initializationWarning,
  onStart,
  starting,
  startError,
  busy,
}: Props) {
  const catalogue = useTrainingCatalogue(project.id, true);
  const models = useModels(project.id, true);
  const dataset = useDataset(project.id);
  const [showErrors, setShowErrors] = useState(false);
  const preflight = usePreflightTraining(project.id);
  const { values, pretrained, warm } = draft;

  const entries = catalogue.data?.models ?? [];
  const current: CatalogueModel | undefined =
    entries.find((m) => m.model === draft.model) ??
    entries.find((m) => m.model === catalogue.data?.default) ??
    entries[0];
  const names = useMemo(() => classNames(dataset.data), [dataset.data]);
  const warmCandidates = models.data?.items ?? [];

  const built = useMemo(
    () => (current ? buildAdvanced(values, current.ranges) : { options: {}, errors: {} }),
    [values, current],
  );
  const options: AdvancedOptions = { ...built.options };
  if (current && current.model !== catalogue.data?.default) options.model = current.model;
  const effectivePretraining = pretrained ?? current?.defaults?.pretrained === true;
  if (current?.pretrainedChoices.includes(true) && pretrained !== undefined && !warm)
    options.pretrained = pretrained;
  if (warm) options.warmStart = warm;
  // 작은 결함용 타일: 서버가 이 모델에 타일 범위를 알려 줄 때만 (회전 모델·패치 모델은 없다)
  const tileable =
    Boolean(current?.ranges.tileSize) &&
    (project.task === 'location' || project.task === 'segmentation');
  const tiles = tileable && draft.tiles && current ? buildTiles(draft.tiles, current.ranges) : null;
  if (tiles) Object.assign(options, tiles.options);
  // 영역 분할은 생성한 결함에 붙일 이름표(배경 제외)를 고른다
  const segmentation = dataset.data?.kind === 'segmentation';
  const defectClasses =
    segmentation && dataset.data?.kind === 'segmentation' ? dataset.data.classes : null;
  const synthesis = current?.synthesis && !warm ? draft.synthesis : null;
  if (current && synthesis) options.synthesis = synthesisBody(synthesis, segmentation);
  const synthesisProblemCode = current
    ? synthesisDraftProblem(synthesis, current, segmentation)
    : null;
  const changed = Object.keys(options).length;
  const hasErrors =
    Object.keys(built.errors).length > 0 || synthesisProblemCode !== null || Boolean(tiles?.error);
  const patch = (p: Partial<SettingsDraft>) => {
    onDraft({ ...draft, ...p });
    setShowErrors(false);
    preflight.reset();
  };
  /** 서버의 dry run으로 메모리를 확인한다. 점검만 하고 학습은 시작하지 않는다. */
  const check = (then?: () => void) => {
    if (hasErrors) return setShowErrors(true);
    preflight.mutate(
      { speed, advanced: options },
      { onSuccess: (r) => r.status !== 'insufficient' && then?.() },
    );
  };
  const refusal =
    startError instanceof ApiError && startError.code !== 'unreachable' ? startError : null;

  return (
    <div className="stack">
      <p className="rec-note">
        <Pill tone="ok">{M.recommended}</Pill> {M.recommendedNote}
      </p>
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
        <>
          <ModelChoice
            entries={entries}
            value={current.model}
            defaultModel={catalogue.data?.default ?? ''}
            onChange={(m) => onDraft({ model: m, values: {}, warm: '' })}
          />
          <Fold
            summary={M.settingsFold}
            open={Object.keys(values).length > 0 || (showErrors && hasErrors)}
          >
            <p className="small muted">{M.settingsLead}</p>
            <SettingsForm
              model={current}
              values={values}
              errors={showErrors ? built.errors : {}}
              onChange={(v) => patch({ values: { ...values, ...v } })}
              names={names}
            />
          </Fold>
          {tileable && (
            <TiledTraining
              model={current}
              task={project.task}
              draft={draft.tiles ?? null}
              error={showErrors ? (tiles?.error ?? null) : null}
              onChange={(t) => patch({ tiles: t })}
            />
          )}
          <SynthesisTraining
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
            entries={entries}
            items={warmCandidates}
            value={warm}
            onChange={(v) => patch({ warm: v })}
            loading={models.isLoading}
            anomaly={project.task === 'anomaly'}
          />
          <div className="stack">
            <p className="small">
              {changed > 0 ? M.startAdvancedSummary(changed) : M.startAdvancedDefault}
            </p>
            {showErrors && hasErrors && (
              <p role="alert" className="form-error">
                {M.fixErrors}
              </p>
            )}
            <div className="row">
              <Button
                variant="primary"
                disabled={starting || busy || preflight.isPending || !current.trainable}
                aria-busy={starting}
                onClick={() => check(() => onStart(options))}
              >
                {preflight.isPending ? M.preflightStarting : M.startAdvanced}
              </Button>
              <Button
                disabled={starting || busy || preflight.isPending || !current.trainable}
                onClick={() => check()}
              >
                {preflight.isPending ? M.preflighting : M.preflightButton}
              </Button>
              <Button
                variant="ghost"
                disabled={changed === 0}
                onClick={() => {
                  onDraft({ model: '', values: {}, warm: '' });
                  setShowErrors(false);
                }}
              >
                {M.resetSettings}
              </Button>
            </div>
            {!current.trainable && (
              <p className="small muted">
                {current.engineAvailable ? M.weightsMissing : M.engineMissing}
              </p>
            )}
            <p className="small muted">{M.memoryNote}</p>
            <PreflightResult
              result={preflight.data ?? null}
              error={preflight.error}
              pending={preflight.isPending}
            />
            {refusal && (
              <div role="alert">
                <WarningBox
                  tone="warn"
                  title={M.refusedTitle}
                  body={
                    isMemoryRefusal(refusal.message)
                      ? M.refusedMemory
                      : `${refusal.message} ${M.refusedNote}`
                  }
                />
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}

function PreflightResult({
  result,
  error,
  pending,
}: {
  result: TrainingPreflight | null;
  error: Error | null;
  pending: boolean;
}) {
  if (pending)
    return (
      <p role="status" className="small muted">
        {M.preflighting}
      </p>
    );
  if (error)
    return (
      <div role="alert">
        <WarningBox
          tone="warn"
          title={M.preflightFailed}
          body={error instanceof ApiError ? error.message : M.preflightFailed}
        />
      </div>
    );
  if (!result) return null;
  const mem = result.memory;
  const numbers = mem
    ? ([formatGiB(mem.estimatedBytes), formatGiB(mem.limitBytes)] as const)
    : null;
  if (result.status === 'insufficient' && numbers)
    return (
      <div role="alert">
        <WarningBox
          tone="warn"
          title={M.preflightTitle}
          body={M.preflightInsufficient(...numbers)}
        />
      </div>
    );
  const text =
    result.status === 'fits' && numbers
      ? M.preflightFits(...numbers)
      : result.status === 'cpu'
        ? M.preflightCpu(result.device)
        : M.preflightNotEstimated;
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
  onChange,
}: {
  entries: CatalogueModel[];
  value: string;
  defaultModel: string;
  onChange: (m: string) => void;
}) {
  const basic = entries.filter((m) => !isExperimentalModel(m.model));
  const experimental = entries.filter((m) => isExperimentalModel(m.model));
  // 허락이 확정되지 않았다는 안내는 구역에 한 번만 말하고, 모델마다는 표시만 붙인다.
  const unresolved = entries.some((m) => m.weightLicence.status !== 'approved');
  const card = (m: CatalogueModel) => {
    const weight = m.weightLicence;
    const n = modelName(m.model, entries);
    // 이용 허락과 출처는 지원 문의용이라 말풍선으로만 둔다.
    const support = [
      M.licenceCode(m.codeLicence.name, m.codeLicence.status),
      weight.source ? M.licenceSource(weight.source) : null,
      n.secondary,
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
          <b>{n.primary}</b> {m.model === defaultModel && <Pill tone="ok">{M.modelDefault}</Pill>}
          {isExperimentalModel(m.model) && <Pill tone="warn">{M.experimentalTag}</Pill>}
        </span>
        <span className="small">{M.modelUse(m.typicalUse)}</span>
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
        {weight.status !== 'approved' && (
          <span>
            <Pill tone="warn">{M.licenceWeight.unresolved}</Pill>
          </span>
        )}
        <span className="small muted">
          {m.measurement
            ? M.measurement(
                m.measurement.msPerPhoto,
                megabytes(m.measurement.sizeBytes),
                m.measurement.inputSize,
              )
            : M.measurementNone}
        </span>
      </label>
    );
  };
  return (
    <fieldset className="model-choice">
      <legend className="flabel">{M.modelChoice}</legend>
      <div className="model-cards">{basic.map(card)}</div>
      {unresolved && <p className="small muted">{M.licenceNotice}</p>}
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
  if (choices.length === 1 && choices[0] === true)
    return <p className="small muted">{M.pretrainedOnly}</p>;
  if (!choices.includes(true)) return <p className="small muted">{M.pretrainedOff}</p>;
  return (
    <label className="check">
      <input
        type="checkbox"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
      />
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
}: {
  model: CatalogueModel;
  values: FormValues;
  errors: Record<string, string>;
  onChange: (patch: Partial<FormValues>) => void;
  names: string[];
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
      {ranges.splitRatios && (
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
          <span className="hint">
            {defaultOf(model, 'splitRatios')
              ? M.defaultBeside(defaultOf(model, 'splitRatios') as string)
              : M.defaultUnknown}
          </span>
        </Field>
      )}
      {ranges.classWeights && names.length > 0 && (
        <Field id="adv-weight-0" name="classWeights" error={errors.classWeights} wide>
          <div className="row">
            {names.map((name, i) => (
              <label key={name} className="split-cell">
                <span className="small">{M.weightFor(name)}</span>
                <input
                  id={`adv-weight-${i}`}
                  className="input"
                  inputMode="decimal"
                  placeholder="1"
                  value={values.weights?.[name] ?? ''}
                  onChange={(e) =>
                    onChange({
                      weights: {
                        ...Object.fromEntries(names.map((n) => [n, values.weights?.[n] ?? ''])),
                        [name]: e.target.value,
                      },
                    })
                  }
                />
              </label>
            ))}
          </div>
          <span className="hint">
            {M.defaultBeside('1')} ·{' '}
            {M.rangeNote(
              (ranges.classWeights[0] as number) ?? 0,
              (ranges.classWeights[1] as number) ?? 0,
            )}
          </span>
        </Field>
      )}
      {extra.length > 0 && (
        <p className="small muted wide">
          {extra
            .map((k) => `${M.settings[k]?.label ?? k}: ${JSON.stringify(ranges[k])}`)
            .join(' · ')}
        </p>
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
  entries,
  items,
  value,
  onChange,
  loading,
  anomaly,
}: {
  entries: CatalogueModel[];
  items: { id: string; model: string | null; createdAt: number; warmStart: boolean }[];
  value: string;
  onChange: (v: string) => void;
  loading: boolean;
  anomaly: boolean;
}) {
  const label = (model: string | null) => {
    const n = modelName(model, entries);
    return n.secondary ? `${n.primary} (${n.secondary})` : n.primary;
  };
  // 이어 학습할 가중치가 없는 모델(빠른 분류 등)은 고를 수 없으므로 목록에서 빼고 한 줄로 이유를 말한다.
  const usable = items.filter((i) => i.warmStart);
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
                {`${label(i.model)} · ${formatUnix(i.createdAt)}`}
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
  const maxOverlap = model.ranges.tileOverlap
    ? Math.min(Number(model.ranges.tileOverlap[1]), Number(draft?.size || 0) - 1)
    : null;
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
              onChange={(e) => onChange({ ...draft, size: e.target.value })}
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
          {maxOverlap !== null && (
            <div className="field">
              <label htmlFor="adv-tile-overlap">{T.overlap}</label>
              <input
                id="adv-tile-overlap"
                className="input"
                inputMode="numeric"
                value={draft.overlap}
                aria-describedby="adv-tile-overlap-help"
                aria-invalid={Boolean(error)}
                onChange={(e) => onChange({ ...draft, overlap: e.target.value })}
              />
              <span className="hint" id="adv-tile-overlap-help">
                {T.overlapHelp(Math.max(0, maxOverlap))}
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
