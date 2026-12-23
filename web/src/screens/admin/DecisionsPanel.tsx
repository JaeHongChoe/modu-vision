import { usePersonName } from '../TeamSession';
import { useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useApi } from '../../api/context';
import type { DecisionSearchQuery } from '../../api/trends';
import { useDecisionSearch } from '../../api/trendsHooks';
import { search as S } from '../../messages.trends';
import {
  ApiError,
  useDecisions,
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
import { saveBlob } from '../../domain/download';
import { RecordedVerdict } from '../../components/RecordedVerdict';
import { secondCheckText } from '../../domain/inspection';
import { operationBound, operationStamp } from '../../domain/operationTime';
import { useOperationDay } from '../../api/operationDay';
import { overview } from '../../messages.operation';
import { carry, line as L } from '../../messages.line';
import { inspection as I, verdictWord } from '../../messages';
import { reviewFlow as RF } from '../../messages.review';
import { ProjectPicker, useProjectPick } from './ProjectPicker';
import { LinePhotoView } from './LinePhotoView';

const PAGE = 50;

export function DecisionsPanel() {
  const { projects, loaded, projectId, setProjectId } = useProjectPick();
  return (
    <div className="stack">
      <p className="lead">{L.decisions.lead}</p>
      {loaded && projects.length === 0 && <p className="muted">{L.decisions.noProjects}</p>}
      {projects.length > 0 && (
        <ProjectPicker
          label={L.decisions.projectPick}
          projects={projects}
          value={projectId}
          onChange={setProjectId}
        />
      )}
      {projectId && <DecisionRecords key={`r${projectId}`} projectId={projectId} />}
    </div>
  );
}

/** 주소의 검색 조건 (운영 추이에서 날짜·불량 종류·보류 판단을 눌러 올 때) */
function searchFrom(params: URLSearchParams): DecisionSearchQuery | null {
  const q: DecisionSearchQuery = {};
  const text = params.get('q');
  if (text) q.q = text;
  if (params.has('type')) q.defectType = params.get('type') ?? '';
  const verdict = params.get('verdict');
  if (verdict === '합격' || verdict === '불합격' || verdict === '재검' || verdict === '건너뜀')
    q.verdict = verdict;
  if (params.get('held') === '1') q.held = true;
  const change = params.get('change');
  if (change) q.change = change;
  return Object.keys(q).length ? q : null;
}

export function DecisionRecords({ projectId }: { projectId: string }) {
  const day = useOperationDay(projectId);
  if (day.isError)
    return <RetryNotice message={L.decisions.dayFailed} onRetry={() => void day.refetch()} />;
  if (!day.data) return <LoadingBlock />;
  const { timeZone, legacy } = day.data;
  return (
    <RecordListing
      key={timeZone}
      projectId={projectId}
      timeZone={timeZone}
      zoneLabel={overview.today.zone(timeZone, legacy)}
    />
  );
}

type RecordClock = { timeZone: string; zoneLabel: string };

function RecordListing({ projectId, timeZone, zoneLabel }: RecordClock & { projectId: string }) {
  const toast = useToast();
  const [params] = useSearchParams();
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
  const [draft, setDraft] = useState({ text: search?.q ?? '', field: search?.field ?? 'any' });
  const q = draft.text.trim();
  const invalid = (startIn.trim() !== '' && !start) || (endIn.trim() !== '' && !end);
  const reversed = Boolean(start && end && start >= end);
  const changed =
    start !== range.start ||
    end !== range.end ||
    q !== (search?.q ?? '') ||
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
  const moved = useRef(newestFirst && Boolean(startIn) && startIn === endIn);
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
    if (clear) setDraft({ text: '', field: 'any' });
    else if (q) {
      next.q = q;
      next.field = draft.field;
    }
    setSearch(Object.keys(next).length ? next : null);
    setRange({ start, end });
    setCursors(['']);
    setSaved(null);
    exporter.reset();
    if (ready && !clear && cursors.length === 1) void page.refetch();
  };
  const limit = search ? 200 : 1000;
  const data = ready && !page.isPlaceholderData && !page.isError ? page.data : undefined;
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
      },
      {
        onSuccess: ({ blob, filename, nextCursor, count }) => {
          const name = part === 1 ? filename : filename.replace(/(\.[^.]+)$/, `-${part}$1`);
          saveBlob(blob, name);
          toast(L.decisions.exported(name));
          setSaved({ format, after: nextCursor, part, count, name });
        },
      },
    );
  const error = page.error;

  return (
    <>
      <Card pad className="stack">
        <h2 className="h3">{L.decisions.range}</h2>
        <form
          className="row decision-fields"
          onSubmit={(e) => {
            e.preventDefault();
            apply();
          }}
        >
          <label className="row">
            <span className="small">{L.decisions.start}</span>
            <input
              type="text"
              inputMode="numeric"
              className="input day-input"
              placeholder={L.decisions.dayPlaceholder}
              aria-invalid={startIn.trim() !== '' && !start}
              value={startIn}
              onChange={(e) => setStartIn(e.target.value)}
            />
          </label>
          <label className="row">
            <span className="small">{L.decisions.end}</span>
            <input
              type="text"
              inputMode="numeric"
              className="input day-input"
              placeholder={L.decisions.dayPlaceholder}
              aria-invalid={endIn.trim() !== '' && !end}
              value={endIn}
              onChange={(e) => setEndIn(e.target.value)}
            />
          </label>
          <Button type="submit" size="sm" disabled={invalid || reversed || exporter.isPending}>
            {L.decisions.query}
          </Button>
        </form>
        <p className="small muted">{L.decisions.rangeNote(zoneLabel)}</p>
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
        {!startIn.trim() && !endIn.trim() && <p className="small muted">{L.decisions.all}</p>}
      </Card>

      {canSearch && (
        <SearchCard
          search={search}
          draft={draft}
          setDraft={setDraft}
          disabled={invalid || reversed || exporter.isPending}
          onSearch={apply}
        />
      )}

      <Card pad className="stack">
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
            <p role="alert">{error instanceof ApiError ? error.message : L.decisions.failed}</p>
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
          <p className="muted">{search ? S.empty : L.decisions.empty}</p>
        )}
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
                  <th scope="col">{L.decisions.photo}</th>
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
        <p className="small muted">
          {L.decisions.csvNote} {L.decisions.jsonlNote}
        </p>
        {ready && saved && (
          <div role="status" className="stack">
            <p>{L.decisions.exportedRows(saved.name, saved.count)}</p>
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
        {ready && exporter.isError && (
          <p role="alert">
            {exporter.error instanceof ApiError ? exporter.error.message : L.decisions.exportFailed}
          </p>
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

function changeLabel(event: Change, { source, sorting }: Decision) {
  // 다른 사람의 판정에 남긴 다른 의견은 되돌림이 아니다: 되돌리기를 눌렀어도 그 판정은 그대로 기록에 남는다.
  if (event.event === 'disagreement') return L.decisions.disagreement;
  // 담당자의 이견 정리: 남긴 판정 (사유는 아래 줄에 보인다)
  if (event.event === 'settlement' && typeof event.decision === 'string')
    return L.decisions.settlement(
      sorting ? I.sortedKind(event.decision) : verdictLabel(event.decision),
    );
  // 라인 판정의 되돌림에는 별도 event 없이 이전 판정과 명시적인 null이 남는다.
  if (
    event.event === 'undo' ||
    (source === 'api' &&
      event.decision === null &&
      (event.previous === 'OK' || event.previous === 'NG'))
  )
    return L.decisions.undo;
  if (event.closureReason) return I.closedFailure;
  // 사진이 그 부품의 것인지 확인하지 못한 기록에 남긴 양품 판정: 판정이 아니라 의견으로만 보인다
  if (event.decision === undefined && event.opinion === 'OK') return L.decisions.goodOpinion;
  if (typeof event.decision !== 'string') return L.decisions.unknownChange;
  return L.decisions.decision(
    sorting ? I.sortedKind(event.decision) : verdictLabel(event.decision),
  );
}

function ChangeHistory({ d, timeZone, zoneLabel }: RecordClock & { d: Decision }) {
  const person = usePersonName();
  const { decisions: M } = L;
  const edited = d.overrideHistory.length > 0;
  return (
    <div className="stack">
      <div>
        <h3>{d.name}</h3>
        {d.trial && <p className="small">{S.trial}</p>}
        <p className="small muted">
          {M.sourceWord[d.source] ?? d.source} · {M.firstDecision}{' '}
          {operationStamp(d.time, timeZone, true) ?? d.time}
        </p>
        <p className="small">
          {M.decisionNumber} · <span className="mono">{d.decisionId}</span>
        </p>
        {d.partId && (
          <p className="small">
            {S.partColumn} · {d.partId}
          </p>
        )}
        {d.modelDisplayName && (
          <p className="small">
            {M.model} · {d.modelDisplayName}
          </p>
        )}
      </div>
      <p>
        {M.current} · <b>{verdictLabel(d.verdict)}</b>
        {d.secondCheck && <> · {secondCheckText(d.secondCheck)}</>}
      </p>
      <RecordedVerdict row={d} />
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
      {(d.carriedDecision || d.decisionSourceRun) && (
        <p className="small">
          {carry.carriedLine(person(d.carriedDecision?.reviewer ?? null) || null)}
        </p>
      )}
      <p className="small muted">{edited ? M.editOrder(zoneLabel) : M.clock(zoneLabel)}</p>
      {edited ? (
        <ol className="decision-history">
          {d.overrideHistory.map((event, index) => (
            <li key={index}>
              <b>{changeLabel(event, d)}</b>
              <p className="small">
                {typeof event.at === 'string'
                  ? (operationStamp(event.at, timeZone, true) ?? M.noTime)
                  : M.noTime}{' '}
                · {person(editor(event)) || M.noActor}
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
      ) : (
        <p className="small">{M.noChanges}</p>
      )}
      {d.photoHash && (
        <details className="small">
          <summary>{M.photo} (SHA-256)</summary>
          <p className="mono">{d.photoHash}</p>
        </details>
      )}
    </div>
  );
}

function DecisionRow({ d, timeZone, zoneLabel }: RecordClock & { d: Decision }) {
  const person = usePersonName();
  const [open, setOpen] = useState(false);
  const editors = [
    ...new Set(d.overrideHistory.map(editor).filter((actor): actor is string => actor !== null)),
  ];
  const closure = d.overrideHistory.at(-1)?.closureReason;
  const count = d.overrideHistory.length;
  return (
    <tr>
      <td className="mono">{operationStamp(d.time, timeZone) ?? d.time}</td>
      <td>
        {d.name}
        {d.trial && <div className="small muted">{S.trial}</div>}
      </td>
      <td className="mono small">{d.partId ?? S.noPart}</td>
      <td>{L.decisions.sourceWord[d.source] ?? d.source}</td>
      <td>{verdictLabel(d.verdict)}</td>
      <td className="small">
        {(d.reasonDetails?.length
          ? d.reasonDetails.map((r) => r.message || reasonText(r.code))
          : d.reasons.map(reasonText)
        ).join(' ')}
        <RecordedVerdict row={d} reason={false} />
        {d.secondCheck && (
          <div>
            <b>{secondCheckText(d.secondCheck)}</b>
          </div>
        )}
        {d.partCheck && (
          <div>
            {L.decisions.partCheck(
              person(d.partCheck.by ?? null) || L.decisions.noActor,
              operationStamp(d.partCheck.at, timeZone) ?? d.partCheck.at ?? L.decisions.noTime,
            )}
            <br />
            {d.partCheck.note}
          </div>
        )}
      </td>
      <td className="mono small">{d.photoHash ? d.photoHash.slice(0, 10) : L.decisions.noHash}</td>
      <td className="small">
        <LinkButton
          aria-haspopup="dialog"
          aria-label={
            count
              ? L.decisions.openHistory(d.name, count)
              : L.decisions.openDetails(d.name, d.decisionId)
          }
          onClick={() => setOpen(true)}
        >
          {count ? L.decisions.editedTimes(count) : L.decisions.details}
        </LinkButton>
        {editors.length > 0 && <div>{editors.map(person).join(', ')}</div>}
        {typeof closure === 'string' && <div>{RF.closure.line(closure)}</div>}
        <Drawer
          open={open}
          onOpenChange={setOpen}
          title={count ? L.decisions.editTitle : L.decisions.detailsTitle}
          closeLabel={count ? L.decisions.closeHistory : L.decisions.closeDetails}
        >
          <ChangeHistory d={d} timeZone={timeZone} zoneLabel={zoneLabel} />
          {d.source === 'api' && (
            <LinePhotoView projectId={d.project} decisionId={d.decisionId} name={d.name} />
          )}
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

const FIELDS = ['any', 'part', 'name'] as const;

/** 부품 번호·사진 이름 검색. 운영 추이에서 넘어온 조건(불량 종류, 보류 판단)은 칩으로 보이고 함께 지울 수 있다. */
interface SearchInput {
  text: string;
  field: (typeof FIELDS)[number];
}

function SearchCard({
  search,
  draft,
  setDraft,
  onSearch,
  disabled,
}: {
  search: DecisionSearchQuery | null;
  draft: SearchInput;
  setDraft: (next: SearchInput) => void;
  onSearch: (clear?: boolean) => void;
  disabled: boolean;
}) {
  const chips: string[] = [];
  if (search?.q) chips.push(S.active.q(search.q));
  if (search?.defectType !== undefined)
    chips.push(search.defectType ? S.active.type(search.defectType) : S.active.untyped);
  if (search?.held) chips.push(S.active.held);
  if (search?.change) chips.push(S.active.change);
  if (search?.verdict && search.defectType === undefined)
    chips.push(S.active.verdict(search.verdict));
  return (
    <Card pad className="stack">
      <h2 className="h3">{S.title}</h2>
      <form
        className="row decision-search decision-fields"
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          onSearch();
        }}
      >
        <label className="row">
          <span className="small">{S.label}</span>
          <input
            type="search"
            className="input search-input"
            placeholder={S.placeholder}
            maxLength={128}
            value={draft.text}
            onChange={(e) => setDraft({ ...draft, text: e.target.value })}
          />
        </label>
        <label className="row">
          <span className="small">{S.fieldLabel}</span>
          <select
            className="input"
            value={draft.field}
            onChange={(e) =>
              setDraft({ ...draft, field: e.target.value as (typeof FIELDS)[number] })
            }
          >
            {FIELDS.map((f) => (
              <option key={f} value={f}>
                {S.field[f]}
              </option>
            ))}
          </select>
        </label>
        <Button type="submit" size="sm" disabled={disabled}>
          {S.submit}
        </Button>
        {search && (
          <Button size="sm" disabled={disabled} onClick={() => onSearch(true)}>
            {S.clear}
          </Button>
        )}
      </form>
      {chips.length > 0 && (
        <p className="small" aria-live="polite">
          <span className="muted">{S.activeTitle}: </span>
          {chips.join(' · ')}
        </p>
      )}
      <p className="small muted">{S.note}</p>
    </Card>
  );
}
