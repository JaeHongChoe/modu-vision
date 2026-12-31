import { useEffect, useId, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { storeWrite, useMutation } from '../../api/cacheWrite';
import { useApi, useCapabilities, type Photo } from '../../api';
import type {
  DefectBookView,
  DefectClassEntry,
  DefectReferenceView,
  ReferenceKind,
} from '../../api/labelQuality';
import { usePhotoFacets } from '../../api/organizeHooks';
import { Button, LinkButton } from '../../components/Button';
import { ConfirmDialog, Drawer } from '../../components/Dialogs';
import { FormError } from '../../components/FormError';
import { PhotoLightbox } from '../../components/PhotoLightbox';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { useToast } from '../../components/Toast';
import { formatDateTime } from '../../domain/format';
import { wholeImageLabel } from '../../domain/labelAgreement';
import { anomalyNames, book as M, kinds, labelKinds } from '../../messages.labelQuality';
import { usePersonName } from '../TeamSession';

const referenceKinds = (task?: string) => (wholeImageLabel(task) ? labelKinds : kinds);
const KINDS: ReferenceKind[] = ['defect', 'good', 'borderline'];
const PER_KIND = 6;
const PICK_PAGE = 48;

export const bookKey = (projectId: string) => ['defect-book', projectId] as const;

export function useDefectBook(projectId: string) {
  const api = useApi().labelQuality;
  return useQuery({
    queryKey: bookKey(projectId),
    queryFn: () => api!.book(projectId),
    enabled: Boolean(api && projectId),
  });
}

/** 불량 종류의 보이는 이름 (이상 영역은 양품/불량) */
export function className(task: string, cls: string): string {
  return task === 'anomaly' ? (anomalyNames[cls] ?? cls) : cls;
}

function asPhotos(refs: DefectReferenceView[]): Photo[] {
  return refs.map((r) => ({ id: r.id, file: r.sourceName ?? r.caption, url: r.imageUrl }));
}

/** 기준 사진 한 구분 (양품 예·불량 예·경계 예)의 작은 사진 줄 */
function RefStrip({
  task,
  cls,
  kind,
  refs,
  onOpen,
  onRemove,
  onAdd,
}: {
  task: string;
  cls: string;
  kind: ReferenceKind;
  refs: DefectReferenceView[];
  onOpen: (ref: DefectReferenceView) => void;
  onRemove?: (ref: DefectReferenceView) => void;
  onAdd?: () => void;
}) {
  const K = referenceKinds(task);
  return (
    <div className={'db-kind ' + kind + (wholeImageLabel(task) ? ' whole-label' : '')}>
      <p className="db-kind-head">
        <span className="db-kind-name">{K[kind].name}</span>
        <span className="muted small">{K[kind].hint}</span>
      </p>
      {refs.length === 0 && !onAdd && <p className="muted small">{M.noReference}</p>}
      {refs.some((r) => !r.inputVerified) && <p className="small db-caution">{M.unverifiedHelp}</p>}
      <ul className="db-refs">
        {refs.map((r, i) => (
          <li key={r.id}>
            <button
              type="button"
              className={r.inputVerified ? 'db-ref' : 'db-ref db-caution'}
              onClick={() => onOpen(r)}
              aria-label={`${cls} ${K[kind].name} ${i + 1}: ${r.caption || r.sourceName || ''}${r.inputVerified ? '' : ' · ' + M.unverified + ' · ' + M.reviewCopy}`}
            >
              {r.inputVerified ? (
                <img src={r.imageUrl} alt="" loading="lazy" />
              ) : (
                <>
                  <span>{M.unverified}</span>
                  <strong>{M.reviewCopy}</strong>
                </>
              )}
            </button>
            {r.caption && <span className="db-caption small">{r.caption}</span>}
            {onRemove && (
              <LinkButton
                className="small"
                aria-label={M.removeAria(cls, K[kind].name, i + 1)}
                onClick={() => onRemove(r)}
              >
                {M.remove}
              </LinkButton>
            )}
          </li>
        ))}
        {onAdd && refs.length < PER_KIND && (
          <li>
            <button
              type="button"
              className="db-ref add"
              onClick={onAdd}
              aria-label={M.addTitle(cls, K[kind].name)}
            >
              <span aria-hidden="true">+</span>
            </button>
          </li>
        )}
      </ul>
    </div>
  );
}

/** 사진을 크게 보는 창 (기준 사진 묶음 안에서 앞뒤로 넘긴다) */
function useRefViewer(task?: string) {
  const K = referenceKinds(task);
  const [open, setOpen] = useState<{ refs: DefectReferenceView[]; index: number } | null>(null);
  const viewer = open && (
    <PhotoLightbox
      photos={asPhotos(open.refs)}
      index={open.index}
      onIndex={(index) => setOpen({ ...open, index })}
      onClose={() => setOpen(null)}
      caption={(p) => {
        const r = open.refs.find((x) => x.id === p.id);
        return r
          ? `${r.inputVerified ? '' : M.unverified + ' · '}${K[r.kind].name}${r.caption ? ' · ' + r.caption : ''}`
          : null;
      }}
    />
  );
  return {
    viewer,
    show: (refs: DefectReferenceView[], ref: DefectReferenceView) => {
      const visible = ref.inputVerified ? refs.filter((r) => r.inputVerified) : [ref];
      setOpen({ refs: visible, index: Math.max(0, visible.indexOf(ref)) });
    },
  };
}

/** 한 불량 종류의 정의·기준·기준 사진 */
function ClassCard({
  projectId,
  book,
  entry,
  editable,
  orphan = false,
}: {
  projectId: string;
  book: DefectBookView;
  entry: DefectClassEntry;
  editable: boolean;
  orphan?: boolean;
}) {
  const api = useApi().labelQuality!;
  const cache = useQueryClient();
  const toast = useToast();
  const person = usePersonName();
  const ids = useId();
  // 화면을 떠나도 이 세션에 초안을 남긴다. 처음 연 판은 다시 읽은 책의 판으로 덮지 않는다.
  type Draft = { base: number; definition: string; criteria: string };
  const draftKey = ['defect-book-draft', projectId, entry.cls] as const;
  const { data: draft } = useQuery<Draft | null>({
    queryKey: draftKey,
    queryFn: () => null,
    enabled: false,
    gcTime: Infinity,
  });
  const write = (next: Draft | null) => cache.setQueryData(draftKey, next);
  const editing = editable && !orphan && !!draft;
  const { definition, criteria, base } = draft ?? { ...entry, base: book.version };
  const [compared, setCompared] = useState<number>();
  const editButton = useRef<HTMLButtonElement>(null);
  const wasEditing = useRef(false);
  useEffect(() => {
    if (wasEditing.current && !editing) editButton.current?.focus();
    wasEditing.current = editing;
  }, [editing]);
  const [adding, setAdding] = useState<ReferenceKind | null>(null);
  const [removing, setRemoving] = useState<DefectReferenceView | null>(null);
  const [removingClass, setRemovingClass] = useState<number | null>(null);
  const { viewer, show } = useRefViewer(book.task);
  const label = wholeImageLabel(book.task);
  const done = (next: DefectBookView) => storeWrite(cache, bookKey(projectId), next);
  const save = useMutation({
    mutationFn: () =>
      api.editClass(projectId, entry.cls, {
        definition,
        criteria,
        expectedVersion: compared ?? base,
      }),
    onSuccess: (next) => {
      done(next);
      if (cache.getQueryData(draftKey) === draft) write(null);
      setCompared(undefined);
      toast(M.saved(className(book.task, entry.cls)));
    },
    onError: async (e) => {
      if ((e as { code?: string }).code !== 'defect_book_changed') return;
      // 지금 저장된 내용을 보여 주고, 확인한 뒤 다시 누르면 그 판 위에 저장한다
      const next = await api.book(projectId);
      done(next);
      setCompared(next.version);
    },
  });
  const remove = useMutation({
    mutationFn: (ref: DefectReferenceView) => api.removeReference(projectId, ref.id),
    onSuccess: (next) => {
      done(next);
      toast(M.removed);
    },
  });
  const removeClass = useMutation({
    mutationFn: (version: number) => api.removeClass(projectId, entry.cls, version),
    onError: () => cache.invalidateQueries({ queryKey: bookKey(projectId) }),
    onSuccess: done,
  });
  const name = className(book.task, entry.cls);
  const headId = ids + '-h';
  return (
    <article className="card pad db-class" aria-labelledby={headId}>
      <header className="db-class-head">
        <h3 id={headId} className="h3">
          {name}
        </h3>
        <span className="muted small">
          {entry.updatedAt
            ? M.updated(person(entry.updatedBy), formatDateTime(entry.updatedAt) ?? '')
            : M.never}
        </span>
        {editable && !editing && !orphan && (
          <Button
            ref={editButton}
            size="sm"
            onClick={() => {
              setCompared(undefined);
              save.reset();
              write({ definition: entry.definition, criteria: entry.criteria, base: book.version });
            }}
          >
            {M.edit}
          </Button>
        )}
        {editable && orphan && (
          <Button size="sm" variant="danger" onClick={() => setRemovingClass(book.version)}>
            {M.removeClass(name)}
          </Button>
        )}
      </header>
      {editing ? (
        <form
          className="db-form"
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          <label className="flabel" htmlFor={ids + '-d'}>
            {M.definition}
          </label>
          <textarea
            id={ids + '-d'}
            className="input"
            rows={2}
            maxLength={2000}
            value={definition}
            aria-describedby={ids + '-dh'}
            disabled={save.isPending}
            onChange={(e) => write({ base, definition: e.target.value, criteria })}
          />
          <span className="hint" id={ids + '-dh'}>
            {label ? M.labelDefinitionHint : M.definitionHint}
          </span>
          <label className="flabel" htmlFor={ids + '-c'}>
            {M.criteria}
          </label>
          <textarea
            id={ids + '-c'}
            className="input"
            rows={3}
            maxLength={2000}
            value={criteria}
            aria-describedby={ids + '-ch'}
            disabled={save.isPending}
            onChange={(e) => write({ base, definition, criteria: e.target.value })}
          />
          <span className="hint" id={ids + '-ch'}>
            {label ? M.labelCriteriaHint : M.criteriaHint}
          </span>
          {(book.version !== (compared ?? base) ||
            (save.error as { code?: string } | null)?.code === 'defect_book_changed') && (
            <div className="db-current" role="status">
              <p className="small">
                {book.version !== (compared ?? base) ? M.changedWhileEditing : M.savedNow}
              </p>
              <dl className="db-text">
                <dt>{M.definition}</dt>
                <dd>{entry.definition || M.noDefinition}</dd>
                <dt>{M.criteria}</dt>
                <dd>{entry.criteria || M.noCriteria}</dd>
              </dl>
            </div>
          )}
          {save.error && (
            <FormError>
              {(save.error as { code?: string }).code === 'defect_book_changed'
                ? M.conflict
                : save.error.message}
            </FormError>
          )}
          <div className="acts">
            <Button type="submit" variant="primary" disabled={save.isPending}>
              {M.save}
            </Button>
            <Button disabled={save.isPending} onClick={() => write(null)}>
              {M.cancel}
            </Button>
          </div>
        </form>
      ) : (
        <dl className="db-text">
          <dt>{M.definition}</dt>
          <dd className={entry.definition ? '' : 'muted'}>{entry.definition || M.noDefinition}</dd>
          <dt>{M.criteria}</dt>
          <dd className={entry.criteria ? '' : 'muted'}>{entry.criteria || M.noCriteria}</dd>
        </dl>
      )}
      <div className="db-kinds">
        {KINDS.map((kind) => {
          const refs = entry.references.filter((r) => r.kind === kind);
          return (
            <RefStrip
              task={book.task}
              key={kind}
              cls={name}
              kind={kind}
              refs={refs}
              onOpen={(r) => show(refs, r)}
              {...(editable && !orphan
                ? {
                    onRemove: (r: DefectReferenceView) => setRemoving(r),
                    onAdd: () => setAdding(kind),
                  }
                : {})}
            />
          );
        })}
      </div>
      {editable && !orphan && <p className="muted small">{M.perKind(PER_KIND)}</p>}
      {(remove.error || removeClass.error) && (
        <FormError>{(remove.error ?? removeClass.error)!.message}</FormError>
      )}
      {viewer}
      {adding && (
        <ReferencePicker
          projectId={projectId}
          cls={entry.cls}
          name={name}
          task={book.task}
          kind={adding}
          onClose={() => setAdding(null)}
        />
      )}
      <ConfirmDialog
        open={removing !== null}
        onOpenChange={(o) => !o && setRemoving(null)}
        title={M.removeTitle}
        body={M.removeBody}
        keepLabel={M.cancel}
        confirmLabel={M.remove}
        onConfirm={() => removing && remove.mutate(removing)}
      />
      <ConfirmDialog
        open={removingClass !== null}
        onOpenChange={(open) => !open && setRemovingClass(null)}
        title={M.removeClass(name)}
        body={M.orphansLead}
        keepLabel={M.cancel}
        confirmLabel={M.remove}
        onConfirm={() => removingClass !== null && removeClass.mutate(removingClass)}
      />
    </article>
  );
}

function ReferenceOption({
  photo,
  selected,
  busy,
  choose,
}: {
  photo: Photo;
  selected: boolean;
  busy: boolean;
  choose: () => void;
}) {
  const [preview, setPreview] = useState<'loading' | 'ready' | 'failed'>('loading');
  const unavailable = photo.inputIssue ? M.badFormat : preview === 'failed' ? M.badPhoto : null;
  return (
    <li role="option" aria-selected={selected}>
      <button
        type="button"
        className={selected ? 'db-pick-item on' : 'db-pick-item'}
        onClick={choose}
        aria-pressed={selected}
        disabled={busy || !!unavailable || preview !== 'ready'}
        aria-label={photo.file}
      >
        {unavailable ? (
          <span className="small db-caution">{unavailable}</span>
        ) : (
          <img
            src={photo.url}
            alt=""
            loading="lazy"
            onLoad={() => setPreview('ready')}
            onError={() => setPreview('failed')}
          />
        )}
        <span className="small">{photo.file}</span>
      </button>
      {preview === 'failed' && (
        <LinkButton onClick={() => setPreview('loading')}>{M.retryPhoto}</LinkButton>
      )}
    </li>
  );
}

/** 프로젝트 사진에서 기준 사진을 고르는 서랍 */
function ReferencePicker({
  task,
  projectId,
  cls,
  name,
  kind,
  onClose,
}: {
  task: string;
  projectId: string;
  cls: string;
  name: string;
  kind: ReferenceKind;
  onClose: () => void;
}) {
  const api = useApi().labelQuality!;
  const cache = useQueryClient();
  const toast = useToast();
  const K = referenceKinds(task);
  const facets = usePhotoFacets(projectId);
  const tags = facets.data?.tags ?? [];
  const [tag, setTag] = useState('');
  const [preview, setPreview] = useState(false);
  const [query, setQuery] = useState('');
  const [search, setSearch] = useState('');
  const [cursors, setCursors] = useState<(string | null)[]>([null]);
  const cursor = cursors.at(-1) ?? null;
  const first = (cursors.length - 1) * PICK_PAGE;
  const waiting = query.trim() !== search;
  useEffect(() => {
    const timer = setTimeout(() => setSearch(query.trim()), 180);
    return () => clearTimeout(timer);
  }, [query]);
  const data = useQuery({
    queryKey: ['defectReferencePage', projectId, search, tag, cursor],
    queryFn: ({ signal }) => api.referencePage(projectId, search, cursor, PICK_PAGE, signal, tag),
    enabled: !waiting,
    gcTime: 0,
  });
  const [chosen, setChosen] = useState<string | null>(null);
  const [caption, setCaption] = useState('');
  const ids = useId();
  const visible = waiting ? [] : (data.data?.photos ?? []);
  const selected = visible.find((photo) => photo.id === chosen && !photo.inputIssue);
  const add = useMutation({
    mutationFn: (photoId: string) => api.addReference(projectId, cls, { photoId, kind, caption }),
    onSuccess: (next) => {
      storeWrite(cache, bookKey(projectId), next);
      toast(M.added);
      onClose();
    },
  });
  const move = (next: (string | null)[]) => {
    setChosen(null);
    setPreview(false);
    add.reset();
    setCursors(next);
  };
  return (
    <Drawer
      open
      onOpenChange={(o) => !o && onClose()}
      title={M.addTitle(name, K[kind].name)}
      closeLabel={M.cancel}
      wide
    >
      <div className="stack">
        <p className="small muted">{M.pickLead}</p>
        <div className="db-pick-filters">
          <label className="field" htmlFor={ids + '-q'}>
            <span className="flabel">{M.search}</span>
            <input
              id={ids + '-q'}
              className="input"
              type="search"
              maxLength={100}
              value={query}
              disabled={add.isPending}
              onChange={(e) => {
                setQuery(e.target.value);
                move([null]);
              }}
            />
          </label>
          {(tags.length > 0 || tag) && (
            <label className="field" htmlFor={ids + '-tag'}>
              <span className="flabel">{M.tag}</span>
              <select
                id={ids + '-tag'}
                className="select"
                value={tag}
                title={tag || M.anyTag}
                disabled={add.isPending}
                onChange={(event) => {
                  setTag(event.target.value);
                  move([null]);
                }}
              >
                <option value="">{M.anyTag}</option>
                {tag && !tags.some((t) => t.value === tag) && <option value={tag}>{tag}</option>}
                {tags.map(({ value }) => (
                  <option key={value} value={value}>
                    {value}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
        {facets.isError && <p className="small muted">{M.tagsUnavailable}</p>}
        {waiting ? (
          <LoadingBlock />
        ) : data.error ? (
          <ErrorBlock message={data.error.message} onRetry={() => void data.refetch()} />
        ) : !data.data ? (
          <LoadingBlock />
        ) : visible.length === 0 && first === 0 ? (
          <p className="muted small">{tag ? M.tagNoMatch : search ? M.noMatch : M.noPhotos}</p>
        ) : (
          <>
            {visible.some((p) => p.inputIssue) && (
              <p className="small db-caution">{M.checkOriginal}</p>
            )}
            <ul className="db-pick" role="listbox" aria-label={M.addTitle(name, K[kind].name)}>
              {visible.map((p) => (
                <ReferenceOption
                  key={p.id}
                  photo={p}
                  selected={chosen === p.id}
                  busy={add.isPending}
                  choose={() => {
                    add.reset();
                    setChosen(p.id);
                  }}
                />
              ))}
            </ul>
            {(first > 0 || !!data.data.nextCursor) && (
              <div className="db-pick-nav">
                <span className="small muted" role="status">
                  {visible.length
                    ? M.page(first + 1, first + visible.length, data.data.matched)
                    : M.noPhotos}
                </span>
                <Button
                  disabled={first === 0 || add.isPending}
                  onClick={() => move(cursors.slice(0, -1))}
                >
                  {M.previousPage}
                </Button>
                <Button
                  disabled={!data.data.nextCursor || add.isPending}
                  onClick={() => {
                    if (data.data?.nextCursor) move([...cursors, data.data.nextCursor]);
                  }}
                >
                  {M.nextPage}
                </Button>
              </div>
            )}
          </>
        )}
        <label className="flabel" htmlFor={ids + '-c'}>
          {M.caption}
        </label>
        <input
          id={ids + '-c'}
          className="input"
          maxLength={300}
          value={caption}
          aria-describedby={ids + '-ch'}
          onChange={(e) => setCaption(e.target.value)}
        />
        <span className="hint" id={ids + '-ch'}>
          {M.captionHint}
        </span>
        {add.error && <FormError>{add.error.message}</FormError>}
        <div className="db-pick-actions">
          <Button
            variant="primary"
            disabled={!selected || add.isPending || !!data.error}
            onClick={() => selected && add.mutate(selected.id)}
          >
            {M.add}
          </Button>
          <Button onClick={onClose}>{M.cancel}</Button>
          {selected && (
            <>
              <Button disabled={add.isPending} onClick={() => setPreview(true)}>
                {M.enlarge}
              </Button>
              <span className="small" role="status" title={selected.file}>
                {M.selected(selected.file)}
              </span>
            </>
          )}
        </div>
        {preview && selected && (
          <PhotoLightbox
            photos={[selected]}
            index={0}
            onIndex={() => {}}
            onClose={() => setPreview(false)}
            returnTo="opener"
          />
        )}
      </div>
    </Drawer>
  );
}

/** 불량 정의서 전체 (이름표 품질 화면의 첫 보기) */
export function DefectBook({ projectId, editable }: { projectId: string; editable: boolean }) {
  const q = useDefectBook(projectId);
  const team = useCapabilities().teamSettings;
  if (q.error) return <ErrorBlock message={q.error.message} onRetry={() => void q.refetch()} />;
  if (!q.data) return <LoadingBlock />;
  const book = q.data;
  return (
    <div className="stack db-book">
      <p className="db-meta small">
        <span className="db-version">{M.version(book.version)}</span>
        <span className="muted">{team ? M.lead : M.singleLead}</span>
      </p>
      {book.classes.length === 0 && (
        <p className="muted">{wholeImageLabel(book.task) ? M.labelEmpty : M.empty}</p>
      )}
      {book.classes.map((entry) => (
        <ClassCard
          key={entry.cls}
          projectId={projectId}
          book={book}
          entry={entry}
          editable={editable}
        />
      ))}
      {book.orphans.length > 0 && (
        <section className="stack" aria-label={M.orphans}>
          <h3 className="h3">{M.orphans}</h3>
          <p className="small muted">{M.orphansLead}</p>
          {book.orphans.map((entry) => (
            <ClassCard
              key={entry.cls}
              projectId={projectId}
              book={book}
              entry={entry}
              editable={editable}
              orphan
            />
          ))}
        </section>
      )}
    </div>
  );
}

/**
 * 판정하는 자리 옆의 작은 정의서: 지금 볼 불량 종류의 정의·기준과 기준 사진.
 * 두 사람 확인의 독립 표시 화면 오른쪽에 둔다.
 */
export function DefectBookPanel({
  projectId,
  focus,
}: {
  projectId: string;
  /** 먼저 펼쳐 둘 종류 (지금 고른 종류) */
  focus?: string | undefined;
}) {
  const q = useDefectBook(projectId);
  const { viewer, show } = useRefViewer(q.data?.task);
  if (!q.data) return null;
  const book = q.data;
  return (
    <section className="db-panel" aria-labelledby="db-panel-title">
      <div className="db-panel-head">
        <h2 id="db-panel-title" className="h4">
          {M.panel} <span className="muted small">{M.version(book.version)}</span>
        </h2>
        <Link className="small" to={'/p/' + projectId + '/label-quality'}>
          {M.panelOpen}
        </Link>
      </div>
      {book.classes.map((entry) => {
        const name = className(book.task, entry.cls);
        return (
          <details
            key={entry.cls}
            className="db-panel-item"
            open={entry.cls === focus || book.classes.length === 1}
          >
            <summary>
              {name}
              {!entry.definition && !entry.references.length && (
                <span className="muted small"> · {M.never}</span>
              )}
            </summary>
            <div className="body">
              {entry.definition && <p className="small">{entry.definition}</p>}
              {entry.criteria && (
                <p className="small">
                  <strong>{M.criteria}</strong> {entry.criteria}
                </p>
              )}
              {KINDS.map((kind) => {
                const refs = entry.references.filter((r) => r.kind === kind);
                return refs.length ? (
                  <RefStrip
                    task={book.task}
                    key={kind}
                    cls={name}
                    kind={kind}
                    refs={refs}
                    onOpen={(r) => show(refs, r)}
                  />
                ) : null;
              })}
            </div>
          </details>
        );
      })}
      {viewer}
    </section>
  );
}
