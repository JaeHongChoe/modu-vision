import type {
  DecisionGuard,
  InspectionCopy,
  InspectionPolicy,
  InspectionRow,
  InspectionRowPage,
  InspectionRowQuery,
  InspectionRun,
  InspectionSource,
  InspectionState,
  InspectionVerdict,
  WatchSettings,
} from '../inspection';
import { canDecide } from '../../domain/inspection';
import { friendlyMessage } from '../errors';
import { buildZip } from '../../domain/zip';
import type { FieldRow, Stream } from './fieldEvidence';
import { ApiError, type TaskKind } from '../types';
import { PATCH_H, PATCH_W, fakeCandidates } from './patch';
import { photoDataUrl } from './photoArt';

/** 가짜 검사 한 번. 사진마다 판정은 번호로 정해진다 (시험에서 같은 결과가 나오게). */
interface FakeRun {
  id: string;
  projectId: string;
  modelId: string;
  total: number;
  /** 서버가 처리를 마친 사진 수 */
  processed: number;
  state: InspectionState;
  rows: InspectionRow[];
  timer?: ReturnType<typeof setInterval>;
  names: string[];
  createdAt: string;
  folder: string | null;
  uploadedCount: number | null;
  /** 검사 기준이 바뀌면 달라지는 값 (시험에서 오래된 기준을 흉내 내려고 바꿀 수 있다) */
  policyRevision: string;
  /** 접수 때 고정한 기준 */
  policy: InspectionPolicy;
  /** 실험용 패치 모델로 검사한다 */
  patch: boolean;
  /** 접수 때의 자동 합격 보류 사유 */
  held: string | null;
  /** 폴더 감시 설정. 감시는 사진이 계속 들어와 스스로 끝나지 않는다. */
  watch: WatchSettings | null;
  paused: boolean;
  /** 같은 프로젝트의 이전 검사 (그 판정을 이어받는 시험 장면) */
  carryFrom: string | null;
  /** 현장 근거를 따르는 검사 (가짜 장면 record=field). 접수 때의 보류 여부·처음 연 적·표본 간격 */
  field: FieldMode | null;
  /** 현장 근거: 사진마다 모델이라면 합격시켰을까 (화면에는 보내지 않는다) */
  wouldPass: Map<number, boolean>;
  /** 확정·되돌리기 기록 (감사 기록의 흉내) */
  audit: {
    rowId: number;
    event: 'decision' | 'undo';
    before: string | null;
    after: string | null;
  }[];
}

const RESULT_BY: ((n: number) => { verdict: InspectionVerdict; reason?: string; score: number })[] =
  [
    // 13번째마다 처리 실패(재검, 합격으로 세지 않음), 7번째마다 불합격, 5번째마다 확신이 낮은 재검
    (n) =>
      n % 13 === 0
        ? { verdict: 'REVIEW', reason: 'processing_failed', score: 0 }
        : n % 7 === 0
          ? { verdict: 'NG', score: 0.88 }
          : n % 5 === 0
            ? { verdict: 'REVIEW', reason: 'low_confidence', score: 0.5 }
            : { verdict: 'OK', score: 0.06 },
  ];

