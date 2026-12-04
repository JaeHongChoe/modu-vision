/**
 * src/renderer/App.tsx
 * Vision AI Studio — Desktop 6-Step Industrial Vision AI Suite Root Orchestrator.
 * Dark Steel Chassis & 1px Precision Hairline Grid Architecture.
 */

import { BrowserSessionGate } from './components/compute/BrowserSessionGate';
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { WorkspaceDialog } from './components/common/WorkspaceDialog';
import { TaskCenter } from './components/training/TaskCenter';
import { ProductDeliveryWorkspace } from './components/runtime/ProductDeliveryWorkspace';
import { WizardHeader } from './components/wizard/WizardHeader';
import { WizardFooter } from './components/wizard/WizardFooter';
import { DatasetStudio } from './components/dataset/DatasetStudio';
import { LabelingTool } from './components/labeling/LabelingTool';
import { TrainingController } from './components/training/TrainingController';
import { EvaluationStudio } from './components/evaluation/EvaluationStudio';
import { FlowchartStudio } from './components/flowchart/FlowchartStudio';
import { InferenceCenterStudio } from './components/inference/InferenceCenterStudio';
import { ErrorDiagnosticsModal } from './components/common/ErrorDiagnosticsModal';
import { FirstRunStudio } from './components/onboarding/FirstRunStudio';
import { useFirstRunStore } from './components/onboarding/firstRunStore';
import { EXAMPLE_NOTICE, shouldOpenFirstRun } from './components/onboarding/firstRun';
import { resolveTheme, useProjectStore } from './stores/useProjectStore';
import { useTrainingStore } from './stores/useTrainingStore';
import { useComputeStore } from './stores/useComputeStore';
import { useDatasetStore } from './stores/useDatasetStore';
import { useEvaluationStore } from './stores/useEvaluationStore';
import { useFlowchartStore } from './stores/useFlowchartStore';
import { completedSteps, mergeStepProgress } from './components/wizard/stepProgress';
import { subscribeWorkflowProgress, workflowProgressReport } from './stores/workflowProgress';
import { telemetryService } from './services/websocket';
import { getApiBaseUrl, getBackendPort, request } from './services/api';
import { needsBrowserHealthProbe, startBrowserHealthProbe } from './services/browserHealth';
import { createCatchUp, createJobEventStream } from './services/jobEventFeed';
import { FirstUseStudyObserver } from './components/onboarding/FirstUseStudyPanel';

// S1-10: after every (re)connection the app reads the job events it may have missed and re-reads its job if needed.
const jobEventStream = createJobEventStream();
// A failed catch-up moved nothing; it is retried once, the next connection catches up again, and live telemetry and
// polling continue meanwhile.
const catchUpJobEvents = createCatchUp(jobEventStream, () => useTrainingStore.getState().jobId,
  () => useTrainingStore.getState().refreshCurrentJob());
// 간단히 보기 menu items use the shared secondary button (the footer's); the 모두 보기 workspace row keeps its own styles.
const MENU_ITEM='workspace-button justify-start whitespace-nowrap';

export default function App(){return <BrowserSessionGate><StudioApp/></BrowserSessionGate>;}

