import {request} from './api';
import type {AnnotationItem} from '../types';
export type DerivedDatasetBranch = {version_id:string;name:string;created_at:string;actor:string;source_dataset_path:string;parent_source_dataset_path:string;record_sha256:string;adopted:unknown[];fixed_test_records:unknown[];fixed_test_sha256:string;review_policy_sha256:string;training_readiness:string};
export interface DiagnosticItem {image_uuid:string;file_path:string;relative_path:string;source_sha256:string;revision:number;issues:string[];blur_score?:number;dark_fraction?:number;bright_fraction?:number;split:string;current_split?:string}
export interface DataDiagnostic {decision:'ready'|'needs_review';stale?:boolean;items:DiagnosticItem[];issue_counts:Record<string,number>;near_duplicates:{images:string[];distance:number;exact_bytes:boolean;cross_split:boolean;splits:string[];current_cross_split?:boolean;current_splits?:string[]}[];summary:{total:number;labeling:Record<string,{count:number;ratio:number}>;assignments:Record<string,{count:number;ratio:number}>;classes?:Record<string,{count:number;ratio:number}>};task_schema?:{task:string;valid_count:number;invalid_count:number;train_defect_named?:number;items:{relative_path:string;valid:boolean;error:string|null}[];limits:string};measurement_limits:string}
export interface DerivedVersion {id:string;parent_id:string|null;source_path:string;source_sha256:string;derived_sha256:string;created_at:number;actor:string;operation:Record<string,unknown>;size:[number,number];annotations:AnnotationItem[];file_path:string;dataset_path:string;image_url:string;omitted_annotation_ids:string[];review_revision?:number;review?:{decision:'approve'|'reject';actor:string;note:string;derived_sha256:string}|null}
export interface LabelQualityAnalysis {id:string;analysis_sha256:string;evaluation_id:string;advisory_only:true;group_independence:'unverified';basis_changed:boolean;algorithm:{name:string;contract:string;upstream_version:string};items:LabelQualityEvidence[]}
export interface LabelQualityEvidence {quality_score:number;given_class:string;predicted_class:string;analysis_id?:string;analysis_sha256?:string;basis_changed?:boolean}
export interface SavedReviewQueue {mode?:'priority'|'label_quality';basis_changed?:boolean;advisory_only?:boolean;group_independence?:'unverified';id:string;revision:number;cursor:number;created_at:number;stale?:boolean;error?:string;origin:{analysis_id?:string;analysis_sha256?:string;evaluation_id?:string;comparison_id?:string;job_id:string|null;step:4;evidence_sha256:string};scope:{source:string;task:string;labelset_id:string};items:(Partial<LabelQualityEvidence>&{relative_path:string;file_path:string;source_sha256:string;reasons:string[];priority:number;state:'pending'|'reviewed'|'skipped'})[]}
export interface ReviewEvaluation {label_quality_available?:boolean;id:string;kind:'evaluation'|'comparison';evaluation_id?:string;comparison_id?:string;created_at:number;job_id:string|null;sample_count:number}
type WorkbenchScope={projectDir:string|null;transportRevision?:number;selectedProfileId?:string|null;apiTransportIdentity?:string;task?:string;project?:{id?:string;task?:string;source_dataset_dir?:string|null;active_labelset_id?:string}|null};
export function dataWorkbenchPersistenceScope(state:WorkbenchScope):string{return JSON.stringify([state.projectDir,state.project?.id,state.project?.task||state.task,state.project?.source_dataset_dir,state.project?.active_labelset_id||'default',state.apiTransportIdentity||'local',state.selectedProfileId||'local']);}
export function dataWorkbenchScope(state:WorkbenchScope):string{return JSON.stringify([dataWorkbenchPersistenceScope(state),state.transportRevision||0]);}
const post=(body:unknown):RequestInit=>({method:'POST',body:JSON.stringify(body)});
export const dataWorkbench={
 savedDiagnostics:()=>request<DataDiagnostic|{report:null}>('/api/data-workbench/diagnostics'),
 diagnose:(thresholds:{blur_threshold:number;exposure_fraction:number;near_distance:number})=>request<DataDiagnostic>('/api/data-workbench/diagnostics',post(thresholds)),
 derivedHistory:(imagePath:string)=>request<{versions:DerivedVersion[]}>(`/api/data-workbench/derived?image_path=${encodeURIComponent(imagePath)}`),
 derive:(body:{image_path:string;expected_sha256:string;expected_revision:number;actor:string;operation:Record<string,unknown>;parent_id?:string})=>request<DerivedVersion>('/api/data-workbench/derived',post(body)),
 reviewDerived:(row:DerivedVersion,actor:string,decision:'approve'|'reject',note:string)=>request<DerivedVersion>(`/api/data-workbench/derived/${encodeURIComponent(row.id)}/review`,post({expected_revision:row.review_revision||0,actor,decision,note})),
 adoptDerived:(version_ids:string[],actor:string,name:string)=>request<DerivedDatasetBranch>('/api/data-workbench/derived-adoptions',post({version_ids,actor,name})),
 derivedAdoptions:()=>request<{versions:DerivedDatasetBranch[]}>('/api/data-workbench/derived-adoptions'),
 derivedAdoption:(id:string)=>request<DerivedDatasetBranch>(`/api/data-workbench/derived-adoptions/${encodeURIComponent(id)}`),
 derivedParent:(id:string)=>request<{source_dataset_path:string}>(`/api/data-workbench/derived-adoptions/${encodeURIComponent(id)}/parent`),
 analyzeLabelQuality:(evaluation_id:string)=>request<LabelQualityAnalysis>('/api/data-workbench/label-quality-analyses',post({evaluation_id})),
 labelQualityAnalysis:(id:string)=>request<LabelQualityAnalysis>(`/api/data-workbench/label-quality-analyses/${encodeURIComponent(id)}`),
 createLabelQualityQueue:(analysis_id:string,top_n=100)=>request<SavedReviewQueue>('/api/data-workbench/review-queues',post({analysis_id,mode:'label_quality',top_n})),
 queues:()=>request<{queues:SavedReviewQueue[]}>('/api/data-workbench/review-queues'),
 queue:(id:string)=>request<SavedReviewQueue>(`/api/data-workbench/review-queues/${encodeURIComponent(id)}`),
 evaluations:()=>request<{evaluations:ReviewEvaluation[]}>('/api/data-workbench/review-evaluations'),
 createQueue:(source:ReviewEvaluation,threshold:number,margin:number)=>request<SavedReviewQueue>('/api/data-workbench/review-queues',post({[source.kind==='comparison'?'comparison_id':'evaluation_id']:source.id,threshold,margin})),
 advance:(queue:SavedReviewQueue,state:'reviewed'|'skipped',actor:string)=>request<SavedReviewQueue>(`/api/data-workbench/review-queues/${encodeURIComponent(queue.id)}/advance`,post({expected_revision:queue.revision,relative_path:queue.items[queue.cursor].relative_path,state,actor})),
};
