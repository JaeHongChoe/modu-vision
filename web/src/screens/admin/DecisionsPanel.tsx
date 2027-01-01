import { usePersonName } from '../TeamSession';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useApi } from '../../api/context';
import type { DecisionSearchQuery } from '../../api/trends';
import { useDecisionSearch } from '../../api/trendsHooks';
import { search as S } from '../../messages.trends';
import { records as T } from '../../messages.sfAdmin';
import {
  ApiError,
  useDecisions,
  decisionFileName,
  useExportDecisions,
  type Decision,
  type DecisionExportFormat,
  type DecisionQuery,
} from '../../api';
import { Drawer } from '../../components/Dialogs';
import { Button, LinkButton } from '../../components/Button';
import { Card } from '../../components/Card';
import { LoadingBlock, RetryNotice } from '../../components/StateMessage';
import { useToast } from '../../components/Toast';
import { DownloadRefusal } from '../../components/FileDownload';
import { VerdictBadge } from '../../components/VerdictBadge';
import { RecordedVerdict } from '../../components/RecordedVerdict';
import { saysHold, secondCheckText, shortHold } from '../../domain/inspection';
import { PassNote } from '../../components/ReleaseNote';
import { operationBound, operationStamp } from '../../domain/operationTime';
import { useOperationDay } from '../../api/operationDay';
import { overview } from '../../messages.operation';
import { carry, line as L } from '../../messages.line';
import { inspection as I, verdictWord } from '../../messages';
import { reviewFlow as RF } from '../../messages.review';
import { ProjectPicker, useProjectPick } from './ProjectPicker';
import { ProjectWarnings } from '../ProjectWarnings';
import { PhotoLightbox } from '../../components/PhotoLightbox';
import { photoOfDecision } from '../../domain/fieldNotice';
import { LinePhotoView } from './LinePhotoView';
import { VERDICTS, searchFrom, withConditions, type VerdictChoice } from './recordsAddress';

const PAGE = 50;

/** 이 쪽에 공개된 판정만 센다. 옛 기록에 표시가 없다고 직접 판정으로 단정하지 않는다. */
export function decisionOrigins(rows: Pick<Decision, 'overrideHistory'>[]) {
  let assisted = 0,
    unmarked = 0;
  for (const row of rows)
    for (const event of row.overrideHistory) {
      if (typeof event.decision !== 'string' || !event.decision) continue;
      if (event.viaAssistant === true) assisted++;
      else unmarked++;
    }
  return { assisted, unmarked };
}

function Origins({ rows }: { rows: Pick<Decision, 'overrideHistory'>[] }) {
  const { assisted, unmarked } = decisionOrigins(rows);
  if (!assisted && !unmarked) return null;
  return (
    <p className="small muted">
      이 쪽의 판정 이력 · 도우미 승인 {assisted}건 · 표시 없음 {unmarked}건
    </p>
  );
}

export function DecisionsPanel() {
  const { projects, query, missing, projectId, setProjectId } = useProjectPick();
  const picker = projects.length > 0 && (
    <ProjectPicker
      label={L.decisions.projectPick}
      projects={projectId ? projects : [{ id: '', name: L.keys.choose }, ...projects]}
      value={projectId}
      onChange={setProjectId}
    />
  );
  return (
    <div className="stack">
      {projectId && <ProjectWarnings key={projectId} projectId={projectId} page="" />}
      {query.isPending && <LoadingBlock text={L.keys.loading} />}
      {query.isError && (
        <RetryNotice message={L.keys.failed} onRetry={() => void query.refetch()} />
      )}
      {missing && <p role="alert">{L.keys.missing}</p>}
      {query.isSuccess && !missing && projects.length === 0 && (
        <p className="muted">{L.decisions.noProjects}</p>
      )}
      {projectId ? (
        <DecisionRecords key={`r${projectId}`} projectId={projectId} picker={picker} />
      ) : (
        missing && picker
      )}
    </div>
  );
}

/**
 * 프로젝트의 기록 화면은 주소가 바뀌면 새로 그려진다. 조회를 누른 사람이 제목으로 밀려나지 않도록,
 * 누른 때의 자리를 적어 두었다가 새 화면이 같은 칸에 초점을 돌려준다.
 */
