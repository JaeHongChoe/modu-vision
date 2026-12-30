import { useId, useRef, useState } from 'react';
import type { PhotoFacets, PhotoSelection } from '../../api';
import { Button, LinkButton } from '../../components/Button';
import { CloseIcon } from '../../components/icons';
import { formatDay, formatUnix } from '../../domain/format';
import {
  cleanFilter,
  LABEL_STATES,
  validDay,
  type DayField,
  type LabelState,
  type Missing,
  type OrganizeFilter,
  type SnapshotScope,
} from '../../domain/organize';
import { common } from '../../messages';
import { organize as M } from '../../messages.organize';
import { photoWork as W } from '../../messages.photowork';
import type { PhotoWork } from './PhotoWork';
import type { Organize } from './useOrganize';
import '../../styles/organize.css';

/** 태그 칸의 `태그 없음` (태그에는 제어 문자가 들어갈 수 없으므로 겹치지 않는다) */
const UNTAGGED = '\u0000untagged';
/** 맡은 사람 칸의 `맡은 사람 없음` (계정 이름과 겹치지 않는다) */
const UNASSIGNED = '\u0000unassigned';

const dayLabels = {
  takenFrom: M.bar.takenFrom,
  takenTo: M.bar.takenTo,
  addedFrom: W.filter.addedFrom,
  addedTo: W.filter.addedTo,
};

/** 달력은 브라우저에 맡기고 직접 입력한 값은 월·일 일부가 비어 있어도 그대로 보인다. */
function OrganizeDay({
  org,
  field,
  errorId,
  min,
  max,
}: {
  org: Organize;
  field: DayField;
  errorId: string;
  min?: string;
  max?: string;
}) {
  const calendar = useRef<HTMLInputElement>(null);
  const label = dayLabels[field];
  const value = org.days[field];
  const invalid = org.dayIssue?.fields.includes(field);
  const picker = typeof HTMLInputElement.prototype.showPicker === 'function';
  return (
    <span className="organize-day">
      <input
        type="text"
        className="input"
        aria-label={label}
        placeholder={M.bar.dayPlaceholder}
        autoComplete="off"
        spellCheck={false}
        aria-invalid={invalid}
        aria-describedby={invalid ? errorId : undefined}
        value={value}
        onChange={(e) => org.editDay(field, e.target.value)}
      />
      <input
        ref={calendar}
        className="organize-calendar"
        type="date"
        min={min}
        max={max}
        title={M.bar.chooseDay(label)}
        aria-hidden={picker}
        tabIndex={picker ? -1 : 0}
        value={validDay(value) ? value : ''}
        onChange={(e) => org.editDay(field, e.target.value)}
      />
      {picker && (
        <button
          type="button"
          title={M.bar.chooseDay(label)}
          onClick={() => calendar.current?.showPicker()}
        >
          <svg
            width="17"
            height="17"
            viewBox="0 0 24 24"
            aria-hidden="true"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
          >
            <rect x="3" y="5" width="18" height="16" rx="2" />
            <path d="M8 3v4m8-4v4M3 10h18" />
          </svg>
        </button>
      )}
    </span>
  );
}

type People = { value: string; name: string; count: number }[] | undefined;
/** 사람 칸의 보이는 이름 (목록에 없으면 계정 이름 그대로) */
const nameOf = (people: People, value: string) =>
  people?.find((p) => p.value === value)?.name ?? value;

interface Chip {
  key: string;
  text: string;
  patch: Partial<OrganizeFilter>;
}

