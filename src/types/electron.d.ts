export interface BackendStatus {
  port: number | null;
  healthy: boolean;
  pid: number | null;
  helper?: {pid:number|null;state:'ready'|'unavailable'};
  device?: string;
  deviceName?: string;
}

export interface CrashEventData {
  exitCode: number | null;
  signal: string | null;
  recentStderr: string[];
  recentStdout: string[];
  restartsAttempted: number;
  message: string;
}

export interface ElectronAPI {
  getDistributionStatus:()=>Promise<DistributionState>;
  configureUpdateChannel:(configuration:UpdateChannel|null)=>Promise<DistributionState>;
  checkForUpdate:()=>Promise<DistributionState>;
  downloadUpdate:()=>Promise<ManualDelivery>;
  verifyOfflineUpdate:()=>Promise<ManualDelivery|null>;
  getSharedConnection:()=>Promise<SharedConnection|null>;
  loginSharedServer:(input:{server_url:string;username:string;password:string})=>Promise<SharedConnection>;
  selectSharedProject:(projectId:string)=>Promise<SharedConnection>;
  disconnectSharedServer:()=>Promise<void>;
  getBackendPort: () => Promise<number | null>;
  getBackendStatus: () => Promise<BackendStatus>;
  selectFolder: (options?: { title?: string; defaultPath?: string }) => Promise<string | null>;
  selectFile: (options?: {
    title?: string;
    defaultPath?: string;
    filters?: Array<{ name: string; extensions: string[] }>;
  }) => Promise<string | null>;
  openExternal: (urlOrPath: string) => Promise<boolean>;
  onBackendStatusChange: (callback: (status: BackendStatus) => void) => () => void;
  onBackendCrashed: (callback: (data: CrashEventData) => void) => () => void;
  platform: 'darwin' | 'win32' | 'linux';
  /** The built-in assistant (main process only holds keys and calls providers); absent in a browser and in older shims. */
  assistant?: AssistantBridge;
}

/** Built-in assistant contract (docs/product-direction-easy-labeling-agent.md §4). The renderer never receives a key:
 *  only whether one is stored. Provider calls run in the Electron main process. */
export type AssistantApiKeyProviderId = 'openai-compatible' | 'anthropic';
export type AssistantProviderId = AssistantApiKeyProviderId | 'chatgpt';
/** OpenAI-compatible request format: Chat Completions or Responses. */
export type AssistantApiFormat = 'chat' | 'responses';
export type AssistantReasoningEffort = 'none'|'minimal'|'low'|'medium'|'high'|'xhigh'|'max'|'ultra';
export interface AssistantModelCapabilities {imageInput:boolean|null;reasoningEfforts:AssistantReasoningEffort[]|null;source:'catalog'|'verified_contract'|'unknown';verifiedAt?:string}
export interface AssistantModel {id:string;label:string;capabilities?:AssistantModelCapabilities}
export interface AssistantProviderPublic {provider:AssistantProviderId;baseUrl:string;model:string;format:AssistantApiFormat|null;hasKey:boolean;supportsImages:boolean;label:string;ready?:boolean;connectionAuthority?:string;capabilities?:AssistantModelCapabilities}
export interface AssistantChatgptAccount {recordId:string;label:string;model:string;signedIn:boolean;planUsageEnabled:boolean;planUsageAcknowledged?:boolean;usagePaused?:boolean;capabilities?:AssistantModelCapabilities}
export interface AssistantChatgptRecoveryState {available:boolean;reason:'none'|'active_owner'|'unverifiable_owner'|'unsafe_store'|'closed'|'encryption_unavailable'|'stale_owner'|'unavailable_authority';ticket?:string}
export interface AssistantChatgptState {accounts:AssistantChatgptAccount[];active:string|null;encryptionAvailable:boolean;status:'idle'|'waiting'|'exchanging'|'connected'|'error';error?:AssistantError;remoteRevocationConfirmed?:boolean;authority?:string;recovery?:AssistantChatgptRecoveryState}
export interface AssistantConfigState {providers:AssistantProviderPublic[];active:AssistantProviderId|null;encryptionAvailable:boolean;chatgpt?:AssistantChatgptState}
export interface AssistantProviderInput {provider:AssistantApiKeyProviderId;baseUrl:string;model:string;format?:AssistantApiFormat;supportsImages:boolean;
  /** Sent once from the key field straight to the main process; never returned. */ key?:string;activate?:boolean}
export interface AssistantToolSpec {name:string;description:string;parameters:Record<string,unknown>}
export interface AssistantToolCall {id:string;name:string;arguments:Record<string,unknown>;argumentsError?:boolean}
export type AssistantMessage =
  | {role:'user';text:string}
  | {role:'assistant';text:string;toolCalls?:AssistantToolCall[];
     /** The provider's own blocks for this turn (Anthropic thinking/tool_use), sent back unchanged; opaque here. */ replay?:unknown}
  | {role:'tool';toolCallId:string;name:string;content:string;isError?:boolean};