const leaving = { control: '', top: 0 };

const denied = (error: unknown) =>
  error instanceof ApiError &&
  ['forbidden', 'not_found', 'http-403', 'http-404'].includes(error.code);

export function DecisionRecords({ projectId, picker }: { projectId: string; picker?: ReactNode }) {
  const day = useOperationDay(projectId);
  // 날짜는 뒤에서 다시 읽는다. 한 번 실패했다고 열어 둔 이력과 입력하던 조건을 치우지 않는다.
  if (day.isError && (!day.data || denied(day.error)))
    return (
      <>
        {picker}
        <RetryNotice
          message={denied(day.error) ? L.decisions.projectUnavailable : L.decisions.dayFailed}
          onRetry={() => void day.refetch()}
        />
      </>
    );
  if (!day.data)
    return (
      <>
        {picker}
        <LoadingBlock />
      </>
    );
  const { timeZone, legacy } = day.data;
  return (
    <RecordListing
      key={timeZone}
      today={day.data.day}
      projectId={projectId}
      timeZone={timeZone}
      zoneLabel={overview.today.zone(timeZone, legacy)}
      picker={picker}
    />
  );
}

type RecordClock = { timeZone: string; zoneLabel: string };

function RecordListing({
  projectId,
  timeZone,
  zoneLabel,
  today,
  picker,
}: RecordClock & { projectId: string; today: string; picker?: ReactNode }) {
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const canSearch = Boolean(useApi().trends);
  const [newestFirst, setNewestFirst] = useState(() => params.get('newest') !== '0');
  const [startIn, setStartIn] = useState(() => params.get('from') ?? '');
  const [endIn, setEndIn] = useState(() => params.get('to') ?? '');
  const start = operationBound(startIn, false, timeZone);
  const end = operationBound(endIn, true, timeZone);
  const [range, setRange] = useState({ start, end });
  const [search, setSearch] = useState<DecisionSearchQuery | null>(() =>
    canSearch ? searchFrom(params) : null,
  );
  const [draft, setDraft] = useState<SearchInput>({
    text: search?.q ?? '',
    field: search?.field ?? 'any',
    verdict: search?.verdict ?? '',
  });
  const q = draft.text.trim();
  const invalid = (startIn.trim() !== '' && !start) || (endIn.trim() !== '' && !end);
  const reversed = Boolean(start && end && start >= end);
  const changed =
    start !== range.start ||
    end !== range.end ||
    q !== (search?.q ?? '') ||
    draft.verdict !== (search?.verdict ?? '') ||
    (q !== '' && draft.field !== (search?.field ?? 'any'));
  const ready = !invalid && !reversed && !changed;
  /** 쪽마다 시작 위치(이전 쪽의 nextCursor). 첫 쪽은 빈 값 */
  const [cursors, setCursors] = useState<string[]>(['']);
  const query: DecisionQuery = {
    timeZone,
    ...(range.start ? { start: range.start } : {}),
    ...(range.end ? { end: range.end } : {}),
    ...(cursors.at(-1) ? { after: cursors.at(-1) as string } : {}),
    ...(!search && newestFirst ? { newestFirst: true } : {}),
    limit: PAGE,
  };
  const listed = useDecisions(ready && !search ? projectId : undefined, query);
  const found = useDecisionSearch(projectId, ready && search ? { ...search, ...query } : null);
  const page = search ? found : listed;
  const exporter = useExportDecisions(projectId);
  const blocked = invalid || reversed || exporter.isPending;
  const [saved, setSaved] = useState<{
    format: DecisionExportFormat;
    after: string | null;
    part: number;
    count: number | null;
    name: string;
  } | null>(null);
  const listStart = useRef<HTMLParagraphElement>(null);
  const retry = useRef<HTMLButtonElement>(null);
  // 오늘 검사에서 넘어온 경우, 검색 양식 아래에 가려진 첫 판정으로 바로 이동한다.
  const moved = useRef(!leaving.control && newestFirst && Boolean(startIn) && startIn === endIn);
  useEffect(() => {
    const { control, top } = leaving;
    if (!control) return;
    leaving.control = '';
    window.scrollTo({ top });
    document.getElementById(control)?.focus({ preventScroll: true });
  }, [params]);
  const offset = (cursors.length - 1) * PAGE;
  const changePage = (next: string[]) => {
    moved.current = true;
    setCursors(next);
  };

  const apply = (clear = false) => {
    if (invalid || reversed || exporter.isPending) return;
    // 운영 추이에서 넘어온 조건은 직접 해제하기 전까지 검색어와 함께 유지한다.
    const next: DecisionSearchQuery = clear ? {} : { ...search };
    delete next.q;
    delete next.field;
    if (clear) setDraft({ text: '', field: 'any', verdict: '' });
    else {
      if (q) {
        next.q = q;
        next.field = draft.field;
      }
      if (draft.verdict) next.verdict = draft.verdict;
      else delete next.verdict;
    }
    const applied = Object.keys(next).length ? next : null;
    setSearch(applied);
    setRange({ start, end });
    setCursors(['']);
    setSaved(null);
    exporter.reset();
    const address = withConditions(params, {
      from: startIn,
      to: endIn,
      newestFirst,
      search: applied,
    });
    if (address.toString() !== params.toString()) {
      const active = document.activeElement?.id ?? '';
      leaving.control = clear ? 'records-q' : active.startsWith('records-') ? active : 'records-go';
      leaving.top = window.scrollY;
      setParams(address, { replace: true });
    } else if (ready && !clear && cursors.length === 1) void page.refetch();
  };
  const limit = search ? 200 : 1000;
  // 같은 쪽을 뒤에서 다시 읽다가 실패하면 읽어 둔 기록과 그 위에 열린 이력을 그대로 두고, 실패는 위에 알린다.
  const data = ready && !page.isPlaceholderData && !denied(page.error) ? page.data : undefined;
  const exportDisabled = exporter.isPending || !data;
  useEffect(() => {
    const target = data ? listStart.current : page.isError ? retry.current : null;
    if (!moved.current || !target) return;
    moved.current = false;
    target.focus({ preventScroll: true });
    target.scrollIntoView({ block: data ? 'start' : 'center' });
  }, [data, cursors.length, page.isError]);
  const doExport = (format: DecisionExportFormat, after?: string, part = 1) =>
    exporter.mutate(
      {
        query: {
          timeZone,
          ...(range.start ? { start: range.start } : {}),
          ...(range.end ? { end: range.end } : {}),
          ...(search ? { search } : newestFirst ? { newestFirst: true } : {}),
          ...(after ? { after } : {}),
          limit,
        },
        format,
        part,
      },
      {
        onSuccess: ({ filename, nextCursor, count }) => {
          const name = decisionFileName(filename, part);
          toast(T.exportToast(name, count));
          setSaved({ format, after: nextCursor, part, count, name });
        },
      },
    );
  const error = page.error;

  return (
    <>
      <Card pad className="stack-sm">
        <h2 className="sr">{canSearch ? T.title : L.decisions.range}</h2>
        <form
          className="decision-fields"
          role={canSearch ? 'search' : undefined}
          onSubmit={(e) => {
            e.preventDefault();
            apply();
          }}
        >
          {picker}
          <div className="decision-group">
            <label>
              <span className="small">{L.decisions.start}</span>
              <input
                id="records-from"
                type="text"
                inputMode="numeric"
                className="input day-input"
                placeholder={L.decisions.dayPlaceholder}
                aria-invalid={startIn.trim() !== '' && !start}
                value={startIn}
                onChange={(e) => setStartIn(e.target.value)}
              />
            </label>
            <label>
              <span className="small">{L.decisions.end}</span>
              <input
                id="records-to"
                type="text"
                inputMode="numeric"
                className="input day-input"
                placeholder={L.decisions.dayPlaceholder}
                aria-invalid={endIn.trim() !== '' && !end}
                value={endIn}
                onChange={(e) => setEndIn(e.target.value)}
              />
            </label>
          </div>
          {canSearch && <SearchFields search={search} draft={draft} setDraft={setDraft} />}
          <Button id="records-go" type="submit" size="sm" variant="primary" disabled={blocked}>
            {L.decisions.query}
          </Button>
          {search && (
            <Button size="sm" disabled={blocked} onClick={() => apply(true)}>
              {S.clear}
            </Button>
          )}
          <details className="small muted decision-help">
            <summary>{T.searchHelp}</summary>
            <p>
              {L.decisions.rangeNote(zoneLabel)} {L.decisions.includesDeleted}
            </p>
            {canSearch && <p>{S.note}</p>}
          </details>
        </form>
        {invalid && (
          <p role="alert" className="form-error">
            {L.decisions.dayInvalid}
          </p>
        )}
        {reversed && (
          <p role="alert" className="form-error">
            {L.decisions.rangeReversed}
          </p>
        )}
        <SearchChips search={search} />
        {!ready && (
          <p role="status" className="small">
            {invalid || reversed ? L.decisions.fixDates : L.decisions.changePending}
          </p>
        )}
        {ready && (page.isPending || page.isPlaceholderData) && (
          <LoadingBlock text={L.decisions.loading} />
        )}
        {ready && page.isError && (
          <>
            <p role="alert">
              {error instanceof ApiError ? error.message : L.decisions.failed}
              {data && ` ${L.decisions.stale}`}
            </p>
            <div className="row">
              <Button
                ref={retry}
                size="sm"
                disabled={page.isFetching}
                onClick={() => {
                  moved.current = true;
                  void page.refetch();
                }}
              >
                {L.decisions.retryPage(cursors.length)}
              </Button>
              {cursors.length > 1 && (
                <Button
                  size="sm"
                  disabled={page.isFetching}
                  onClick={() => changePage(cursors.slice(0, -1))}
                >
                  {L.decisions.prev}
                </Button>
              )}
            </div>
          </>
        )}
        {data && (
          <div className="row between">
            <p
              ref={listStart}
              tabIndex={-1}
              className="decision-position small muted"
              aria-live="polite"
            >
              {!startIn.trim() && !endIn.trim() && `${L.decisions.all} · `}
              {startIn && startIn === endIn && `${startIn} · `}
              {L.decisions.page(cursors.length)} · {L.decisions.shown(data.items.length)} ·{' '}
              {L.decisions.order(Boolean(search) || newestFirst)}
            </p>
            {!search && (data.items.length > 1 || cursors.length > 1 || data.nextCursor) && (
              <LinkButton
                className="small"
                disabled={exporter.isPending || page.isFetching}
                onClick={() => {
                  setNewestFirst(!newestFirst);
                  setSaved(null);
                  exporter.reset();
                  changePage(['']);
                }}
              >
                {newestFirst ? L.decisions.oldest : L.decisions.newest}
              </LinkButton>
            )}
          </div>
        )}
        {data && data.items.length === 0 && (
          <p className="muted">
            {startIn.trim() > today
              ? L.decisions.future(zoneLabel, today)
              : search
                ? S.empty
                : L.decisions.empty}
          </p>
        )}
        {data?.items.some((d) => saysHold(reasonsOf(d))) && <PassNote />}
        {data && data.items.length > 0 && (
          <div className="table-scroll">
            <table className="data-table decision-table">
              <caption className="sr">{L.decisions.title}</caption>
              <thead>
                <tr>
                  <th scope="col">{L.decisions.time}</th>
                  <th scope="col">{L.decisions.name}</th>
                  <th scope="col">{S.partColumn}</th>
                  <th scope="col">{L.decisions.source}</th>
                  <th scope="col">{L.decisions.verdict}</th>
                  <th scope="col">{L.decisions.reasons}</th>
                  <th scope="col">{L.decisions.history}</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((d) => (
                  <DecisionRow key={d.decisionId} d={d} timeZone={timeZone} zoneLabel={zoneLabel} />
                ))}
              </tbody>
            </table>
          </div>
        )}
        {data && (
          <div className="row between">
            <span className="small muted">
              {data.items.length > 0 &&
                L.decisions.rangeOfRows(offset + 1, offset + data.items.length)}
            </span>
            <div className="row">
              <Button
                size="sm"
                disabled={cursors.length === 1 || page.isFetching}
                onClick={() => changePage(cursors.slice(0, -1))}
              >
                {L.decisions.prev}
              </Button>
              <Button
                size="sm"
                disabled={!data.nextCursor || page.isFetching}
                onClick={() => {
                  const next = data.nextCursor;
                  if (next) changePage([...cursors, next]);
                }}
              >
                {L.decisions.next}
              </Button>
            </div>
          </div>
        )}
        {data && <Origins rows={data.items} />}
      </Card>

      <Card pad className="stack">
        <h2 className="h3">{L.decisions.exportTitle}</h2>
        <p className="small muted">
          {search ? L.decisions.exportSearchLead : L.decisions.exportLead}
        </p>
        <div className="row">
          <Button size="sm" disabled={exportDisabled} onClick={() => doExport('csv')}>
            {L.decisions.csv}
          </Button>
          <Button size="sm" disabled={exportDisabled} onClick={() => doExport('jsonl')}>
            {L.decisions.jsonl}
          </Button>
        </div>
        {ready && <DownloadRefusal error={exporter.error} fallback={L.decisions.exportFailed} />}
        <p className="small muted">
          {L.decisions.csvNote} {L.decisions.jsonlNote}
        </p>
        {ready && saved && (
          <div role="status" className="stack">
            <p>
              <span>{T.exportStarted}</span>{' '}
              <span>{L.decisions.exportedRows(saved.name, saved.count)}</span>
            </p>
            {saved.after && <p className="small">{L.decisions.exportMore}</p>}
            {saved.after && (
              <div>
                <Button
                  size="sm"
                  disabled={exportDisabled}
                  onClick={() => doExport(saved.format, saved.after ?? undefined, saved.part + 1)}
                >
                  {L.decisions.exportContinue(limit)}
                </Button>
              </div>
            )}
          </div>
        )}
      </Card>
    </>
  );
}

