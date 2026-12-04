import type { ReactNode } from 'react';
import { DEFECT_KINDS, type DefectKind, type SynthesisSettings } from '../../domain/synthesis';
import { synthetic as M } from '../../messages.synthetic';

/** 미리보기와 학습이 같이 쓰는 결함 생성 설정 칸. 값은 서버 스키마의 기본값에서 시작한다. */
export type FullSynthesis = Required<
  Pick<
    SynthesisSettings,
    | 'kinds'
    | 'size'
    | 'contrast'
    | 'blur'
    | 'orientation'
    | 'roiFraction'
    | 'syntheticPerGood'
    | 'realFraction'
    | 'pasteFraction'
  >
> &
  Pick<SynthesisSettings, 'mode' | 'targetClass'>;

interface Props {
  value: FullSynthesis;
  onChange: (next: FullSynthesis) => void;
  /** 서버 스키마에 있는 종류 */
  kinds: readonly DefectKind[];
  disabled?: boolean;
  /** 어느 칸이 틀렸는지 (synthesisProblem의 결과) */
  problem?: string | null;
  idPrefix: string;
}

const num = (e: { target: { value: string } }) =>
  e.target.value === '' ? NaN : Number(e.target.value);

function Pair({
  id,
  label,
  hint,
  value,
  step,
  onChange,
  disabled,
  invalid,
}: {
  id: string;
  label: string;
  hint: string;
  value: number[];
  step: number;
  onChange: (v: [number, number]) => void;
  disabled?: boolean;
  invalid: boolean;
}) {
  return (
    <div className="field">
      <span className="flabel" id={`${id}-l`}>
        {label}
      </span>
      <div className="row" role="group" aria-labelledby={`${id}-l`}>
        {[0, 1].map((i) => (
          <label key={i} className="field-inline">
            <span className="small">{i === 0 ? M.min : M.max}</span>
            <input
              className="input angle-input"
              type="number"
              step={step}
              value={Number.isNaN(value[i]) ? '' : value[i]}
              disabled={disabled}
              aria-invalid={invalid}
              onChange={(e) => {
                const next: [number, number] = [value[0] as number, value[1] as number];
                next[i] = num(e);
                onChange(next);
              }}
            />
          </label>
        ))}
      </div>
      <span className="hint">{hint}</span>
    </div>
  );
}

export function SynthesisForm({ value, onChange, kinds, disabled, problem, idPrefix }: Props) {
  const set = (patch: Partial<FullSynthesis>) => onChange({ ...value, ...patch });
  const toggle = (k: DefectKind, on: boolean) =>
    set({
      kinds: on
        ? DEFECT_KINDS.filter((x) => x === k || value.kinds.includes(x))
        : value.kinds.filter((x) => x !== k),
    });
  return (
    <div className="stack synthesis-form">
      <fieldset className="budget-choice">
        <legend className="flabel">{M.kindsLegend}</legend>
        <div className="chips" role="group" aria-label={M.kindsLegend}>
          {kinds.map((k) => (
            <label key={k} className="check">
              <input
                type="checkbox"
                checked={value.kinds.includes(k)}
                disabled={disabled}
                onChange={(e) => toggle(k, e.target.checked)}
              />
              {M.kinds[k]}
            </label>
          ))}
        </div>
        <p className="small muted">{M.kindsNote}</p>
        {problem === 'kinds' && <p role="alert">{M.invalid.kinds}</p>}
      </fieldset>
      <Pair
        id={`${idPrefix}-size`}
        label={M.size}
        hint={M.sizeHint}
        value={value.size}
        step={1}
        disabled={disabled}
        invalid={problem === 'size'}
        onChange={(size) => set({ size })}
      />
      <Pair
        id={`${idPrefix}-contrast`}
        label={M.contrast}
        hint={M.contrastHint}
        value={value.contrast}
        step={0.05}
        disabled={disabled}
        invalid={problem === 'contrast'}
        onChange={(contrast) => set({ contrast })}
      />
      <Pair
        id={`${idPrefix}-blur`}
        label={M.blur}
        hint={M.blurHint}
        value={value.blur}
        step={0.5}
        disabled={disabled}
        invalid={problem === 'blur'}
        onChange={(blur) => set({ blur })}
      />
      <Pair
        id={`${idPrefix}-orientation`}
        label={M.orientation}
        hint={M.orientationHint}
        value={value.orientation}
        step={5}
        disabled={disabled}
        invalid={problem === 'orientation'}
        onChange={(orientation) => set({ orientation })}
      />
      <div className="field">
        <span className="flabel" id={`${idPrefix}-roi-l`}>
          {M.roi}
        </span>
        <div className="row" role="group" aria-labelledby={`${idPrefix}-roi-l`}>
          {M.roiParts.map((part, i) => (
            <label key={part} className="field-inline">
              <span className="small">{part}</span>
              <input
                className="input angle-input"
                type="number"
                step={0.05}
                value={Number.isNaN(value.roiFraction[i]) ? '' : value.roiFraction[i]}
                disabled={disabled}
                aria-invalid={problem === 'roiFraction'}
                onChange={(e) => {
                  const roi = [...value.roiFraction];
                  roi[i] = num(e);
                  set({ roiFraction: roi });
                }}
              />
            </label>
          ))}
        </div>
        <span className="hint">{M.roiHint}</span>
      </div>
      {problem && M.invalid[problem] && problem !== 'kinds' && <Alert>{M.invalid[problem]}</Alert>}
    </div>
  );
}

function Alert({ children }: { children: ReactNode }) {
  return <p role="alert">{children}</p>;
}