function chipsOf(f: OrganizeFilter, facets: PhotoFacets | undefined): Chip[] {
  const out: Chip[] = [];
  const C = M.bar.chip;
  if (f.q.trim()) out.push({ key: 'q', text: C.q(f.q.trim()), patch: { q: '' } });
  if (f.tag) out.push({ key: 'tag', text: C.tag(f.tag), patch: { tag: '' } });
  if (f.untagged) out.push({ key: 'untagged', text: C.untagged, patch: { untagged: false } });
  if (f.lot) out.push({ key: 'lot', text: C.lot(f.lot), patch: { lot: '' } });
  if (f.camera) out.push({ key: 'camera', text: C.camera(f.camera), patch: { camera: '' } });
  if (f.takenFrom || f.takenTo)
    out.push({
      key: 'taken',
      text: C.taken(f.takenFrom || null, f.takenTo || null),
      patch: { takenFrom: '', takenTo: '' },
    });
  if (f.labelState)
    out.push({
      key: 'state',
      text: W.filter.chip.state(W.filter.states[f.labelState]),
      patch: { labelState: '' },
    });
  if (f.addedFrom || f.addedTo)
    out.push({
      key: 'added',
      text: W.filter.chip.added(f.addedFrom || null, f.addedTo || null),
      patch: { addedFrom: '', addedTo: '' },
    });
  if (f.reviewer)
    out.push({
      key: 'reviewer',
      text: W.filter.chip.reviewer(nameOf(facets?.reviewers, f.reviewer)),
      patch: { reviewer: '' },
    });
  if (f.checker)
    out.push({
      key: 'checker',
      text: W.filter.chip.checker(nameOf(facets?.checkers, f.checker)),
      patch: { checker: '' },
    });
  if (f.assignee)
    out.push({
      key: 'assignee',
      text: W.filter.chip.assignee(nameOf(facets?.assignees, f.assignee)),
      patch: { assignee: '' },
    });
  if (f.unassigned)
    out.push({ key: 'unassigned', text: W.filter.chip.unassigned, patch: { unassigned: false } });
  if (f.leftOut) out.push({ key: 'left-out', text: C.leftOut, patch: { leftOut: '' } });
  if (f.missing)
    out.push({ key: 'missing', text: M.bar.missingOption[f.missing], patch: { missing: '' } });
  if (f.batch) {
    const batch = facets?.batches.find((b) => b.id === f.batch);
    out.push({
      key: 'batch',
      text: C.batch(batch ? (formatUnix(batch.at) ?? '') : ''),
      patch: { batch: '' },
    });
  }
  if (f.snapshot) {
    const name = facets?.snapshots.find((s) => s.id === f.snapshot)?.name ?? '';
    out.push({
      key: 'snapshot',
      text: C.snapshot(name, M.bar.scopes[f.scope]),
      patch: { snapshot: '', scope: 'in' },
    });
  }
  return out;
}

/** 지금 값이 목록에 없더라도(주소로 들어온 조건) 고른 값으로 보이게 한다 */
function withCurrent(values: { value: string; count: number }[], current: string) {
  if (!current || values.some((v) => v.value.toLocaleLowerCase() === current.toLocaleLowerCase()))
    return values;
  return [{ value: current, count: 0 }, ...values];
}

/** 사람 칸 (확인한 사람·두 번째 확인한 사람): 목록에 없는 주소의 값도 고른 값으로 보인다 */
function withPerson(people: People, current: string) {
  const list = people ?? [];
  if (!current || list.some((p) => p.value === current)) return list;
  return [{ value: current, name: current, count: 0 }, ...list];
}

/**
 * 자료 정리 막대: 사진 이름 검색, 이름표 상태, 태그·LOT·카메라·촬영일 조건, 더 보기(가져온 날짜·확인한 사람·
 * 두 번째 확인·맡은 사람·빠진 정보·가져온 묶음·저장한 시점 비교). 조건이 있으면 맞는 수와 지울 수 있는 조건 칩,
 * 맞는 사진 모두에 태그·정보 지정, 맡기기, 제외 단추를 보인다.
 */