type Change = Decision['overrideHistory'][number];

function editor(event: Change) {
  const user = event.actor ?? event.reviewer;
  return typeof user === 'string' && user ? user : null;
}

const by = (event: Change, name: string) =>
  name && event.viaAssistant === true ? I.viaAssistant(name) : name;

/**
 * 사람이 판정을 바꾼 횟수. 첫 확정은 확인이고, 같은 판정을 다시 확정하거나 다른 의견을 남긴 것도 바꾼 것이 아니다.
 * 되돌린 뒤 새로 확정한 것은 한 번으로 센다.
 */
export function verdictChanges(history: Decision['overrideHistory']): number {
  let standing: string | null | undefined;
  let changes = 0;
  for (const event of history) {
    if (event.event === 'disagreement') continue;
    const now = typeof event.decision === 'string' ? event.decision : null;
    if (standing && now !== standing) changes++;
    standing = now;
  }
  return changes;
}

function changeLabel(event: Change, { source, sorting }: Decision) {
  // 다른 사람의 판정에 남긴 다른 의견은 되돌림이 아니다: 되돌리기를 눌렀어도 그 판정은 그대로 기록에 남는다.
  if (event.event === 'disagreement') return L.decisions.disagreement;
  // 담당자의 이견 정리: 남긴 판정 (사유는 아래 줄에 보인다)
  if (event.event === 'settlement' && typeof event.decision === 'string')
    return L.decisions.settlement(
      sorting ? I.sortedKind(event.decision) : verdictLabel(event.decision),
    );
  // 사진이 그 부품의 것인지 확인하지 못한 기록에 남긴 양품 판정: 판정이 아니라 의견으로만 보인다
  if (typeof event.decision !== 'string' && event.event !== 'undo' && event.opinion === 'OK')
    return event.event === 'settlement' ? L.decisions.settlementOpinion : L.decisions.goodOpinion;
  // 라인 판정의 되돌림에는 별도 event 없이 이전 판정과 명시적인 null이 남는다.
  if (
    event.event === 'undo' ||
    (source === 'api' &&
      event.decision === null &&
      (event.previous === 'OK' || event.previous === 'NG'))
  )
    return L.decisions.undo;
  if (event.closureReason) return I.closedFailure;
  if (typeof event.decision !== 'string') return L.decisions.unknownChange;
  return L.decisions.decision(
    sorting ? I.sortedKind(event.decision) : verdictLabel(event.decision),
  );
}

