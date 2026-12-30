import { Link } from 'react-router-dom';
import type { EvaluationSheet, SheetFigures } from '../../api/evaluationSheets';
import { Card } from '../../components/Card';
import { Fold } from '../../components/Fold';
import { Pill } from '../../components/Tag';
import { formatStampSeconds } from '../../domain/format';
import {
  deletedGood,
  duration,
  evaluation as M,
  holdAction,
  holdText,
  limits,
  photoGroups,
  upperPercent,
} from '../../messages.evaluation';
import { operatePath } from './paths';

/** 다음 행동이 가리키는 곳. 한도와 복원 확인은 같은 화면의 입력으로 간다. */
const target = (projectId: string, to: NonNullable<(typeof holdAction)['no_photos']['to']>) =>
  to === 'limit' || to === 'restore'
    ? `#sheet-${to}`
    : operatePath(projectId, to === 'overview' ? '' : to);

export type Outdated = NonNullable<EvaluationSheet['outdated']> | null;

/** 결론 한 마디. 복원 전이나 이전 집계 방법의 평가표는 지금의 결론처럼 보이지 않게 한다. */
export function ConclusionPill({
  conclusion,
  outdated,
}: {
  conclusion: SheetFigures['conclusion'];
  outdated: Outdated;
}) {
  const word = M.conclusion[conclusion];
  if (!outdated) return <Pill tone={conclusion === 'hold' ? 'warn' : 'ok'}>{word}</Pill>;
  return (
    <>
      <Pill>{M.outdated[outdated]}</Pill> <span className="small muted">{M.then(word)}</span>
    </>
  );
}

/**
 * 결론 → 사유 → 다음에 할 일, 그 아래 분모가 있는 네 수. 미리 보기와 저장한 평가표가 같이 쓴다.
 * 저장한 평가표는 지난 기록이므로 다음에 할 일을 권하지 않는다.
 */
export function SheetConclusion({
  projectId,
  sheet,
  stored = false,
  outdated = null,
}: {
  projectId: string;
  sheet: SheetFigures;
  stored?: boolean;
  /** 저장한 평가표가 지금의 결론이 아닌 이유 */
  outdated?: Outdated;
}) {
  const counted = sheet.countedAt ?? ('createdAt' in sheet ? String(sheet.createdAt) : null);
  const held = sheet.conclusion === 'hold';
  const { misses, photos, load, reviewTime, evidence } = sheet;
  const waiting = sheet.waitingPhotos ?? photos.unconfirmed;
  const bound = evidence.upper95 === null ? M.kpi.noBound : upperPercent(evidence.upper95);
  return (
    <Card pad className="stack" role="region" aria-labelledby="sheet-conclusion">
      <div className="row">
        <h2 id="sheet-conclusion" className="h3">
          {stored ? M.storedTitle : M.nowTitle}
        </h2>
        <ConclusionPill conclusion={sheet.conclusion} outdated={outdated} />
        {counted && (
          <span className="small muted">{M.countedAt(formatStampSeconds(counted) ?? counted)}</span>
        )}
      </div>
      {outdated && <p role="note">{M.outdatedNote[outdated]}</p>}
      {held ? (
        <ol className="sheet-holds" aria-label={M.reasonsTitle}>
          {sheet.holds.map((hold) => {
            const next = holdAction[hold.code];
            return (
              <li key={hold.code}>
                <strong>{holdText(hold, sheet)}</strong>
                {!stored && (
                  <p className="small">
                    {next.text}{' '}
                    {next.to &&
                      (next.to === 'limit' || next.to === 'restore' ? (
                        <a href={target(projectId, next.to)}>{next.link}</a>
                      ) : (
                        <Link to={target(projectId, next.to)}>{next.link}</Link>
                      ))}
                  </p>
                )}
              </li>
            );
          })}
        </ol>
      ) : (
        <p>{M.met}</p>
      )}
      <div className="stat-row sheet-stats">
        <div data-tile="missed">
          <span>{M.kpi.missed}</span>
          <b className={misses.missedParts || misses.elsewhere ? 'defect-risk' : undefined}>
            {misses.defectiveParts ? M.parts(misses.missedParts) : '미측정'}
          </b>
          <small>{M.kpi.missedDetail(misses.defectiveParts, bound)}</small>
        </div>
        <div data-tile="waiting">
          <span>{M.kpi.waiting}</span>
          <b>{photos.total ? M.photos(waiting) : '미측정'}</b>
          <small>{M.kpi.waitingDetail(sheet)}</small>
        </div>
        <div data-tile="sent">
          <span>{M.kpi.sent}</span>
          <b>{load.records ? M.records(load.sent) : '미측정'}</b>
          <small>{M.kpi.sentDetail(load.sent, load.records)}</small>
        </div>
        <div data-tile="time">
          <span>{M.kpi.time}</span>
          <b>{duration(reviewTime.seconds)}</b>
          <small>{M.kpi.timeDetail(reviewTime.reviewed, reviewTime.measured)}</small>
        </div>
      </div>
      {misses.unnumberedPhotos > 0 && (
        <p className="small" data-testid="sheet-parts">
          {M.partsBoth(misses)}
        </p>
      )}
      {misses.missedParts + misses.elsewhere > 0 && (
        <p className="small" data-testid="sheet-miss-units">
          {M.missUnitsText(misses)}
        </p>
      )}
      <p className="small muted">{M.rule(sheet)}</p>
      {!held && <p className="small">{M.notGuarantee}</p>}
    </Card>
  );
}

