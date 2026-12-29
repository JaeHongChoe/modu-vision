import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import {
  ApiError,
  readingKeys,
  useCapabilities,
  useMarkStep,
  useProposals,
  useReaderCatalogue,
  useReadingPhotos,
  type Project,
} from '../../api';
import { Button } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { Card } from '../../components/Card';
import { Fold } from '../../components/Fold';
import { WarningBox } from '../../components/Warning';
import { DropZone } from '../../components/DropZone';
import { pickFiles } from '../../components/files';
import { PageHeading } from '../../components/PageHeading';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { common, data as D } from '../../messages';
import { reading as M } from '../../messages.reading';
import { answersFor, sortReadingOrder, type RegionDraft } from '../../domain/reading';
import { usePageTitle } from '../../usePageTitle';
import { UploadPanel } from '../data/UploadPanel';
import { useUpload } from '../data/useUpload';
import { RegionCanvas } from './RegionCanvas';
import { RuleEditor } from './RuleEditor';
import { useDraft } from './useDraft';
import { emptyHistory, record, redo, undo, type History } from '../../domain/editHistory';
import { saveState as S } from '../../messages.editor';
import { readingDraftSync as RS } from '../../messages.editorFrame';
import type { DraftSync } from './useDraft';
import { KeyHelp, regionKeyRows } from '../data/KeyHelp';
import { clockText } from '../data/useBoxEdits';
import { isTyping } from '../data/DetectionEditor';
import { CollapseButton, SideRail, UndoRedo } from '../data/EditorFrame';
import { useFitHeight } from '../data/useFitHeight';
import { readingWidths, useEditorPanels } from '../data/useEditorPanels';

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
  const [draft, update, draftSync] = useDraft(project.id);
  const [selected, setSelected] = useState<string | null>(null);
  const proposals = useProposals(project.id);
  // 문자 읽기 모델이 없는 서버: 영역·규칙 편집은 되지만 학습 화면에서 리더를 만들 수 없다. 미리 알린다.
  const catalogue = useReaderCatalogue(project.id);
  const engineMissing = catalogue.data
    ? !catalogue.data.models.some((m) => m.engineAvailable)
    : false;
  const [adoptions, setAdoptions] = useState<Record<number, string>>({});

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
  // 지정한 참조 사진이 없으면 첫 사진을 참조 사진으로 삼는다. 서버 초안을 불러온 뒤에만 정한다
  // (먼저 정하면 이 변경이 서버의 영역 초안을 빈 초안으로 덮는다).
  const draftLoading = draftSync.sync.state === 'loading';
  useEffect(() => {
    if (!draftLoading && !draft.referencePhotoId && list[0])
      update({ referencePhotoId: list[0].id });
  }, [list, draft.referencePhotoId, update, draftLoading]);

  const pick = () => {
    if (uploader.busy) return;
    if (!caps.readFiles) return uploader.start(undefined);
    void pickFiles({ directory: true }).then((files) => {
      if (files.length) uploader.start(files);
    });
  };

  const sorted = useMemo(() => sortReadingOrder(draft.regions), [draft.regions]);
  // 영역의 되돌리기 이력 (박스 편집기와 같은 규칙: 최대 50단계, 같은 영역의 연속 이동은 한 단계)
  const snapshot = answersFor(draft, sorted);
  const history = useRef<History<typeof snapshot>>(emptyHistory());
  const [, setHistoryTick] = useState(0);
  const setRegions = (regions: RegionDraft[], group?: string) => {
    history.current = record(history.current, snapshot, group);
    setHistoryTick((n) => n + 1);
    update(answersFor(draft, sortReadingOrder(regions)));
  };
  const stepHistory = (dir: 'undo' | 'redo') => {
    const res = (dir === 'undo' ? undo : redo)(history.current, snapshot);
    if (!res) return;
    history.current = res.history;
    setHistoryTick((n) => n + 1);
    update(res.value);
    if (selected && !res.value.regions.some((r) => r.id === selected)) setSelected(null);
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
  // 규칙 고치기도 되돌리기 한 단계다 (같은 영역의 연속 입력은 한 단계로 묶는다)
  const changeRule = (id: string, rule: RegionDraft['rule']) =>
    setRegions(
      draft.regions.map((r) => (r.id === id ? { ...r, rule } : r)),
      `rule:${id}`,
    );
  // 사진 칸(참조 사진)은 남은 화면 높이에 맞춘다. 아래 `다음` 막대 자리는 남긴다.
  const fit = useRef<HTMLDivElement>(null);
  useFitHeight(fit, { reserve: 72, min: 300 });
  // 좁은 화면(도우미 창을 연 1366 등)에서는 오른쪽 칸을 띠로 접어 참조 사진을 넓힌다
  const panels = useEditorPanels(fit, { widths: readingWidths, key: 'mv-reading-panels' });

  const { reset } = proposals;
  useEffect(() => {
    reset();
    setAdoptions({});
  }, [reference?.id, reset]);
  const found = reference && proposals.data?.photoId === reference.id ? proposals.data : undefined;
  const adopted = (i: number) => draft.regions.some((r) => r.id === adoptions[i]);
  const ask = () => {
    if (!reference) return;
    setAdoptions({});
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
      {engineMissing && (
        <div role="note">
          <WarningBox tone="info" title={M.data.engineTitle} body={M.data.engineMissing} />
        </div>
      )}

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
        // 편집기 배치: 왼쪽은 참조 사진(남은 높이에 맞춤), 오른쪽은 사진·영역·규칙 (스크롤)
        <div
          className="reading-editor"
          ref={fit}
          data-side={panels.side}
          // 서버 초안을 불러오는 동안은 고칠 수 없다 (불러온 초안이 이 브라우저의 사본을 대신한다)
          aria-busy={draftLoading}
        >
          <div className="reading-main">
            <div className="reading-bar">
              <UndoRedo
                undo={() => stepHistory('undo')}
                redo={() => stepHistory('redo')}
                canUndo={history.current.past.length > 0}
                canRedo={history.current.future.length > 0}
                undoSteps={history.current.past.length}
                redoSteps={history.current.future.length}
              />
              <Button size="sm" disabled={!reference || proposals.isPending} onClick={ask}>
                {proposals.isPending ? M.data.proposalsLoading : M.data.proposalsAsk}
              </Button>
              <DraftSaveLine {...draftSync} />
            </div>
            {reference ? (
              <div
                className="region-fit"
                style={{ ['--region-ratio' as string]: String(reference.width / reference.height) }}
              >
                <RegionCanvas
                  key={reference.id}
                  src={reference.originalUrl}
                  width={reference.width}
                  height={reference.height}
                  regions={draft.regions}
                  selected={selected}
                  proposals={(found?.proposals ?? []).map((p, i) => ({
                    id: `p${i}`,
                    box: p.box,
                    label: p.text,
                  }))}
                  onSelect={setSelected}
                  onChange={setRegions}
                />
              </div>
            ) : (
              <p className="muted">{M.data.needReference}</p>
            )}
          </div>

          {panels.side === 'closed' ? (
            <>
              <SideRail classes={[]} active="" onPick={() => {}} onExpand={panels.toggleSide} />
              <KeyHelp hidden screen="region" rows={regionKeyRows} />
            </>
          ) : (
            <div className="reading-side">
              {panels.collapsible && (
                <div className="reading-side-head">
                  <CollapseButton which="side" onClick={panels.toggleSide} />
                </div>
              )}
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
                {reference && (
                  <>
                    <p className="small">
                      {M.data.reference} · <span className="mono">{reference.name}</span>
                    </p>
                    <p className="small muted">
                      {M.data.referenceNote} {M.data.sizeNote(reference.width, reference.height)}
                    </p>
                    <p className="small">{M.data.drawHint}</p>
                    <Fold summary={M.data.drawKeysTitle}>
                      <p className="small">{M.data.drawKeys}</p>
                    </Fold>
                    <KeyHelp screen="region" rows={regionKeyRows} />
                  </>
                )}
              </Card>

              {(found || proposals.isError) && (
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
                  {found?.processingError && (
                    <FormError>{found.processingError}</FormError>
                  )}
                  {found && found.proposals.length === 0 && (
                    <p className="muted">{M.data.proposalsNone}</p>
                  )}
                  <ul className="stack">
                    {found?.proposals.map((p, i) => (
                      <li key={i} className="row between">
                        <span>
                          <span className="mono">{p.text || '∅'}</span>{' '}
                          <span className="small muted">{M.data.coords(p.box)}</span>
                        </span>
                        <Button
                          size="sm"
                          disabled={adopted(i)}
                          onClick={() => {
                            const id = `r${Date.now().toString(36)}${i}`;
                            setAdoptions((a) => ({ ...a, [i]: id }));
                            setRegions([...draft.regions, { id, box: p.box, rule: {} }]);
                            setSelected(id);
                          }}
                        >
                          {adopted(i) ? M.data.proposalAdopted : M.data.proposalAdopt}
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
            </div>
          )}
        </div>
      )}

      {/* 분류와 같은 자리(화면 아래)에 다음 단계를 붙인다. 그리는 영역은 이 막대보다 위에서 끝난다. */}
      <div className="footbar sticky">
        <span className="why" role="status">
          {why}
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

/** 영역 초안의 저장 상태: 서버에 저장됨(다른 PC에서도 보임), 저장 중, 실패(다시 저장), 다른 곳의 변경을 불러옴 */
function DraftSaveLine({ sync, retry }: { sync: DraftSync; retry: () => void }) {
  const time = (at: number | null) => (at ? clockText(new Date(at)) : '');
  return (
    <p
      className={`save-line small${sync.state === 'failed' || sync.state === 'conflict' ? '' : ' muted'}`}
      role="status"
    >
      {sync.state === 'loading' && null}
      {sync.state === 'saving' && RS.saving}
      {sync.state === 'saved' &&
        (sync.moved
          ? RS.moved
          : `${sync.at ? RS.saved(time(sync.at)) : ''} ${RS.savedNote}`.trim())}
      {sync.state === 'local' &&
        (sync.at ? `${S.browserOnly(time(sync.at))} ${S.browserOnlyNote}` : M.data.draftNote)}
      {sync.state === 'conflict' && RS.conflict}
      {sync.state === 'failed' && (
        <>
          {RS.failed}{' '}
          <Button size="sm" onClick={retry}>
            {RS.retry}
          </Button>
        </>
      )}
    </p>
  );
}
