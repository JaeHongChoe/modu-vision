import { useMemo } from 'react';
import { isPatchModel, type CatalogueModel } from '../../api';
import { synthesisProblem, synthesisSpec, type SynthesisMode } from '../../domain/synthesis';
import { synthetic as M } from '../../messages.synthetic';
import { SynthesisForm, type FullSynthesis } from '../data/SynthesisForm';

/** 설정해서 학습의 결함 생성 입력. null이면 쓰지 않는다(기존 학습). */
export interface SynthesisDraft {
  mode: SynthesisMode;
  value: FullSynthesis;
}

// 원본 패치는 불량 종류를 구별하지 않는다. 칠한 불량 없이 분할 입력을 구성할 때에는
// 서버가 학습 자료에 기록할 불량 이름을 하나 요구한다.
export function synthesisScope(
  model: string | undefined,
  segmentation: boolean,
  reviewedDefects: boolean,
) {
  const patch = isPatchModel(model);
  return { segmentation, patch, needTarget: segmentation && (!patch || !reviewedDefects) };
}
type SynthesisScope = ReturnType<typeof synthesisScope>;

/** 입력을 서버가 받는 advanced.synthesis로 */
export function synthesisBody(d: SynthesisDraft, { segmentation, needTarget }: SynthesisScope) {
  const v = d.value;
  return {
    mode: d.mode,
    kinds: v.kinds,
    size: v.size,
    contrast: v.contrast,
    blur: v.blur,
    orientation: v.orientation,
    roiFraction: v.roiFraction,
    syntheticPerGood: v.syntheticPerGood,
    ...(d.mode === 'mixed'
      ? {
          realFraction: v.realFraction,
          ...(segmentation ? { pasteFraction: v.pasteFraction } : {}),
        }
      : {}),
    ...(needTarget && v.targetClass ? { targetClass: v.targetClass } : {}),
  };
}

export function synthesisDraftProblem(
  d: SynthesisDraft | null | undefined,
  model: CatalogueModel,
  { segmentation, needTarget }: SynthesisScope,
  defectClasses: string[] | null,
): string | null {
  if (!d) return null;
  const spec = synthesisSpec(model.synthesis);
  const p = synthesisProblem({ ...d.value, mode: d.mode }, spec.perGoodMax);
  if (p) return p;
  if (d.mode === 'mixed' && d.value.pasteFraction && !segmentation) return 'pasteFraction';
  if (needTarget && (!d.value.targetClass || !defectClasses?.includes(d.value.targetClass)))
    return 'targetClass';
  return null;
}

interface Props {
  scope: SynthesisScope;
  model: CatalogueModel;
  draft: SynthesisDraft | null | undefined;
  onChange: (d: SynthesisDraft | null) => void;
  /** 영역 분할: 생성한 결함에 붙일 이름표 후보(배경 제외) */
  defectClasses: string[] | null;
  /** 이어 학습을 고르면 결함 생성은 쓸 수 없다 */
  blockedByWarm: boolean;
  showProblem: boolean;
}

