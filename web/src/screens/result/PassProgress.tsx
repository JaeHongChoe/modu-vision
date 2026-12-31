import { workloadRange, perThousandRange } from '../../domain/workloadRange';
import { useRelease } from '../../api/release';
import type { RoutingForecast } from '../../api/routingForecast';
import {
  conditionCells,
  conditionNote,
  openedLoad,
  progressSummary,
  withinYear,
  type PassCondition,
  type PassProgress as Progress,
} from '../../domain/passProgress';
import { neverOpens } from '../../domain/nextStep';
import { reviewLoad } from '../../domain/resultDecision';
import { progress as M } from '../../messages.counts';
import { arrivalRule } from '../../messages.folders';
import '../../styles/pass-progress.css';

/** 허용 뒤의 양 한 줄. 줄지 않으면 화살표 대신 말과 이유로 적는다. */
function openedText(p: Progress, forecast: RoutingForecast): string | null {
  const { none, only, range } = workloadRange(forecast);
  if (none) return null;
  const now = reviewLoad(forecast).per;
  const load = openedLoad(p, now);
  if (!load || !p.opened) return null;
  const after = perThousandRange(p.opened);
  if (only) return after ? M.opened.ranged(load.per, after) : null;
  if (forecast.modelUse && after && range && !load.noGain)
    return M.opened.short(now, load.per) + ` · 현재 ${range}, 허용 후 ${after}`;
  return load.noGain
    ? M.opened.noGain(p.opened.photos, p.opened.passed, p.opened.sample)
    : M.opened.short(now, load.per);
}

/**
 * 자동 합격까지 남은 조건. 조건과 수는 서버가 자동 합격을 막는 규칙에서 읽은 값이다(backend/api/v2/pass_progress.py).
 * 보여 주기만 하며 어떤 판정도 바꾸지 않는다. 예상 시점과 허용 뒤의 양은 예상값으로 표시하고 근거를 함께 적는다.
 */

/** 합격 기준이 없는 모델은 조건을 채워도 열리지 않는다. 남은 조건의 수와 허용 뒤의 양을 말하지 않는다. */
const withoutLine = (f: RoutingForecast) => !!f.modelUse?.noPassLine || neverOpens(f.holdReason);

/** 접힌 자동 합격 카드의 한 줄 */
export function PassProgressLine({ forecast }: { forecast?: RoutingForecast }) {
  const { automaticPass } = useRelease();
  const p = forecast?.progress;
  if (!automaticPass || !p || !forecast.held || withoutLine(forecast)) return null;
  const { met, total } = progressSummary(p);
  const opened = openedText(p, forecast);
  const pace = p.pace;
  return (
    <p className="small pass-progress-line" data-testid="pass-progress-line">
      <strong>{M.summary(met, total)}</strong>
      {pace?.status === 'estimate' && ` · ${M.pace.short(withinYear(pace.days))}`}
      {pace?.status === 'not_enough' && ` · ${M.pace.shortNone}`}
      {opened && ` · ${opened}`}
    </p>
  );
}

export function PassProgressDetails({ forecast }: { forecast?: RoutingForecast }) {
  const { automaticPass } = useRelease();
  const p = forecast?.progress;
  if (!automaticPass || !p || !forecast.held || withoutLine(forecast)) return null;
  const left = p.conditions.filter((row) => row.state !== 'met');
  const met = p.conditions.filter((row) => row.state === 'met');
  const field = p.conditions.find((row) => row.key === 'field_defects');
  return (
    <div className="pass-progress" data-testid="pass-progress">
      <div className="table-scroll">
        <ConditionTable rows={left} caption={M.title} />
      </div>
      {met.length > 0 && (
        <details className="adv">
          <summary>{M.metRows(met.length)}</summary>
          <div className="body table-scroll">
            <ConditionTable rows={met} caption={M.metRows(met.length)} hideCaption />
          </div>
        </details>
      )}
      {field && (
        <ul className="small muted pass-progress-rules">
          {p.fieldMissed > 0 && field.required != null && p.fieldBase != null && (
            <li>{M.raised(p.fieldMissed, p.fieldBase, field.required)}</li>
          )}
          <li>{M.missRule}</li>
          <li>{M.resetRule}</li>
          <li>{arrivalRule.settledNoPass}</li>
        </ul>
      )}
      <Pace pace={p.pace} />
      <Opened forecast={forecast} progress={p} />
    </div>
  );
}