export function RecordedPhoto({ d }: { d: Decision }) {
  const api = useApi();
  const [show, setShow] = useState(false);
  const [failed, setFailed] = useState(false);
  const photo = d.source !== 'api' && photoOfDecision(d.decisionId);
  if (!photo || !Number.isSafeInteger(Number(photo.photoId))) return null;
  const url = api.inspectionImageUrl(d.project, photo.runId, Number(photo.photoId), false, 2560);
  const content =
    d.photoHash && /^[a-f0-9]{64}$/.test(d.photoHash) ? '&content=' + d.photoHash : '';
  return (
    <div className="line-photo">
      {failed ? (
        <p className="small">{I.photoLoadFailed}</p>
      ) : (
        <img
          src={
            api.inspectionImageUrl(d.project, photo.runId, Number(photo.photoId), false, 1024) +
            content
          }
          alt={d.name}
          onError={() => setFailed(true)}
        />
      )}
      <LinkButton onClick={() => setShow(true)}>{L.decisions.openPhoto}</LinkButton>
      {show && (
        <PhotoLightbox
          photos={[{ id: d.decisionId, file: d.name, url: url + content }]}
          index={0}
          onIndex={() => {}}
          returnTo="opener"
          onClose={() => setShow(false)}
        />
      )}
    </div>
  );
}