/** 무엇을 어떤 기준으로 셌는지. 보고서의 ‘작성 근거’와 ‘사진 구분’과 같은 값이다. */
export function SheetDetails({
  sheet,
  anomaly = false,
  person = (name) => name,
}: {
  sheet: SheetFigures;
  anomaly?: boolean;
  person?: (name: string) => string;
}) {
  const { basis, selection: s, misses, load, reviewTime, photos, statement } = sheet;
  const stamp = (iso: string) => formatStampSeconds(iso) ?? iso;
  const rows: [string, string][] = [
    [M.model, [basis.modelName, basis.modelNumber].filter(Boolean).join(' · ')],
    [M.criterion, M.criterionText(basis.criterion, anomaly)],
    [M.fixed, `${stamp(basis.fixedAt)} · ${M.fixedBy[basis.fixedBy]}`],
    [
      M.selection,
      `${s.firstDay && s.lastDay ? M.period(s.firstDay, s.lastDay) : M.all} · ${stamp(s.start)} ~ ${stamp(s.end)}`,
    ],
    [M.numbered, M.parts(misses.numberedParts)],
    [M.unnumbered, M.unnumberedText(misses)],
    [M.allParts, M.parts(misses.allParts)],
    [M.stated, statement ? M.statedBy(person(statement.by), stamp(statement.at)) : M.statedNone],
    [M.carried, M.carriedText(sheet)],
    [M.elsewhere, M.photos(misses.elsewhere)],
    [M.missUnits, M.missUnitsText(misses)],
    [M.risks, M.counted(misses.risks)],
    [M.unanswered, M.counted(misses.unanswered)],
    [M.load, M.loadText(sheet)],
    [M.observed, M.hours(load.observedHours)],
    [M.median, duration(reviewTime.medianSeconds)],
    [M.pixels, M.pixelsText(sheet.newness)],
    [M.earlier, M.earlierText(sheet.newness)],
  ];
  return (
    <section className="stack" aria-label={M.detailsTitle}>
      {s.outsideRecords > 0 && (
        <p className="small" role="status">
          {M.outside(s.outsideRecords, s.outsideUnconfirmed)}
        </p>
      )}
      <Fold summary={M.detailsTitle}>
        <div className="table-scroll">
          <table className="data-table sheet-facts">
            <tbody>
              {rows.map(([name, value]) => (
                <tr key={name}>
                  <th scope="row">{name}</th>
                  <td>{value}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Fold>
      <div>
        <h3 className="h3">{M.limitsTitle}</h3>
        <ul className="sheet-limits small">
          {limits(sheet, stamp).map((text) => (
            <li key={text}>{text}</li>
          ))}
        </ul>
      </div>
      <Fold summary={M.groupsTitle}>
        <div className="table-scroll">
          <table className="data-table" data-testid="sheet-groups">
            <caption className="small muted">{M.groupsCaption(photos.total)}</caption>
            <thead>
              <tr>
                <th scope="col">{M.colGroup}</th>
                <th scope="col" className="num">
                  {M.colPhotos}
                </th>
                <th scope="col">{M.colNote}</th>
              </tr>
            </thead>
            <tbody>
              {photoGroups.map(([key, name, note]) => (
                <tr key={key}>
                  <th scope="row">{name}</th>
                  <td className="num">{M.counted(photos[key])}</td>
                  <td>{key === 'good' ? deletedGood(photos) : note}</td>
                </tr>
              ))}
              <tr>
                <th scope="row">{M.total}</th>
                <td className="num">{M.photos(photos.total)}</td>
                <td />
              </tr>
            </tbody>
          </table>
        </div>
      </Fold>
    </section>
  );
}