/** 고급 학습의 결함 생성 구역: 사용 안 함 / 합성 전용 / 혼합, 그리고 실제 불량을 기본으로 평가에만 쓴다는 규칙 */
export function SynthesisTraining({
  scope,
  model,
  draft,
  onChange,
  defectClasses,
  blockedByWarm,
  showProblem,
}: Props) {
  const spec = useMemo(() => synthesisSpec(model.synthesis), [model.synthesis]);
  if (!model.synthesis) return null;
  const { segmentation, patch, needTarget } = scope;
  const mode: 'off' | SynthesisMode = draft ? draft.mode : 'off';
  const pick = (next: 'off' | SynthesisMode) => {
    if (next === 'off') return onChange(null);
    const value: FullSynthesis = draft?.value ?? {
      ...spec.defaults,
      targetClass: needTarget ? (defectClasses?.[0] ?? null) : null,
    };
    onChange({
      mode: next,
      value: { ...value, pasteFraction: next === 'mixed' ? value.pasteFraction : 0 },
    });
  };
  const problem = showProblem ? synthesisDraftProblem(draft, model, scope, defectClasses) : null;
  const value = draft?.value;
  return (
    <fieldset className="model-choice synthesis-training" disabled={blockedByWarm}>
      <legend className="flabel">{M.trainTitle}</legend>
      <p className="small">{M.trainLead}</p>
      <p className="small">
        <b>{M.rule}</b> {segmentation ? M.ruleDetail : M.ruleDetailNoPaste}
      </p>
      <p className="small muted">{M.limits}</p>
      {blockedByWarm && <p className="small muted">{M.independent}</p>}
      {(
        [
          ['off', M.modeOff, M.modeOffHelp],
          ['syntheticOnly', M.modeOnly, M.modeOnlyHelp],
          ['mixed', M.modeMixed, segmentation ? M.modeMixedHelp : M.modeMixedNoPaste],
        ] as const
      ).map(([key, label, help]) => (
        <label key={key} className="radio-line">
          <input
            type="radio"
            name="synthesis-mode"
            checked={mode === key}
            onChange={() => pick(key)}
          />{' '}
          <b>{label}</b> <span className="small muted">{help}</span>
        </label>
      ))}
      {draft && value && (
        <div className="stack">
          {patch && <p className="small">{M.patchTraining}</p>}
          <SynthesisForm
            idPrefix="train-synthesis"
            value={value}
            onChange={(v) => onChange({ ...draft, value: v })}
            kinds={spec.kinds}
            problem={problem}
          />
          <div className="field">
            <label htmlFor="synthesis-per-good">{M.perGood}</label>
            <input
              id="synthesis-per-good"
              className="input angle-input"
              type="number"
              step={0.25}
              value={Number.isNaN(value.syntheticPerGood) ? '' : value.syntheticPerGood}
              aria-invalid={problem === 'syntheticPerGood'}
              onChange={(e) =>
                onChange({
                  ...draft,
                  value: {
                    ...value,
                    syntheticPerGood: e.target.value === '' ? NaN : Number(e.target.value),
                  },
                })
              }
            />
            <span className="hint">
              {M.perGoodHint(spec.perGoodMax)}{' '}
              {value.syntheticPerGood > 0 && value.syntheticPerGood < 1 && M.maskMinimum}
            </span>
          </div>
          {draft.mode === 'mixed' && (
            <>
              <div className="field">
                <label htmlFor="synthesis-real">{M.realFraction}</label>
                <input
                  id="synthesis-real"
                  className="input angle-input"
                  type="number"
                  step={0.05}
                  min={0}
                  max={1}
                  value={Number.isNaN(value.realFraction) ? '' : value.realFraction}
                  aria-invalid={problem === 'realFraction'}
                  onChange={(e) =>
                    onChange({
                      ...draft,
                      value: {
                        ...value,
                        realFraction: e.target.value === '' ? NaN : Number(e.target.value),
                      },
                    })
                  }
                />
              </div>
              <div className="field">
                <label htmlFor="synthesis-paste">{M.pasteFraction}</label>
                <input
                  id="synthesis-paste"
                  className="input angle-input"
                  type="number"
                  step={0.05}
                  min={0}
                  max={1}
                  disabled={!segmentation}
                  value={Number.isNaN(value.pasteFraction) ? '' : value.pasteFraction}
                  aria-invalid={problem === 'pasteFraction'}
                  onChange={(e) =>
                    onChange({
                      ...draft,
                      value: {
                        ...value,
                        pasteFraction: e.target.value === '' ? NaN : Number(e.target.value),
                      },
                    })
                  }
                />
                {!segmentation && <span className="hint">{M.pasteNeeds}</span>}
              </div>
            </>
          )}
          {needTarget && defectClasses && (
            <div className="field">
              <label htmlFor="synthesis-target">{patch ? M.patchTarget : M.targetClass}</label>
              <select
                id="synthesis-target"
                className="input"
                value={value.targetClass ?? ''}
                aria-invalid={problem === 'targetClass'}
                onChange={(e) =>
                  onChange({ ...draft, value: { ...value, targetClass: e.target.value || null } })
                }
              >
                <option value="">{M.targetNone}</option>
                {defectClasses.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
              <span className="hint">{patch ? M.patchTargetHint : M.targetClassHint}</span>
            </div>
          )}
        </div>
      )}
    </fieldset>
  );
}