function ConditionTable({
  rows,
  caption,
  hideCaption = false,
}: {
  rows: PassCondition[];
  caption: string;
  hideCaption?: boolean;
}) {
  return (
    <table className="data-table pass-conditions" aria-label={hideCaption ? caption : undefined}>
      {!hideCaption && <caption>{caption}</caption>}
      <thead>
        <tr>
          <th scope="col">{M.columns.condition}</th>
          <th scope="col">{M.columns.required}</th>
          <th scope="col">{M.columns.has}</th>
          <th scope="col">{M.columns.remaining}</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => {
          const cells = conditionCells(row);
          const note = conditionNote(row);
          return (
            <tr key={row.key} data-condition={row.key} data-state={row.state}>
              <th scope="row">
                {row.key === 'stored_defects' && row.unit === 'part'
                  ? M.storedUnits
                  : M.condition[row.key]}
                {note && <span className="pass-condition-note">{note}</span>}
              </th>
              <td className="num">{cells.required}</td>
              <td className="num">{cells.has}</td>
              <td className={`num is-${row.state}`}>{cells.remaining}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function Pace({ pace }: { pace: Progress['pace'] }) {
  if (!pace || pace.status === 'met') return null;
  const T = M.pace;
  return (
    <div className="pass-estimate" data-testid="pass-pace">
      <h4 className="routing-sub">{T.title}</h4>
      {pace.status === 'estimate' ? (
        <>
          <p>
            <strong>{T.estimate(pace.windowDays, pace.parts, withinYear(pace.days))}</strong>
          </p>
          <p className="small muted">
            {T.range(pace.daysLow ?? 0, withinYear(pace.daysHigh))} {T.caution}
          </p>
        </>
      ) : (
        <p>
          {pace.status === 'not_enough'
            ? pace.hasRecords === false
              ? T.noRecords(pace.minimumDays ?? 0, pace.minimumParts ?? 0)
              : pace.windowDays === 0
                ? T.firstDay(pace.parts, pace.minimumDays ?? 0, pace.minimumParts ?? 0)
                : T.notEnough(
                    pace.windowDays,
                    pace.parts,
                    pace.minimumDays ?? 0,
                    pace.minimumParts ?? 0,
                  )
            : pace.status === 'waiting'
              ? T.waiting
              : T.otherConditions}
        </p>
      )}
    </div>
  );
}

function Opened({ forecast, progress: p }: { forecast: RoutingForecast; progress: Progress }) {
  const T = M.opened;
  const line = openedText(p, forecast);
  const why =
    forecast.modelUse?.code === 'not_usable'
      ? (p.openedUnavailable === 'evaluation_missed'
          ? '이 모델은 저장 평가에서 불량을 놓치거나 잘못 판정해 계산하지 않습니다. '
          : '') + forecast.modelUse.action
      : p.openedUnavailable && T.unavailable[p.openedUnavailable];
  if (!line && !why) return null;
  return (
    <div className="pass-estimate" data-testid="pass-opened">
      <h4 className="routing-sub">{T.title}</h4>
      {line && p.opened ? (
        <>
          <p>
            <strong>{line}</strong>
          </p>
          <p className="small muted">
            {T.basis(p.opened.split, p.opened.photos, p.opened.review, p.opened.sample)} {T.caution}
          </p>
        </>
      ) : (
        <p>{why}</p>
      )}
    </div>
  );
}