export function fakeRows(
  task: TaskKind,
  n: number,
  names: string[],
  upTo: number,
  patch = false,
  /** 자동 합격 보류 사유. 있으면 서버처럼 합격 판정을 재검으로 보낸다. */
  held: string | null = null,
): InspectionRow[] {
  const rows: InspectionRow[] = [];
  for (let id = 1; id <= upTo && id <= n; id++) {
    const r = (
      RESULT_BY[0] as (n: number) => { verdict: InspectionVerdict; reason?: string; score: number }
    )(id);
    const row: InspectionRow = {
      id,
      name: names[id - 1] ?? `IMG_${String(id).padStart(4, '0')}.jpg`,
      verdict: r.verdict,
      score: r.score,
      confidence: r.reason === 'processing_failed' ? null : r.verdict === 'NG' ? 0.92 : 0.64,
      decision: null,
      reviewer: null,
      reviewedAt: null,
      decisionRevision: 0,
      ...(r.reason ? { reason: r.reason } : {}),
      ...(r.reason === 'processing_failed' ? { processingError: 'processing_failed' } : {}),
    };
    if (patch) {
      // 실험용 패치 모델: 자동 합격을 보류하므로 합격은 없다. 불합격 사진에는 위치 후보가 있다.
      row.candidates = r.verdict === 'NG' ? fakeCandidates(7000 + id) : [];
      row.width = PATCH_W;
      row.height = PATCH_H;
      if (r.verdict === 'OK') {
        row.verdict = 'REVIEW';
        row.reason = 'automatic_pass_suspended';
      }
    }
    if (held && !patch && row.verdict === 'OK') {
      // 서버: 자동 합격을 보류하는 동안 모델이 양품으로 본 사진도 사람이 확인한다.
      row.verdict = 'REVIEW';
      row.reason = held;
    }
    if (task === 'goodbad' && r.reason !== 'processing_failed') {
      // 양품/불량 분류는 예측한 이름표와 확신도를 준다. 사진마다 확신이 달라 불량 가능성 순위가 생긴다.
      const doubtful = r.verdict === 'REVIEW';
      row.prediction = r.verdict === 'NG' || (doubtful && id % 10 === 0) ? '불량' : '양품';
      row.confidence =
        r.verdict === 'REVIEW'
          ? 0.5 + ((id * 7) % 19) / 100
          : r.verdict === 'OK'
            ? 0.8 + ((id * 7) % 19) / 100
            : (row.confidence ?? null);
    }
    if (task === 'reading') {
      const text = `KA-${387600 + id}`;
      const weak = r.verdict === 'REVIEW';
      const scores = [...text].map((_, k) => (weak && k === 4 ? 0.62 : 0.99));
      row.readings = [
        {
          text: r.reason === 'processing_failed' ? '' : text,
          characterConfidence: r.reason === 'processing_failed' ? [] : scores,
          confidence: r.reason === 'processing_failed' ? 0 : Math.min(...scores),
          box: [20, 20, 300, 62],
          verdict: r.verdict,
        },
      ];
    }
    if (task === 'location' && r.verdict === 'NG')
      row.boxes = [{ cls: '긁힘', x: 90 + id * 3, y: 80, w: 70, h: 40, confidence: 0.9 }];
    if (task === 'segmentation' && r.verdict === 'NG')
      row.regions = [{ cls: '균열', x: 90 + id * 3, y: 80, w: 70, h: 40, confidence: 0.9 }];
    rows.push(row);
  }
  return rows;
}

/** 서버의 defectScore와 같은 정의: 분류는 양품 예측이면 1 − 확신도, 불량 예측이면 확신도, 이상 영역은 점수. 처리 오류는 null */
export function fakeDefectScore(task: TaskKind, row: InspectionRow): number | null {
  if (row.processingError) return null;
  if (task === 'anomaly') return typeof row.score === 'number' ? row.score : null;
  if (task === 'goodbad' && row.prediction && typeof row.confidence === 'number')
    return row.prediction === '양품' ? 1 - row.confidence : row.confidence;
  return null;
}

/** 현장 근거 장면의 검사 방식 (접수 때 고정) */
export interface FieldMode {
  /** 보류 중이었다: 모든 사진을 사람이 확인한다 */
  suspended: boolean;
  /** 한 번이라도 열린 적이 있다: 새 사진은 표본(audit)과 표본 밖(unsampled)으로 나뉜다 */
  everOpen: boolean;
  /** 표본 간격 (5%면 20장마다 한 장. 가짜 어댑터는 번호로 뽑아 시험이 되풀이된다) */
  stride: number;
}

export interface FakeFieldHooks {
  /** 이 프로젝트가 현장 근거를 따르면 지금의 방식, 아니면 null */
  mode(projectId: string): FieldMode | null;
  /** 검사 사진의 확정·되돌리기 뒤 */
  changed(
    projectId: string,
    change: { runId: string; rowId: number; before: string | null; after: string | null },
  ): void;
}