/** 판정 배지. 종류 이름과 건너뜀은 합격·불합격·재검이 아니므로 색 없이 적는다. */
function RecordBadge({ verdict, trial }: { verdict: string; trial?: boolean }) {
  const text = verdictLabel(verdict);
  return (
    <VerdictBadge tone={TONES[text] ?? 'kind'} trial={trial}>
      {text}
    </VerdictBadge>
  );
}

const TONES: Record<string, 'ok' | 'bad' | 'recheck'> = {
  합격: 'ok',
  불합격: 'bad',
  재검: 'recheck',
};

const reasonsOf = (d: Decision) =>
  (d.reasonDetails?.length
    ? d.reasonDetails.map((r) => r.message || reasonText(r.code))
    : d.reasons.map(reasonText)
  ).join(' ');

/** 왜 이 판정인가: 사진, 자동 판정과 그 이유, 확정한 사람과 시각, 나머지 기록의 차례로 답한다. */
function ChangeHistory({ d, timeZone, zoneLabel }: RecordClock & { d: Decision }) {
  const person = usePersonName(true);
  const { decisions: M } = L;
  const edited = d.overrideHistory.length > 0;
  const first = edited
    ? d.firstAnswer && {
        verdict: d.firstAnswer.verdict,
        why: (d.firstAnswer.reasonDetails ?? [])
          .map((r) => r.message || reasonText(r.code))
          .join(' '),
      }
    : // 답한 뒤에 판정이 바뀐 기록은 답한 판정이 첫 자동 판정이다. 바뀐 이유는 아래 ‘당시 판정’ 줄이 말한다.
      { verdict: d.recordedVerdict ?? d.verdict, why: d.recordedVerdict ? '' : reasonsOf(d) };
  return (
    <div className="stack">
      <div className="stack-sm">
        <h3 className="decision-name">{d.name}</h3>
        {d.source === 'api' ? (
          <LinePhotoView projectId={d.project} decisionId={d.decisionId} name={d.name} />
        ) : (
          <RecordedPhoto d={d} />
        )}
        {d.trial && <p className="small">{S.trial}</p>}
      </div>
      {first && (
        <section className="stack-sm">
          <h4>{M.automatic}</h4>
          <div>
            <RecordBadge verdict={first.verdict} />
          </div>
          {first.why && <p>{first.why}</p>}
          <p className="small muted">{operationStamp(d.time, timeZone, true) ?? d.time}</p>
        </section>
      )}
      <section className="stack-sm">
        <h4>{M.people}</h4>
        {edited && (
          <ol className="decision-history">
            {d.overrideHistory.map((event, index) => (
              <li key={index}>
                <b>{changeLabel(event, d)}</b>
                <p className="small">
                  {by(event, person(editor(event))) || M.noActor} ·{' '}
                  {typeof event.at === 'string'
                    ? (operationStamp(event.at, timeZone, true) ?? M.noTime)
                    : M.noTime}
                </p>
                {typeof event.closureReason === 'string' && (
                  <p className="small">{RF.closure.line(event.closureReason)}</p>
                )}
                {event.event === 'settlement' && typeof event.reason === 'string' && (
                  <p className="small">
                    {I.settle.reason}: {event.reason}
                  </p>
                )}
              </li>
            ))}
          </ol>
        )}
        {!edited && <p className="small">{M.noChanges}</p>}
        {(d.carriedDecision || d.decisionSourceRun) && (
          <p className="small">
            {carry.carriedLine(person(d.carriedDecision?.reviewer ?? null) || null)}
          </p>
        )}
        {d.partCheck && (
          <p className="small">
            {M.partCheck(
              person(d.partCheck.by ?? null) || M.noActor,
              operationStamp(d.partCheck.at, timeZone, true) ?? d.partCheck.at ?? M.noTime,
            )}
            <br />
            {d.partCheck.note}
          </p>
        )}
        {(edited || d.secondCheck || d.recordedVerdict) && (
          <p>
            {M.current} · <b>{verdictLabel(d.verdict)}</b>
            {d.secondCheck && <> · {secondCheckText(d.secondCheck, d.secondOpinionBasis)}</>}
          </p>
        )}
        <RecordedVerdict row={d} />
      </section>
      <section className="stack-sm small muted">
        <h4>{M.rest}</h4>
        <p>
          {M.sourceWord[d.source] ?? d.source} · {M.firstDecision}{' '}
          {operationStamp(d.time, timeZone, true) ?? d.time}
        </p>
        <p>{edited ? M.editOrder(zoneLabel) : M.clock(zoneLabel)}</p>
        {d.partId && (
          <p>
            {S.partColumn} · {d.partId}
          </p>
        )}
        {d.modelDisplayName && (
          <p>
            {M.model} · {d.modelDisplayName}
          </p>
        )}
        <p>
          {M.decisionNumber} · <span className="mono">{d.decisionId}</span>
        </p>
        {d.photoHash && (
          <details>
            <summary>{M.photo} (SHA-256)</summary>
            <p className="mono">{d.photoHash}</p>
          </details>
        )}
      </section>
    </div>
  );
}

