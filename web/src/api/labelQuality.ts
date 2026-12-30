import type {
  AgreementBox,
  AgreementRegion,
  DefectBookView,
  DefectClassEntry,
  DefectReferenceView,
  ExpertAnswer,
  ExpertAnswers,
  ExpertQuestion,
  ExpertQuestions,
  LabelAgreementInput,
  LabelAgreementView,
  LabelCheckPhoto,
  LabelChecksWaiting,
  LabelCheckView,
  LabelClassAgreement,
  LabelQualityView,
  LabellerStat,
  PhotoSearchPage,
  SecondLabelInput,
} from './generated';
import type { Http } from './http/client';
import { photoFromServer } from './http/mapping';
import type { ServerPhoto } from './http/serverTypes';
import type { Photo } from './types';

export type {
  AgreementBox,
  AgreementRegion,
  DefectBookView,
  DefectClassEntry,
  DefectReferenceView,
  ExpertAnswer,
  ExpertAnswers,
  ExpertQuestion,
  ExpertQuestions,
  LabelAgreementInput,
  LabelAgreementView,
  LabelCheckPhoto,
  LabelChecksWaiting,
  LabelCheckView,
  LabelClassAgreement,
  LabelQualityView,
  LabellerStat,
  SecondLabelInput,
};

/** 반려 사유 코드 (서버 label_quality.Reason과 같다) */
export const REJECT_REASONS = [
  'missed_defect',
  'extra_label',
  'wrong_class',
  'inaccurate_region',
  'definition_mismatch',
  'unclear_photo',
  'other',
] as const;
export type RejectReason = (typeof REJECT_REASONS)[number];
export type ReferenceKind = DefectReferenceView['kind'];

/**
 * 라벨 품질: 두 번째 확인의 독립 라벨과 종류별 일치 점수, 라벨러별 작업량, 불량 정의서.
 * 서버가 제공할 때만 Api.labelQuality가 있다.
 */
export interface LabelQualityApi {
  /** 맡은 두 번째 확인 항목. 독립 라벨을 내기 전에는 먼저 라벨을 주지 않는다. */
  check(projectId: string, item: string): Promise<LabelCheckView>;
  submit(projectId: string, input: SecondLabelInput): Promise<LabelCheckView>;
  /** 내 표시에만 있는 불량을 이름표에 더하거나 틀렸다고 답하면서 동의한다 (한 요청으로 저장한다) */
  agree(projectId: string, input: LabelAgreementInput): Promise<unknown>;
  /** 사진 한 장의 질문과 답. 사진을 정하지 않으면 답을 기다리는 모든 질문 */
  questions?(projectId: string, photoId?: string): Promise<ExpertQuestions>;
  /** 내가 묻고 아직 읽지 않은 답 (볼 수 있는 모든 프로젝트를 한 번에) */
  expertAnswers?(projectId: string): Promise<ExpertAnswers>;
  answerRead?(projectId: string, item: string): Promise<unknown>;
  /** 두 사람 확인을 켤 때 다른 사람의 확인을 기다릴 이름표 수 */
  checksWaiting?(projectId: string): Promise<LabelChecksWaiting>;
  stats(projectId: string, days: number): Promise<LabelQualityView>;
  setThreshold(
    projectId: string,
    agreementThreshold: number,
    expectedAgreementThreshold?: number,
  ): Promise<unknown>;
  book(projectId: string): Promise<DefectBookView>;
  referencePage(
    projectId: string,
    name: string,
    cursor: string | null,
    limit: number,
    signal: AbortSignal,
    tag?: string,
  ): Promise<{ photos: Photo[]; matched: number; nextCursor: string | null }>;
  editClass(
    projectId: string,
    cls: string,
    text: { definition: string; criteria: string; expectedVersion: number },
  ): Promise<DefectBookView>;
  addReference(
    projectId: string,
    cls: string,
    ref: { photoId: string; kind: ReferenceKind; caption: string },
  ): Promise<DefectBookView>;
  removeReference(projectId: string, refId: string): Promise<DefectBookView>;
  removeClass(projectId: string, cls: string, expectedVersion?: number): Promise<DefectBookView>;
}

export function labelQualityHttp(http: Http): LabelQualityApi {
  const base = (id: string) => '/projects/' + encodeURIComponent(id);
  const put = <T>(path: string, body: unknown) =>
    http.json<T>(path, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
  return {
    check: (id, item) =>
      http.get(base(id) + '/review/label-check?item=' + encodeURIComponent(item)),
    submit: (id, input) => http.post(base(id) + '/review/label-check', input),
    agree: (id, input) => http.post(base(id) + '/review/label-check/agree', input),
    questions: (id, photoId) =>
      http.get(
        base(id) +
          '/review/questions' +
          (photoId === undefined ? '' : '?photoId=' + encodeURIComponent(photoId)),
      ),
    expertAnswers: (id) => http.get(base(id) + '/review/questions/answers'),
    answerRead: (id, item) => http.post(base(id) + '/review/questions/read', { item }),
    checksWaiting: (id) => http.get(base(id) + '/label-quality/waiting'),
    stats: (id, days) => http.get(base(id) + '/label-quality?days=' + days),
    setThreshold: (id, agreementThreshold, expectedAgreementThreshold) =>
      put(base(id) + '/label-quality/settings', { agreementThreshold, expectedAgreementThreshold }),
    book: (id) => http.get(base(id) + '/defect-book'),
    async referencePage(id, name, cursor, limit, signal, tag) {
      const page = await http.json<PhotoSearchPage>(base(id) + '/photo-search', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          filter: { ...(name ? { q: name } : {}), ...(tag ? { tags: [tag] } : {}) },
          cursor,
          limit,
          withIds: false,
        }),
        signal,
      });
      return {
        photos: page.items.map((raw) => {
          const photo = raw as unknown as ServerPhoto;
          return photoFromServer(photo, photo.thumbnailUrl);
        }),
        matched: page.matched,
        nextCursor: page.nextCursor ?? null,
      };
    },
    editClass: (id, cls, text) =>
      put(base(id) + '/defect-book/classes?cls=' + encodeURIComponent(cls), text),
    addReference: (id, cls, ref) =>
      http.create(
        '기준 사진 등록이',
        base(id) + '/defect-book/classes/references?cls=' + encodeURIComponent(cls),
        ref,
      ),
    removeReference: (id, refId) =>
      http.delete(base(id) + '/defect-book/references/' + encodeURIComponent(refId)),
    removeClass: (id, cls, expectedVersion) =>
      http.delete(
        base(id) +
          '/defect-book/classes?cls=' +
          encodeURIComponent(cls) +
          (expectedVersion === undefined ? '' : '&expectedVersion=' + expectedVersion),
      ),
  };
}
