import { expectTypeOf, test } from 'vitest';
import type {
  DeletedModel,
  DiskReport,
  InspectionStatus,
  JobResponse,
  LabelPreview,
  PhotoPageResponse,
  ProjectResponse,
  ReportStatus,
  ArchivedInspection,
  DecisionPage,
  KeySummary,
  QueueJob,
  WebhookState,
} from './generated';
import type { InspectionRun } from './inspection';
import type { ServerJob, ServerPhotoPage, ServerProject } from './http/serverTypes';
import type * as Lifecycle from './lifecycle';
import type * as Exchange from './exchange';
import type * as Line from './line';
import type * as Gpu from './gpu';

/**
 * 화면이 쓰는 응답 타입이 서버가 선언한 타입(generated.ts)과 어긋나면 이 파일이 실패한다.
 * `npm test`(vitest typecheck)와 `npm run typecheck`가 모두 이 파일을 검사한다.
 *
 * 화면 타입 S의 필수 필드는 모두 서버 타입 G에 있어야 하고, G의 그 필드 타입이 S의 필드 타입에 들어가야 한다
 * (서버가 주는 값을 화면이 읽을 수 있다). 서버 쪽이 더 넓게 선언한 필드(자유 형식 객체 등)는
 * Skip에 이름을 적어 이유와 함께 남긴다 — 조용히 넘어가지 않는다.
 */
type RequiredKeys<S> = {
  [K in keyof S]-?: Record<never, never> extends Pick<S, K> ? never : K;
}[keyof S];
export type Mismatch<G, S, Skip extends PropertyKey = never> = {
  [K in RequiredKeys<S>]: K extends Skip
    ? never
    : K extends keyof G
      ? [G[K]] extends [S[K]]
        ? never
        : K
      : K;
}[RequiredKeys<S>];

// 시험이 시험으로서 의미 있는지: 일부러 어긋난 쌍은 잡아낸다.
test('어긋난 타입 쌍은 어긋난 필드 이름으로 드러난다', () => {
  type Server = { id: string; state: 'a' | 'b'; extra: number };
  type Screen = { id: string; state: 'a'; missing: string };
  expectTypeOf<Mismatch<Server, Screen>>().toEqualTypeOf<'state' | 'missing'>();
  expectTypeOf<Mismatch<Server, { id: string }>>().toEqualTypeOf<never>();
});

test('서버 선언과 같은 타입을 그대로 쓰는 화면 타입', () => {
  expectTypeOf<Lifecycle.DiskReport>().toEqualTypeOf<DiskReport>();
  expectTypeOf<Lifecycle.DeletedModel>().toEqualTypeOf<DeletedModel>();
  expectTypeOf<Lifecycle.InspectionArchive>().toEqualTypeOf<ArchivedInspection>();
  expectTypeOf<Lifecycle.ReportJob>().toEqualTypeOf<ReportStatus>();
  expectTypeOf<Exchange.LabelPreview>().toEqualTypeOf<LabelPreview>();
  expectTypeOf<Line.WebhookState>().toEqualTypeOf<WebhookState>();
  expectTypeOf<Line.KeySummary>().toEqualTypeOf<KeySummary>();
  expectTypeOf<Line.DecisionPage>().toEqualTypeOf<DecisionPage>();
  expectTypeOf<Gpu.QueueJob>().toEqualTypeOf<QueueJob>();
});

test('손으로 적은 서버 응답 타입이 서버 선언과 어긋나지 않는다', () => {
  // 폴더 검사 상태. 화면은 policy·watch를 좁힌 타입(InspectionPolicy·WatchSettings)으로 읽는다.
  // createdAt·folder·uploadedCount는 서버가 항상 보내는데(inspection.py setdefault) 스키마는 선택으로 선언하고,
  // classes는 스키마에 없다(색인 서명으로만 들어온다). audit 8-1에 백엔드 요청으로 적었다.
  type RunServerGaps = 'createdAt' | 'folder' | 'uploadedCount' | 'classes';
  expectTypeOf<
    Mismatch<InspectionStatus, InspectionRun, 'policy' | 'watch' | RunServerGaps>
  >().toEqualTypeOf<never>();
  // 프로젝트: 서버는 task를 문자열로, latestJob.kind를 문자열로 선언한다. 화면은 값 집합을 좁혀 읽는다.
  expectTypeOf<
    Mismatch<ProjectResponse, ServerProject, 'task' | 'latestJob'>
  >().toEqualTypeOf<never>();
  expectTypeOf<
    Mismatch<PhotoPageResponse, ServerPhotoPage, 'items' | 'counts'>
  >().toEqualTypeOf<never>();
  // 작업: kind·state는 서버가 문자열로 선언하고 projectId는 선택으로 선언한다. 화면은 좁혀 읽는다.
  expectTypeOf<
    Mismatch<JobResponse, ServerJob, 'kind' | 'state' | 'projectId'>
  >().toEqualTypeOf<never>();
});
