import { useEffect, useRef, useState } from 'react';
import { useLocation, useParams } from 'react-router-dom';
import { useApi, useCapabilities, useDataset, useMarkStep, useProject } from '../../api';
import { pickFiles } from '../../components/files';
import { ErrorBlock } from '../../components/StateMessage';
import { PageHeading } from '../../components/PageHeading';
import { useToast } from '../../components/Toast';
import { isEmptyDataset } from '../../domain/dataset';
import { TASKS } from '../../domain/tasks';
import { usePageTitle } from '../../usePageTitle';
import { anomaly as A, common, data as M, segmentation as S, upload as U } from '../../messages';
import { ClassificationBoard } from './ClassificationBoard';
import { DataSkeleton } from './DataSkeleton';
import { DetectionEditor } from './DetectionEditor';
import { LabelExchange } from './LabelExchange';
import { canExchange, canSynthesize } from '../../domain/exchange';
import { Drawer } from '../../components/Dialogs';
import { MenuButton, type MenuItem } from '../../components/MenuButton';
import { dataTools as D } from '../../messages.site';
import { SyntheticPanel } from './SyntheticPanel';
import { PrelabelPanel } from '../prelabel/PrelabelPanel';
import { SegmentationEditor } from './SegmentationEditor';
import { ReadingData } from '../reading/ReadingData';
import { EnhancementData } from '../enhancement/EnhancementData';
import { EmptyDrop, ImportError } from './ImportStates';
import { UploadPanel } from './UploadPanel';
import { useUpload } from './useUpload';
import { SampleLine, TrainingEditsLine } from './TrainingEditsLine';

type Tool = 'import' | 'export' | 'synthetic';

/** 2. 사진과 이름표. 문자 읽기는 영역과 규칙을 정하는 화면이 따로 있다. */
export function DataScreen() {
  const { projectId = '' } = useParams();
  const project = useProject(projectId);
  if (project.data?.task === 'reading') return <ReadingData project={project.data} />;
  if (project.data?.task === 'enhancement') return <EnhancementData project={project.data} />;
  return <GenericDataScreen />;
}

