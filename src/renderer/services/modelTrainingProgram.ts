import { request, type JobObservation } from './api';
import {workflowError} from './datasetWorkflow';
import type {PatchRecipe} from '../components/flowchart/flowchartGraph';

export type ModelFamily = 'classification' | 'segmentation' | 'detection' | 'anomaly' |
  'patch_classification' | 'ocr' | 'rotated_detection' | 'rotation' | 'defect_gan' | 'enhancement';
export type LocalTrainingDevice = 'cpu' | 'mps' | 'cuda';
export type PreparedDataset = {dataset_path: string; sample_count?: number; patch_count?: number;
  patch_size?: number; stride?: number; classes?: string[]; normal_class?: string;
  provenance: {split_counts?: Record<string, number>; source_dataset_path?: string; dataset_sha256?: string}};
export type PatchSample={sample_index:number;sample_count:number;source_relative_path:string;source_sha256:string;box:number[];label:string;split:string;source_size:number[];patch_size:number;stride:number;preview_only:true;original_base64:string;patch_base64:string};
export type PatchPrediction={decision:'FAIL'|'PASS';recipe:PatchRecipe;ng_count:number;patch_count:number;ng_fraction:number;max_defect_score:number;source_sha256:string;model_sha256:string;source_size:number[];original_base64:string;score_map_base64:string;score_map_definition:string;patches:Array<{box:number[];defect_score:number;decision:string;predicted_class:string}>};
export type FamilyModel = {job_id: string; checkpoint_path?: string; metadata: Record<string, unknown> & {dataset_path?: string; source_dataset_path?: string;training_provenance?:{family_dataset_path?:string}}};
export type ProgramJob = {execution_job_id?:string;model_id?:string;compute_profile_id?:string;job_id: string; status: string; task?: string; dataset_path?: string; source_dataset_path?: string;
  observation?: JobObservation;
  epoch?: number; epochs?: number; current_epoch?: number; total_epochs?: number; loss?: number;
  current_train_loss?: number; output_dir?: string; error?: string | {message?: string};
  training_provenance?: {labelset_id?: string}; result?: Record<string, unknown>};
export type TrialCapability = {architectures: string[]; metric_key: string; direction: 'min' | 'max';
  search_defaults: Record<string, Array<string | number>>; prepared_input: boolean; architecture_key?: string};
export type MeasuredTrial = {trial_id: string; config: Record<string, unknown>; status: string; metrics: Record<string, number>;
  latency_ms?: number; latency_scope?: string; objective?: number; checkpoint_path?: string; checkpoint_sha256?: string; error?: string;
  progress?:{epoch?:number;epochs?:number;batch?:number;batches?:number;loss?:number}};
export type AutomatedTrainingJob = {search_id: string; task: ModelFamily; status: string; mode: string;compute_profile_id?:string;
  dataset_path: string; source_dataset_path?: string; created_at: number; trials: MeasuredTrial[]; winner?: MeasuredTrial;
  training_provenance?: {labelset_id?: string}; stop_reason?: string; error?: string; epochs_consumed?: number; duration_seconds?: number; device?: string; memory_scope?:string; memory_used_mb?:number; budget?: {max_trials:number;max_total_epochs:number;max_seconds:number;max_memory_mb?:number}};

const post = <T>(path: string, body: unknown) => request<T>(path, {method: 'POST', body: JSON.stringify(body)});
// A job in any of these states is still working (a server job also transfers and syncs); a new start waits for it.
export const activeProgramJob = (status: string) => ['queued', 'preparing', 'transferring', 'running', 'stopping', 'cancelling', 'syncing'].includes(status);
export const programError = (cause: unknown) => cause instanceof Error ? cause.message
  : typeof cause === 'string' ? cause : workflowError(cause);

export const modelTrainingProgram = {
  automated: {
    capabilities: () => request<{tasks: Partial<Record<ModelFamily, TrialCapability>>}>('/api/automated-training/capabilities'),
    jobs: () => request<{jobs: AutomatedTrainingJob[]}>('/api/automated-training/jobs'),
    status: (search_id: string) => request<AutomatedTrainingJob>(`/api/automated-training/jobs/${encodeURIComponent(search_id)}`),
    cancel: (search_id: string) => post<AutomatedTrainingJob>(`/api/automated-training/jobs/${encodeURIComponent(search_id)}/cancel`, {}),
    start: (options: {task: ModelFamily; dataset_path: string; family_dataset_path?: string; device: LocalTrainingDevice;
      mode: 'quick' | 'search' | 'fast_retrain'; epochs_per_trial: number; parent_job_id?: string;compute_profile_id?:string;seed?:number;reuse_search_id?:string;
      objective: 'val_loss' | 'loss_latency'; latency_weight: number;
      budget: {max_trials: number; max_total_epochs: number; max_seconds: number;max_memory_mb?:number};
      search_space: Record<string, Array<string | number>>; base_config: Record<string, unknown>}) => post<AutomatedTrainingJob>('/api/automated-training/start', {...options, background: true}),
  },
};