export class FakeInspections {
  private readonly runs = new Map<string, FakeRun>();
  private seq = 0;

  constructor(
    private readonly step: number,
    private readonly taskOf: (projectId: string) => TaskKind,
    private readonly patchOf: (projectId: string) => boolean = () => false,
    /** 자동 합격 보류 사유 (보류가 아니면 null). 접수 때 고정한다. */
    private readonly heldOf: (projectId: string) => string | null = () => null,
    private readonly field: FakeFieldHooks | null = null,
  ) {}

  /** 현장 근거를 따르는 검사의 사진들 (검사 접수 순서, 번호 순서). 처리 오류는 근거에 들지 않는다 */
  fieldRows(projectId: string): FieldRow[] {
    return [...this.runs.values()]
      .filter((r) => r.projectId === projectId && r.field)
      .sort((a, b) => a.createdAt.localeCompare(b.createdAt))
      .flatMap((run) =>
        run.rows
          .filter((row) => row.fieldAssignment?.stream)
          .map((row) => {
            const stream = row.fieldAssignment?.stream as Stream;
            const wouldPass = run.wouldPass.get(row.id) ?? false;
            return {
              runId: run.id,
              rowId: row.id,
              stream,
              wouldPass,
              automaticPass:
                wouldPass && stream === 'unsampled' && !(run.field?.suspended ?? false),
              decision: row.decision,
              reviewedAt: row.reviewedAt,
            };
          }),
      );
  }

  /** 현장 근거 장면: 서버처럼 사진마다 표본을 정하고, 보류 중이거나 표본이면 사람이 확인하도록 재검으로 보낸다 */
  private applyField(run: FakeRun, rows: InspectionRow[]): InspectionRow[] {
    const mode = run.field;
    if (!mode) return rows;
    return rows.map((row) => {
      if (row.fieldAssignment || row.processingError) return row;
      const wouldPass = row.verdict === 'OK';
      run.wouldPass.set(row.id, wouldPass);
      const stream: Stream = !mode.everOpen
        ? 'held'
        : row.id % mode.stride === 1 % mode.stride
          ? 'audit'
          : 'unsampled';
      const review = stream === 'audit' || mode.suspended;
      return {
        ...row,
        ...(review ? { verdict: 'REVIEW' as const, reason: 'field_confirmation' } : {}),
        fieldAssignment: { stream },
      };
    });
  }

  start(projectId: string, modelId: string, source: InspectionSource): InspectionRun {
    if (source.kind === 'folder' && !FOLDERS.input.includes(source.folder))
      throw new ApiError('not_found', '등록 폴더를 찾을 수 없습니다.');
    const names =
      source.kind === 'upload'
        ? source.files.map((f) => f.name)
        : Array.from({ length: 36 }, (_, i) => `라인1/IMG_${String(i + 1).padStart(4, '0')}.jpg`);
    if (names.length === 0) throw new ApiError('no_files', '사진을 선택하세요.');
    this.seq += 1;
    const run: FakeRun = {
      id: `run${this.seq}`.padEnd(32, '0'),
      projectId,
      modelId,
      total: names.length,
      processed: 0,
      state: 'running',
      rows: [],
      names,
      createdAt: new Date(Date.UTC(2026, 11, 1, 6, this.seq)).toISOString(),
      folder: source.kind === 'folder' ? source.folder : null,
      uploadedCount: source.kind === 'upload' ? names.length : null,
      policyRevision: `p${this.seq}`.padEnd(64, '0'),
      policy: {
        reviewThreshold: 0.6,
        defectThreshold: this.taskOf(projectId) === 'goodbad' ? null : 0.5,
        normalLabel: this.taskOf(projectId) === 'kinds' ? null : '양품',
        automaticPassSuspended:
          this.heldOf(projectId) !== null ||
          this.taskOf(projectId) === 'anomaly' ||
          this.field?.mode(projectId)?.suspended
            ? true
            : null,
        modelCreatedAt: '2026-12-01T05:30:00+00:00',
        autoOkOverride: null,
      },
      audit: [],
      field: this.field?.mode(projectId) ?? null,
      wouldPass: new Map(),
      patch: this.patchOf(projectId),
      held: this.heldOf(projectId),
      watch: null,
      paused: false,
      carryFrom: this.latestRunId(projectId),
    };
    this.runs.set(run.id, run);
    run.timer = setInterval(() => this.tick(run), 220 / this.step);
    return this.snapshot(run);
  }

