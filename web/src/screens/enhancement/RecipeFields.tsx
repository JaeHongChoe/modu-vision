import type { Dispatch, SetStateAction } from 'react';
import { modelNumber } from '../../domain/modelNames';
import { formatUnix } from '../../domain/format';
import type { EnhancementMethod, RestorationModel } from '../../api';
import type { CatalogueModel } from '../../api/training';
import { PARAMS, inParameterRange, rangeOf, type RecipeDraft } from '../../domain/enhancement';
import { enhancement as M } from '../../messages.enhancement';

/** 보정 방법의 이름·매개변수 칸 (범위는 서버 카탈로그에서 읽는다) */
export function RecipeFields({
  method,
  entry,
  draft,
  setDraft,
  restorationModels,
  onModelChange,
  idPrefix,
}: {
  method: EnhancementMethod;
  entry: CatalogueModel | undefined;
  draft: RecipeDraft;
  setDraft: Dispatch<SetStateAction<RecipeDraft>>;
  restorationModels: RestorationModel[];
  onModelChange?: (id: string) => void;
  idPrefix: string;
}) {
  const setValue = (key: keyof RecipeDraft['values'], raw: string) =>
    setDraft((d) => {
      const values = { ...d.values };
      if (raw === '') delete values[key];
      else values[key] = Number(raw);
      return { ...d, values };
    });
  return (
    <div className="stack">
      <div className="enh-fields">
        <div className="field">
          <label htmlFor={`${idPrefix}-name`}>{M.nameLabel}</label>
          <input
            id={`${idPrefix}-name`}
            className="input"
            value={draft.name}
            maxLength={80}
            placeholder={M.methods[method]}
            onChange={(e) => setDraft((d) => ({ ...d, name: e.target.value }))}
            autoComplete="off"
          />
        </div>
        {PARAMS[method].length > 0 && (
          <>
            {PARAMS[method].map((p) => {
              const r = rangeOf(entry, p.key);
              const value = draft.values[p.key];
              const id = `${idPrefix}-p-${p.key}`;
              return (
                <div className="field" key={p.key}>
                  <label htmlFor={id}>{M.params[p.key] ?? p.key}</label>
                  <input
                    id={id}
                    className="input angle-input"
                    type="number"
                    inputMode="decimal"
                    step={p.integer ? 1 : 'any'}
                    aria-describedby={r ? `${id}-range` : undefined}
                    aria-invalid={
                      value === undefined ||
                      (p.integer === true && !Number.isInteger(value)) ||
                      (r !== null && !inParameterRange(value, r, p.exclusiveMin))
                    }
                    {...(r ? { min: r[0], max: r[1] } : {})}
                    value={value ?? ''}
                    onChange={(e) => setValue(p.key, e.target.value)}
                  />
                  {r && (
                    <span id={`${id}-range`} className="hint">
                      {M.range(r[0], r[1], p.exclusiveMin)}
                    </span>
                  )}
                </div>
              );
            })}
          </>
        )}
      </div>
      {method === 'flat_field' && (
        <fieldset className="field">
          <legend>{M.gridLegend}</legend>
          <div className="enh-grid">
            {draft.grid.map((v, i) => (
              <input
                key={`cell-${i + 1}`}
                className="input"
                type="number"
                min={1}
                max={255}
                aria-label={M.gridCell(i + 1)}
                value={v}
                onChange={(e) =>
                  setDraft((d) => ({
                    ...d,
                    grid: d.grid.map((x, j) => (j === i ? e.target.value : x)),
                  }))
                }
              />
            ))}
          </div>
          <span className="hint">{M.gridHint}</span>
        </fieldset>
      )}
      {method === 'restoration' && (
        <div className="field">
          <label htmlFor={`${idPrefix}-model`}>{M.restorationModel}</label>
          <select
            id={`${idPrefix}-model`}
            className="select"
            value={draft.modelId}
            onChange={(e) => {
              const id = e.target.value;
              setDraft((d) => ({ ...d, modelId: id }));
              onModelChange?.(id);
            }}
          >
            {restorationModels.map((m) => (
              <option key={m.id} value={m.id}>
                {M.modelLabel(formatUnix(m.createdAt) ?? '', modelNumber(m.id))}
              </option>
            ))}
          </select>
        </div>
      )}
    </div>
  );
}
