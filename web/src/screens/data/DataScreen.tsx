import { usePhotoRefresh } from './usePhotoRefresh';
import { PhotoEvaluationNote } from '../train/StartChecks';
import { retainedProject } from '../../api/projectFile';
import { useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import type { InputIssues } from '../../api/generated';
import { useApi, useCapabilities, useDataset, useMarkStep, useProject } from '../../api';
import { pickFiles } from '../../components/files';
import { ErrorBlock, PageState, RetryNotice } from '../../components/StateMessage';
import { isUnknownOutcome } from '../../api/unknownOutcome';
import { PageHeading } from '../../components/PageHeading';
import { usePageToast } from '../../components/Toast';
import { isEmptyDataset } from '../../domain/dataset';
import { TASKS, setupTask } from '../../domain/tasks';
import { usePageTitle } from '../../usePageTitle';
import { labelEdit as L } from '../../messages.labeledit';
import { EditorDuplicates, RemainingCopies } from './EditorDuplicates';
import {
  anomaly as A,
  board,
  common,
  data as M,
  segmentation as S,
  upload as U,
} from '../../messages';
import { useNormalLabel } from './useNormalLabel';
import { ClassificationBoard } from './ClassificationBoard';
import { DataSkeleton } from './DataSkeleton';
import { DetectionEditor } from './DetectionEditor';
import { LabelExchange, type LabelFolder } from './LabelExchange';
import { asksNormalLabel, synthesisEntry } from '../../domain/checks';
import { GoodOnlyLead } from './GoodOnlyLead';
import { canExchange, canSynthesize, labelFormatHint } from '../../domain/exchange';
import { Button } from '../../components/Button';
import { Drawer } from '../../components/Dialogs';
import { ThumbSizeControl } from '../../components/ThumbSize';
import { MenuButton, type MenuItem } from '../../components/MenuButton';
import { dataTools as D, exchange as X } from '../../messages.site';
import { SyntheticPanel } from './SyntheticPanel';
import { prelabelTargetCount } from '../../domain/prelabel';
import { PrelabelPanel } from '../prelabel/PrelabelPanel';
import { SegmentationEditor } from './SegmentationEditor';
import { ReadingData } from '../reading/ReadingData';
import { EnhancementData } from '../enhancement/EnhancementData';
import { EmptyDrop, ImportError } from './ImportStates';
import { PhotoOutcomeNotice } from './PhotoOutcomeNotice';
import { UploadPanel } from './UploadPanel';
import { useUpload } from './useUpload';
import { dataTraining } from '../../domain/dataTraining';
import { SampleLine, TrainingEditsLine } from './TrainingEditsLine';
import { organize as O } from '../../messages.organize';
import { InfoCsvPanel } from './InfoCsvPanel';
import { OrganizeBar } from './OrganizeBar';
import { PhotoInfoDrawer } from './PhotoInfoDrawer';
import { SnapshotPanel } from './SnapshotPanel';
import { OrganizeContext, useOrganize, type InfoTarget } from './useOrganize';
import { EMPTY_FILTER, loadedMatches } from '../../domain/organize';
import { photoWork as W } from '../../messages.photowork';
import { ExcludedPanel, usePhotoWork, type PhotoWork } from './PhotoWork';
import { selectedFolder } from '../../domain/uploadPlan';
import { FileRows } from './FileRows';
import {
  anomalyFolderRoles,
  classificationFolderReview,
  labelFolderReview,
  type FolderRoles,
} from '../../domain/importRoles';
import { emptyDetection as ED } from '../../messages.editor';

type Tool = 'duplicates' | 'import' | 'export' | 'synthetic' | 'snapshots' | 'infoCsv' | 'excluded';

/** 2. 사진과 이름표. 문자 읽기는 영역과 규칙을 정하는 화면이 따로 있다. */
export function DataScreen() {
  const { projectId = '' } = useParams();
  const project = useProject(projectId);
  if (project.data?.task === 'reading')
    return <ReadingData key={projectId} project={project.data} />;
  if (project.data?.task === 'enhancement') return <EnhancementData project={project.data} />;
  return <GenericDataScreen key={projectId} />;
}

function FormatNotice({
  issues,
  work,
  busy,
}: {
  issues: InputIssues;
  work: PhotoWork | null;
  busy: boolean;
}) {
  const { total, samples, excludableCount, excludableIds } = issues;
  const location = useLocation();
  const navigate = useNavigate();
  const exclude = () =>
    work?.exclude(excludableIds, issues.revisions ?? {}, () => {
      const state = location.state as { photoId?: string } | null;
      if (state?.photoId && excludableIds.includes(state.photoId))
        void navigate(location, { replace: true, state: { ...state, photoId: undefined } });
    });
  return (
    <section className="warn input-issues" aria-label={W.format.thumbnail}>
      <div>
        <b role="alert">{W.format.title(total)}</b>
        <p>{W.format.guide}</p>
        {excludableCount === 0 || !work?.canExclude ? (
          <p>{W.format.denied}</p>
        ) : (
          excludableCount < total && <p>{W.format.manager(total - excludableCount)}</p>
        )}
        {excludableCount > excludableIds.length && <p>{W.format.batch(excludableIds.length)}</p>}
        <details className="small">
          <summary>{W.format.examples(samples.length, total)}</summary>
          {(['unsupported_depth', 'multiple_frames'] as const).map((reason) => {
            const entries = samples.filter((item) => item.reason === reason);
            return (
              entries.length > 0 && (
                <div key={reason}>
                  <p>{W.format.reason[reason]}</p>
                  <ul>
                    {entries.map((item) => (
                      <li key={item.id}>{item.name}</li>
                    ))}
                  </ul>
                </div>
              )
            );
          })}
        </details>
      </div>
      {work?.canExclude && excludableIds.length > 0 && (
        <Button disabled={busy || work.busy} onClick={exclude}>
          {W.format.exclude(excludableIds.length)}
        </Button>
      )}
    </section>
  );
}

function GenericDataScreen() {
  const { projectId = '' } = useParams();
  const project = useProject(projectId);
  const location = useLocation();
  const navigate = useNavigate();
  const opening = location.state as { photoId?: string; openExcluded?: boolean } | null;
  const requested = opening?.photoId;
  const found = useRef<string | null>(null);
  const dataset = useDataset(projectId, requested);
  const markStep = useMarkStep(projectId);
  const normal = useNormalLabel(projectId, project.data, dataset.data);
  const training = dataTraining(project.data);
  // 양품/불량 프로젝트에 하위 폴더 없는 폴더를 넣으면 폴더 이름이 이름표와 같을 때만 이름표로 쓴다.
  const hasSite = Boolean(useApi().site);
  const uploader = useUpload(projectId, {
    photosOnly: hasSite,
    folderMode:
      project.data?.task === 'anomaly'
        ? 'anomaly'
        : dataset.data?.kind === 'classification'
          ? 'labels'
          : 'flat',
    labelName: (id) =>
      dataset.data?.kind === 'classification'
        ? (dataset.data.labels.find((label) => label.id === id)?.name ?? id)
        : U.good,
    expectedNormalLabel:
      dataset.data?.kind === 'classification' ? (project.data?.normalLabel ?? '') : undefined,
    loneFolderLabels: () =>
      project.data?.task === 'goodbad' && dataset.data?.kind === 'classification'
        ? dataset.data.labels.map((l) => l.name)
        : null,
  });
  const toast = usePageToast();
  const markedRef = useRef(false);
  const caps = useCapabilities();
  const [labelFolder, setLabelFolder] = useState<LabelFolder | null>(null);
  const [conflictingFolders, setConflictingFolders] = useState<{
    files: File[];
    photos: number;
    conflicts: string[];
  } | null>(null);
  const [singleLabel, setSingleLabel] = useState<{
    files: File[];
    labelId: string;
    folder: string | null;
    review: NonNullable<ReturnType<typeof labelFolderReview>>;
  } | null>(null);
  const [pickError, setPickError] = useState<string | null>(null);
  const [pending, setPending] = useState<{
    files: File[];
    roles: FolderRoles;
    name: string | null;
  } | null>(null);
  const roles = pending?.roles ?? { good: 0, defect: 0, other: 0 };
  const [copyId, setCopyId] = useState<string>();
  const [compared, setCompared] = useState<string[]>();
  const [tool, setTool] = useState<Tool | null>(null);
  /** 방금 가져온 이름표에서 사진 가장자리에서 자른 도형 수 (보드 첫 줄에 한 번 더 보인다) */
  const [clipped, setClipped] = useState(0);
  /** 자료 정리: 조건(주소), 맞는 사진, 태그·촬영 정보 편집 창 */
  const org = useOrganize(projectId, project.data, dataset.data);
  usePhotoRefresh(projectId, org.editorHeld || uploader.busy, dataset.data?.photoRevision);
  const [infoTarget, setInfoTarget] = useState<InfoTarget | null>(null);
  const [findOpen, setFindOpen] = useState(false);
  const [fileSlot, setFileSlot] = useState<HTMLDivElement | null>(null);
  /** 일괄 작업: 제외(되돌리기), 맡기기(팀 서버) */
  const { work, dialogs: workDialogs } = usePhotoWork(projectId, project.data);
  usePageTitle(M.title, project.data?.name);

  useEffect(() => {
    if (opening?.openExcluded !== true || !org.available || !work) return;
    setTool('excluded');
    void navigate(location, { replace: true, state: { ...opening, openExcluded: undefined } });
  }, [opening, org.available, work, navigate, location]);

  useEffect(() => {
    if (!markedRef.current && project.data) {
      markedRef.current = true;
      if (!project.data.reached.includes('data')) markStep.mutate('data');
    }
  }, [project.data, markStep]);

  // 끝나면 한 줄로 알린다. 취소·실패·건너뜀이 없으면 요약 상자는 닫는다.
  const { state, dismiss } = uploader;
  const labels = dataset.data?.kind === 'classification' ? dataset.data.labels : [];
  const labelsRef = useRef(labels);
  labelsRef.current = labels;
  // 결과마다 한 번만 알린다 (화면이 다시 그려져도 같은 알림을 되풀이하지 않게).
  const announced = useRef<unknown>(null);
  useEffect(() => {
    if (state.phase !== 'finished' || announced.current === state.result) return;
    announced.current = state.result;
    const r = state.result;
    if (r.cancelled) return;
    const l = state.labelId ? labelsRef.current.find((x) => x.id === state.labelId) : undefined;
    if (r.added > 0 && !r.failed?.length)
      toast(l ? U.doneLabel(l.name, r.added, r.skipped) : U.done(r.added, r.skipped, r.unlabeled));
    if (
      !r.failed?.length &&
      !r.skippedLines?.length &&
      !r.recordedDefects &&
      r.loneFolder?.asLabel !== false
    )
      dismiss();
  }, [state, toast, dismiss]);

  const failed = (project.isError && !retainedProject(project)) || dataset.isError;
  const retry = () => {
    void project.refetch();
    void dataset.refetch();
  };
  if (
    failed &&
    (!project.data ||
      !dataset.data ||
      (project.isError && !retainedProject(project) && !isUnknownOutcome(project.error)) ||
      (dataset.isError && !isUnknownOutcome(dataset.error)))
  )
    return (
      <PageState
        title={M.title}
        error={project.error?.message ?? dataset.error?.message ?? common.projectLoadFailed}
        onRetry={retry}
      />
    );
  if (
    !project.data ||
    !dataset.data ||
    (requested && dataset.isFetching && !dataset.isFetchedAfterMount)
  )
    return <DataSkeleton />;

  // 이름표를 추가하거나 옮긴 답에는 칸마다 앞쪽 사진만 있다. 한 번 찾은 사진이 그 목록에 없는 것은 없어진 것이 아니다.
  if (requested && Object.values(dataset.data.photos).some((p) => p.id === requested))
    found.current = requested;
  if (requested && found.current !== requested)
    return dataset.isFetching ? (
      <DataSkeleton />
    ) : (
      <PageState title={M.title} error={M.linkedMissing} onRetry={() => void dataset.refetch()}>
        <Link className="btn" to={`/p/${projectId}/data`}>
          {M.allPhotos}
        </Link>
      </PageState>
    );
  const { task } = project.data;
  const ds = dataset.data;
  const info = TASKS[task];
  const reviewCopy = (id?: string) => {
    setCopyId(id);
    setTool('duplicates');
  };

  const openImport = () => {
    setPickError(null);
    if (state.phase === 'error' && !isUnknownOutcome(state.error)) dismiss();
    setTool('import');
  };
  const prepare = (files?: File[], labelId?: string) => {
    if (work?.busy) return;
    if (files?.length === 0) {
      setPickError(U.emptyFolder);
      return;
    }
    setPickError(null);
    if (files && labelId && (task === 'goodbad' || task === 'kinds')) {
      const target = labels.find((label) => label.id === labelId);
      if (!target) return;
      const review = labelFolderReview(
        files,
        target.name,
        labels.map((label) => label.name),
        task === 'goodbad' ? (project.data?.normalLabel ?? null) : null,
      );
      if (review) {
        setSingleLabel({ files, labelId, review, folder: selectedFolder(files) });
        return;
      }
    }
    if (files && !labelId && hasSite) {
      const format = labelFormatHint(task, files);
      if (format) {
        setLabelFolder({ files, format });
        openImport();
        return;
      }
    }
    if (files && !labelId && (task === 'goodbad' || task === 'kinds')) {
      const review = classificationFolderReview(
        files,
        labels.map((label) => label.name),
        task === 'goodbad' ? (project.data?.normalLabel ?? null) : null,
      );
      if (review) {
        setConflictingFolders({ files, ...review });
        return;
      }
    }
    if (
      files &&
      !labelId &&
      (task === 'anomaly' ||
        (task === 'segmentation' && !files.some((file) => /\.json$/i.test(file.name))))
    ) {
      const detected = anomalyFolderRoles(files);
      if (detected.good + detected.defect + detected.other > 0) {
        if (state.phase === 'error' && !isUnknownOutcome(state.error)) dismiss();
        setPending({ files, roles: detected, name: selectedFolder(files) });
        return;
      }
    }
    uploader.start(files, labelId);
  };
  const recognized = task === 'anomaly' && roles.good + roles.defect > 0;
  const total = roles.good + roles.defect + roles.other;
  const onlyGood = recognized && roles.good === total;
  const onlyDefect = recognized && roles.defect === total;
  const hasDefect = roles.defect > 0 || Boolean(roles.conflicts?.length);
  const confirmImport = (labelId?: string) => {
    if (!pending || (labelId && hasDefect)) return;
    uploader.start(pending.files, labelId);
    setPending(null);
  };

  /** 실제 파일을 읽는 어댑터는 고르기 창을 열어 폴더를 받고, 가짜 어댑터는 그냥 예시를 넣는다. */
  const pick = (labelId?: string, folder?: boolean) => {
    if (uploader.busy || work?.busy) return;
    if (!caps.readFiles) return uploader.start(undefined, labelId);
    void pickFiles({
      onEmpty: () => prepare([]),
      // 검출은 사진 고르기가 기본이고 폴더 고르기는 따로 둔다 (folder)
      directory: folder ?? (task !== 'location' && (task !== 'anomaly' || labelId === undefined)),
    }).then((files) => {
      if (files.length) prepare(files, labelId);
    });
  };

  const empty = isEmptyDataset(ds);
  // 첫 목록을 받기 전부터 보드 폭을 써서 전송 결과의 단추가 포인터 아래에서 움직이지 않게 한다.
  const openingBoard =
    empty &&
    ds.kind === 'classification' &&
    state.phase === 'finished' &&
    state.result.added > 0 &&
    dataset.isFetching;
  /** 조건이 있으면 맞는 사진만 남긴 데이터 (없으면 그대로) */
  const shown =
    org.dataset && ds.inputIssues
      ? { ...org.dataset, inputIssues: ds.inputIssues }
      : (org.dataset ?? ds);
  const organizing = org.available && !empty;
  // 자료 정리 막대를 늘 펴 두면 사진이 화면 아래로 밀리므로, 조건이 없을 때는 머리글의 `사진 찾기` 단추 뒤에 접어 둔다.
  // 조건이 있으면 늘 보인다.
  const filtered = org.active || Boolean(org.typed);
  if (filtered && !findOpen) setFindOpen(true);
  const finding = findOpen || filtered;
  const labelFilesHint =
    task === 'location' ? ED.skippedLabels : task === 'segmentation' ? ED.skippedMasks : undefined;
  const importError = !uploader.choice && state.phase === 'error' && (
    <ImportError
      error={state.error}
      onPick={() => pick(undefined, true)}
      onPickPhotos={task === 'location' && caps.readFiles ? () => pick() : undefined}
      onRetry={uploader.retry}
      onDismiss={dismiss}
    />
  );
  let body;
  if (empty && (uploader.busy || importError || openingBoard)) body = null;
  else if (empty && work?.progress) body = <p role="status">{work.progress}</p>;
  else if (empty && task !== 'anomaly')
    body = (
      <EmptyDrop
        task={task}
        onImport={prepare}
        onReadError={() => setPickError(U.unreadableFolder)}
        onPick={() => pick()}
        onPickFolder={task === 'location' ? () => pick(undefined, true) : undefined}
        onLabeled={
          hasSite && canExchange(task)
            ? // 도구 메뉴의 이름표 가져오기 서랍을 연다 (형식 이름은 그 안에 있다)
              openImport
            : undefined
        }
      />
    );
  else if (organizing && org.dayIssue) body = null;
  else if (organizing && org.active && (!org.current || org.current.matched === 0))
    body = org.failed ? (
      <ErrorBlock message={O.bar.failed} onRetry={org.retry} />
    ) : (
      <p className="organize-empty" role="status">
        {org.current ? O.bar.noMatch : O.bar.searching}
      </p>
    );
  else if (shown.kind === 'classification')
    body = (
      <ClassificationBoard
        normal={normal}
        projectId={projectId}
        project={project.data}
        dataset={shown}
        base={org.active && ds.kind === 'classification' ? ds : undefined}
        uploading={uploader.busy}
        onPick={pick}
        onImport={prepare}
        onReadError={() => setPickError(U.unreadableFolder)}
        evaluation={
          !ds.inputIssues &&
          training.operate &&
          !training.active &&
          (task === 'anomaly' ||
            (task === 'goodbad' &&
              (project.data.normalLabel || project.data.legacyNormalLabels))) && (
            <div className="photo-evaluation">
              <PhotoEvaluationNote projectId={projectId} dataset={ds} />
            </div>
          )
        }
      />
    );
  else if (shown.kind === 'segmentation')
    body = (
      <SegmentationEditor
        fileSlot={fileSlot}
        projectId={projectId}
        dataset={shown}
        onPick={() => pick()}
        uploading={uploader.busy || Boolean(work?.busy)}
      />
    );
  else
    body = (
      <>
        {task === 'location' && (project.data.access?.actions.includes('operate') ?? true) && (
          <PrelabelPanel
            project={project.data}
            targets={ds.kind === 'detection' ? prelabelTargetCount(ds) : null}
          />
        )}
        <DetectionEditor
          fileSlot={fileSlot}
          projectId={projectId}
          dataset={shown}
          onPick={() => pick()}
          uploading={uploader.busy || Boolean(work?.busy)}
        />
      </>
    );

  const tools: MenuItem[] = [];
  if (hasSite && canExchange(task)) {
    tools.push({ id: 'import', label: D.importLabels, onSelect: openImport });
    if (!empty && (project.data.access?.actions.includes('export') ?? true))
      tools.push({ id: 'export', label: D.exportLabels, onSelect: () => setTool('export') });
  }
  if (task === 'location' && !empty && caps.readFiles)
    tools.push({ id: 'folder', label: W.import.pickFolder, onSelect: () => pick(undefined, true) });
  if (org.available && work)
    tools.push({ id: 'excluded', label: W.excluded.menu, onSelect: () => setTool('excluded') });
  if (organizing) {
    tools.push({ id: 'snapshots', label: O.snapshot.menu, onSelect: () => setTool('snapshots') });
    if (org.canEdit)
      tools.push({ id: 'infoCsv', label: O.csv.menu, onSelect: () => setTool('infoCsv') });
  }
  if (
    (project.data.access?.actions.includes('operate') ?? true) &&
    hasSite &&
    canSynthesize(task) &&
    !empty
  )
    tools.push({
      id: 'synthetic',
      label: D.synthetic,
      tag: D.advanced,
      onSelect: () => setTool('synthetic'),
    });

  const experiment = synthesisEntry(project.data, ds);
  /** 양품만 있거나 이름표가 하나뿐이다: 불량 사진 추가를 먼저 권한다 */
  const goodOnly = experiment === 'available' || experiment === 'needNormal';
  const showBoard = ds.kind === 'classification' && (!empty || openingBoard);
  const choosingNormal = asksNormalLabel(
    project.data,
    labels.map((l) => l.name),
    normal,
  );
  const needsLabels = showBoard && !ds.anomaly && labels.length < 2 && caps.emptyLabels;
  // 사진이 있으면 화면을 설명하지 않는다. 비어 있거나 이름표가 모자랄 때만 할 일을 말한다.
  const lead = empty
    ? task === 'anomaly'
      ? A.lead
      : task === 'segmentation'
        ? S.lead
        : task === 'location'
          ? M.leadLocation
          : M.leadClassify
    : needsLabels && (labels.length ? M.leadSecondLabel : M.leadFirstLabel);
  const leadLine = openingBoard ? (
    <p className="lead" role="status">
      {U.openingBoard}
    </p>
  ) : ds.inputIssues ? null : goodOnly ? (
    <GoodOnlyLead confirmed={experiment === 'available'} />
  ) : (
    lead && <p className="lead">{lead}</p>
  );
  // 사진 칸을 다 읽으면 이 줄이 바뀌거나 없어진다. 전송 결과가 있는 동안에는 그 아래에 두어, 펼친 실패 목록이 움직이지 않게 한다.
  const leadBelow = state.phase === 'finished';
  return (
    <section className={showBoard ? 'screen data-screen has-board' : 'screen data-screen'}>
      <div>
        {failed && <RetryNotice message={common.projectLoadFailed} onRetry={retry} />}
        {/* 프로젝트 이름은 상단에 있다. 본문 머리에는 검사 유형만 둔다. */}
        {!showBoard && (
          <p className="eyebrow">{normal.setNormal.isPending ? M.normalPending : info.title}</p>
        )}
        <div className="title-row">
          <PageHeading>{M.title}</PageHeading>
          {showBoard && (
            <p className="eyebrow">
              {normal.setNormal.isPending
                ? M.normalPending
                : choosingNormal
                  ? M.normalNeeded
                  : TASKS[setupTask(project.data, labels.length)].title}
            </p>
          )}
          {(ds.kind === 'detection' || ds.kind === 'segmentation') && (
            <div ref={setFileSlot} className="editor-file-slot" role="status" />
          )}
          {ds.kind !== 'classification' && !!ds.duplicateCount && work && (
            <Button
              className="editor-duplicates"
              size="sm"
              disabled={work.busy || org.editorHeld || uploader.busy}
              onClick={() => reviewCopy()}
            >
              {L.review(ds.duplicateCount)}
            </Button>
          )}
          <ThumbSizeControl hidden={!showBoard} />
          {organizing && (
            <Button
              className="title-find"
              size="sm"
              aria-expanded={finding}
              aria-controls="organize-bar"
              // 조건이 걸려 있으면 막대를 숨길 수 없다 (걸린 조건이 보이지 않게 된다)
              disabled={org.active || Boolean(org.typed)}
              onClick={() => setFindOpen((v) => !v)}
            >
              {O.bar.find}
            </Button>
          )}
          <MenuButton label={D.tools} items={tools} disabled={work?.busy || org.editorHeld} />
        </div>
        {!leadBelow && leadLine}
      </div>
      {compared && (
        <RemainingCopies
          projectId={projectId}
          ids={compared}
          openExcluded={() => setTool('excluded')}
          close={() => setCompared(undefined)}
        />
      )}
      {ds.inputIssues && (
        <FormatNotice
          issues={ds.inputIssues}
          work={work}
          busy={uploader.busy || dataset.isFetching}
        />
      )}
      {pickError && (
        <div className="warn row" role="alert">
          <span>{pickError}</span>
          <Button size="sm" onClick={() => setPickError(null)}>
            {U.dismiss}
          </Button>
        </div>
      )}
      <PhotoOutcomeNotice projectId={projectId} />
      <TrainingEditsLine project={project.data} />
      <SampleLine project={project.data} />
      {/* 첫 사진을 읽어 칸을 그릴 때도 펼친 전송 결과와 검색·쪽·단추 초점을 유지한다. */}
      {importError}
      <UploadPanel
        uploader={uploader}
        inDrop={empty}
        allowance={empty && !showBoard && task !== 'anomaly' && !importError}
        labelFilesHint={labelFilesHint}
      />
      {leadBelow && leadLine && <div className="lead-below">{leadLine}</div>}
      {conflictingFolders && (
        <Drawer
          open
          onOpenChange={(open) => {
            if (!open) setConflictingFolders(null);
          }}
          title={M.folderConflictTitle}
          closeLabel={common.cancel}
        >
          <p>{M.folderConflicts(conflictingFolders.photos, conflictingFolders.conflicts.length)}</p>
          <FileRows files={conflictingFolders.conflicts} />
          <div className="row">
            <Button
              variant="primary"
              onClick={() => {
                setConflictingFolders(null);
                uploader.start(
                  conflictingFolders.files,
                  undefined,
                  new Set(conflictingFolders.conflicts),
                );
              }}
            >
              {M.importConflictPhotos(conflictingFolders.photos)}
            </Button>
            <Button
              onClick={() => {
                setConflictingFolders(null);
                pick();
              }}
            >
              {M.labelRepick}
            </Button>
          </div>
        </Drawer>
      )}
      {singleLabel && (
        <Drawer
          open
          onOpenChange={(open) => {
            if (!open) setSingleLabel(null);
          }}
          title={M.labelPreview}
          closeLabel={common.cancel}
        >
          {singleLabel.folder && (
            <strong className="exchange-source">{X.selectedFolder(singleLabel.folder)}</strong>
          )}
          <p>
            {M.importPhotosCount(
              singleLabel.review.photos,
              singleLabel.files.length - singleLabel.review.photos,
            )}
          </p>
          {singleLabel.review.conflicts.length > 0 ? (
            <>
              <p className="warn">
                {M.labelConflicts(singleLabel.review.target, singleLabel.review.conflicts.length)}
              </p>
              <details>
                <summary>{M.conflictPhotos}</summary>
                <FileRows files={singleLabel.review.conflicts} />
              </details>
              {singleLabel.review.split ? (
                <>
                  <p>{M.labelSplit}</p>
                  <ul>
                    {singleLabel.review.split.map(([name, count]) => (
                      <li key={name}>{M.labelCount(name, count)}</li>
                    ))}
                  </ul>
                  <Button
                    variant="primary"
                    onClick={() => {
                      setSingleLabel(null);
                      prepare(singleLabel.files);
                    }}
                  >
                    {M.labelByFolder}
                  </Button>
                </>
              ) : (
                <p>{M.labelRetry}</p>
              )}
            </>
          ) : (
            <>
              <p>{M.labelTarget(singleLabel.review.target, singleLabel.review.photos)}</p>
              <Button
                variant="primary"
                onClick={() => {
                  setSingleLabel(null);
                  uploader.start(singleLabel.files, singleLabel.labelId);
                }}
              >
                {M.labelAll(singleLabel.review.target, singleLabel.review.photos)}
              </Button>
            </>
          )}
          <Button
            variant={
              singleLabel.review.conflicts.length && !singleLabel.review.split
                ? 'primary'
                : undefined
            }
            onClick={() => {
              setSingleLabel(null);
              pick(singleLabel.labelId);
            }}
          >
            {M.labelRepick}
          </Button>
        </Drawer>
      )}
      <Drawer
        open={pending !== null}
        onOpenChange={(open) => {
          if (!open) setPending(null);
        }}
        title={M.importPreview}
        closeLabel={common.cancel}
      >
        {pending?.name && (
          <strong className="exchange-source">{X.selectedFolder(pending.name)}</strong>
        )}
        <p>{M.importFileCount(pending?.files.length ?? 0)}</p>
        {pending && pending.files.length > total && (
          <p>{M.importPhotosCount(total, pending.files.length - total)}</p>
        )}
        {roles.conflicts && (
          <details className="warn">
            <summary>{M.folderConflict(roles.conflicts.length)}</summary>
            <FileRows files={roles.conflicts} />
          </details>
        )}
        <p>
          {onlyGood
            ? M.onlyGood(total)
            : onlyDefect
              ? M.onlyDefect(total)
              : recognized
                ? W.anomalyImport.recognized(roles.good, roles.defect, roles.other)
                : task === 'anomaly'
                  ? hasDefect
                    ? null
                    : M.anomalyImportHint
                  : hasDefect
                    ? M.segmentationMixed
                    : M.segmentationImportHint}
        </p>
        <div className="row acts">
          <Button variant="primary" onClick={() => confirmImport()}>
            {onlyGood
              ? M.importAllGood
              : onlyDefect
                ? M.importAllDefect
                : recognized
                  ? W.anomalyImport.split
                  : M.confirmImport}
          </Button>
          {!hasDefect && !onlyGood && (
            <Button onClick={() => confirmImport(task === 'anomaly' ? 'good' : 'l:good')}>
              {M.importAllGood}
            </Button>
          )}
        </div>
      </Drawer>
      <Drawer
        open={tool !== null}
        onOpenChange={(open) => {
          if (!open) {
            setTool(null);
            setLabelFolder(null);
          }
        }}
        title={
          tool === 'duplicates'
            ? board.checkDuplicates
            : tool === 'snapshots'
              ? O.snapshot.title
              : tool === 'excluded'
                ? W.excluded.title
                : tool === 'infoCsv'
                  ? O.csv.title
                  : tool
                    ? D.drawerTitle[tool]
                    : ''
        }
        closeLabel={D.close}
        wide
      >
        {(tool === 'import' || tool === 'export') && (
          <LabelExchange
            projectId={projectId}
            task={task}
            mode={tool}
            initial={labelFolder}
            onNext={(train) => {
              setTool(null);
              setLabelFolder(null);
              if (train) void navigate(`/p/${projectId}/train`);
            }}
            onPhotosOnly={(files) => {
              setTool(null);
              setLabelFolder(null);
              uploader.start(files);
            }}
            onApplied={(count) => {
              setClipped(count);
              if (state.phase === 'finished' && !state.result.failed?.length) dismiss();
            }}
          />
        )}
        {tool === 'synthetic' && <SyntheticPanel project={project.data} />}
        {tool === 'snapshots' && (
          <SnapshotPanel
            projectId={projectId}
            canCreate={org.canEdit}
            canDelete={project.data.access?.actions.includes('manage') ?? true}
            onShow={(snapshot, scope) => {
              org.setFilter({ ...EMPTY_FILTER, snapshot, scope });
              setTool(null);
            }}
          />
        )}
        {tool === 'infoCsv' && <InfoCsvPanel projectId={projectId} onDone={() => setTool(null)} />}
        {tool === 'duplicates' && work && (
          <EditorDuplicates
            projectId={projectId}
            selected={copyId}
            work={work}
            held={org.editorHeld || uploader.busy}
            exclude={(photo, ids) => {
              setTool(null);
              work.exclude(
                [photo.id],
                { [photo.id]: photo.revision },
                () => {
                  setCompared(ids);
                  if (requested === photo.id)
                    void navigate(location, {
                      replace: true,
                      state: { ...opening, photoId: undefined },
                    });
                },
                () => setCompared(ids),
              );
            }}
          />
        )}
        {tool === 'excluded' && <ExcludedPanel projectId={projectId} project={project.data} />}
      </Drawer>
      {workDialogs}
      {organizing && (!finding || org.dayIssue) && work?.progress && (
        <p role="status">{work.progress}</p>
      )}
      <PhotoInfoDrawer
        projectId={projectId}
        target={infoTarget}
        onClose={() => setInfoTarget(null)}
      />
      {clipped > 0 && (
        <p className="small" role="status">
          {X.clippedApplied(clipped)}
        </p>
      )}
      {organizing && finding && (
        <fieldset className="organize-controls" disabled={org.editorHeld}>
          <OrganizeBar
            org={org}
            work={work}
            onEditMatches={(selection) => setInfoTarget({ selection, kind: 'matches' })}
          />
        </fieldset>
      )}
      {organizing && org.active && org.current && org.current.matched > 0 && (
        <p className="small muted organize-note">
          {org.editorHeld ? O.bar.finishEditing : O.bar.filteredNote}
          {ds.kind !== 'classification' &&
            ds.more &&
            loadedMatches(ds, org.current) < org.current.matched &&
            ` ${O.bar.stillLoading}`}
        </p>
      )}
      <OrganizeContext.Provider
        value={
          organizing
            ? {
                projectId,
                active: org.active,
                editorHeld: org.editorHeld,
                holdEditor: org.holdEditor,
                matched: org.current?.matched ?? 0,
                canEdit: org.canEdit,
                clear: org.clear,
                editInfo: setInfoTarget,
                reviewCopy,
                ...(org.loadBin ? { loadBin: org.loadBin } : {}),
                ...(org.binIds ? { binIds: org.binIds } : {}),
                loadingBins: org.loadingBins,
                work,
              }
            : null
        }
      >
        {body}
      </OrganizeContext.Provider>
    </section>
  );
}
