import { useMemo, useState } from 'react';
import { useApi } from '../../api/context';
import type { FieldComparison, FieldPrediction } from '../../api/generated';
import { Button, LinkButton } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { PhotoLightbox } from '../../components/PhotoLightbox';
import { Pill } from '../../components/Tag';
import { field, fieldVerdict } from '../../messages.field';

const M = field.compare;
const PAGE = 20;

export function comparisonComplete(report: FieldComparison) {
  return (
    report.items.length > 0 &&
    [report.activeModelId, report.candidateId].every((id) => {
      const facts = report.facts?.[id];
      return (
        facts &&
        facts.total === report.items.length &&
        facts.unavailable === 0 &&
        Number.isInteger(report.correct[id])
      );
    })
  );
}

function modelDecision(row: FieldPrediction, id: string) {
  const raw = row.modelVerdicts?.[id];
  const routed = row.predictions[id];
  const result =
    raw && routed && raw !== routed
      ? M.heldVerdict(fieldVerdict(raw), fieldVerdict(routed))
      : fieldVerdict(raw);
  return row.truth === 'NG' && raw === 'OK' ? (
    <strong className="candidate-risk">{result}</strong>
  ) : (
    result
  );
}

type ComparisonProps = { id: string; report: FieldComparison };

function PhotoRows({ id, report }: ComparisonProps) {
  const service = useApi().field!;
  const [start, setStart] = useState(0);
  const [index, setIndex] = useState<number | null>(null);
  const rows = report.items;
  const end = Math.min(start + PAGE, rows.length);
  const photos = useMemo(
    () =>
      rows.map((row, i) => ({
        id: row.decisionId,
        file: row.name || M.noName(i + 1),
        url: service.holdoutImage(id, row.decisionId),
      })),
    [id, rows, service],
  );
  const current = index == null ? undefined : rows[index];
  return (
    <details className="adv">
      <summary>{M.photos(rows.length)}</summary>
      <div className="stack body">
        <p className="small muted">{M.openHelp}</p>
        <div className="table-scroll">
          <table className="data-table min-wide" aria-label={M.photos(rows.length)}>
            <thead>
              <tr>
                <th scope="col">{M.photo}</th>
                <th scope="col">{M.truth}</th>
                <th scope="col">{M.current}</th>
                <th scope="col">{M.candidate}</th>
              </tr>
            </thead>
            <tbody>
              {rows.slice(start, end).map((row, i) => (
                <tr key={row.decisionId}>
                  <th scope="row">
                    <LinkButton
                      className="note-line"
                      data-photo={row.decisionId}
                      aria-label={M.openPhoto(photos[start + i]!.file)}
                      onClick={() => setIndex(start + i)}
                    >
                      {photos[start + i]!.file}
                    </LinkButton>
                    {row.trial && <Pill tone="warn">{field.summary.trial}</Pill>}
                  </th>
                  <td>{fieldVerdict(row.truth)}</td>
                  <td>{modelDecision(row, report.activeModelId)}</td>
                  <td>{modelDecision(row, report.candidateId)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {rows.length > PAGE && (
          <div className="pager">
            <Button size="sm" disabled={!start} onClick={() => setStart(start - PAGE)}>
              {M.previous}
            </Button>
            <span role="status">{M.page(start + 1, end, rows.length)}</span>
            <Button size="sm" disabled={end === rows.length} onClick={() => setStart(start + PAGE)}>
              {M.next}
            </Button>
          </div>
        )}
        {index !== null && current && (
          <PhotoLightbox
            losslessSource
            photos={photos}
            index={index}
            onIndex={(next) => {
              setStart(Math.floor(next / PAGE) * PAGE);
              setIndex(next);
            }}
            onClose={() => setIndex(null)}
            caption={() => (
              <span className="vs small">
                {current.trial && <Pill tone="warn">{field.summary.trial}</Pill>}
                <span>
                  {M.truth} <strong>{fieldVerdict(current.truth)}</strong>
                </span>
                <span>
                  · {M.current} {modelDecision(current, report.activeModelId)}
                </span>
                <span>
                  · {M.candidate} {modelDecision(current, report.candidateId)}
                </span>
              </span>
            )}
          />
        )}
      </div>
    </details>
  );
}

export function FieldComparisonResult({ id, report }: ComparisonProps) {
  const current = report.facts?.[report.activeModelId];
  const candidate = report.facts?.[report.candidateId];
  if (!current || !candidate) return <FormError>{M.missing}</FormError>;
  const complete = comparisonComplete(report);
  return (
    <>
      <div className="table-scroll">
        <table className="data-table min-wide" aria-label={M.caption}>
          <thead>
            <tr>
              <th scope="col">{M.modelTitle}</th>
              <th scope="col" className="num">
                {M.misses}
              </th>
              <th scope="col" className="num">
                {M.held}
              </th>
              <th scope="col" className="num">
                {M.falseRejects}
              </th>
              <th scope="col" className="num">
                {M.reviews}
              </th>
              {!complete && (
                <th scope="col" className="num">
                  {M.incomplete}
                </th>
              )}
            </tr>
          </thead>
          <tbody>
            {[current, candidate].map((facts, index) => (
              <tr key={index}>
                <th scope="row">{index === 0 ? M.current : M.candidate}</th>
                <td className={(facts.missed ?? 0) > 0 ? 'num candidate-risk' : 'num'}>
                  {facts.missed === null
                    ? facts.unavailable
                      ? M.notMeasured
                      : M.noDefects
                    : M.measured(facts.missed, facts.defects)}
                </td>
                <td className="num">
                  {facts.missed ? field.summary.count(facts.heldMissed) : M.notApplicable}
                </td>
                <td className="num">
                  {facts.overcalls === null
                    ? facts.unavailable
                      ? M.notMeasured
                      : M.noGoods
                    : M.measured(facts.overcalls, facts.goods)}
                </td>
                <td className="num">{field.summary.count(facts.review)}</td>
                {!complete && <td className="num">{field.summary.count(facts.unavailable)}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {complete ? (
        <p role="status">
          {M.result(
            report.items.length,
            report.correct[report.activeModelId]!,
            report.correct[report.candidateId]!,
          )}
        </p>
      ) : (
        <FormError>{M.partial}</FormError>
      )}
      <div className="small muted">
        <p>{M.why}</p>
        <p>{M.basis}</p>
      </div>
      <PhotoRows key={report.candidateId} id={id} report={report} />
    </>
  );
}