  startWatch(projectId: string, modelId: string, watch: WatchSettings): InspectionRun {
    if (!FOLDERS.input.includes(watch.folder))
      throw new ApiError('not_found', '등록 폴더를 찾을 수 없습니다.');
    if (watch.copyTo && !FOLDERS.output.includes(watch.copyTo))
      throw new ApiError('not_found', '등록 폴더를 찾을 수 없습니다.');
    this.seq += 1;
    const run: FakeRun = {
      id: `watch${this.seq}`.padEnd(32, '0'),
      projectId,
      modelId,
      total: 0,
      processed: 0,
      state: 'running',
      rows: [],
      names: [],
      createdAt: new Date(Date.UTC(2026, 11, 1, 6, this.seq)).toISOString(),
      folder: watch.folder,
      uploadedCount: null,
      policyRevision: `p${this.seq}`.padEnd(64, '0'),
      policy: {
        reviewThreshold: 0.6,
        defectThreshold: this.taskOf(projectId) === 'goodbad' ? null : 0.5,
        normalLabel: this.taskOf(projectId) === 'kinds' ? null : '양품',
        automaticPassSuspended:
          this.heldOf(projectId) !== null ||
          this.taskOf(projectId) === 'anomaly' ||
          this.field?.mode(projectId)?.suspended
            ? true
            : null,
        modelCreatedAt: '2026-12-01T05:30:00+00:00',
        autoOkOverride: null,
      },
      audit: [],
      field: this.field?.mode(projectId) ?? null,
      wouldPass: new Map(),
      patch: this.patchOf(projectId),
      held: this.heldOf(projectId),
      watch,
      paused: false,
      carryFrom: this.latestRunId(projectId),
    };
    this.runs.set(run.id, run);
    run.timer = setInterval(() => this.tick(run), 220 / this.step);
    return this.snapshot(run);
  }

  control(projectId: string, runId: string, action: 'pause' | 'resume'): InspectionRun {
    const run = this.get(projectId, runId);
    if (!run.watch) throw new ApiError('not_watching', '폴더 감시 중인 검사가 아닙니다.');
    run.paused = action === 'pause';
    return this.snapshot(run);
  }

  private latestRunId(projectId: string): string | null {
    const runs = [...this.runs.values()].filter((r) => r.projectId === projectId);
    return runs.at(-1)?.id ?? null;
  }

  /**
   * 이전 검사가 있으면 그 판정을 이어받은 장면을 만든다 (시험용): 홀수 번호의 불합격 판정을 그대로 이어받고,
   * 9번째마다 사진 근거가 바뀌어 재검토가 필요하며(영역 두 곳), 이미 사람이 건드린 행은 그대로 둔다.
   */
  private carry(run: FakeRun, rows: InspectionRow[]): InspectionRow[] {
    const from = run.carryFrom;
    if (!from) return rows;
    return rows.map((r) => {
      if (r.decision !== null || r.decisionRevision > 0 || r.decisionSourceRun !== undefined)
        return r;
      const hash = (k: number) => `${String(r.id).padStart(2, '0')}${k}`.padEnd(64, 'a');
      if (r.id % 9 === 0)
        return {
          ...r,
          needsReview: true,
          decisionSourceRun: null,
          evidenceHash: hash(9),
          regionDecisions: [0, 1].map((k) => ({
            evidenceHash: hash(k),
            decision: k === 0 ? ('confirm' as const) : null,
            sourceRun: k === 0 ? from : null,
          })),
        };
      if (r.id % 2 === 1 && r.verdict === 'NG')
        return {
          ...r,
          decision: 'NG',
          reviewer: '이전 작업자',
          reviewedAt: '2026-12-01T05:00:00.000Z',
          decisionSourceRun: from,
          // 서버 계약의 이어받은 판정 (원래 판정자와 시각)
          carriedDecision: {
            sourceRun: from,
            decision: 'NG',
            reviewer: '이전 작업자',
            reviewedAt: '2026-12-01T05:00:00.000Z',
          },
          needsReview: false,
          evidenceHash: hash(6),
          regionDecisions: [
            { evidenceHash: hash(0), decision: 'confirm' as const, sourceRun: from },
          ],
        };
      return { ...r, needsReview: false, decisionSourceRun: null, regionDecisions: [] };
    });
  }

