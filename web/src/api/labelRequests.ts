import type {
  LabelChanges,
  LabelProposal,
  LabelRequestInput,
  LabelRequestPage,
  LabelRequestsCreated,
  LabelRequestView,
  OriginalLabel,
  PhotoLabelCheck,
  RecordedMisses,
} from './generated';
import type { Http } from './http/client';
import { SERVER_PAGE } from './serverPage';

export type {
  LabelChanges,
  LabelProposal,
  LabelRequestInput,
  LabelRequestPage,
  LabelRequestView,
  OriginalLabel,
  PhotoLabelCheck,
  RecordedMisses,
};

/** 한 번에 읽는 요청 수. 서버는 기다리는 요청을 먼저, 최근 것부터 돌려준다. */
export const REQUEST_PAGE = SERVER_PAGE;

/** 오판정 사진의 이름표를 다른 사람에게 확인받는 일. 서버가 제공할 때만 Api.labelRequests가 있다. */
export interface LabelRequestsApi {
  /** 한 장의 지금 이름표, 고를 수 있는 제안, 마지막 요청 */
  photo(projectId: string, photoId: string): Promise<PhotoLabelCheck>;
  list(
    projectId: string,
    state: 'open' | 'decided' | 'all',
    limit: number,
    offset?: number,
    /** 이 사진의 요청만 */
    photoId?: string,
  ): Promise<LabelRequestPage>;
  ask(projectId: string, input: LabelRequestInput): Promise<LabelRequestsCreated>;
  withdraw(projectId: string, requestId: string, note: string): Promise<LabelRequestView>;
}

export function labelRequestsHttp(http: Http): LabelRequestsApi {
  const base = (id: string) => '/projects/' + encodeURIComponent(id) + '/label-requests';
  return {
    photo: (id, photo) => http.get(base(id) + '/photo/' + encodeURIComponent(photo)),
    list: (id, state, limit, offset = 0, photoId) =>
      http.get(
        `${base(id)}?state=${state}&limit=${limit}&offset=${offset}` +
          (photoId === undefined ? '' : '&photoId=' + encodeURIComponent(photoId)),
      ),
    ask: (id, input) => http.post(base(id), input),
    withdraw: (id, request, note) =>
      http.post(`${base(id)}/${encodeURIComponent(request)}/withdraw`, { note }),
  };
}
