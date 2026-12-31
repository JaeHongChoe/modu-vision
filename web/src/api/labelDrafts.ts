import type {
  ConvertRequest,
  DraftDecision,
  DraftDecisionResult,
  DraftEngines,
  DraftJob,
  DraftList,
  DraftPhoto,
  DraftRun,
  ExampleStatus,
  LabelDraft,
  SimilarRequest,
} from './generated';
import type { Http } from './http/client';

export type {
  DraftDecisionResult,
  DraftEngines,
  DraftJob,
  DraftList,
  DraftPhoto,
  DraftRun,
  ExampleStatus,
  LabelDraft,
  SimilarRequest,
};

/**
 * 라벨 초안 (backend/api/v2/label_drafts.py): 비슷한 곳 찾기, 박스를 영역으로, 확인한 사진으로 만든 초안,
 * 여러 사진의 초안을 한 번에 채택·제외. 초안은 사람이 채택하기 전까지 이름표가 아니다.
 */
export interface LabelDraftsApi {
  engines(project: string): Promise<DraftEngines>;
  list(project: string, limit?: number): Promise<DraftList>;
  photo(project: string, photoId: string): Promise<DraftPhoto>;
  similar(project: string, body: SimilarRequest): Promise<DraftRun>;
  convert(project: string, body: ConvertRequest): Promise<DraftPhoto>;
  examples(project: string): Promise<ExampleStatus>;
  startExamples(project: string, photoIds: string[]): Promise<DraftJob>;
  job(project: string, jobId: string): Promise<DraftJob>;
  cancel(project: string, jobId: string): Promise<DraftJob>;
  decide(project: string, body: DraftDecision): Promise<DraftDecisionResult>;
}

export function httpLabelDrafts(http: Http): LabelDraftsApi {
  const base = (p: string) => `/projects/${encodeURIComponent(p)}`;
  return {
    engines: (p) => http.get(base(p) + '/label-drafts/engines'),
    list: (p, limit = 100) => http.get(base(p) + '/label-drafts?limit=' + limit),
    photo: (p, f) => http.get(base(p) + '/photos/' + encodeURIComponent(f) + '/label-drafts'),
    similar: (p, b) => http.create('초안 만들기가', base(p) + '/label-drafts/similar', b),
    convert: (p, b) => http.create('초안 만들기가', base(p) + '/label-drafts/convert', b),
    examples: (p) => http.get(base(p) + '/label-drafts/examples'),
    startExamples: (p, photoIds) =>
      http.create('초안 만들기가', base(p) + '/label-drafts/examples', { photoIds }),
    job: (p, j) => http.get(base(p) + '/label-draft-jobs/' + encodeURIComponent(j)),
    cancel: (p, j) => http.post(base(p) + '/label-draft-jobs/' + encodeURIComponent(j) + '/cancel'),
    decide: (p, b) => http.post(base(p) + '/label-drafts/decide', b),
  };
}