  private tick(run: FakeRun) {
    const state: InspectionState = run.state;
    if (state === 'stopping') {
      run.state = 'aborted';
    } else if (state === 'running' && run.watch) {
      // 감시: 일시 정지가 아니면 사진이 두 장씩 들어와 처리된다. 끝나지 않는다.
      if (!run.paused) {
        run.total += 2;
        run.processed = run.total;
        run.names = Array.from(
          { length: run.total },
          (_, i) => `${run.watch?.folder ?? ''}/CAM_${String(i + 1).padStart(5, '0')}.jpg`,
        );
        const keep = run.rows.filter((r) => r.decision !== null);
        const fresh = fakeRows(
          this.taskOf(run.projectId),
          run.total,
          run.names,
          run.processed,
          run.patch,
          run.held,
        );
        run.rows = this.carry(
          run,
          this.applyField(
            run,
            fresh.map((r) => keep.find((k) => k.id === r.id) ?? r),
          ),
        );
      }
    } else if (state === 'running') {
      run.processed = Math.min(run.total, run.processed + 4);
      const keep = run.rows.filter((r) => r.decision !== null);
      const fresh = fakeRows(
        this.taskOf(run.projectId),
        run.total,
        run.names,
        run.processed,
        run.patch,
        run.held,
      );
      run.rows = this.carry(
        run,
        this.applyField(
          run,
          fresh.map((r) => keep.find((k) => k.id === r.id) ?? r),
        ),
      );
      if (run.processed >= run.total) run.state = 'completed';
    }
    const after: InspectionState = run.state;
    if (after !== 'running' && after !== 'stopping' && run.timer) clearInterval(run.timer);
  }

  private get(projectId: string, runId: string): FakeRun {
    const run = this.runs.get(runId);
    if (!run || run.projectId !== projectId)
      throw new ApiError('not_found', '검사 작업을 찾을 수 없습니다.');
    return run;
  }

  private snapshot(run: FakeRun): InspectionRun {
    const counts: Record<string, number> = {};
    let review = 0;
    let blocked = 0;
    for (const r of run.rows) {
      const key = r.decision ?? r.verdict ?? '';
      counts[key] = (counts[key] ?? 0) + 1;
      if (r.needsReview || (r.verdict === 'REVIEW' && r.decision === null)) review += 1;
      if (r.needsReview) blocked += 1;
    }
    return {
      id: run.id,
      modelId: run.modelId,
      mode: 'inspection',
      classes: ['OK', 'NG'],
      state:
        run.paused && run.state === 'running'
          ? 'paused'
          : run.state === 'completed' && blocked > 0
            ? 'needs_review'
            : run.state,
      needsReviewCount: blocked,
      // 서버처럼: 검사 당시의 보류 여부와 그 때문에 재검으로 간 사진 수 (이후 확정과 무관)
      automaticPassHeld: run.field ? run.field.suspended : run.held !== null,
      heldGoodReviewCount: run.field
        ? run.field.suspended
          ? run.rows.filter((r) => run.wouldPass.get(r.id)).length
          : 0
        : run.held
          ? run.rows.filter((r) => r.reason === run.held).length
          : 0,
      total: run.total,
      processed: run.processed,
      counts,
      reviewCount: review,
      ...(run.watch ? { watch: run.watch, queueLength: run.paused ? 3 : 1 } : {}),
      createdAt: run.createdAt,
      folder: run.folder,
      uploadedCount: run.uploadedCount,
      policyRevision: run.policyRevision,
      policy: run.policy,
    };
  }

