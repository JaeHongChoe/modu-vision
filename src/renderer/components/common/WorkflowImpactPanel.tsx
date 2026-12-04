import { useEffect, useRef, useState } from 'react';
import { useProjectStore } from '../../stores/useProjectStore';
import { recoveryStep } from '../wizard/workflowReadiness';
import { request } from '../../services/api';
import { useDeliveryScope } from '../runtime/useDeliveryScope';
import { AsyncAction } from './AsyncAction';
import { StatusBadge } from './StatusBadge';
import { WorkspaceDialog } from './WorkspaceDialog';
import { WorkspaceFeedback } from '../layout/WorkspaceFeedback';
import { WorkspaceSection } from '../layout/WorkspaceSection';

type Evidence = { state?: string; checkpoint_state?: string; data_state?: string; reason?: string; job_id?: string; version_id?: string; package_id?: string; evaluation_id?: string; revision_id?: string; name?: string };
type Impact = { models: Evidence[]; flows: Evidence[]; model_evaluations: Evidence[]; flow_evaluations: Evidence[]; approvals: Evidence[]; packages: Evidence[]; required_actions: string[] };
const actions: Record<string, string> = { review_data: '변경 라벨 검수', train_candidate: '후보 모델 학습 검토', evaluate_model: '모델 재평가', compare_fixed_cohort: '동일 시험 데이터로 비교', approve_model: '검토 후 모델 승인', evaluate_flow: '전체 플로우 재평가', export_package: '검증 후 패키지 다시 생성', verify_target: '대상 장치에서 실행 확인', verify_dataset_version: '학습 데이터 버전 확인', inspect_training_config: '저장된 학습 설정 확인', review_approval: '승인 근거 다시 검토', inspect_evidence: '원본 기록 확인' };
const states: Record<string, string> = { current: '현재 입력과 일치', changed: '변경됨', revalidation_required: '재검증 필요', unverified: '근거 확인 필요', different_source: '이전 데이터 원본 · 재사용 계보 확인 필요' };
const message = (cause: unknown) => cause instanceof Error ? cause.message : String(cause);

export function WorkflowImpactPanel() {
  const { scope, key, projectDir } = useDeliveryScope();
  const [open, setOpen] = useState(false);
  const [result, setResult] = useState<Impact | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const currentGeneration = useRef(0);
  useEffect(() => {
    setOpen(false); setResult(null); setError(''); setBusy(false);
    return () => { currentGeneration.current++; };
  }, [key]);
  const close = () => {
    currentGeneration.current++;
    setBusy(false); setOpen(false);
  };
  const refreshCurrent = async () => {
    const started = scope.current, generation = ++currentGeneration.current;
    const isCurrent = () => scope.current === started && currentGeneration.current === generation;
    setBusy(true); setError('');
    try { const value = await request<Impact>('/api/provenance/impact'); if (isCurrent()) setResult(value); }
    catch (cause) { if (isCurrent()) setError(message(cause)); }
    finally { if (isCurrent()) setBusy(false); }
  };
  const refresh = () => { void refreshCurrent(); };
  if (!projectDir) return null;
  const groups: [string, Evidence[]][] = result ? [['학습 모델', result.models], ['저장 플로우', result.flows], ['모델 평가', result.model_evaluations], ['승인 기록', result.approvals], ['배포 패키지', result.packages]] : [];
  return <section className="workspace-launcher shrink-0" aria-label="데이터·모델 변경 영향">
    <button type="button" className="workspace-button" aria-haspopup="dialog" aria-expanded={open} onClick={() => { setOpen(true); refresh(); }}>데이터·모델 변경 영향 확인</button>
    {open && <WorkspaceDialog title="데이터·모델 변경 영향" description="현재 입력과 과거 기록을 함께 확인하고, 필요한 검토 작업을 정리합니다." onClose={close}>
      <div className="workspace-stack">
        <div className="workspace-toolbar"><AsyncAction pending={busy} pendingLabel="확인 중…" onClick={refresh}>현재 입력 다시 확인</AsyncAction><p className="workspace-description">이전 결과는 보존됩니다. 데이터 수정 후 다시 확인하세요.</p></div>
        <WorkspaceSection title="현재 입력과 저장 이력" description="이미지·라벨·분할·체크포인트를 저장된 학습 버전과 비교합니다. 입력이 일치해도 품질 승인이나 현장 배포 검증을 뜻하지 않습니다.">
          {busy && <WorkspaceFeedback kind="loading" title="현재 입력을 확인하는 중…" />}
          {error && <WorkspaceFeedback kind="error" title="현재 입력을 비교하지 못했습니다." description={error}
            action={<AsyncAction pending={busy} onClick={() => void refreshCurrent()}>현재 입력 비교 다시 시도</AsyncAction>} />}
          {result && <div className="workspace-stack">
            {error && <p className="workspace-description">아래는 마지막 조회 결과입니다. 현재 입력을 다시 확인하세요.</p>}
            <div className="workspace-toolbar">{result.required_actions.length ? result.required_actions.map(action => <button key={action} className="workspace-button" onClick={()=>{close();void useProjectStore.getState().setStep(recoveryStep(action));}}>{actions[action] || action} → {recoveryStep(action)}단계</button>) : <p className="workspace-description">확인한 기록에서 추가 작업이 발견되지 않았습니다. 아래 근거의 확인 상태를 함께 보세요.</p>}</div>
            <div className="workspace-grid">{groups.map(([title, rows]) => <details key={title} className="workspace-record workspace-disclosure"><summary>{title} · {rows.length}</summary>
              <ul className="workspace-records">{rows.map((row, index) => <li key={index}><strong>{row.name || row.job_id || row.version_id || row.evaluation_id || row.revision_id || row.package_id}</strong><p><StatusBadge tone={row.state === 'current' ? 'success' : 'neutral'}>{row.state ? states[row.state] || row.state : `모델 ${states[row.checkpoint_state || 'unverified']} · 데이터 ${states[row.data_state || 'unverified']}`}</StatusBadge></p>{row.reason && <p className="workspace-description">{row.reason}</p>}</li>)}</ul>
              {!rows.length && <p className="workspace-description">저장 기록 없음</p>}
            </details>)}</div>
            <p className="workspace-description">전체 플로우 평가 {result.flow_evaluations.length}건의 상세 근거는 5단계의 전체 플로우 평가에서 확인하세요.</p>
          </div>}
        </WorkspaceSection>
      </div>
    </WorkspaceDialog>}
  </section>;
}
