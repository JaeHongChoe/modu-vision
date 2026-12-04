import { useId } from 'react';

interface SegmentedProps<T extends string> {
  value: T;
  options: readonly T[] | readonly { value: T; label: string }[];
  onChange: (v: T) => void;
  label: string;
}

/** 라디오 묶음을 가로로 이어 붙인 선택 막대 */
export function Segmented<T extends string>({
  value,
  options,
  onChange,
  label,
}: SegmentedProps<T>) {
  const name = useId();
  return (
    <div className="seg" role="radiogroup" aria-label={label}>
      {options.map((o) => {
        const v = (typeof o === 'string' ? o : o.value) as T;
        const text = typeof o === 'string' ? o : o.label;
        return (
          <label key={v}>
            <input
              type="radio"
              name={name}
              value={v}
              checked={value === v}
              onChange={() => onChange(v)}
            />
            {text}
          </label>
        );
      })}
    </div>
  );
}