  /** 시험용: 검사 기준이 다른 곳에서 바뀐 것처럼 만든다 (오래된 확정은 409 policy_changed) */
  changePolicy(projectId: string, runId: string): void {
    const run = this.get(projectId, runId);
    run.policyRevision = `${run.policyRevision.slice(0, 32)}x`.padEnd(64, '1');
  }

  /** 시험용: 다른 사용자가 먼저 확정한 것처럼 만든다 */
  decideElsewhere(projectId: string, runId: string, rowId: number, decision: string): void {
    const run = this.get(projectId, runId);
    const row = run.rows.find((r) => r.id === rowId);
    if (!row) return;
    row.decision = decision;
    row.reviewer = '다른 사용자';
    row.reviewedAt = new Date().toISOString();
    row.decisionRevision += 1;
  }

  auditLog(projectId: string, runId: string) {
    return [...this.get(projectId, runId).audit];
  }

  list(projectId: string): InspectionRun[] {
    return [...this.runs.values()]
      .filter((r) => r.projectId === projectId)
      .map((r) => this.snapshot(r));
  }

  status(projectId: string, runId: string): InspectionRun {
    return this.snapshot(this.get(projectId, runId));
  }

  cancel(projectId: string, runId: string): InspectionRun {
    const run = this.get(projectId, runId);
    if (run.state === 'running') {
      run.state = 'stopping';
      run.paused = false;
    }
    return this.snapshot(run);
  }

  rows(projectId: string, runId: string, q: InspectionRowQuery): InspectionRowPage {
    const run = this.get(projectId, runId);
    const limit = q.limit ?? 100;
    const after = q.after ?? 0;
    const task = this.taskOf(run.projectId);
    const matches = (r: InspectionRow) =>
      !q.verdict || r.verdict === q.verdict || (q.verdict === 'REVIEW' && r.needsReview === true);
    if (q.order === 'defect') {
      // 서버: 점수가 없는 사진 먼저, 그다음 defectScore 큰 순, 같으면 번호 순. 다음 쪽은 after=nextCursor(건넌 수).
      const key = (r: InspectionRow) => fakeDefectScore(task, r) ?? Number.POSITIVE_INFINITY;
      const sorted = run.rows.filter(matches).sort((a, b) => key(b) - key(a) || a.id - b.id);
      const items = sorted.slice(after, after + limit).map((r) => this.view(run, r));
      return { items, nextCursor: sorted.length > after + limit ? after + limit : null };
    }
    const all = run.rows.filter((r) => r.id > after && matches(r));
    const items = all.slice(0, limit).map((r) => this.view(run, r));
    return { items, nextCursor: all.length > limit ? (items.at(-1)?.id ?? null) : null };
  }

  /** 행에 서버가 주는 사진 주소를 붙인다 (가짜 어댑터는 데이터 주소) */
  private view(run: FakeRun, row: InspectionRow): InspectionRow {
    const found = row.verdict === 'NG';
    return {
      ...row,
      defectScore: fakeDefectScore(this.taskOf(run.projectId), row),
      thumbnailUrl: this.imageUrl(run.projectId, run.id, row.id, false),
      previewUrl: this.imageUrl(run.projectId, run.id, row.id, false),
      overlayPreviewUrl: this.imageUrl(run.projectId, run.id, row.id, found),
    };
  }

  private guard(run: FakeRun, row: InspectionRow, guard: DecisionGuard) {
    if (guard.policyRevision !== run.policyRevision)
      throw new ApiError('policy_changed', '검사 기준이 변경되었습니다. 다시 확인하십시오.');
    if (guard.revision !== row.decisionRevision)
      throw new ApiError('revision_conflict', '최신 검사 결과를 다시 확인하십시오.');
  }