export interface AssistantImageInput {grantId:string;imageIdentity:string;mediaType:'image/png'|'image/jpeg'|'image/webp';base64:string}
export interface AssistantSendInput {requestId:string;context:Record<string,unknown>;messages:AssistantMessage[];tools:AssistantToolSpec[];image?:AssistantImageInput;reasoningEffort?:AssistantReasoningEffort}
export type AssistantErrorCode = 'no_provider'|'no_key'|'storage_unavailable'|'bad_key'|'forbidden'|'billing'|'not_found'|'bad_request'
  |'rate_limited'|'overloaded'|'server'|'network'|'timeout'|'cancelled'|'bad_response'|'invalid_input'|'image_refused';
export interface AssistantErrorDiagnostics {providerCode?:string;param?:string;bodyShape:'error_object'|'oauth_error'|'detail'|'other'|'response_error'|'stream_error'}
export interface AssistantError {code:AssistantErrorCode;reason:string;action:string;status?:number;requestId?:string;detail?:string;diagnostics?:AssistantErrorDiagnostics}
export type AssistantSendResult =
  | {ok:true;text:string;toolCalls:AssistantToolCall[];replay?:unknown;stop:'end'|'tool'|'length';requestId?:string}
  | {ok:false;error:AssistantError};
export type AssistantModelList = {ok:true;models:AssistantModel[]} | {ok:false;error:AssistantError};
export type AssistantImageGrant = {ok:true;grantId:string;message:string;providerLabel:string;expiresAt:number} | {ok:false;error:AssistantError};
export interface AssistantBridge {
  getState:()=>Promise<AssistantConfigState>;
  saveProvider:(input:AssistantProviderInput)=>Promise<AssistantConfigState>;
  removeKey:(provider:AssistantProviderId)=>Promise<AssistantConfigState>;
  removeProvider:(provider:AssistantProviderId)=>Promise<AssistantConfigState>;
  setActive:(provider:AssistantProviderId)=>Promise<AssistantConfigState>;
  listModels:(provider:AssistantProviderId)=>Promise<AssistantModelList>;
  send:(input:AssistantSendInput)=>Promise<AssistantSendResult>;
  cancel:(requestId:string)=>Promise<boolean>;
  /** Step one of an image question: names the provider for the person's confirmation; no pixels move yet. */
  imageIntent:(input:{fileName:string;imageIdentity:string;context?:Record<string,unknown>})=>Promise<AssistantImageGrant>;
  /** Arms the run-id header on the one backend write a confirmed tool makes; endRun disarms it. */
  beginRun:(runId:string,tool:string)=>Promise<boolean>;
  endRun:(runId:string)=>Promise<void>;
  /** Optional in older desktop bridges. Tokens and authorization URLs never cross IPC. */
  chatgpt?: {
    begin:(input:{termsAccepted:true;recordId?:string;label?:string;enablePlanUsage?:true})=>Promise<AssistantConfigState>;
    acknowledgePlanUsage:(recordId:string)=>Promise<AssistantConfigState>;
    resumeUsage:(recordId:string)=>Promise<AssistantConfigState>;
    recover:(input:{ticket:string;confirmed:true})=>Promise<AssistantConfigState>;
    cancel:()=>Promise<AssistantConfigState>;
    selectAccount:(recordId:string|null)=>Promise<AssistantConfigState>;
    selectModel:(recordId:string,model:string)=>Promise<AssistantConfigState>;
    signOut:(recordId:string)=>Promise<AssistantConfigState>;
  };
}

export interface NativeSignature {status:'verified'|'unsigned'|'invalid'|'unavailable'|'development';reason:string;publisher?:string;platform:string;checked_at:string}
export interface UpdateChannel {channel:'stable'|'beta';manifest_url:string}
export interface UpdateRelease {version:string;channel:'stable'|'beta';platform:string;arch:string;url:string;sha256:string;size:number}
export interface DeliveryRecovery {schema_version:1;status:string;manifest_sha256:string;candidate_sha256:string;installed_sha256:string|null;candidate_path?:string;version:string;checked_at:string;error?:string}
export interface DistributionBackend {status:'development'|'inventory_bound'|'missing'|'invalid';build_identity_sha256?:string;executable_sha256?:string;startup_acceptance?:'passed'|'unverified';signature?:NativeSignature;offline?:{network_downloads_required_for_uncached_training:boolean;inference_requires_exported_package_weights:boolean;optional_features_unavailable:string[]};prerequisites:string[];reason?:string}
export interface DistributionState {backend?:DistributionBackend;app_version:string;version_source:'electron';platform:string;architecture:string;signature:NativeSignature;update:{configured:boolean;configuration:UpdateChannel|null;status:'not_configured'|'configured'|'available'|'up_to_date';release:UpdateRelease|null;automatic_update_available:false;prerequisite:string;recovery?:DeliveryRecovery|null}}
export interface ManualDelivery {offline?:boolean;artifacts_verified?:number;version:string;path:string;sha256:string;integrity_verified:true;signature:NativeSignature;publisher_matches_installed:boolean;handoff_ready:boolean;prerequisite:string}


export interface SharedConnection {server_url:string;transport_url?:string;remote_id?:string;authority_epoch?:number;expires_at:number;user:{id:string;username:string;administrator:boolean|number};project_id?:string}

declare global {
  interface Window {
    /** The desktop preload bridge; absent in a plain browser. Components use services/hostAdapter.ts instead. */
    api?: ElectronAPI;
  }
}
