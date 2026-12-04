import type { TextRule } from '../../api';
import { hasRule, scoreFloor } from '../../domain/reading';
import { reading as M } from '../../messages.reading';

const R = M.rule;

/** 규칙 한 영역분. 값이 없는 칸은 보내지 않는다. 규칙이 하나도 없으면 자유 전사다. */
export function RuleEditor({
  id,
  rule,
  onChange,
}: {
  id: string;
  rule: TextRule;
  onChange: (rule: TextRule) => void;
}) {
  const set = (patch: Partial<TextRule>) => onChange({ ...rule, ...patch });
  return (
    <div className="stack">
      <div className="grid-fields">
        <div className="field">
          <label htmlFor={`${id}-expected`}>{R.expected}</label>
          <input
            id={`${id}-expected`}
            className="input mono"
            maxLength={256}
            value={rule.expected ?? ''}
            onChange={(e) => set({ expected: e.target.value })}
          />
          <span className="hint">{R.expectedHint}</span>
        </div>
        <div className="field">
          <label htmlFor={`${id}-pattern`}>{R.pattern}</label>
          <input
            id={`${id}-pattern`}
            className="input mono"
            maxLength={256}
            placeholder="KA-######"
            value={rule.pattern ?? ''}
            onChange={(e) => set({ pattern: e.target.value })}
          />
          <span className="hint">{R.patternHint}</span>
        </div>
        <div className="field">
          <label htmlFor={`${id}-allowed`}>{R.allowed}</label>
          <input
            id={`${id}-allowed`}
            className="input mono"
            maxLength={512}
            value={rule.allowed ?? ''}
            onChange={(e) => set({ allowed: e.target.value })}
          />
          <span className="hint">{R.allowedHint}</span>
        </div>
        <div className="field">
          <label htmlFor={`${id}-length`}>{R.length}</label>
          <input
            id={`${id}-length`}
            className="input"
            inputMode="numeric"
            value={rule.length ?? ''}
            onChange={(e) => {
              const n = Number(e.target.value);
              set({
                length:
                  e.target.value === '' || !Number.isInteger(n) || n < 1 ? null : Math.min(256, n),
              });
            }}
          />
          <span className="hint">{R.lengthHint}</span>
        </div>
      </div>
      <label className="check small">
        <input
          type="checkbox"
          checked={rule.checksum === 'luhn'}
          onChange={(e) => set({ checksum: e.target.checked ? 'luhn' : null })}
        />
        {R.checksum}
      </label>
      <p className="small muted">{hasRule(rule) ? R.floor(scoreFloor(rule)) : R.freeFloor}</p>
    </div>
  );
}

export function ruleSummary(rule: TextRule): string {
  const parts: string[] = [];
  if (rule.expected) parts.push(R.summary.expected(rule.expected));
  if (rule.pattern) parts.push(R.summary.pattern(rule.pattern));
  if (rule.allowed) parts.push(R.summary.allowed(rule.allowed));
  if (rule.length) parts.push(R.summary.length(rule.length));
  if (rule.checksum) parts.push(R.summary.checksum);
  return parts.length ? parts.join(' · ') : R.summary.free;
}