  decide(
    projectId: string,
    runId: string,
    rowId: number,
    decision: string,
    guard: DecisionGuard,
  ): InspectionRow {
    const run = this.get(projectId, runId);
    const row = run.rows.find((r) => r.id === rowId);
    if (!row) throw new ApiError('not_found', '검사 사진을 찾을 수 없습니다.');
    this.guard(run, row, guard);
    if (!canDecide(row))
      throw new ApiError('already_decided', '재검 대기 중인 사진만 확정할 수 있습니다.');
    if (decision !== 'OK' && decision !== 'NG')
      throw new ApiError('invalid_decision', '판정 값을 확인하세요.');
    if (decision === 'OK' && row.reason === 'processing_failed')
      throw new ApiError('processing_failed', '처리하지 못한 사진은 합격으로 확정할 수 없습니다.');
    const before = row.decision;
    run.audit.push({ rowId, event: 'decision', before: row.decision, after: decision });
    row.needsReview = false;
    row.decisionSourceRun = null;
    row.decision = decision;
    row.reviewer = '시험 사용자';
    row.reviewedAt = new Date().toISOString();
    row.decisionRevision += 1;
    if (run.field && row.fieldAssignment)
      this.field?.changed(projectId, { runId, rowId, before, after: decision });
    return this.view(run, row);
  }

  undo(projectId: string, runId: string, rowId: number, guard: DecisionGuard): InspectionRow {
    const run = this.get(projectId, runId);
    const row = run.rows.find((r) => r.id === rowId);
    if (!row) throw new ApiError('not_found', '검사 사진을 찾을 수 없습니다.');
    this.guard(run, row, guard);
    if (row.decision === null) throw new ApiError('no_decision', '되돌릴 확정 판정이 없습니다.');
    const before = row.decision;
    run.audit.push({ rowId, event: 'undo', before: row.decision, after: null });
    row.decision = null;
    row.reviewer = null;
    row.reviewedAt = null;
    row.decisionRevision += 1;
    if (run.field && row.fieldAssignment)
      this.field?.changed(projectId, { runId, rowId, before, after: null });
    return this.view(run, row);
  }

  reviewRegion(
    projectId: string,
    runId: string,
    rowId: number,
    index: number,
    decision: 'confirm' | 'dismiss',
    evidenceHash: string,
  ): InspectionRow {
    const run = this.get(projectId, runId);
    const row = run.rows.find((r) => r.id === rowId);
    const region = row?.regionDecisions?.[index];
    if (!row || !region) throw new ApiError('not_found', '검사 영역을 찾을 수 없습니다.');
    if (region.evidenceHash !== evidenceHash)
      throw new ApiError('evidence_changed', '검사 영역이 변경되었습니다.');
    region.decision = decision;
    region.sourceRun = null;
    region.reviewer = '시험 사용자';
    region.reviewedAt = new Date().toISOString();
    return this.view(run, row);
  }

  csv(projectId: string, runId: string): string {
    const run = this.get(projectId, runId);
    const lines = [
      'id,name,prediction,confidence,score,verdict,reason,decision,reviewer,reviewedAt',
    ];
    for (const r of run.rows)
      lines.push(
        [
          r.id,
          r.name,
          '',
          r.confidence ?? '',
          r.score ?? '',
          r.verdict ?? '',
          r.reason ?? '',
          r.decision ?? '',
          r.reviewer ?? '',
          r.reviewedAt ?? '',
        ].join(','),
      );
    return String.fromCharCode(0xfeff) + lines.join('\n') + '\n';
  }