function DecisionRow({ d, timeZone, zoneLabel }: RecordClock & { d: Decision }) {
  const person = usePersonName(true);
  const [open, setOpen] = useState(false);
  const editors = [
    ...new Set(d.overrideHistory.map((event) => by(event, person(editor(event)))).filter(Boolean)),
  ];
  const closure = d.overrideHistory.at(-1)?.closureReason;
  const count = d.overrideHistory.length;
  const changes = verdictChanges(d.overrideHistory);
  const first = changes === 0 && editors.length === 1 ? editors[0] : undefined;
  const said = changes ? L.decisions.changedTimes(changes) : L.decisions.confirmedBy(first);
  // 두 줄에 다 들어가지 않는 이유는 상세와 이 칸의 title에 온전히 있다.
  const why = [
    d.recordedVerdict && I.recordedVerdict(verdictLabel(d.recordedVerdict)),
    d.secondCheck && secondCheckText(d.secondCheck, d.secondOpinionBasis),
    typeof closure === 'string' && RF.closure.line(closure),
    shortHold(reasonsOf(d)),
    d.partCheck && I.decisionPart,
  ]
    .filter(Boolean)
    .join(' · ');
  return (
    <tr>
      <td className="mono">{operationStamp(d.time, timeZone) ?? d.time}</td>
      <td title={d.name}>{d.name}</td>
      <td className="mono small" title={d.partId ?? undefined}>
        {d.partId ?? S.noPart}
      </td>
      <td>{L.decisions.sourceWord[d.source] ?? d.source}</td>
      <td>
        <RecordBadge verdict={d.verdict} trial={Boolean(d.trial)} />
      </td>
      <td className="small" title={why}>
        <div className="decision-why">{why}</div>
      </td>
      <td className="small" title={editors.join(', ') || undefined}>
        <LinkButton
          aria-haspopup="dialog"
          aria-label={
            count
              ? L.decisions.openHistory(d.name, d.decisionId, said)
              : L.decisions.openDetails(d.name, d.decisionId)
          }
          onClick={() => setOpen(true)}
        >
          {count ? said : L.decisions.details}
        </LinkButton>
        {editors.length > 0 && !first && ` · ${editors.join(', ')}`}
        <Drawer
          open={open}
          onOpenChange={setOpen}
          title={count ? L.decisions.editTitle : L.decisions.detailsTitle}
          closeLabel={count ? L.decisions.closeHistory : L.decisions.closeDetails}
        >
          <ChangeHistory d={d} timeZone={timeZone} zoneLabel={zoneLabel} />
        </Drawer>
      </td>
    </tr>
  );
}

