import { editorKeysBlocked } from '../../domain/reviewKeys';
import { inspectionTask } from '../../domain/tasks';
import {
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type PointerEvent,
} from 'react';
import { Link, useBlocker, useParams } from 'react-router-dom';
import { useApi, usePhotoPage, useProject } from '../../api';
import { storageWarning } from '../../api/errors';
import { EvaluationMisses } from '../../components/EvaluationMisses';
import { PhotoJump } from '../../components/PhotoJump';
import { limited } from '../../messages.access';
import { ApiError } from '../../api/types';
import { useReevaluate } from '../../api/hooks';
import { useRelease } from '../../api/release';
import { useInspectionRegion, useSetInspectionRegion } from '../../api/regionHooks';
import type { InspectionRegionState } from '../../api/region';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { formatShortId } from '../../domain/format';
import { ConfirmDialog } from '../../components/Dialogs';
import { FormError } from '../../components/FormError';
import { PageHead } from '../../components/PageHeading';
import { ErrorBlock, LoadingBlock, PageState } from '../../components/StateMessage';
import { useToast } from '../../components/Toast';
import { WarningBox } from '../../components/Warning';
import { ZoomStage } from '../../components/ZoomStage';
import { useStagePhoto } from '../../components/useStagePhoto';
import { photoWork } from '../../messages.photowork';
import { photoRenditions } from '../../domain/photoRenditions';
import {
  bodyOf,
  draftOf,
  isWhole,
  MAX_POINTS,
  MAX_SHAPES,
  maskedCount,
  moveShape,
  moveVertex,
  outsidePath,
  problems,
  pt,
  rectFromDrag,
  sameDraft,
  svgPoints,
  vertices,
  type Exclusion,
  type Handling,
  type Pt,
  type RegionDraft,
  type Shape,
} from '../../domain/region';
import { saveState as S } from '../../messages.editor';
import { region as M } from '../../messages.region';
import { release } from '../../messages.release';
import { usePageTitle } from '../../usePageTitle';
import { usePersonName } from '../TeamSession';
import { useFitHeight } from './useFitHeight';
import './region.css';

type Tool = 'select' | 'includeRect' | 'includePolygon' | 'excludeRect' | 'excludePolygon';
type List = 'include' | 'exclude';
type Sel = { list: List; index: number } | null;
type Gesture =
  | { kind: 'draw'; list: List; start: Pt }
  | { kind: 'move'; list: List; index: number; start: Pt; shape: Shape }
  | { kind: 'vertex'; list: List; index: number; vertex: number; shape: Shape };

const TOOLS: Tool[] = ['select', 'includeRect', 'includePolygon', 'excludeRect', 'excludePolygon'];
const listOf = (tool: Tool): List => (tool.startsWith('include') ? 'include' : 'exclude');
const isPolygonTool = (tool: Tool) => tool.endsWith('Polygon');
/** 다각형을 닫는 거리: 첫 점에서 사진 변의 1.5% 안 */
const CLOSE = 0.015;

const PHOTO_PAGE = 120;

/**
 * 검사 영역 설정 (프로젝트 설정 → 검사 영역). 공통 사진 뷰어 위에 검사 영역과 제외 영역을 그린다.
 * 저장한 영역은 학습·평가·검사·라인 판정·모델 패키지에 똑같이 적용되고, 영역을 바꾸면 운영 모델은 다시 평가할 때까지
 * 자동 합격을 보류한다. 가린 곳이 있으면 자동 합격이 없다. 영역 밖의 불량은 기본으로 재검으로 보낸다.
 */
export function RegionSetup() {
  const { projectId = '' } = useParams();
  const project = useProject(projectId);
  usePageTitle(M.title, project.data?.name);
  const state = useInspectionRegion(projectId);

  const head = (
    <PageHead
      back={{ to: `/p/${projectId}/settings`, label: M.back }}
      above={project.data?.name}
      title={M.title}
    >
      {state.data?.supported ? (
        <Legend
          classification={project.data?.task === 'goodbad' || project.data?.task === 'kinds'}
        />
      ) : (
        <p className="lead">{M.lead}</p>
      )}
    </PageHead>
  );
  if (state.isPending || project.isPending) return <PageState title={M.title} />;
  if (!state.data)
    return (
      <section className="screen">
        {head}
        <ErrorBlock
          message={state.error?.message ?? M.loadFailed}
          onRetry={() => void state.refetch()}
        />
      </section>
    );
  if (!state.data.supported)
    return (
      <section className="screen">
        {head}
        <Card pad className="notice" role="status">
          <p>{M.unsupported}</p>
        </Card>
      </section>
    );
  return (
    <section className="screen rg">
      {head}
      <Editor
        projectId={projectId}
        sorting={!!project.data && inspectionTask(project.data) === 'kinds'}
        state={state.data}
        refetch={() => void state.refetch()}
        classification={
          project.data?.task === 'goodbad' || project.data?.task === 'kinds'
            ? project.data.task
            : null
        }
      />
    </section>
  );
}