export function OrganizeBar({
  org,
  work,
  onEditMatches,
}: {
  org: Organize;
  work?: PhotoWork | null;
  onEditMatches: (selection: PhotoSelection) => void;
}) {
  const id = useId();
  const { filter, facets, days, dayIssue } = org;
  const errorId = `${id}-day-error`;
  const [more, setMore] = useState(
    Boolean(
      filter.missing ||
      filter.batch ||
      filter.snapshot ||
      filter.addedFrom ||
      filter.addedTo ||
      filter.reviewer ||
      filter.checker ||
      filter.assignee ||
      filter.unassigned,
    ),
  );
  const states = LABEL_STATES.filter((k) => k in (facets?.labelStates ?? {}));
  const reviewers = withPerson(facets?.reviewers, filter.reviewer);
  const checkers = withPerson(facets?.checkers, filter.checker);
  const assignees = withPerson(facets?.assignees, filter.assignee);
  // 맡기기는 팀 서버에서만 쓴다: 맡긴 사진이 있거나 맡길 수 있을 때만 칸을 보인다
  const showAssignee =
    assignees.length > 0 ||
    Boolean(work?.canAssign) ||
    filter.unassigned ||
    Boolean(filter.assignee);
  const added = facets?.added;
  const day = (at: number | null | undefined) =>
    at == null ? undefined : formatDay(new Date(at * 1000));
  const expanded = more || dayIssue?.range === 'added';
  const set = (patch: Partial<OrganizeFilter>) => org.patchFilter(patch);
  const chips = chipsOf(filter, facets);
  const matched = org.current?.matched ?? 0;
  const selection =
    matched > 0 && org.current?.selectionRevision
      ? { filter: cleanFilter(filter), selectionRevision: org.current.selectionRevision }
      : null;
  const tags = withCurrent(facets?.tags ?? [], filter.tag);
  const lots = withCurrent(facets?.lots ?? [], filter.lot);
  const cameras = withCurrent(facets?.cameras ?? [], filter.camera);
  // 값이 있는 사진이 하나도 없는 조건은 고를 것이 없으므로 보이지 않는다
  const showTaken = Boolean(
    facets?.taken.first || days.takenFrom || days.takenTo || dayIssue?.range === 'taken',
  );
  const count = (c: number) => (c ? ` (${c.toLocaleString('ko-KR')})` : '');

  return (
    <section id="organize-bar" className="organize" aria-label={M.bar.region}>
      <div className="organize-row">
        <label className="organize-field organize-search" htmlFor={`${id}-q`}>
          <span className="organize-cap">{M.bar.search}</span>
          <input
            id={`${id}-q`}
            type="search"
            className="input"
            placeholder={M.bar.searchPlaceholder}
            maxLength={100}
            value={org.typed}
            onChange={(e) => org.setTyped(e.target.value)}
          />
        </label>
        {(states.length > 0 || filter.labelState) && (
          <label className="organize-field organize-state" htmlFor={`${id}-state`}>
            <span className="organize-cap">{W.filter.state}</span>
            <select
              id={`${id}-state`}
              aria-label={W.filter.state}
              className="select"
              value={filter.labelState}
              onChange={(e) => set({ labelState: e.target.value as LabelState | '' })}
            >
              <option value="">{W.filter.anyState}</option>
              {(filter.labelState && !states.includes(filter.labelState)
                ? [filter.labelState, ...states]
                : states
              ).map((k) => (
                <option key={k} value={k}>
                  {W.filter.states[k]}
                  {count(facets?.labelStates?.[k] ?? 0)}
                </option>
              ))}
            </select>
          </label>
        )}
        {(tags.length > 0 || filter.untagged) && (
          <label className="organize-field" htmlFor={`${id}-tag`}>
            <span className="organize-cap">{M.bar.tag}</span>
            <select
              id={`${id}-tag`}
              aria-label={M.bar.tag}
              className="select"
              value={filter.untagged ? UNTAGGED : filter.tag}
              onChange={(e) =>
                e.target.value === UNTAGGED
                  ? set({ tag: '', untagged: true })
                  : set({ tag: e.target.value, untagged: false })
              }
            >
              <option value="">{M.bar.anyTag}</option>
              <option value={UNTAGGED}>
                {M.bar.untagged}
                {count(facets?.untagged ?? 0)}
              </option>
              {tags.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.value}
                  {count(t.count)}
                </option>
              ))}
            </select>
          </label>
        )}
        {lots.length > 0 && (
          <label className="organize-field" htmlFor={`${id}-lot`}>
            <span className="organize-cap">{M.bar.lot}</span>
            <select
              id={`${id}-lot`}
              aria-label={M.bar.lot}
              className="select"
              value={filter.lot}
              onChange={(e) => set({ lot: e.target.value })}
            >
              <option value="">{M.bar.anyLot}</option>
              {lots.map((v) => (
                <option key={v.value} value={v.value}>
                  {v.value}
                  {count(v.count)}
                </option>
              ))}
            </select>
          </label>
        )}
        {cameras.length > 0 && (
          <label className="organize-field" htmlFor={`${id}-camera`}>
            <span className="organize-cap">{M.bar.camera}</span>
            <select
              id={`${id}-camera`}
              aria-label={M.bar.camera}
              className="select"
              value={filter.camera}
              onChange={(e) => set({ camera: e.target.value })}
            >
              <option value="">{M.bar.anyCamera}</option>
              {cameras.map((v) => (
                <option key={v.value} value={v.value}>
                  {v.value}
                  {count(v.count)}
                </option>
              ))}
            </select>
          </label>
        )}
        {showTaken && (
          <div
            className="organize-field organize-dates"
            role="group"
            aria-labelledby={`${id}-taken`}
          >
            <span id={`${id}-taken`} className="organize-cap">
              {M.bar.takenRange}
            </span>
            <div className="organize-range">
              <OrganizeDay
                org={org}
                field="takenFrom"
                errorId={errorId}
                max={days.takenTo || undefined}
              />
              <span aria-hidden="true">~</span>
              <OrganizeDay
                org={org}
                field="takenTo"
                errorId={errorId}
                min={days.takenFrom || undefined}
              />
            </div>
          </div>
        )}
        <Button
          size="sm"
          variant="ghost"
          className="organize-more"
          aria-expanded={expanded}
          disabled={dayIssue?.range === 'added'}
          aria-controls={`${id}-more`}
          onClick={() => setMore((m) => !m)}
        >
          {expanded ? M.bar.less : M.bar.more}
        </Button>
      </div>
      {expanded && (
        <div className="organize-row" id={`${id}-more`}>
          <div
            className="organize-field organize-dates"
            role="group"
            aria-labelledby={`${id}-added`}
          >
            <span id={`${id}-added`} className="organize-cap">
              {W.filter.added}
            </span>
            <div className="organize-range">
              <OrganizeDay
                org={org}
                field="addedFrom"
                errorId={errorId}
                min={day(added?.first)}
                max={days.addedTo || day(added?.last)}
              />
              <span aria-hidden="true">~</span>
              <OrganizeDay
                org={org}
                field="addedTo"
                errorId={errorId}
                min={days.addedFrom || day(added?.first)}
                max={day(added?.last)}
              />
            </div>
          </div>
          <label className="organize-field organize-person" htmlFor={`${id}-reviewer`}>
            <span className="organize-cap">{W.filter.reviewer}</span>
            <select
              id={`${id}-reviewer`}
              aria-label={W.filter.reviewer}
              className="select"
              value={filter.reviewer}
              disabled={reviewers.length === 0}
              onChange={(e) => set({ reviewer: e.target.value })}
            >
              <option value="">{W.filter.anyReviewer}</option>
              {reviewers.map((p) => (
                <option key={p.value} value={p.value}>
                  {p.name}
                  {count(p.count)}
                </option>
              ))}
            </select>
          </label>
          {(checkers.length > 0 || filter.checker) && (
            <label className="organize-field organize-person" htmlFor={`${id}-checker`}>
              <span className="organize-cap">{W.filter.checker}</span>
              <select
                id={`${id}-checker`}
                aria-label={W.filter.checker}
                className="select"
                value={filter.checker}
                onChange={(e) => set({ checker: e.target.value })}
              >
                <option value="">{W.filter.anyChecker}</option>
                {checkers.map((p) => (
                  <option key={p.value} value={p.value}>
                    {p.name}
                    {count(p.count)}
                  </option>
                ))}
              </select>
            </label>
          )}
          {showAssignee && (
            <label className="organize-field organize-person" htmlFor={`${id}-assignee`}>
              <span className="organize-cap">{W.filter.assignee}</span>
              <select
                id={`${id}-assignee`}
                aria-label={W.filter.assignee}
                className="select"
                value={filter.unassigned ? UNASSIGNED : filter.assignee}
                onChange={(e) =>
                  e.target.value === UNASSIGNED
                    ? set({ assignee: '', unassigned: true })
                    : set({ assignee: e.target.value, unassigned: false })
                }
              >
                <option value="">{W.filter.anyAssignee}</option>
                <option value={UNASSIGNED}>
                  {W.filter.unassigned}
                  {count(facets?.unassigned ?? 0)}
                </option>
                {assignees.map((p) => (
                  <option key={p.value} value={p.value}>
                    {p.name}
                    {count(p.count)}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label className="organize-field" htmlFor={`${id}-missing`}>
            <span className="organize-cap">{M.bar.missing}</span>
            <select
              id={`${id}-missing`}
              aria-label={M.bar.missing}
              className="select"
              value={filter.missing}
              onChange={(e) => set({ missing: e.target.value as Missing | '' })}
            >
              <option value="">{M.bar.anyMissing}</option>
              {(['lot', 'camera', 'taken'] as const).map((k) => (
                <option key={k} value={k}>
                  {M.bar.missingOption[k]}
                  {count(facets?.missing[k] ?? 0)}
                </option>
              ))}
            </select>
          </label>
          <label className="organize-field" htmlFor={`${id}-batch`}>
            <span className="organize-cap">{M.bar.batch}</span>
            <select
              id={`${id}-batch`}
              aria-label={M.bar.batch}
              className="select"
              value={filter.batch}
              onChange={(e) => set({ batch: e.target.value })}
            >
              <option value="">{M.bar.anyBatch}</option>
              {(facets?.batches ?? []).map((b) => (
                <option key={b.id} value={b.id}>
                  {M.bar.batchOption(formatUnix(b.at), b.count)}
                </option>
              ))}
            </select>
          </label>
          <label className="organize-field" htmlFor={`${id}-snap`}>
            <span className="organize-cap">{M.bar.snapshot}</span>
            <select
              id={`${id}-snap`}
              aria-label={M.bar.snapshot}
              className="select"
              value={filter.snapshot}
              onChange={(e) => set({ snapshot: e.target.value })}
            >
              <option value="">{M.bar.anySnapshot}</option>
              {(facets?.snapshots ?? []).map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
          </label>
          <label className="organize-field" htmlFor={`${id}-scope`}>
            <span className="organize-cap">{M.bar.scope}</span>
            <select
              id={`${id}-scope`}
              aria-label={M.bar.scope}
              className="select"
              value={filter.scope}
              disabled={!filter.snapshot}
              onChange={(e) => set({ scope: e.target.value as SnapshotScope })}
            >
              {(['in', 'added', 'changed', 'infoChanged'] as const).map((k) => (
                <option key={k} value={k}>
                  {M.bar.scopes[k]}
                </option>
              ))}
            </select>
          </label>
        </div>
      )}
      {dayIssue ? (
        <div className="organize-status">
          <p id={errorId} className="organize-count form-error" role="alert">
            {dayIssue.fields.length === 1
              ? M.bar.invalidDay(dayLabels[dayIssue.fields[0]!])
              : M.bar.reversedDays(dayIssue.range === 'taken' ? M.bar.takenRange : W.filter.added)}
          </p>
          <LinkButton onClick={org.clear}>{M.bar.clear}</LinkButton>
        </div>
      ) : org.active ? (
        <div className="organize-status">
          <p className="organize-count" role="status" aria-live="polite">
            {work?.progress ? (
              <b>{work.progress}</b>
            ) : org.failed ? (
              <span className="form-error">{M.bar.failed}</span>
            ) : org.current ? (
              <b>{M.bar.result(org.current.matched, org.current.total)}</b>
            ) : (
              M.bar.searching
            )}
            {!work?.progress && org.searching && org.current && (
              <span className="muted"> · {M.bar.searching}</span>
            )}
          </p>
          <ul className="organize-chips" aria-label={M.bar.region}>
            {chips.map((c) => (
              <li key={c.key}>
                <span className="organize-chip">
                  {c.text}
                  <button
                    type="button"
                    className="organize-chip-x"
                    aria-label={M.bar.removeChip(c.text)}
                    onClick={() => {
                      if (c.key === 'q') org.setTyped('');
                      set(c.patch);
                    }}
                  >
                    <CloseIcon />
                  </button>
                </span>
              </li>
            ))}
          </ul>
          <LinkButton onClick={org.clear}>{M.bar.clear}</LinkButton>
          <span className="sp" />
          {org.failed && (
            <Button size="sm" onClick={org.retry}>
              {common.retry}
            </Button>
          )}
          {!selection && matched > 0 && (org.canEdit || work?.canAssign || work?.canExclude) && (
            <span className="small muted">{M.bar.updateServer}</span>
          )}
          {org.canEdit && selection && (
            <Button size="sm" disabled={work?.busy} onClick={() => onEditMatches(selection)}>
              {M.bar.editMatches(matched)}
            </Button>
          )}
          {work?.canAssign && selection && (
            <Button size="sm" disabled={work.busy} onClick={() => work.assign(selection, matched)}>
              {W.bulk.assignMatches(matched)}
            </Button>
          )}
          {work?.canExclude && selection && (
            <Button
              size="sm"
              disabled={work.busy}
              onClick={() => work.excludeMatches(selection, matched)}
            >
              {W.bulk.excludeMatches(matched)}
            </Button>
          )}
        </div>
      ) : work?.progress ? (
        <p className="small organize-idle" role="status">
          {work.progress}
        </p>
      ) : org.editorHeld ? (
        <p className="small muted organize-idle">{M.bar.finishEditing}</p>
      ) : null}
    </section>
  );
}
