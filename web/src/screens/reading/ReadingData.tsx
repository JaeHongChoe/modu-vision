import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import {
  ApiError,
  readingKeys,
  useCapabilities,
  useMarkStep,
  useProposals,
  useReadingPhotos,
  type Project,
} from '../../api';
import { Button } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { Card } from '../../components/Card';
import { Fold } from '../../components/Fold';
import { DropZone } from '../../components/DropZone';
import { pickFiles } from '../../components/files';
import { PageHeading } from '../../components/PageHeading';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { common, data as D } from '../../messages';
import { reading as M } from '../../messages.reading';
import { sortReadingOrder, type RegionDraft } from '../../domain/reading';
import { usePageTitle } from '../../usePageTitle';
import { UploadPanel } from '../data/UploadPanel';
import { useUpload } from '../data/useUpload';
import { RegionCanvas } from './RegionCanvas';
import { RuleEditor } from './RuleEditor';
import { useDraft } from './useDraft';
import { emptyHistory, record, redo, undo, type History } from '../../domain/editHistory';
import { saveState as S } from '../../messages.editor';
import { KeyHelp, regionKeyRows } from '../data/KeyHelp';
import { clockText } from '../data/useBoxEdits';
import { isTyping } from '../data/DetectionEditor';

/** 2. 사진과 이름표 (문자 읽기): 사진을 올리고 참조 사진 위에 읽을 영역과 규칙을 정한다. */
export function ReadingData({ project }: { project: Project }) {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const caps = useCapabilities();
  usePageTitle(M.data.title, project.name);
  const photos = useReadingPhotos(project.id);
  const uploader = useUpload(project.id);
  const markStep = useMarkStep(project.id);
  const marked = useRef(false);
  const [draft, update] = useDraft(project.id);
  const [selected, setSelected] = useState<string | null>(null);
  const proposals = useProposals(project.id);
  const [adopted, setAdopted] = useState<Set<string>>(new Set());

  useEffect(() => {
    if (!marked.current) {
      marked.current = true;
      if (!project.reached.includes('data')) markStep.mutate('data');
    }
  }, [project.reached, markStep]);

  const { state } = uploader;
  useEffect(() => {
    if (state.phase === 'finished')
      void qc.invalidateQueries({ queryKey: readingKeys.photos(project.id) });
  }, [state, qc, project.id]);

  const list = useMemo(() => photos.data ?? [], [photos.data]);
  const reference = list.find((p) => p.id === draft.referencePhotoId) ?? null;
  // 지정한 참조 사진이 없으면 첫 사진을 참조 사진으로 삼는다.
  useEffect(() => {
    if (!draft.referencePhotoId && list[0]) update({ referencePhotoId: list[0].id });
  }, [list, draft.referencePhotoId, update]);

  const pick = () => {
    if (uploader.busy) return;
    if (!caps.readFiles) return uploader.start(undefined);
    void pickFiles({ directory: true }).then((files) => {
      if (files.length) uploader.start(files);
    });
  };

  const sorted = useMemo(() => sortReadingOrder(draft.regions), [draft.regions]);
  // 영역의 되돌리기 이력 (박스 편집기와 같은 규칙: 최대 50단계, 같은 영역의 연속 이동은 한 단계)
  const history = useRef<History<RegionDraft[]>>(emptyHistory());
  const [savedAt, setSavedAt] = useState<Date | null>(null);
  const [, setHistoryTick] = useState(0);
  const setRegions = (regions: RegionDraft[], group?: string) => {
    history.current = record(history.current, draft.regions, group);
    setHistoryTick((n) => n + 1);
    update({ regions: sortReadingOrder(regions) });
    setSavedAt(new Date());
  };
  const stepHistory = (dir: 'undo' | 'redo') => {
    const res = (dir === 'undo' ? undo : redo)(history.current, draft.regions);
    if (!res) return;
    history.current = res.history;
    setHistoryTick((n) => n + 1);
    update({ regions: res.value });
    setSavedAt(new Date());
    if (selected && !res.value.some((r) => r.id === selected)) setSelected(null);
  };
  const stepRef = useRef(stepHistory);
  stepRef.current = stepHistory;
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || isTyping(e.target) || e.altKey) return;
      if (!(e.ctrlKey || e.metaKey)) return;
      const key = e.key.toLowerCase();
      if (key !== 'z' && key !== 'y') return;
      e.preventDefault();
      stepRef.current(key === 'y' || e.shiftKey ? 'redo' : 'undo');
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);
  const changeRule = (id: string, rule: RegionDraft['rule']) =>
    update((d) => ({ ...d, regions: d.regions.map((r) => (r.id === id ? { ...r, rule } : r)) }));

  const ask = () => {
    if (!reference) return;
    setAdopted(new Set());
    proposals.mutate({
      photoId: reference.id,
      detector: draft.detector,
      recognizer: draft.recognizer,
    });
  };

  if (photos.isError)
    return <ErrorBlock message={M.data.loadFailed} onRetry={() => void photos.refetch()} />;
  if (photos.isPending) return <LoadingBlock text={common.loading} />;

  const ready = Boolean(reference) && draft.regions.length > 0;
  const why = !reference
    ? M.data.needReference
    : draft.regions.length === 0
      ? M.data.needRegion
      : M.data.ready(draft.regions.length);

  return (
    <section className="screen reading-data">
      <div>
        <p className="eyebrow">{project.name}</p>
        <PageHeading>{M.data.title}</PageHeading>
        <p className="lead">{M.data.lead}</p>
      </div>

      <UploadPanel uploader={uploader} />
      {state.phase === 'error' && <FormError>{M.data.uploadFailed}</FormError>}

      {list.length === 0 ? (
        <DropZone id="dropzone" onFiles={(f) => uploader.start(f)}>
          <div className="stack">
            <b>{D.pickFolder}</b>
            <span className="small muted">{M.data.empty}</span>
          </div>
          <div className="row">
            <Button size="sm" onClick={pick}>
              {D.pickFolder}
            </Button>
          </div>
        </DropZone>
      ) : (
        <>
          <Card pad className="stack">
            <div className="row between">
              <h2 className="h3">{M.data.photosHeading(list.length)}</h2>
              <Button size="sm" onClick={pick} disabled={uploader.busy}>
                {D.pickFolder}
              </Button>
            </div>
            <div className="photo-strip">
              {list.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  aria-pressed={p.id === draft.referencePhotoId}
                  aria-label={
                    p.id === draft.referencePhotoId
                      ? `${p.name} · ${M.data.isReference}`
                      : `${p.name} · ${M.data.pickReference}`
                  }
                  onClick={() => update({ referencePhotoId: p.id })}
                >
                  <img src={p.thumbnailUrl} alt="" loading="lazy" />
                  <span>{p.id === draft.referencePhotoId ? `✓ ${p.name}` : p.name}</span>
                </button>
              ))}
            </div>
          </Card>

          {reference && (
            <Card pad className="stack">
              <h2 className="h3">
                {M.data.reference} · <span className="mono">{reference.name}</span>
              </h2>
              <p className="small muted">
                {M.data.referenceNote} {M.data.sizeNote(reference.width, reference.height)}
              </p>
              <p className="small">{M.data.drawHint}</p>
              <Fold summary={M.data.drawKeysTitle}>
                <p className="small">{M.data.drawKeys}</p>
              </Fold>
              <RegionCanvas
                key={reference.id}
                src={reference.originalUrl}
                width={reference.width}
                height={reference.height}
                regions={draft.regions}
                selected={selected}
                proposals={(proposals.data?.proposals ?? []).map((p, i) => ({
                  id: `p${i}`,
                  box: p.box,
                  label: p.text,
                }))}
                onSelect={setSelected}
                onChange={setRegions}
              />
              <div className="row">
                <Button size="sm" disabled={proposals.isPending} onClick={ask}>
                  {proposals.isPending ? M.data.proposalsLoading : M.data.proposalsAsk}
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={history.current.past.length === 0}
                  onClick={() => stepHistory('undo')}
                  title="Ctrl+Z"
                >
                  {S.undo}
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={history.current.future.length === 0}
                  onClick={() => stepHistory('redo')}
                  title="Ctrl+Shift+Z"
                >
                  {S.redo}
                </Button>
              </div>
              <p className="save-line small muted" role="status">
                {savedAt ? S.browserOnly(clockText(savedAt)) : M.data.draftNote}{' '}
                {savedAt && S.browserOnlyNote}
              </p>
              <KeyHelp rows={regionKeyRows} />
            </Card>
          )}

          {(proposals.data || proposals.isError) && (
            <Card pad className="stack" aria-labelledby="proposals-title">
              <h2 id="proposals-title" className="h3">
                {M.data.proposals}
              </h2>
              <p className="small muted">{M.data.proposalsLead}</p>
              {proposals.isError && (
                <FormError>
                  {proposals.error instanceof ApiError
                    ? proposals.error.message
                    : M.data.loadFailed}
                </FormError>
              )}
              {proposals.data?.processingError && (
                <FormError>{proposals.data.processingError}</FormError>
              )}
              {proposals.data && proposals.data.proposals.length === 0 && (
                <p className="muted">{M.data.proposalsNone}</p>
              )}
              <ul className="stack">
                {proposals.data?.proposals.map((p, i) => (
                  <li key={i} className="row between">
                    <span>
                      <span className="mono">{p.text || '∅'}</span>{' '}
                      <span className="small muted">{M.data.coords(p.box)}</span>
                    </span>
                    <Button
                      size="sm"
                      disabled={adopted.has(`p${i}`)}
                      onClick={() => {
                        setAdopted((a) => new Set(a).add(`p${i}`));
                        const id = `r${Date.now().toString(36)}${i}`;
                        setRegions([...draft.regions, { id, box: p.box, rule: {} }]);
                        setSelected(id);
                      }}
                    >
                      {adopted.has(`p${i}`) ? M.data.proposalAdopted : M.data.proposalAdopt}
                    </Button>
                  </li>
                ))}
              </ul>
            </Card>
          )}

          <Card pad className="stack">
            <h2 className="h3">{M.data.regionsTitle}</h2>
            {sorted.length === 0 ? (
              <p className="muted">{M.data.regionsEmpty}</p>
            ) : (
              <>
                <p className="small muted">{M.data.order}</p>
                {sorted.map((r, i) => (
                  <div key={r.id} className={`region-rule${selected === r.id ? ' sel' : ''}`}>
                    <div className="row between">
                      <h3 className="h4">{M.data.regionLabel(i + 1)}</h3>
                      <Button
                        size="sm"
                        variant="danger"
                        aria-label={`${M.data.regionLabel(i + 1)} ${M.data.remove}`}
                        onClick={() => {
                          setRegions(draft.regions.filter((x) => x.id !== r.id));
                          if (selected === r.id) setSelected(null);
                        }}
                      >
                        {M.data.remove}
                      </Button>
                    </div>
                    {r.box && <p className="small muted mono">{M.data.coords(r.box)}</p>}
                    <RuleEditor
                      id={`rule-${r.id}`}
                      rule={r.rule}
                      onChange={(rule) => changeRule(r.id, rule)}
                    />
                  </div>
                ))}
              </>
            )}
          </Card>
        </>
      )}

      <div className="footbar">
        <span className="why" role="status">
          {why} {M.data.draftNote}
        </span>
        <Button
          variant="primary"
          size="big"
          disabled={!ready}
          onClick={() => navigate(`/p/${project.id}/train`)}
        >
          {M.data.next}
        </Button>
      </div>
    </section>
  );
}