function Editor({
  sorting,
  projectId,
  state,
  refetch,
  classification,
}: {
  projectId: string;
  state: InspectionRegionState;
  sorting: boolean;
  refetch: () => void;
  classification: 'goodbad' | 'kinds' | null;
}) {
  const layout = useRef<HTMLDivElement>(null);
  const options = useRef<HTMLDivElement>(null);
  useFitHeight(layout, { reserve: 8 });
  const site = useApi().site;
  const { automaticPass } = useRelease();
  const toast = useToast();
  // 초안은 편집을 시작한 판에 묶는다. 서버에서 새 판을 받아도
  // 기존 초안의 저장 기준이나 변경 여부가 임의로 바뀌어서는 안 된다.
  const [base, setBase] = useState(state.region);
  const saved = useMemo(() => draftOf(base), [base]);
  const [draft, setDraft] = useState<RegionDraft>(saved);
  const [tool, setTool] = useState<Tool>('select');
  const [sel, setSel] = useState<Sel>(null);
  const [poly, setPoly] = useState<Pt[]>([]);
  const [hover, setHover] = useState<Pt | null>(null);
  const [live, setLive] = useState<Shape | null>(null);
  const [modelView, setModelView] = useState(false);
  const [loaded, setLoaded] = useState<{ url: string; ok: boolean } | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [cur, setCur] = useState(0);
  const [note, setNote] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [conflicts, setConflicts] = useState<string[]>([]);
  const [confirm, setConfirm] = useState(false);
  const [showProblems, setShowProblems] = useState(false);
  const gesture = useRef<Gesture | null>(null);
  const save = useSetInspectionRegion(projectId);
  useLayoutEffect(() => {
    if (layout.current) layout.current.inert = save.isPending;
  }, [save.isPending]);
  const edit = state.canEdit;
  const dirty = !sameDraft(draft, saved);

  // 목록만 움직인다. 새 도형이나 방금 연 사유 칸을 보이려고 사진까지 밀어 올리지 않는다.
  useLayoutEffect(() => {
    const panel = options.current;
    if (!panel || panel.scrollHeight <= panel.clientHeight) return;
    const item = panel.querySelector('li.sel');
    if (!item) return;
    const bounds = panel.getBoundingClientRect();
    const row = item.getBoundingClientRect();
    if (row.top < bounds.top) panel.scrollTop += row.top - bounds.top;
    else if (row.bottom > bounds.bottom) panel.scrollTop += row.bottom - bounds.bottom;
  }, [sel]);

  const stale = state.region.revision !== base.revision;
  const hasDraft = dirty || poly.length > 0 || !!live;
  const guard = edit && (hasDraft || note.trim().length > 0);
  const leaving = useRef(false);
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      guard && currentLocation.pathname !== nextLocation.pathname,
  );
  useEffect(() => {
    if (!guard) return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = true;
    };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [guard]);
  useEffect(() => {
    if (stale && !hasDraft && !save.isPending) {
      setBase(state.region);
      setDraft(draftOf(state.region));
      setLoaded(null);
      setSel(null);
      setError(null);
    }
  }, [state.region, stale, hasDraft, save.isPending]);

  // 사진을 넘기는 동안에도 도형과 메모는 같은 편집기에 둡니다. 이전 쪽의 사진에 새 번호를 붙이지 않습니다.
  const { query, photos, total, first, pending } = usePhotoPage(
    projectId,
    Math.floor(cur / PHOTO_PAGE) * PHOTO_PAGE,
    PHOTO_PAGE,
  );
  const photo = pending || query.error ? undefined : photos[cur - first];
  function go(index: number) {
    setLoaded(null);
    setCur(index);
  }
  const resetPhotos = (
    <Button size="sm" onClick={() => go(0)}>
      {limited.photos.reset}
    </Button>
  );
  const renditions = useMemo(() => (photo ? photoRenditions(photo) : null), [photo]);
  const image = useStagePhoto(photo?.id, renditions?.base ?? '', !photo?.inputIssue);
  const ready = !!photo && !photo.inputIssue && image.ready;
  const canDraw = edit && ready && !modelView;
  const size = photo?.original
    ? { width: photo.original.width, height: photo.original.height }
    : null;
  const previewUrl =
    modelView && !dirty && ready && site && !isWhole(saved)
      ? site.regionPreviewUrl(projectId, photo.id)
      : null;
  // 판이 바뀌면 다른 주소가 되어 이전 판의 사진을 다시 쓰지 않는다
  const preview = previewUrl
    ? `${previewUrl}${previewUrl.includes('?') ? '&' : '?'}revision=${base.revision}`
    : null;
  const displayed = loaded?.url === preview ? loaded : null;
  const issues = problems(draft);

  const update = (next: RegionDraft) => {
    setDraft(next);
    setError(null);
  };
  const shapeAt = (d: RegionDraft, s: NonNullable<Sel>): Shape | undefined => d[s.list][s.index];
  const replace = (d: RegionDraft, list: List, index: number, shape: Shape): RegionDraft =>
    list === 'include'
      ? {
          ...d,
          include: d.include.map((s, i) =>
            i === index ? { kind: shape.kind, points: shape.points } : s,
          ),
        }
      : {
          ...d,
          exclude: d.exclude.map((s, i) => (i === index ? { ...s, points: shape.points } : s)),
        };
  const add = (list: List, shape: Shape) => {
    if (draft[list].length >= MAX_SHAPES) {
      toast(M.tooMany);
      return;
    }
    const next =
      list === 'include'
        ? { ...draft, include: [...draft.include, shape] }
        : {
            ...draft,
            exclude: [
              ...draft.exclude,
              { ...shape, handling: 'review' as Handling, name: '', reason: '' },
            ],
          };
    update(next);
    setSel({ list, index: next[list].length - 1 });
  };
  const remove = (list: List, index: number) => {
    update(
      list === 'include'
        ? { ...draft, include: draft.include.filter((_, i) => i !== index) }
        : { ...draft, exclude: draft.exclude.filter((_, i) => i !== index) },
    );
    setSel(null);
  };
  const patchExclusion = (index: number, patch: Partial<Exclusion>) =>
    update({
      ...draft,
      exclude: draft.exclude.map((e, i) => (i === index ? { ...e, ...patch } : e)),
    });
  const closePolygon = () => {
    if (poly.length >= 3) add(listOf(tool), { kind: 'polygon', points: poly });
    setPoly([]);
  };

  // 키보드: Delete 지우기, Enter 다각형 닫기, Backspace 마지막 점, Esc 취소
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (
        !canDraw ||
        confirm ||
        blocker.state === 'blocked' ||
        save.isPending ||
        editorKeysBlocked(e.target)
      )
        return;
      if (poly.length) {
        if (e.key === 'Enter') closePolygon();
        else if (e.key === 'Backspace') setPoly((p) => p.slice(0, -1));
        else if (e.key === 'Escape') setPoly([]);
        else return;
        e.preventDefault();
      } else if ((e.key === 'Delete' || e.key === 'Backspace') && sel) {
        e.preventDefault();
        remove(sel.list, sel.index);
      } else if (e.key === 'Escape' && sel) setSel(null);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  const point = (e: PointerEvent<HTMLDivElement>): Pt => {
    const b = e.currentTarget.getBoundingClientRect();
    return pt((e.clientX - b.left) / b.width, (e.clientY - b.top) / b.height);
  };
  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if (!canDraw || !e.isPrimary || e.button !== 0) return;
    const p = point(e);
    const target = e.target instanceof Element ? e.target : null;
    const vertex = target?.closest<HTMLElement>('[data-vertex]');
    if (tool === 'select' || vertex) {
      if (vertex && sel) {
        const shape = shapeAt(draft, sel);
        if (shape)
          gesture.current = {
            kind: 'vertex',
            list: sel.list,
            index: sel.index,
            vertex: Number(vertex.dataset.vertex),
            shape,
          };
      } else {
        const hit = target?.closest<SVGElement>('[data-shape]');
        if (hit) {
          const [list, index] = (hit.dataset.shape as string).split(':') as [List, string];
          const s = { list, index: Number(index) };
          setSel(s);
          const shape = shapeAt(draft, s);
          if (shape) gesture.current = { kind: 'move', list, index: s.index, start: p, shape };
        } else setSel(null);
      }
    } else if (isPolygonTool(tool)) {
      const first = poly[0];
      if (first && poly.length >= 3 && Math.hypot(first[0] - p[0], first[1] - p[1]) < CLOSE)
        closePolygon();
      else if (poly.length < MAX_POINTS) setPoly([...poly, p]);
      return;
    } else gesture.current = { kind: 'draw', list: listOf(tool), start: p };
    if (gesture.current) e.currentTarget.setPointerCapture(e.pointerId);
  };
  const changed = (g: Gesture, p: Pt): Shape | null => {
    if (g.kind === 'draw') return rectFromDrag(g.start, p);
    if (g.kind === 'vertex') return moveVertex(g.shape, g.vertex, p);
    return moveShape(g.shape, p[0] - g.start[0], p[1] - g.start[1]);
  };
  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    if (!canDraw) return;
    const p = point(e);
    if (poly.length) setHover(p);
    const g = gesture.current;
    if (g && e.isPrimary) setLive(changed(g, p));
  };
  const clearGesture = () => {
    gesture.current = null;
    setLive(null);
  };
  const onPointerUp = (e: PointerEvent<HTMLDivElement>) => {
    if (!canDraw) return clearGesture();
    const g = gesture.current;
    if (!g || !e.isPrimary) return;
    const shape = changed(g, point(e));
    clearGesture();
    if (g.kind === 'draw') {
      if (shape) add(g.list, shape);
      else toast(M.tooSmall);
    } else if (shape) update(replace(draft, g.list, g.index, shape));
  };

  /** 그리는 중이면 고친 모양을, 아니면 초안을 그린다 */
  const shown = (list: List, index: number): Shape => {
    const g = gesture.current;
    if (live && g && g.kind !== 'draw' && g.list === list && g.index === index) return live;
    return draft[list][index] as Shape;
  };
  const includes = draft.include.map((_, i) => shown('include', i));
  const excludes = draft.exclude.map((e, i) => ({ ...e, points: shown('exclude', i).points }));
  const selected = sel
    ? sel.list === 'include'
      ? includes[sel.index]
      : excludes[sel.index]
    : undefined;
  const maskId = useId();
  const outsideId = useId();
  // 각각 따로 빼야 겹친 부분도 검사된다. 중첩 SVG 마스크는 도형을 지운 뒤 옛 모양이 남을 수 있다.
  const outside = (
    <>
      <path d={outsidePath(includes.slice(0, 1))} fill="white" fillRule="evenodd" />
      {includes.slice(1).map((shape, i) => (
        <polygon key={i} points={svgPoints(shape)} fill="black" />
      ))}
    </>
  );

  const doSave = () => {
    setConfirm(false);
    setConflicts([]);
    if (!ready || stale || save.isPending) return;
    setError(null);
    save.mutate(bodyOf(draft, base.revision, note), {
      onSuccess: (next) => {
        setDraft(draftOf(next.region));
        setBase(next.region);
        setNote('');
        setShowProblems(false);
        toast(
          next.region.revision === state.region.revision
            ? M.unchanged
            : M.saved(next.region.revision),
        );
      },
      onError: (err) => {
        if (err instanceof ApiError && err.code === 'labels_in_masked_area')
          setConflicts(err.details);
        if (err instanceof ApiError && err.code === 'region_changed') refetch();
        setError(err.message);
      },
    });
  };
  const onSave = () => {
    if (!ready) return;
    if (poly.length) {
      setError(M.polygonOpen);
      return;
    }
    if (issues.length) {
      setShowProblems(true);
      setError(issues.includes('tooMany') ? M.tooMany : M.reasonRequired);
      return;
    }
    if (maskedCount(draft) > 0) setConfirm(true);
    else doSave();
  };

  const conflictNames = (ids: string[]) => {
    const byId = new Map(state.labelConflicts.map((c) => [c.photoId, c.name]));
    const names = ids.map((id) => byId.get(id) ?? photos.find((p) => p.id === id)?.file ?? id);
    return (
      names.slice(0, 8).join(', ') +
      (names.length > 8 ? ` ${M.conflictMore(names.length - 8)}` : '')
    );
  };
  const savedConflictIds = state.labelConflicts.map((c) => c.photoId);
  const conflictIds = conflicts.length ? conflicts : savedConflictIds;
  const conflictCount = conflicts.length || state.labelConflictCount;

  return (
    <>
      {conflictCount > 0 && (
        <WarningBox tone="warn" title={M.conflictTitle} body={M.conflictBody(conflictCount)}>
          <span className="small">{conflictNames(conflictIds)}</span>
        </WarningBox>
      )}

      <div className="rg-layout" aria-busy={save.isPending} ref={layout}>
        <div className="rg-main">
          <div className="rg-work">
            <div className="rg-tool-row">
              {edit && (
                <div className="rg-tools" role="toolbar" aria-label={M.tools}>
                  {TOOLS.map((t) => (
                    <button
                      key={t}
                      type="button"
                      className="chip"
                      aria-pressed={tool === t}
                      disabled={!canDraw}
                      onClick={() => {
                        setTool(t);
                        setPoly([]);
                      }}
                    >
                      {M.tool[t]}
                    </button>
                  ))}
                </div>
              )}
              <label className="rg-toggle small">
                <input
                  type="checkbox"
                  checked={modelView}
                  disabled={!ready}
                  onChange={(e) => {
                    setLoaded(null);
                    setModelView(e.target.checked);
                  }}
                />
                {M.modelView}
              </label>
            </div>
            {edit && ready && (
              <p className="small muted rg-help">
                {modelView
                  ? M.previewHelp
                  : tool === 'select'
                    ? M.toolHelp.select
                    : isPolygonTool(tool)
                      ? M.toolHelp.polygon
                      : M.toolHelp.rect}
              </p>
            )}
            {query.error ? (
              <div className="stack">
                <ErrorBlock
                  message={storageWarning(query.error) ?? M.photosFailed}
                  onRetry={() => void query.refetch()}
                />
                {cur > 0 && <div>{resetPhotos}</div>}
              </div>
            ) : query.isPending || pending ? (
              <div className="rg-photo-wait">
                <LoadingBlock />
              </div>
            ) : !photo || !renditions ? (
              <Card pad className="notice">
                {total ? (
                  <>
                    <p>{limited.photos.changed}</p>
                    {resetPhotos}
                  </>
                ) : (
                  <p>{M.noPhotos}</p>
                )}
              </Card>
            ) : photo.inputIssue ? (
              <div className="rg-photo-wait" role="status">
                <WarningBox
                  tone="warn"
                  title={`${photoWork.format.thumbnail} · ${photo.file}`}
                  body={photoWork.format.reason[photo.inputIssue]}
                >
                  <Link className="btn sm" to={`/p/${projectId}/data`}>
                    {limited.photos.title}
                  </Link>
                </WarningBox>
              </div>
            ) : image.failed ? (
              <div className="rg-photo-wait">{image.notice}</div>
            ) : (
              <ZoomStage
                image={size}
                src={renditions.base}
                baseLongSide={renditions.baseLongSide}
                detailSrc={renditions.detail}
                alt={photo.file}
                name={photo.file}
                mode="editor"
                {...image.stage}
                adjustScope="region-setup"
                className="rg-zs"
                fill
                onGestureStart={clearGesture}
              >
                <div
                  className={`rg-stage${canDraw && tool !== 'select' ? ' drawing' : ''}`}
                  role="group"
                  aria-label={M.stageAria(photo.file)}
                  data-testid="region-stage"
                  onPointerDown={onPointerDown}
                  onPointerMove={onPointerMove}
                  onPointerUp={onPointerUp}
                  onPointerCancel={clearGesture}
                  onLostPointerCapture={clearGesture}
                >
                  {preview && (
                    <div className="rg-preview-cover">
                      <img
                        key={`${preview}:${attempt}`}
                        className="rg-preview"
                        src={preview}
                        alt=""
                        hidden={displayed?.ok === false}
                        onLoad={() => setLoaded({ url: preview, ok: true })}
                        onError={() => setLoaded({ url: preview, ok: false })}
                      />
                    </div>
                  )}
                  <svg className="rg-svg" viewBox="0 0 1 1" preserveAspectRatio="none" aria-hidden>
                    <defs>
                      <mask
                        id={outsideId}
                        maskUnits="userSpaceOnUse"
                        x="0"
                        y="0"
                        width="1"
                        height="1"
                      >
                        {outside}
                      </mask>
                      <mask id={maskId} maskUnits="userSpaceOnUse" x="0" y="0" width="1" height="1">
                        {draft.include.length > 0 && draft.outside === 'mask' && outside}
                        {excludes
                          .filter((e) => e.handling === 'mask')
                          .map((e, i) => (
                            <polygon key={`m${i}`} points={svgPoints(e)} fill="white" />
                          ))}
                        {excludes
                          .filter((e) => e.handling === 'review')
                          .map((e, i) => (
                            <polygon key={`r${i}`} points={svgPoints(e)} fill="black" />
                          ))}
                      </mask>
                    </defs>
                    {modelView ? (
                      !preview && (
                        <rect
                          className="rg-fill"
                          x="0"
                          y="0"
                          width="1"
                          height="1"
                          mask={`url(#${maskId})`}
                        />
                      )
                    ) : (
                      <>
                        {draft.include.length > 0 && (
                          <rect
                            className={`rg-outside ${draft.outside}`}
                            width="1"
                            height="1"
                            mask={`url(#${outsideId})`}
                          />
                        )}
                        {includes.map((s, i) => (
                          <polygon
                            key={`i${i}`}
                            data-shape={`include:${i}`}
                            className={`rg-shape include${sel?.list === 'include' && sel.index === i ? ' sel' : ''}`}
                            points={svgPoints(s)}
                            vectorEffect="non-scaling-stroke"
                          />
                        ))}
                        {excludes.map((s, i) => (
                          <polygon
                            key={`e${i}`}
                            data-shape={`exclude:${i}`}
                            className={`rg-shape ${s.handling}${sel?.list === 'exclude' && sel.index === i ? ' sel' : ''}`}
                            points={svgPoints(s)}
                            vectorEffect="non-scaling-stroke"
                          />
                        ))}
                        {live && gesture.current?.kind === 'draw' && (
                          <polygon
                            className={`rg-shape draft ${gesture.current.list === 'include' ? 'include' : 'review'}`}
                            points={svgPoints(live)}
                            vectorEffect="non-scaling-stroke"
                          />
                        )}
                        {poly.length > 0 && (
                          <polyline
                            className={`rg-shape draft open ${listOf(tool) === 'include' ? 'include' : 'review'}`}
                            points={[...poly, ...(hover ? [hover] : [])]
                              .map((p) => p.join(','))
                              .join(' ')}
                            vectorEffect="non-scaling-stroke"
                          />
                        )}
                      </>
                    )}
                  </svg>
                  {!modelView &&
                    edit &&
                    selected &&
                    vertices(selected).map(([x, y], i) => (
                      <span
                        key={i}
                        className="rg-handle"
                        data-vertex={i}
                        style={{ left: `${x * 100}%`, top: `${y * 100}%` }}
                      />
                    ))}
                  {!modelView &&
                    poly.map(([x, y], i) => (
                      <span
                        key={i}
                        className={`rg-handle point${i === 0 ? ' first' : ''}`}
                        style={{ left: `${x * 100}%`, top: `${y * 100}%` }}
                      />
                    ))}
                </div>
              </ZoomStage>
            )}
            {total > 1 && (photo || pending) && (
              <div className="rg-nav">
                <Button size="sm" disabled={pending || cur <= 0} onClick={() => go(cur - 1)}>
                  {M.prevPhoto}
                </Button>
                <span className="small muted" role="status">
                  {M.photoPosition(cur + 1, total)}
                </span>
                <Button
                  size="sm"
                  disabled={pending || cur >= total - 1}
                  onClick={() => go(cur + 1)}
                >
                  {M.nextPhoto}
                </Button>
                {total > 24 && <PhotoJump key={cur} total={total} pending={pending} onOpen={go} />}
              </div>
            )}
          </div>
          {photo && !photo.inputIssue && !image.failed && !ready && image.notice}
          {ready &&
            modelView &&
            (preview && displayed?.ok === false ? (
              <div className="row small" role="alert">
                <span>{M.previewFailed}</span>
                <Button
                  size="sm"
                  onClick={() => {
                    setLoaded(null);
                    refetch();
                    setAttempt((n) => n + 1);
                  }}
                >
                  {M.previewRetry}
                </Button>
              </div>
            ) : (
              <p className="small muted" role="status">
                {!preview ? M.modelViewNote : displayed?.ok ? M.modelViewServer : M.previewLoading}
              </p>
            ))}
          <p className="small muted">
            {total > 1 && M.photoHint} {edit && M.pan}
          </p>
        </div>

        <div className="rg-side">
          <div className="rg-options" ref={options}>
            <p className="small muted">{M.lead}</p>
            <ModelStatus
              sorting={sorting}
              projectId={projectId}
              state={state}
              refetch={refetch}
              editing={hasDraft || save.isPending || stale}
            />
            {!edit && (
              <p className="small muted" role="note">
                {M.readOnly}
              </p>
            )}
            {classification && (
              <p className="small muted">{sorting ? M.sortingNote : M.classificationNote}</p>
            )}
            <Card pad className="stack">
              <h2 className="h3">{M.includeTitle}</h2>
              {draft.include.length === 0 ? (
                <p className="small muted">
                  {draft.exclude.length === 0
                    ? M.includeNone
                    : draft.exclude.some((e) => e.handling === 'mask')
                      ? M.includeExceptMasked
                      : M.includeWithExclusions}
                </p>
              ) : (
                <ul className="rg-list">
                  {draft.include.map((s, i) => {
                    const label = M.includeItem(i + 1, s.kind);
                    return (
                      <li
                        key={i}
                        className={sel?.list === 'include' && sel.index === i ? 'sel' : undefined}
                      >
                        <button
                          type="button"
                          className="link"
                          onClick={() => setSel({ list: 'include', index: i })}
                          aria-label={M.select(label)}
                        >
                          {label}
                        </button>
                        {edit && (
                          <Button
                            size="sm"
                            variant="ghost"
                            aria-label={M.removeAria(label)}
                            disabled={!canDraw}
                            onClick={() => remove('include', i)}
                          >
                            {M.remove}
                          </Button>
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}
              {draft.include.length > 0 && (
                <fieldset className="rg-handling" disabled={!canDraw}>
                  <legend className="flabel">{M.outsideTitle}</legend>
                  <HandlingChoice
                    classification={!!classification}
                    sorting={sorting}
                    value={draft.outside}
                    onChange={(outside) => update({ ...draft, outside })}
                  />
                  {draft.outside === 'mask' && (
                    <ReasonField
                      value={draft.outsideReason}
                      invalid={showProblems && issues.includes('outsideReason')}
                      onChange={(outsideReason) => update({ ...draft, outsideReason })}
                    />
                  )}
                </fieldset>
              )}
            </Card>

            <Card pad className="stack">
              <h2 className="h3">{M.excludeTitle}</h2>
              {draft.exclude.length === 0 ? (
                <p className="small muted">{M.excludeNone}</p>
              ) : (
                <ul className="rg-list">
                  {draft.exclude.map((e, i) => {
                    const label = e.name.trim() || M.excludeItem(i + 1);
                    return (
                      <li
                        key={i}
                        className={`rg-ex${sel?.list === 'exclude' && sel.index === i ? ' sel' : ''}`}
                      >
                        <div className="rg-ex-head">
                          <button
                            type="button"
                            className="link"
                            onClick={() => setSel({ list: 'exclude', index: i })}
                            aria-label={M.select(label)}
                          >
                            {label}
                          </button>
                          {edit && (
                            <Button
                              size="sm"
                              variant="ghost"
                              aria-label={M.removeAria(label)}
                              disabled={!canDraw}
                              onClick={() => remove('exclude', i)}
                            >
                              {M.remove}
                            </Button>
                          )}
                        </div>
                        <fieldset className="rg-handling" disabled={!canDraw}>
                          <label className="field">
                            <span className="flabel">{M.excludeName}</span>
                            <input
                              className="input"
                              value={e.name}
                              maxLength={40}
                              placeholder={M.excludeNamePlaceholder}
                              onChange={(ev) => patchExclusion(i, { name: ev.target.value })}
                            />
                          </label>
                          <HandlingChoice
                            classification={!!classification}
                            sorting={sorting}
                            value={e.handling}
                            onChange={(handling) => patchExclusion(i, { handling })}
                          />
                          {e.handling === 'mask' && (
                            <ReasonField
                              value={e.reason}
                              invalid={showProblems && issues.includes(`reason:${i}`)}
                              onChange={(reason) => patchExclusion(i, { reason })}
                            />
                          )}
                        </fieldset>
                      </li>
                    );
                  })}
                </ul>
              )}
            </Card>
          </div>
          {edit && (
            <Card pad className="stack rg-save" data-keep-clear="">
              {dirty && !stale && (
                <p className="small" role="status">
                  <b>{M.dirty}</b>{' '}
                  {sorting
                    ? M.saveEffectSorting
                    : maskedCount(draft) && automaticPass
                      ? M.saveEffectHidden
                      : M.saveEffect}
                </p>
              )}
              <label className="field">
                <span className="flabel">{M.note}</span>
                <input
                  className="input"
                  value={note}
                  maxLength={200}
                  placeholder={M.notePlaceholder}
                  onChange={(e) => setNote(e.target.value)}
                />
              </label>
              {stale ? (
                <FormError>{M.stale(state.region.revision)}</FormError>
              ) : (
                error && <FormError>{error}</FormError>
              )}
              <div className="row acts">
                <Button
                  disabled={!guard || save.isPending}
                  onClick={() => {
                    setBase(state.region);
                    setDraft(draftOf(state.region));
                    setNote('');
                    setConflicts([]);
                    setLoaded(null);
                    setSel(null);
                    setPoly([]);
                    setError(null);
                    setShowProblems(false);
                  }}
                >
                  {stale ? M.discardAndReload : M.discard}
                </Button>
                <Button
                  variant="primary"
                  disabled={!ready || !dirty || stale || save.isPending}
                  onClick={onSave}
                >
                  {save.isPending ? M.saving : M.save}
                </Button>
              </div>
            </Card>
          )}
        </div>
      </div>

      <History state={state} />

      {blocker.state === 'blocked' && (
        <ConfirmDialog
          open
          title={M.leaveTitle}
          body={M.leaveBody}
          keepLabel={S.keepEditing}
          confirmLabel={S.discardAndLeave}
          onOpenChange={(open) => {
            if (!open && !leaving.current) blocker.reset();
          }}
          onConfirm={() => {
            leaving.current = true;
            blocker.proceed();
          }}
        />
      )}
      <ConfirmDialog
        open={confirm}
        onOpenChange={setConfirm}
        title={M.confirmMaskTitle}
        body={(sorting
          ? M.confirmMaskSorting
          : automaticPass
            ? M.confirmMaskBody
            : M.confirmMasked)(maskedCount(draft))}
        keepLabel={M.confirmMaskKeep}
        confirmLabel={M.confirmMaskOk}
        onConfirm={doSave}
      />
    </>
  );
}

export function HandlingChoice({
  value,
  onChange,
  classification,
  sorting,
}: {
  value: Handling;
  onChange: (v: Handling) => void;
  classification: boolean;
  sorting: boolean;
}) {
  const description = (handling: Handling) =>
    classification && handling === 'review' ? M.classifyHelp : M.handlingHelp[handling];
  const { automaticPass } = useRelease();
  const name = useId();
  const help = useId();
  // 두 선택을 한 줄에 두고, 고른 쪽의 설명만 아래에 보인다 (제외 영역이 여럿이어도 옆 칸이 길어지지 않게).
  return (
    <div className="rg-choice">
      <div
        className="rg-choice-row"
        role="radiogroup"
        aria-label={M.handlingLabel}
        aria-describedby={help}
      >
        {(['review', 'mask'] as const).map((h) => (
          <label key={h} className="rg-radio" title={description(h)}>
            <input type="radio" name={name} checked={value === h} onChange={() => onChange(h)} />
            <span>{classification && h === 'review' ? M.classifyReview : M.handling[h]}</span>
          </label>
        ))}
      </div>
      <p id={help} className="small muted rg-choice-help">
        {description(value)}
      </p>
      {value === 'mask' && !sorting && automaticPass && (
        <p className="small" role="status">
          <b className="warn-text">{M.hiddenNoPassTitle}</b> {M.hiddenNoPass}
        </p>
      )}
    </div>
  );
}

function ReasonField({
  value,
  invalid,
  onChange,
}: {
  value: string;
  invalid: boolean;
  onChange: (v: string) => void;
}) {
  const field = useRef<HTMLLabelElement>(null);
  useLayoutEffect(() => {
    const node = field.current;
    const panel = node?.closest('.rg-options');
    if (!node || !panel || panel.scrollHeight <= panel.clientHeight) return;
    const below = node.getBoundingClientRect().bottom - panel.getBoundingClientRect().bottom;
    if (below > 0) panel.scrollTop += below + 8;
  }, []);
  return (
    <label className="field" ref={field}>
      <span className="flabel">{M.reason}</span>
      <input
        className="input"
        value={value}
        maxLength={200}
        required
        aria-invalid={invalid || undefined}
        placeholder={M.reasonPlaceholder}
        onChange={(e) => onChange(e.target.value)}
      />
    </label>
  );
}

function Legend({ classification }: { classification: boolean }) {
  return (
    <ul className="rg-legend small" aria-label={M.legendTitle}>
      <li>
        <span className="rg-swatch include" aria-hidden />
        {M.legend.include}
      </li>
      <li>
        <span className="rg-swatch review" aria-hidden />
        {classification ? M.legend.together : M.legend.review}
      </li>
      <li>
        <span className="rg-swatch mask" aria-hidden />
        {M.legend.mask}
      </li>
    </ul>
  );
}

function ModelStatus({
  projectId,
  sorting,
  state,
  refetch,
  editing,
}: {
  editing: boolean;
  sorting: boolean;
  projectId: string;
  state: InspectionRegionState;
  refetch: () => void;
}) {
  const model = state.activeModel ?? null;
  const revision = state.region.revision;
  const reevaluate = useReevaluate(projectId, model?.modelId ?? null, revision);
  const toast = useToast();
  const hidden = state.region.masked && !sorting;
  const { automaticPass } = useRelease();
  if (!model && !hidden)
    return (
      <p className="small muted" role="status">
        {M.status.noModel}
      </p>
    );
  if (editing) {
    return <WarningBox tone="info" title={M.status.editing} body={M.status.saveFirst} />;
  }
  const measured = model?.latestEvaluation;
  const action = model?.canReevaluate && state.canEdit && (
    <Button
      variant={model.evaluated || hidden ? 'default' : 'primary'}
      size="sm"
      disabled={reevaluate.isPending}
      onClick={() =>
        reevaluate.mutate(undefined, {
          onSuccess: () => {
            toast(M.status.reevaluated(revision));
            refetch();
          },
          onError: (err) => {
            if (err instanceof ApiError && err.code === 'region_changed') refetch();
            toast(err.message);
          },
        })
      }
    >
      {reevaluate.isPending ? M.status.reevaluating : M.status.reevaluate}
    </Button>
  );
  if (hidden)
    return (
      <WarningBox
        tone="warn"
        title={automaticPass ? M.status.hiddenTitle : M.status.maskedTitle}
        body={[
          measured && `${M.status.evaluation(measured)}.`,
          automaticPass
            ? M.status.hold.inspection_region_hidden
            : `${M.status.masked} ${release.automaticPass}`,
        ]
          .filter(Boolean)
          .join(' ')}
      >
        {model && measured && (
          <EvaluationMisses
            projectId={projectId}
            modelId={model.modelId}
            evaluationId={measured.evaluationId}
            total={measured.missed}
          />
        )}
        {action}
      </WarningBox>
    );
  if (!model) return null;
  const name = model.modelDisplayName ?? formatShortId(model.modelId);
  if (!sorting && model.evaluated && !model.approvalBlockedBy)
    return (
      <WarningBox
        tone={measured ? 'info' : 'ok'}
        title={M.status.evaluatedTitle}
        body={
          measured
            ? `${M.status.evaluation(measured)}. ${M.status.evaluatedLabels} ${M.status.checkPass}`
            : M.status.evaluated(name, state.region.revision)
        }
      >
        {measured && action}
        {measured && state.canEdit && (
          <Link className="link" to={`/p/${projectId}/operate`}>
            {M.status.operations}
          </Link>
        )}
      </WarningBox>
    );
  const incomplete = model.approvalBlockedBy === 'inspection_region_incomplete';
  return (
    <WarningBox
      tone={
        sorting &&
        model.evaluated &&
        (!model.approvalBlockedBy || model.approvalBlockedBy === 'inspection_region_hidden')
          ? 'info'
          : 'warn'
      }
      title={
        sorting
          ? M.status.sortingTitle
          : incomplete
            ? M.status.incompleteTitle
            : measured
              ? M.status.evaluatedTitle
              : M.status.heldTitle
      }
      body={
        sorting
          ? [
              M.status.sortingScope,
              measured
                ? M.status.sortingAssessment(measured)
                : model.evaluated
                  ? M.status.evaluated(name, revision)
                  : M.status.sortingMissing,
              !model.evaluated && !model.canReevaluate && M.status.heldNoTest,
            ]
              .filter(Boolean)
              .join(' ')
          : model.approvalBlockedBy === 'inspection_region_normal_changed'
            ? M.status.hold[model.approvalBlockedBy]
            : incomplete
              ? [
                  measured && M.status.evaluation(measured),
                  M.status.incomplete(model.canReevaluate, measured),
                ]
                  .filter(Boolean)
                  .join('. ')
              : measured && model.approvalBlockedBy
                ? `${M.status.evaluation(measured)}. ${M.status.hold[model.approvalBlockedBy]}`
                : model.canReevaluate
                  ? M.status.held(name)
                  : `${M.status.held(name)} ${M.status.heldNoTest}`
      }
    >
      {!sorting && measured && (
        <EvaluationMisses
          projectId={projectId}
          modelId={model.modelId}
          evaluationId={measured.evaluationId}
          total={measured.missed}
        />
      )}
      {!sorting && incomplete && state.canEdit && M.status.checkDefects(measured) && (
        <Link className="btn" to={`/p/${projectId}/data`}>
          {M.status.labels}
        </Link>
      )}
      {action}
    </WarningBox>
  );
}

function History({ state }: { state: InspectionRegionState }) {
  const person = usePersonName();
  return (
    <Card pad className="stack">
      <h2 className="h3">{M.historyTitle}</h2>
      {state.history.length === 0 ? (
        <p className="small muted">{M.historyNone}</p>
      ) : (
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                {M.historyCols.map((c) => (
                  <th key={c} scope="col">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {state.history.map((h) => (
                <tr key={h.revision}>
                  <th scope="row" className="num">
                    {h.revision}
                    {h.revision === state.region.revision && (
                      <span className="small muted"> · {M.current}</span>
                    )}
                  </th>
                  <td>{M.when(h.at)}</td>
                  <td>{person(h.actor)}</td>
                  <td>{M.historyContent(h.include, h.exclude, h.masked, h.whole)}</td>
                  <td>
                    {h.activeModelName ??
                      (h.activeModelId ? formatShortId(h.activeModelId) : M.none)}
                  </td>
                  <td>{h.note ?? M.none}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