  copy(projectId: string, runId: string, folder: string): InspectionCopy {
    const run = this.get(projectId, runId);
    if (run.state !== 'completed' && run.state !== 'aborted')
      throw new ApiError('run_active', '검사가 끝난 뒤 복사하세요.');
    if (run.rows.some((r) => r.needsReview))
      throw new ApiError('needs_review', friendlyMessage('needs_review', ''));
    if (!FOLDERS.output.includes(folder))
      throw new ApiError('not_found', '등록 폴더를 찾을 수 없습니다.');
    return { folder, snapshot: `${runId}-${this.seq.toString(16).padStart(8, '0')}` };
  }

  imageUrl(projectId: string, runId: string, rowId: number, overlay: boolean): string {
    const run = this.get(projectId, runId);
    const row = run.rows.find((r) => r.id === rowId);
    const defects =
      row && row.verdict === 'NG'
        ? [{ t: '긁힘' as const, x: 40, y: 38, w: 22, h: 14 }]
        : undefined;
    const url = photoDataUrl({
      kind: 'plate',
      seed: 7000 + rowId,
      ...(defects ? { defects } : {}),
    });
    // 서버처럼 overlay이면 찾은 영역을 사진 위에 그려서 돌려준다 (분류는 그릴 것이 없다).
    const found = [
      ...(row?.boxes ?? []),
      ...(row?.regions ?? []),
      ...(row?.candidates ?? []).map((c) => ({ x: c.x, y: c.y, w: c.width, h: c.height })),
    ];
    if (!overlay || found.length === 0) return url;
    const rects = found
      .map(
        (r) =>
          `<rect x="${r.x}" y="${r.y}" width="${r.w}" height="${r.h}" fill="none" stroke="red" stroke-width="3"/>`,
      )
      .join('');
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 240"><image href="${url}" width="320" height="240" preserveAspectRatio="none"/>${rects}</svg>`;
    return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
  }
}

export const FOLDERS = { input: ['2라인 입고', '3라인 입고'], output: ['검사 보관'] };

/** 가짜 모델 패키지: 진짜 zip 읽기를 거치도록 저장 방식 zip을 만든다. */
export function fakePackageBlob(modelId: string, task: TaskKind): Blob {
  const enc = new TextEncoder();
  const meta = {
    modelId,
    engine: 'GetiTune EfficientNet-B0',
    classes: task === 'kinds' ? ['나사', '너트', '와셔'] : ['양품', '불량'],
    input_size: [224, 224],
    mean: [0.485, 0.456, 0.406],
    std: [0.229, 0.224, 0.225],
    pretrained: false,
    policy: { threshold: 0.6, normal: ['양품'], suspendOK: false },
    trainingPhotosBySplit: { train: 33, val: 7 },
    runtimeVersions: { onnxruntime: '1.20.1', numpy: '2.1.3', Pillow: '11.0.0' },
  };
  const licence =
    '가중치 이용 안내\n이 패키지는 자체 환경에서 추론을 실행할 수 있도록 구성되었습니다.\n제품에서 내려받는 행위는 가중치, 학습 사진 또는 제3자 구성요소에 대한 별도의 이용허락을 부여하지 않습니다.\n\n이 학습은 사전학습 가중치를 사용하지 않았습니다.\n';
  const files = [
    { name: 'model.onnx', data: new Uint8Array(4096).fill(7) },
    { name: 'metadata.json', data: enc.encode(JSON.stringify(meta, null, 2)) },
    { name: 'LICENCE.txt', data: enc.encode(licence) },
    {
      name: 'requirements.txt',
      data: enc.encode('onnxruntime==1.20.1\nnumpy==2.1.3\nPillow==11.0.0\n'),
    },
    {
      name: 'README.txt',
      data: enc.encode('python -m pip install -r requirements.txt\npython predict.py photo.jpg\n'),
    },
    { name: 'predict.py', data: enc.encode('# 예제\n') },
    { name: 'portable.py', data: enc.encode('# 모듈\n') },
    ...(task === 'segmentation'
      ? [{ name: 'segmentation_geometry.py', data: enc.encode('# 분할 좌표·정규화·타일 규격\n') }]
      : []),
  ];
  return new Blob([buildZip(files) as BlobPart], { type: 'application/zip' });
}
