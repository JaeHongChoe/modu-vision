import { Link } from 'react-router-dom';
import type { PassEvidence } from '../../api/passEvidence';
import { useRelease } from '../../api/release';
import { evidence as E } from '../../messages.evidence';
import { overview as M } from '../../messages.operation';
import { helpPath } from '../help/manual';
import { fieldSample, readableUpper, readableTarget, roundedUpper } from './evidenceSample';

export function FieldGroupingNote({ approximate }: { approximate: boolean }) {
  return (
    <p className="small muted">
      {approximate ? M.state.approximate : M.state.grouped}{' '}
      <Link className="link" to={helpPath('auto-pass', '현장-확인을-묶는-기준')}>
        {M.state.groupHelp}
      </Link>
    </p>
  );
}

/** 열람용 결과 화면에는 자동 합격 절이 없다. 현황에서 이미 받은 근거만 펼친다. */
export function ReadOnlyEvidence({
  evidence,
  label,
  groupingShown,
}: {
  evidence: PassEvidence;
  label: string;
  groupingShown?: boolean;
}) {
  const { automaticPass } = useRelease();
  const sample = fieldSample(evidence);
  const target = readableTarget(evidence);
  const upper = readableUpper(evidence, sample);
  const bound = upper === null ? E.fact.boundNone : M.state.boundValue(roundedUpper(upper, target));
  return (
    <details>
      <summary>{label}</summary>
      <dl className="facts-list">
        <dt>{evidence.field !== undefined ? E.field.field : E.fact.checked}</dt>
        <dd>
          {sample
            ? E.field.fieldValue(sample.defects, sample.caught, sample.missed)
            : M.state.unknownCount}
        </dd>
        {automaticPass && (
          <>
            <dt>{E.fact.bound}</dt>
            <dd>{bound}</dd>
            <dt>{M.state.target}</dt>
            <dd>{target === null ? M.state.unknownCount : M.state.targetValue(target)}</dd>
          </>
        )}
      </dl>
      {!sample && <p className="small warn">{M.state.damaged}</p>}
      {!groupingShown &&
        evidence.field &&
        sample &&
        (sample.defects > 0 || evidence.field.approximateUnits) && (
          <FieldGroupingNote approximate={evidence.field.approximateUnits} />
        )}
      {evidence.field && <p className="small muted">{E.field.order}</p>}
      {automaticPass && <p className="small muted">{M.state.evidenceNote}</p>}
      <Link className="link" to={helpPath('auto-pass')}>
        {M.state.evidenceHelp}
      </Link>
    </details>
  );
}
