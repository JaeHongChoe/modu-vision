import { useState } from 'react';
import type { Advanced, LastTraining } from '../../api/generated';
import type { CatalogueModel, ModelListItem } from '../../api/training';
import { Button } from '../../components/Button';
import { WarningBox } from '../../components/Warning';
import { formatDateTime } from '../../domain/format';
import { modelName } from '../../domain/modelNames';
import { synthesisSpec } from '../../domain/synthesis';
import { FORM_KEYS } from '../../domain/training';
import { training as M } from '../../messages';
import type { SettingsDraft } from './SettingsView';

type AvailableModel = Pick<
  CatalogueModel,
  'model' | 'ranges' | 'pretrainedChoices' | 'warmStart' | 'synthesis'
>;
type Warm = Pick<ModelListItem, 'id' | 'warmStart'>;

/** 모델이나 지원 항목이 바뀌었다면 일부만 복원해 같은 설정처럼 보이지 않도록 한다. */
export function retryDraft(
  options: Advanced,
  model: AvailableModel | undefined,
  models: readonly Warm[],
): SettingsDraft | null {
  if (!model || (options.model != null && options.model !== model.model)) return null;
  const { ranges } = model;
  const draft: SettingsDraft = { model: model.model, values: {}, warm: options.warmStart ?? '' };
  for (const key of FORM_KEYS) {
    const value = options[key];
    if (value == null) continue;
    if (!ranges[key]) return null;
    draft.values[key] = String(value);
  }
  if (options.pretrained != null) {
    if (!model.pretrainedChoices.includes(options.pretrained)) return null;
    draft.pretrained = options.pretrained;
  }
  if (
    draft.warm &&
    (!model.warmStart ||
      !models.some((m) => m.id === draft.warm && m.warmStart) ||
      options.synthesis ||
      options.pretrained)
  )
    return null;
  if (options.splitRatios) {
    if (!ranges.splitRatios || options.splitRatios.length !== 3) return null;
    const percent = (ratio: number) => {
      const short = Number((ratio * 100).toFixed(10));
      return String(short / 100 === ratio ? short : ratio * 100);
    };
    const [train, validation, test] = options.splitRatios.map(percent);
    if (!train || !validation || !test) return null;
    draft.values.split = [train, validation, test];
  }
  if (options.classWeights) {
    if (!ranges.classWeights) return null;
    draft.values.weights = Object.fromEntries(
      Object.entries(options.classWeights).map(([name, n]) => [name, String(n)]),
    );
  }
  if (options.tileSize != null || options.tileOverlap != null) {
    if (
      !ranges.tileSize ||
      !options.tileSize ||
      (options.tileOverlap != null && !ranges.tileOverlap)
    )
      return null;
    draft.tiles = {
      size: String(options.tileSize),
      overlap: String(options.tileOverlap ?? 0),
      overlapEdited: true,
    };
  }
  if (options.synthesis) {
    if (!model.synthesis) return null;
    const spec = synthesisSpec(model.synthesis);
    if (options.synthesis.kinds?.some((kind) => !spec.kinds.includes(kind))) return null;
    draft.synthesis = {
      mode: options.synthesis.mode ?? 'syntheticOnly',
      value: { ...spec.defaults, ...options.synthesis },
    };
  }
  return draft;
}

export function RetrySettings({
  run,
  entries,
  defaultModel,
  models,
  draft,
  change,
}: {
  run: LastTraining;
  entries: CatalogueModel[];
  defaultModel?: string | undefined;
  models: readonly Warm[] | undefined;
  draft: SettingsDraft;
  change: (next: SettingsDraft) => void;
}) {
  const [last, setLast] = useState<{ before: SettingsDraft; after: SettingsDraft } | null>(null);
  const options = run.requestedSettings;
  const at = formatDateTime(run.finishedAt ?? run.createdAt);
  const model = entries.find((m) => m.model === (options?.model ?? defaultModel));
  const title = M.retryTitle(
    run.state === 'stopped',
    at,
    options?.model ? modelName(options.model, entries).primary : null,
  );
  const restored = options ? retryDraft(options, model, models ?? []) : null;
  const applied = last?.after === draft;
  const note = !options
    ? M.retryNoSettings
    : options.warmStart && !models
      ? M.retryCheckingModel
      : !restored
        ? M.retryUnavailable
        : applied
          ? M.retryLoaded
          : M.retryLead;
  return (
    <section aria-label={M.retrySection} aria-live="polite">
      <WarningBox tone={restored ? 'info' : 'warn'} title={title} body={note}>
        {restored && (
          <Button
            size="sm"
            onClick={() => {
              if (last && applied) {
                change(last.before);
                setLast(null);
              } else {
                setLast({ before: draft, after: restored });
                change(restored);
              }
            }}
          >
            {applied ? M.retryUndo : M.retryApply}
          </Button>
        )}
      </WarningBox>
    </section>
  );
}