function StudioApp() {
  const { language, activeStep, backendStatus, setBackendStatus, showError, syncCurrentProject, viewMode } = useProjectStore();
  // The step bar marks finished steps from what the stores already hold (no extra request).
  const hasData = useDatasetStore(s => s.hasSelectedFolder);
  const images = useDatasetStore(s => s.sourceImages || s.totalImages);
  const unlabeled = useDatasetStore(s => s.unlabeledImages);
  const trainingDone = useTrainingStore(s => s.isCurrentData && s.status === 'completed');
  const evaluated = useEvaluationStore(s => Boolean(s.jobId) || s.testPredictions.length > 0);
  const flowSaved = useFlowchartStore(s => Boolean(s.baseVersionId) && !s.pipelineDirty && !s.pipelineIsDraft);
  // The footer's last impact report adds what the saved project proves (a current model, its evaluation, an evaluated
  // flow), so finished steps keep their checkmark after a reload.
  const progressScope = useProjectStore(s => JSON.stringify([s.project?.id, s.project?.source_dataset_dir, s.project?.active_labelset_id || 'default', s.task]));
  const [, setProgressTick] = useState(0);
  useEffect(() => subscribeWorkflowProgress(() => setProgressTick(value => value + 1)), []);
  const doneSteps = mergeStepProgress(completedSteps({ hasData, images, unlabeled, trainingDone, evaluated, flowSaved }), workflowProgressReport(progressScope));
  const { updateFromTelemetry } = useTrainingStore();
  const [utility,setUtility]=useState<'tasks'|'delivery'|null>(null);
  const [workspaceRequest,setWorkspaceRequest]=useState<{tab:'recent'|'create';nonce:number}>();
  const transportRevision=useComputeStore(s=>s.transportRevision);
  const project=useProjectStore(s=>s.project);
  const {onboarding,open:firstRunOpen,demo,setOpen:setFirstRunOpen,dismiss:dismissFirstRun}=useFirstRunStore();
  const firstRunOffered=useRef(false);
  // S2-01: the example marker is written by the backend into project.json and comes back with the project.
  const exampleProject=Boolean((project as {example?:unknown}|null)?.example);
  const firstRunLabel=language==='ko'?(demo?.state==='running'?'처음 시작 · 예제 만드는 중':'처음 시작 안내'):(demo?.state==='running'?'Getting started · building example':'Getting started');

  useEffect(() => {
    let active = true;
    let statusRevision = 0;
    let unsubStatus: (() => void) | undefined;
    let unsubCrash: (() => void) | undefined;
    let stopHealthProbe: (() => void) | undefined;

    // 1. Hook Electron preload IPC events if running under Electron
    if (typeof window !== 'undefined' && window.api) {
      unsubStatus = window.api.onBackendStatusChange?.((newStatus) => {
        if (!active) return;
        statusRevision += 1;
        setBackendStatus(newStatus);
      });
      // A live event supersedes the initial snapshot; a disposed effect owns no status update.
      const initialStatusRevision = statusRevision;
      window.api.getBackendStatus().then(status => {
        if (active && statusRevision === initialStatusRevision) setBackendStatus(status);
      }).catch(console.error);

      unsubCrash = window.api.onBackendCrashed?.((crashData) => {
        showError({
          code: 'ERR_001',
          title_en: 'Backend Process Crash',
          title_kr: '백엔드 프로세스 충돌',
          description_en: crashData.message,
          description_kr: `백엔드 데몬이 비정상 종료되었습니다: ${crashData.message}`,
          remediation_en: 'Check system memory and logs.',
          remediation_kr: '시스템 메모리 및 로그를 확인하세요.',
          severity: 'critical',
          auto_fixable: false,
        });
      });
    } else if (needsBrowserHealthProbe(typeof window === 'undefined' ? undefined : window)) {
      // 1b. A plain browser has no preload status events; the backend's /health through the same
      // transport is the status source that starts project discovery (and with it telemetry).
      stopHealthProbe = startBrowserHealthProbe({
        check: async signal => {
          const health = await request<{ status: string; device?: string; device_name?: string }>('/health', { signal, projectContext: null });
          let processes:{server:{pid:number};helper:{pid:number|null;state:'ready'|'unavailable'}}|null=null;
          // A remote server's health must never be labelled with localhost PIDs.
          if(await getApiBaseUrl()===window.location.origin){
            try{processes=await request('/api/local-host/status',{signal,projectContext:null});}catch{/* Before login, ordinary health remains available. */}
          }
          return { healthy: health.status === 'ok', device: health.device, deviceName: health.device_name,
            ...(processes?{pid:processes.server.pid,helper:processes.helper}:{}) };
        },
        port: getBackendPort,
        onStatus: setBackendStatus,
      });
    }

    // 2. Initialize WebSocket telemetry streaming
    telemetryService.connect();
    const unsubTelemetry = telemetryService.subscribe((event, data) => {
      if (event === 'telemetry_connected') { void catchUpJobEvents(); return; }
      updateFromTelemetry(event, data);
      if (event === 'training_error') {
        showError(data);
      }
    });

    return () => {
      active = false;
      if (unsubStatus) unsubStatus();
      if (unsubCrash) unsubCrash();
      if (stopHealthProbe) stopHealthProbe();
      unsubTelemetry();
      telemetryService.disconnect();
    };
  }, [setBackendStatus, showError, updateFromTelemetry]);

  // The chosen theme (or the OS preference) is written on <html>, where the light stylesheet keys off it.
  const theme = useProjectStore(s => s.theme);
  useEffect(() => {
    const media = typeof window.matchMedia === 'function' ? window.matchMedia('(prefers-color-scheme: light)') : null;
    const apply = () => {
      const resolved = resolveTheme(theme, Boolean(media?.matches));
      document.documentElement.dataset.theme = resolved;
      document.documentElement.classList.toggle('dark', resolved === 'dark');
    };
    apply();
    media?.addEventListener?.('change', apply);
    return () => media?.removeEventListener?.('change', apply);
  }, [theme]);

  // The view mode is written on <html> too: the simple view's type floor (index.css) keys off it, 모두 보기 is untouched.
  // A layout effect, so the first painted frame already has it.
  useLayoutEffect(() => { document.documentElement.dataset.view = viewMode; }, [viewMode]);

  useEffect(() => {
    if (!backendStatus.healthy) return;
    // The guide's state is read after the first project sync: read together, the sync's step restore could land after a
    // stage the user already chose and take the app back to step 1.
    void syncCurrentProject().finally(() => { void useFirstRunStore.getState().load(); });
  }, [backendStatus.healthy, backendStatus.port, syncCurrentProject]);

  // The first-run guide opens by itself once per start, only before any project has data and until dismissed.
  useEffect(() => {
    if (firstRunOffered.current || !onboarding || !project) return;
    firstRunOffered.current = true;
    if (shouldOpenFirstRun(onboarding, Boolean(project.source_dataset_dir))) setFirstRunOpen(true);
  }, [onboarding, project, setFirstRunOpen]);

  return (
    <div data-labeling-layout={activeStep === 2 ? '' : undefined} className={`modu-studio flex flex-col h-screen w-screen select-none overflow-hidden font-sans`}>
      <FirstUseStudyObserver />
      {/* Precision Industrial Header Frame */}
      {/* 간단히 보기: the first-run guide, the workspace switch, the task center and packages join the header's 더 보기 menu
          (the only menu). 모두 보기 keeps the workspace row below, as it was. */}
      <WizardHeader workspaceRequest={workspaceRequest} completedSteps={doneSteps} simpleControls={<button className={MENU_ITEM} onClick={()=>setFirstRunOpen(true)}>{firstRunLabel}</button>}
        simpleMenu={<>
            <button className={MENU_ITEM} onClick={()=>setUtility('tasks')}>{language==='ko'?'작업 센터 · 진행 중인 작업':'Task center'}</button>
            <button className={MENU_ITEM} onClick={()=>setUtility('delivery')}>{language==='ko'?'패키지·장치·진단':'Packages, devices and diagnostics'}</button>
        </>}/>

      {exampleProject&&<p role="note" aria-label="예제 프로젝트" className="shrink-0 border-b border-amber-700/60 bg-amber-950/30 px-4 py-1.5 text-xs text-amber-200">예제 프로젝트 · {EXAMPLE_NOTICE}</p>}
      {/* Primary Inspection Studio Workspace with 1px Hairline Grid Containment */}
      <div className="modu-workspace-body">
      <main key={transportRevision} className="modu-stage-content flex min-w-0 min-h-0 overflow-hidden">
        {activeStep === 1 && <DatasetStudio />}
        {activeStep === 2 && <LabelingTool />}
        {activeStep === 3 && <div className="flex min-h-0 min-w-0 flex-1 flex-col">
          <TrainingController key={transportRevision}/>
        </div>}
        {activeStep === 4 && <EvaluationStudio />}
        {activeStep === 5 && <FlowchartStudio />}
        {activeStep === 6 && <InferenceCenterStudio />}
      </main>

      {/* Docked Telemetry & Navigation Footer */}
      <WizardFooter />
      </div>

      {/* Global Industrial Fault Diagnostic Dialog */}
      <ErrorDiagnosticsModal />
      {firstRunOpen&&<WorkspaceDialog title="처음 시작하기" onClose={()=>setFirstRunOpen(false)}>
        <FirstRunStudio onClose={()=>setFirstRunOpen(false)} onDismiss={()=>void dismissFirstRun()}
          onOpenWorkspace={tab=>{setFirstRunOpen(false);setWorkspaceRequest(previous=>({tab,nonce:(previous?.nonce??0)+1}));}}/>
      </WorkspaceDialog>}
      {utility&&<WorkspaceDialog key={`${utility}:${transportRevision}`} title={utility==='tasks'?'작업 센터':'패키지·장치·설치·진단'} onClose={()=>setUtility(null)}>
        {utility==='tasks'?<TaskCenter initialOpen onNavigate={()=>{setUtility(null);}}/>:<ProductDeliveryWorkspace/>}
      </WorkspaceDialog>}
    </div>
  );
}