function GenericDataScreen() {
  const { projectId = '' } = useParams();
  const project = useProject(projectId);
  const requested = (useLocation().state as { photoId?: string } | null)?.photoId;
  const dataset = useDataset(projectId, requested);
  const markStep = useMarkStep(projectId);
  const uploader = useUpload(projectId);
  const toast = useToast();
  const markedRef = useRef(false);
  const caps = useCapabilities();
  const hasSite = Boolean(useApi().site);
  const [tool, setTool] = useState<Tool | null>(null);
  usePageTitle(M.title, project.data?.name);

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
    if (r.added > 0)
      toast(l ? U.doneLabel(l.name, r.added, r.skipped) : U.done(r.added, r.skipped, r.unlabeled));
    if (!r.failed?.length && !r.skippedLines?.length) dismiss();
  }, [state, toast, dismiss]);

  if (project.isError || dataset.isError)
    return (
      <ErrorBlock
        message={common.projectLoadFailed}
        onRetry={() => {
          void project.refetch();
          void dataset.refetch();
        }}
      />
    );
  if (!project.data || !dataset.data) return <DataSkeleton />;

  if (requested && !Object.values(dataset.data.photos).some((p) => p.id === requested))
    return dataset.isFetching ? (
      <DataSkeleton />
    ) : (
      <ErrorBlock
        message="요청한 사진을 찾을 수 없습니다."
        onRetry={() => void dataset.refetch()}
      />
    );
  const { task } = project.data;
  const ds = dataset.data;
  const info = TASKS[task];

  /** 실제 파일을 읽는 어댑터는 고르기 창을 열어 폴더를 받고, 가짜 어댑터는 그냥 예시를 넣는다. */
  const pick = (labelId?: string) => {
    if (uploader.busy) return;
    if (!caps.readFiles) return uploader.start(undefined, labelId);
    void pickFiles({
      directory: task !== 'location' && (task !== 'anomaly' || labelId === undefined),
    }).then((files) => {
      if (files.length) uploader.start(files, labelId);
    });
  };

  const empty = isEmptyDataset(ds);
  let body;
  if (empty && state.phase === 'running')
    body = (
      <div className="drop">
        <UploadPanel uploader={uploader} />
      </div>
    );
  else if (state.phase === 'error' && empty)
    body = <ImportError error={state.error} onPick={() => pick()} onRetry={uploader.retry} />;
  else if (empty && task !== 'anomaly')
    body = (
      <>
        <UploadPanel uploader={uploader} />
        <EmptyDrop
          task={task}
          onImport={(files) => uploader.start(files)}
          onPick={() => pick()}
          onLabeled={
            task === 'location' && hasSite && canExchange(task)
              ? // 도구 메뉴의 이름표 가져오기 서랍을 연다 (형식 이름은 그 안에 있다)
                () => setTool('import')
              : undefined
          }
        />
      </>
    );
  else if (ds.kind === 'classification')
    body = (
      <>
        {state.phase === 'error' && (
          <ImportError error={state.error} onPick={() => pick()} onRetry={uploader.retry} />
        )}
        <ClassificationBoard
          projectId={projectId}
          project={project.data}
          dataset={ds}
          uploader={uploader}
          onPick={pick}
        />
      </>
    );
  else if (ds.kind === 'segmentation')
    body = (
      <>
        {state.phase === 'error' && (
          <ImportError error={state.error} onPick={() => pick()} onRetry={uploader.retry} />
        )}
        <UploadPanel uploader={uploader} />
        <SegmentationEditor
          projectId={projectId}
          dataset={ds}
          onPick={() => pick()}
          uploading={uploader.busy}
        />
      </>
    );
  else
    body = (
      <>
        {state.phase === 'error' && (
          <ImportError error={state.error} onPick={() => pick()} onRetry={uploader.retry} />
        )}
        <UploadPanel uploader={uploader} />
        {task === 'location' && (project.data.access?.actions.includes('operate') ?? true) && (
          <PrelabelPanel project={project.data} />
        )}
        <DetectionEditor
          projectId={projectId}
          dataset={ds}
          onPick={() => pick()}
          uploading={uploader.busy}
        />
      </>
    );

  const tools: MenuItem[] = [];
  if (hasSite && canExchange(task)) {
    tools.push({ id: 'import', label: D.importLabels, onSelect: () => setTool('import') });
    if (!empty)
      tools.push({ id: 'export', label: D.exportLabels, onSelect: () => setTool('export') });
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

  return (
    <section className="screen data-screen">
      <div>
        <p className="eyebrow">
          {info.title} · {project.data.name}
        </p>
        <div className="title-row">
          <PageHeading>{M.title}</PageHeading>
          <MenuButton label={D.tools} items={tools} />
        </div>
        <p className="lead">
          {task === 'anomaly'
            ? A.lead
            : task === 'segmentation'
              ? S.lead
              : task === 'location'
                ? M.leadLocation
                : task === 'kinds'
                  ? M.leadKinds
                  : M.leadGoodbad}
        </p>
      </div>
      <TrainingEditsLine project={project.data} />
      <SampleLine project={project.data} />
      <Drawer
        open={tool !== null}
        onOpenChange={(open) => {
          if (!open) setTool(null);
        }}
        title={tool ? D.drawerTitle[tool] : ''}
        closeLabel={D.close}
        wide
      >
        {(tool === 'import' || tool === 'export') && (
          <LabelExchange projectId={projectId} task={task} mode={tool} />
        )}
        {tool === 'synthetic' && <SyntheticPanel project={project.data} dataset={ds} />}
      </Drawer>
      {body}
    </section>
  );
}