/** 검사 화면과 같은 문장으로 이유 코드를 옮긴다. 모르는 코드는 서버 값을 그대로 둔다. */
function reasonText(code: string): string {
  return I.reasons[code] ?? verdictLabel(code);
}

/** 서버가 한국어 판정(합격·불합격·재검)을 그대로 준다. OK/NG/REVIEW로 와도 같은 말로 바꾼다. */
function verdictLabel(v: string): string {
  return v === 'OK' || v === 'NG' || v === 'REVIEW' ? verdictWord[v] : v;
}

const FIELDS = ['any', 'part', 'name', 'decision'] as const;

interface SearchInput {
  text: string;
  field: (typeof FIELDS)[number];
  verdict: VerdictChoice;
}

/** 부품 번호·사진 이름과 판정으로 찾기. 기간과 한 줄에 놓이고, 좁으면 칸 단위로 다음 줄로 내려간다. */
function SearchFields({
  search,
  draft,
  setDraft,
}: {
  search: DecisionSearchQuery | null;
  draft: SearchInput;
  setDraft: (next: SearchInput) => void;
}) {
  const skipped = draft.verdict === '건너뜀' || search?.verdict === '건너뜀';
  return (
    <div className="decision-group">
      <label>
        <span className="small">{S.label}</span>
        <input
          id="records-q"
          type="search"
          className="input search-input"
          placeholder={draft.field === 'decision' ? S.field.decision : S.placeholder}
          maxLength={128}
          value={draft.text}
          onChange={(e) => setDraft({ ...draft, text: e.target.value })}
        />
      </label>
      <label>
        <span className="small">{S.fieldLabel}</span>
        <select
          id="records-field"
          className="input"
          value={draft.field}
          onChange={(e) => setDraft({ ...draft, field: e.target.value as SearchInput['field'] })}
        >
          {FIELDS.map((f) => (
            <option key={f} value={f}>
              {S.field[f]}
            </option>
          ))}
        </select>
      </label>
      <label>
        <span className="small">{T.verdict}</span>
        <select
          id="records-verdict"
          className="input"
          value={draft.verdict}
          onChange={(e) => setDraft({ ...draft, verdict: e.target.value as VerdictChoice })}
        >
          <option value="">{T.verdictAll}</option>
          {VERDICTS.map((v) => (
            <option key={v} value={v}>
              {v}
            </option>
          ))}
          {skipped && <option value="건너뜀">{T.verdictSkipped}</option>}
        </select>
      </label>
    </div>
  );
}

/** 지금 표에 적용한 조건. 운영 추이에서 넘어온 조건(불량 종류, 보류 판단)도 함께 보이고 검색 해제로 지운다. */
function SearchChips({ search }: { search: DecisionSearchQuery | null }) {
  const chips: string[] = [];
  if (search?.q) chips.push(S.active.q(search.q));
  if (search?.defectType !== undefined)
    chips.push(search.defectType ? S.active.type(search.defectType) : S.active.untyped);
  if (search?.held) chips.push(S.active.held);
  if (search?.change) chips.push(S.active.change);
  if (search?.verdict && (search.defectType === undefined || search.verdict !== '불합격'))
    chips.push(S.active.verdict(search.verdict));
  if (chips.length === 0) return null;
  return (
    <p className="small" aria-live="polite">
      <span className="muted">{S.activeTitle}: </span>
      {chips.join(' · ')}
    </p>
  );
}
