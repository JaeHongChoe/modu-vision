import { fakeExplanationUrl } from './explanation';
import type {
  DecisionGuard,
  InspectionCopy,
  InspectionPace,
  InspectionPolicy,
  InspectionRow,
  InspectionRowPage,
  InspectionRowQuery,
  SettlementState,
  InspectionRun,
  InspectionSource,
  InspectionState,
  InspectionVerdict,
  UnjudgedPhotos,
  WatchSettings,
} from '../inspection';
import { canDecide, canOverride, isCarried, isPending } from '../../domain/inspection';
import { isProcessingFailed, isWithoutPhoto } from '../../domain/reviewOpinion';
import { friendlyMessage } from '../errors';
import { buildZip } from '../../domain/zip';
import type { FieldRow, Stream } from './fieldEvidence';
import { ApiError, type TaskKind } from '../types';
import { PATCH_H, PATCH_W, fakeCandidates } from './patch';
import { photoDataUrl } from './photoArt';
import type { InspectionPhotoView } from '../photoView';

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
  /** 처리한 박자 수. 가짜 시간으로 한 박자를 1초로 친다 (처리 속도·남은 시간 흉내). */
  ticks?: number;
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
  /** 운영 모델이 아닌 모델로 한 일회 검사 (비운영 검사) */
  trial: boolean;
  /** 접수 때의 자동 합격 보류 사유 */
  held: string | null;
  /** 폴더 감시 설정. 감시는 사진이 계속 들어와 스스로 끝나지 않는다. */
  watch: WatchSettings | null;
  paused: boolean;
  /** 같은 프로젝트의 이전 검사 (그 판정을 이어받는 시험 장면) */
  carryFrom: string | null;
  /** 원래 검사에서 판정이 바뀌어 이어받은 판정을 거둔 사진 (사진 번호 → 거둔 판정) */
  withdrawn?: Map<number, string>;
  /** 현장 근거를 따르는 검사 (가짜 장면 record=field). 접수 때의 보류 여부·처음 연 적·표본 간격 */
  field: FieldMode | null;
  /** 현장 근거: 사진마다 모델이라면 합격시켰을까 (화면에는 보내지 않는다) */
  wouldPass: Map<number, boolean>;
  /** 확정·되돌리기 기록 (감사 기록의 흉내) */
  audit: {
    rowId: number;
    event: 'decision' | 'undo' | 'disagreement' | 'settlement' | 'handled';
    before: string | null;
    after: string | null;
  }[];
}

/** 시험 사용자가 되돌리기를 누르면 남는 기록 (서버 undoRecords): 다른 사람의 확정에는 다른 의견 */
function undoRecords(row: InspectionRow): InspectionRow['undoRecords'] {
  if (row.decision === null) return null;
  return row.reviewer === '시험 사용자' && !row.decisionSourceRun ? 'undo' : 'disagreement';
}

/** 이견이 새로 기록된 사진: 담당자의 정리를 기다린다. 앞서 정리한 것이 있으면 함께 보인다. */
function disputeAgain(row: InspectionRow): SettlementState {
  const last = row.settlement?.last;
  return {
    canSettle: true,
    toSettle: true,
    rejects: 1,
    last: last ? { ...last, disputedSince: true, canUndo: false } : null,
  };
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
      // 모델이 본 곳은 열 때만 묻는다. 7번째마다 지도가 없는 사진이다.
      if (!patch)
        row.explanationUrl = fakeExplanationUrl(`row-${id}`, row.prediction, id % 7 !== 0);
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
  percent: number;
}

export interface FakeFieldHooks {
  samplePercent?(projectId: string): number;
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
  /** ?review=kinds-4: 종류를 고르는 검사. 고를 종류 (없으면 합격·불합격) */
  kinds: string[] | null = null;
  private seq = 0;
  /** 판정별 복사 횟수 (복사 폴더 이름의 복사 시각) */
  private copies = 0;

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

  /**
   * 현장 근거 장면: 서버(field_evidence.route)처럼 사진마다 갈 곳을 정한다. 보류 중에는 합격 후보만 재검으로 보내고,
   * 모델이 불합격으로 본 사진은 불합격으로 두되 표본 비율만큼은 사람이 확인한다. 연 뒤에는 표본만 재검이다.
   */
  private applyField(run: FakeRun, rows: InspectionRow[]): InspectionRow[] {
    // 비운영 검사: 현장 근거를 남기지 않고, 모델이 합격으로 본 사진도 사람이 확인한다.
    if (run.trial)
      return rows.map((row) =>
        row.verdict === 'OK' ? { ...row, verdict: 'REVIEW' as const, reason: 'trial_run' } : row,
      );
    const mode = run.field;
    if (!mode) {
      const percent = this.field?.samplePercent?.(run.projectId) ?? 5;
      const now = Date.now() / 1000;
      return rows.map((row) => {
        // 가짜 사진은 파일 이름이 같으면 같은 사진이다. 이미 처리한 사진은 다시 뽑지 않는다.
        const previous = run.rows[row.id - 1];
        if (previous) return previous;
        if (row.verdict !== 'NG' || row.processingError) return row;
        let hash = 2166136261;
        for (const char of run.modelId + '/' + row.name)
          hash = Math.imul(hash ^ char.charCodeAt(0), 16777619);
        if ((hash >>> 0) % 100 >= percent) return row;
        return {
          ...row,
          verdict: 'REVIEW' as const,
          reason: 'reject_sample',
          sampleOf: 'NG',
          rejectSample: { percent, receivedAt: now, assignedAt: now },
        };
      });
    }
    return rows.map((row) => {
      if (row.fieldAssignment || row.processingError) return row;
      const wouldPass = row.verdict === 'OK';
      run.wouldPass.set(row.id, wouldPass);
      const drawn = row.id % mode.stride === 1 % mode.stride;
      if (row.verdict === 'NG' && mode.suspended)
        return {
          ...row,
          ...(drawn ? { verdict: 'REVIEW' as const, reason: 'reject_sample', sampleOf: 'NG' } : {}),
          fieldAssignment: { stream: 'rejected' as Stream, sampled: drawn, percent: mode.percent },
        };
      const stream: Stream = !mode.everOpen ? 'held' : drawn ? 'audit' : 'unsampled';
      const review = stream === 'audit' || mode.suspended;
      const reason =
        stream === 'audit'
          ? 'audit_sample'
          : wouldPass
            ? 'pass_candidate_held'
            : (row.reason ?? 'low_confidence');
      return {
        ...row,
        ...(review ? { verdict: 'REVIEW' as const, reason } : {}),
        fieldAssignment: { stream, percent: mode.percent },
      };
    });
  }

  start(
    projectId: string,
    modelId: string,
    source: InspectionSource,
    trial = false,
  ): InspectionRun {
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
      field: trial ? null : (this.field?.mode(projectId) ?? null),
      wouldPass: new Map(),
      patch: this.patchOf(projectId),
      trial,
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
      trial: false,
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
    if (!run.watch) throw new ApiError('not_watching', '실시간 검사가 아닙니다.');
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
      const taken = run.withdrawn?.get(r.id);
      if (taken !== undefined) return this.returned(r, from, taken);
      const hash = (k: number) => `${String(r.id).padStart(2, '0')}${k}`.padEnd(64, 'a');
      if (r.id % 9 === 0)
        return {
          ...r,
          needsReview: true,
          reasonCode: 'changed_evidence',
          decisionSourceRun: null,
          // 서버처럼 이어받지 못한 이전 판정을 함께 준다 (이전 검사에서 사람이 불합격으로 확정)
          previousDecision: { sourceRun: from, decision: 'NG' },
          evidenceHash: hash(9),
          // 실제 서버와 같이 확인 근거마다 원본 사진 위의 위치도 같은 순서로 준다.
          regions: [
            { x: 114, y: 78, w: 70, h: 40 },
            { x: 127, y: 93, w: 50, h: 51 },
          ],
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
          regions: [{ x: 114, y: 78, w: 70, h: 40 }],
          regionDecisions: [
            { evidenceHash: hash(0), decision: 'confirm' as const, sourceRun: from },
          ],
        };
      return { ...r, needsReview: false, decisionSourceRun: null, regionDecisions: [] };
    });
  }

  /** 서버처럼: 원래 판정이 바뀌었거나 취소된 사진은 이어받은 판정을 거두고 그 이유와 함께 재검토로 돌려준다. */
  private returned(row: InspectionRow, source: string, decision: string): InspectionRow {
    return {
      ...row,
      decision: null,
      reviewer: null,
      reviewedAt: null,
      needsReview: true,
      decisionSourceRun: null,
      carriedDecision: null,
      returnedFor: 'source_decision_changed',
      previousDecision: {
        sourceRun: source,
        sourcePhotoId: row.id,
        sourceSorting: false,
        decision,
      },
    };
  }

  /** 한 검사의 판정이 바뀌거나 취소되면 그 판정을 이어받은 다른 검사의 사진을 재검토로 되돌린다. */
  private withdraw(source: FakeRun, rowId: number, after: string | null) {
    for (const run of this.runs.values()) {
      if (run.carryFrom !== source.id) continue;
      const index = run.rows.findIndex(
        (r) => r.id === rowId && r.decisionSourceRun === source.id && r.decision !== null,
      );
      const row = run.rows[index];
      if (!row || row.decision === null || row.decision === after) continue;
      (run.withdrawn ??= new Map()).set(rowId, row.decision);
      run.rows[index] = {
        ...this.returned(row, source.id, row.decision),
        decisionRevision: row.decisionRevision + 2,
      };
    }
  }

  /** 두 사람 확인에서 다른 의견이 나오면 첫 확정을 풀어 재검으로 되돌린다 (현장 표본 배정이 없어도 같다). */
  disagreed(projectId: string, runId: string, rowId: number) {
    const run = this.runs.get(runId);
    const row = run?.projectId === projectId ? run.rows.find((r) => r.id === rowId) : undefined;
    if (!run || !row || row.decision === null) return;
    this.before.set(`${runId}-${rowId}`, { ...row });
    run.audit.push({ rowId, event: 'disagreement', before: row.decision, after: null });
    row.decision = null;
    row.reviewer = null;
    row.reviewedAt = null;
    row.closureReason = null;
    row.decisionRevision += 1;
    row.returnedForDisagreement = true;
    this.withdraw(run, rowId, null);
  }

  /** 두 번째 사람의 동의: 확정은 그대로이고, 그 사람이 되돌릴 수 있다 */
  agreed(projectId: string, runId: string, rowId: number) {
    const run = this.get(projectId, runId);
    const row = run.rows.find((r) => r.id === rowId);
    if (row) this.before.set(`${runId}-${rowId}`, { ...row });
  }

  /** 본인이 방금 남긴 기록(두 번째 의견, 이견 정리) 앞의 사진. 그 기록을 되돌리면 서버처럼 이 상태가 된다. */
  private before = new Map<string, InspectionRow>();

  /** 방금 남긴 두 번째 의견이나 이견 정리를 되돌린다. 그 뒤에 다른 기록이 있으면 null이다. */
  private takeBack(run: FakeRun, row: InspectionRow): InspectionRow | null {
    const key = `${run.id}-${row.id}`;
    const prior = this.before.get(key);
    this.before.delete(key);
    if (!prior || row.decisionRevision > prior.decisionRevision + 1) return null;
    const settled = Boolean(row.settlement?.last?.canUndo);
    run.audit.push({ rowId: row.id, event: 'undo', before: row.decision, after: prior.decision });
    if (prior.decision === 'OK' && !settled && row.decision === null)
      // 되돌리기는 다른 사람의 합격을 되살리지 않는다: 사진은 재검으로 남는다 (서버 verdicts 규칙 6).
      Object.assign(row, {
        decisionRevision: row.decisionRevision + 1,
        needsReview: true,
        returnedFor: 'decision_undone',
        returnedForDisagreement: false,
      });
    else Object.assign(row, prior, settled ? { decisionRevision: row.decisionRevision + 1 } : {});
    return this.view(run, row);
  }

  private tick(run: FakeRun) {
    const state: InspectionState = run.state;
    if (state === 'running' && !run.paused) run.ticks = (run.ticks ?? 0) + 1;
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

  /** 서버(progress_estimate.inspection)와 같은 규칙: 세 장 이상 처리해야 속도를 말한다. */
  private pace(run: FakeRun): InspectionPace | null {
    if (!['accepted', 'running', 'stopping'].includes(run.state)) return null;
    const ticks = run.ticks ?? 0;
    if (run.watch) {
      const waiting = run.paused ? 3 : 1;
      if (run.paused || ticks < 20)
        return {
          elapsedSeconds: null,
          photosPerMinute: null,
          remainingSeconds: null,
          waiting,
          basis: 'estimating',
        };
      return {
        elapsedSeconds: null,
        photosPerMinute: 120,
        remainingSeconds: waiting / 2,
        waiting,
        basis: 'measured',
      };
    }
    const waiting = Math.max(0, run.total - run.processed);
    if (run.processed < 3 || ticks < 1)
      return {
        elapsedSeconds: ticks || null,
        photosPerMinute: null,
        remainingSeconds: null,
        waiting,
        basis: 'estimating',
      };
    const rate = run.processed / ticks;
    return {
      elapsedSeconds: ticks,
      photosPerMinute: Math.round(rate * 600) / 10,
      remainingSeconds: Math.round((waiting / rate) * 10) / 10,
      waiting,
      basis: 'measured',
    };
  }

  private snapshot(run: FakeRun): InspectionRun {
    const counts: Record<string, number> = Object.create(null);
    let review = 0;
    let blocked = 0;
    for (const r of run.rows) {
      const key = r.needsReview ? 'REVIEW' : (r.decision ?? r.verdict ?? '');
      counts[key] = (counts[key] ?? 0) + 1;
      if (r.needsReview || (r.verdict === 'REVIEW' && r.decision === null)) review += 1;
      if (r.needsReview) blocked += 1;
    }
    return {
      id: run.id,
      modelId: run.modelId,
      ...(run.trial ? { trial: true } : {}),
      mode: this.kinds ? 'sorting' : 'inspection',
      classes: this.kinds ?? ['OK', 'NG'],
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
      uncheckedRejects: !review && !this.kinds ? uncheckedRejects(run.rows) : null,
      decisionVersion: run.audit.length,
      handledCount: run.rows.filter((r) => r.handled).length,
      ...(run.watch ? { watch: run.watch, queueLength: run.paused ? 3 : 1 } : {}),
      pace: this.pace(run),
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
    const changed =
      q.changedAfter == null
        ? null
        : new Set(run.audit.slice(q.changedAfter).map((entry) => entry.rowId));
    const matches = (r: InspectionRow) => {
      if (changed) return changed.has(r.id);
      if (q.awaitingSecond) return r.secondCheck === 'pending';
      if (!q.verdict) return true;
      if (q.verdict === 'HANDLED') return Boolean(q.current && r.handled);
      if (q.current) {
        if (r.handled) return false;
        if (r.needsReview) return q.verdict === 'REVIEW';
        if (r.decision !== null) return r.decision === q.verdict;
        return r.verdict === q.verdict;
      }
      return r.verdict === q.verdict || (q.verdict === 'REVIEW' && r.needsReview === true);
    };
    if (q.order === 'defect') {
      // 서버처럼 직전 쪽 마지막 사진 번호를 기준으로 한다. 확정한 행이 빠져도 다음 쪽을 건너뛰지 않는다.
      const key = (r: InspectionRow) =>
        r.fieldAssignment?.stream === 'audit'
          ? Number.POSITIVE_INFINITY
          : (fakeDefectScore(task, r) ?? Number.POSITIVE_INFINITY);
      const compare = (a: InspectionRow, b: InspectionRow) => key(b) - key(a) || a.id - b.id;
      const anchor = after ? run.rows.find((r) => r.id === after) : null;
      const sorted = run.rows
        .filter((r) => matches(r) && (!anchor || compare(r, anchor) > 0))
        .sort(compare);
      const items = sorted.slice(0, limit).map((r) => this.view(run, r));
      return {
        items,
        nextCursor: sorted.length > limit ? (items.at(-1)?.id ?? null) : null,
        total: after ? null : sorted.length,
      };
    }
    if (q.awaitingSecond) {
      const pending = run.rows.filter(matches);
      const before = q.before;
      const earlier = before == null ? null : pending.filter((r) => r.id < before);
      const pendingBefore = earlier
        ? Math.max(0, earlier.length - limit)
        : pending.filter((r) => r.id <= after).length;
      const items = (earlier ?? pending)
        .slice(pendingBefore, pendingBefore + limit)
        .map((r) => this.view(run, r));
      return {
        items,
        nextCursor:
          pendingBefore + items.length < pending.length ? (items.at(-1)?.id ?? null) : null,
        pendingBefore,
        total: pending.length,
      };
    }
    const all = run.rows.filter((r) => r.id > after && matches(r));
    const items = all.slice(0, limit).map((r) => this.view(run, r));
    return {
      items,
      nextCursor: all.length > limit ? (items.at(-1)?.id ?? null) : null,
      // 서버처럼 첫 쪽에만 목록 전체의 장수를 싣는다
      total: after || changed ? null : all.length,
    };
  }

  /** 행에 서버가 주는 사진 주소를 붙인다 (가짜 어댑터는 데이터 주소) */
  private view(run: FakeRun, row: InspectionRow): InspectionRow {
    const found = row.verdict === 'NG';
    return {
      ...row,
      undoRecords: undoRecords(row),
      rejectedBefore:
        row.decision === 'NG' ||
        run.audit.some(
          (entry) =>
            entry.rowId === row.id &&
            (entry.event === 'disagreement' ||
              entry.event === 'settlement' ||
              entry.before === 'NG' ||
              entry.after === 'NG'),
        ),
      ...(row.verdict === 'REVIEW' &&
      row.decision === null &&
      row.decisionRevision >= 2 &&
      !row.needsReview &&
      !row.returnedForDisagreement &&
      !row.handled
        ? { undoneToRecheck: true }
        : {}),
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
    if (
      !canDecide(row) ||
      (canOverride(row) && !isPending(row) && !isCarried(row) && !guard.override)
    )
      throw new ApiError(
        'already_decided',
        '확인 대기 중인 사진만 확정할 수 있습니다. 최신 판정을 확인하십시오.',
      );
    const closes = isProcessingFailed(row) && decision === 'NG';
    if (!closes && !(this.kinds ?? ['OK', 'NG']).includes(decision))
      throw new ApiError('invalid_decision', '판정 값을 확인하세요.');
    if (isProcessingFailed(row) && decision === 'OK')
      throw new ApiError('processing_failed', '처리하지 못한 사진은 합격으로 확정할 수 없습니다.');
    this.before.delete(`${runId}-${rowId}`);
    const before = row.decision;
    if (
      decision === 'OK' &&
      row.decision === 'NG' &&
      row.reviewer &&
      row.reviewer !== '시험 사용자'
    ) {
      // 서버처럼: 다른 사람의 불합격이 남아 있으면 합격은 확정이 아니라 그 불합격에 대한 다른 의견이다.
      run.audit.push({ rowId, event: 'disagreement', before, after: null });
      row.decision = null;
      row.reviewer = null;
      row.reviewedAt = null;
      row.decisionRevision += 1;
      row.needsReview = true;
      row.returnedFor = null;
      row.disputedDecision = 'NG';
      row.disputedOpinion = 'OK';
      row.settlement = disputeAgain(row);
      this.withdraw(run, rowId, null);
      return this.view(run, row);
    }
    run.audit.push({ rowId, event: 'decision', before: row.decision, after: decision });
    row.needsReview = false;
    row.disputedDecision = null;
    row.disputedOpinion = null;
    row.settlement = null;
    row.decisionSourceRun = null;
    row.carriedDecision = null;
    row.returnedFor = null;
    row.returnedForDisagreement = false;
    row.decision = decision;
    row.closureReason = guard.closureReason ?? null;
    row.reviewer = '시험 사용자';
    row.reviewedAt = new Date().toISOString();
    row.decisionRevision += 1;
    this.withdraw(run, rowId, decision);
    if (run.field && row.fieldAssignment)
      this.field?.changed(projectId, { runId, rowId, before, after: decision });
    return this.view(run, row);
  }

  close(projectId: string, runId: string, rowId: number, note: string): InspectionRow {
    const run = this.get(projectId, runId);
    const row = run.rows.find((r) => r.id === rowId);
    if (!row) throw new ApiError('not_found', '검사 사진을 찾을 수 없습니다.');
    if (!isWithoutPhoto(row))
      throw new ApiError('picture_exists', '사진이 있는 기록은 사진을 보고 판정하십시오.');
    if (row.handled) throw new ApiError('already_handled', '이미 처리 완료로 닫은 기록입니다.');
    row.handled = { note, by: '시험 사용자', at: new Date().toISOString() };
    run.audit.push({ rowId, event: 'handled', before: null, after: null });
    return this.view(run, row);
  }

  /** 담당자의 이견 정리 (서버처럼 이견이 없으면 거절한다) */
  settle(
    projectId: string,
    runId: string,
    rowId: number,
    decision: string,
    reason: string,
    guard: DecisionGuard,
  ): InspectionRow {
    const run = this.get(projectId, runId);
    const row = run.rows.find((r) => r.id === rowId);
    if (!row) throw new ApiError('not_found', '검사 사진을 찾을 수 없습니다.');
    this.guard(run, row, guard);
    if (!row.settlement?.canSettle || !row.disputedDecision)
      throw new ApiError(
        'nothing_to_settle',
        '정리할 이견이 없습니다. 최신 판정을 다시 확인하십시오.',
      );
    if (!reason.trim()) throw new ApiError('invalid_request', '정리 사유를 입력하십시오.');
    this.before.set(`${runId}-${rowId}`, { ...row });
    run.audit.push({ rowId, event: 'settlement', before: row.disputedDecision, after: decision });
    // 정리해도 사람마다의 의견은 남는다. 같은 정리를 다시 묻지 않는다.
    row.settlement = {
      canSettle: true,
      toSettle: false,
      rejects: 1,
      last: {
        decision,
        reason: reason.trim(),
        by: '시험 사용자',
        at: new Date().toISOString(),
        disputedSince: false,
        canUndo: true,
      },
    };
    if (decision === 'OK' && row.disputedDecision === 'NG') {
      // 서버처럼: 양품 정리는 담당자 한 사람의 양품 의견이다. 불량 의견이 남아 있으면 합격이 아니다.
      // 시험용 서버에는 사용자가 한 사람이므로 다른 의견도 같은 사람의 것이다.
      row.returnedFor = 'settlement_open';
      row.returnedForDisagreement = false;
      row.disputedOpinion = 'OK';
      row.decisionRevision += 1;
      return this.view(run, row);
    }
    row.needsReview = false;
    row.returnedFor = null;
    row.returnedForDisagreement = false;
    row.disputedDecision = null;
    row.disputedOpinion = null;
    row.decision = decision;
    row.reviewer = '시험 사용자';
    row.reviewedAt = new Date().toISOString();
    row.decisionRevision += 1;
    this.withdraw(run, rowId, decision);
    return this.view(run, row);
  }

  undo(projectId: string, runId: string, rowId: number, guard: DecisionGuard): InspectionRow {
    const run = this.get(projectId, runId);
    const row = run.rows.find((r) => r.id === rowId);
    if (!row) throw new ApiError('not_found', '검사 사진을 찾을 수 없습니다.');
    this.guard(run, row, guard);
    const taken = this.takeBack(run, row);
    if (taken) return taken;
    if (row.decision === null) throw new ApiError('no_decision', '되돌릴 확정 판정이 없습니다.');
    const before = row.decision;
    if (guard.records && guard.records !== undoRecords(row))
      throw new ApiError(
        'undo_records_changed',
        '되돌릴 기록이 바뀌어 아무것도 기록하지 않았습니다. 최신 판정을 확인하십시오.',
      );
    if (undoRecords(row) === 'disagreement') {
      // 서버처럼: 다른 사람의 확정은 되돌리지 않고 다른 의견으로 기록한다. 사진은 재검 대기가 된다.
      run.audit.push({ rowId, event: 'disagreement', before, after: null });
      row.decision = null;
      row.closureReason = null;
      row.reviewer = null;
      row.reviewedAt = null;
      row.decisionRevision += 1;
      row.decisionSourceRun = null;
      row.carriedDecision = null;
      row.needsReview = true;
      row.returnedFor = null;
      row.returnedForDisagreement = true;
      row.disputedDecision = before;
      row.disputedOpinion = null;
      row.settlement = disputeAgain(row);
      this.withdraw(run, rowId, null);
      if (run.field && row.fieldAssignment)
        this.field?.changed(projectId, { runId, rowId, before, after: null });
      return this.view(run, row);
    }
    run.audit.push({ rowId, event: 'undo', before: row.decision, after: null });
    row.decision = null;
    row.closureReason = null;
    row.reviewer = null;
    row.reviewedAt = null;
    row.decisionRevision += 1;
    // 서버처럼: 사람이 판단한 뒤에는 모델의 자동 합격으로 돌아가지 않고(불합격을 되돌린 불량 판단 사진도)
    // 다시 재검 대기가 된다.
    if (row.verdict === 'OK' || (row.verdict === 'NG' && before === 'NG')) {
      row.needsReview = true;
      row.returnedFor = 'decision_undone';
    }
    this.withdraw(run, rowId, null);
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
    shown: 'confirm' | 'dismiss' | null,
  ): InspectionRow {
    const run = this.get(projectId, runId);
    const row = run.rows.find((r) => r.id === rowId);
    const region = row?.regionDecisions?.[index];
    if (!row || !region) throw new ApiError('not_found', '검사 영역을 찾을 수 없습니다.');
    if (region.evidenceHash !== evidenceHash)
      throw new ApiError('evidence_changed', '검사 영역이 변경되었습니다.');
    if (region.decision !== shown)
      throw new ApiError(
        'region_answer_changed',
        '이 영역의 답이 바뀌어 기록하지 않았습니다. 지금 표시된 답을 확인한 뒤 다시 답하십시오.',
      );
    region.decision = decision;
    region.sourceRun = null;
    region.reviewer = '시험 사용자';
    region.reviewedAt = new Date().toISOString();
    // 서버처럼: 불량으로 확인한 영역은 그 사진에 대한 불량 의견이다. 합격이던 사진은 재검 대기가 된다.
    const confirmed = decision === 'confirm';
    region.defectStands = confirmed;
    region.ownDefect = confirmed;
    const passes = row.decision === 'OK' || (row.decision === null && row.verdict === 'OK');
    if (confirmed && !row.needsReview && passes) {
      row.decision = null;
      row.reviewer = null;
      row.reviewedAt = null;
      row.needsReview = true;
      row.returnedFor = 'region_defect';
      this.withdraw(run, rowId, null);
    }
    return this.view(run, row);
  }

  /** 접수했으나 판정하지 않은 사진 (서버처럼 100장씩) */
  unjudged(projectId: string, runId: string, after: number): UnjudgedPhotos {
    const run = this.get(projectId, runId);
    const left = run.names.map((name, index) => ({ id: index + 1, name })).slice(run.processed);
    const items = left.filter((photo) => photo.id > after);
    return {
      items: items.slice(0, 100),
      nextCursor: items.length > 100 ? items[99]!.id : null,
      total: after ? null : left.length,
    };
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

  copy(projectId: string, runId: string, folder: string, projectName = projectId): InspectionCopy {
    const run = this.get(projectId, runId);
    if (run.state !== 'completed' && run.state !== 'aborted')
      throw new ApiError('run_active', '검사가 끝난 뒤 복사하세요.');
    if (!run.processed)
      throw new ApiError('no_results_to_copy', '처리한 사진이 없어 복사할 수 없습니다.');
    if (run.rows.some((r) => r.needsReview))
      throw new ApiError('needs_review', friendlyMessage('needs_review', ''));
    if (!FOLDERS.output.includes(folder))
      throw new ApiError('not_found', '등록 폴더를 찾을 수 없습니다.');
    // 서버처럼 사람이 여는 폴더 이름: 프로젝트_검사 시각_검사 이름_복사 시각 (식별자를 쓰지 않는다)
    const source = run.folder ? `폴더 검사 ${run.folder}` : '사진 업로드 검사';
    const stamp = (at: Date, seconds: boolean) =>
      at
        .toISOString()
        .slice(0, seconds ? 19 : 16)
        .replace('T', '_')
        .replace(/:/g, '');
    this.copies += 1;
    const snapshot = `${projectName}_${stamp(new Date(run.createdAt), false)}_${source}_복사 ${stamp(
      new Date(Date.UTC(2026, 11, 1, 7, 0, this.copies)),
      true,
    )}`;
    const word: Record<string, string> = { OK: '합격', NG: '불합격', REVIEW: '재검' };
    const copied: Record<string, number> = Object.create(null);
    for (const r of run.rows) {
      const key = r.decision ?? r.verdict ?? r.prediction ?? 'REVIEW';
      const label = word[key] ?? key;
      copied[label] = (copied[label] ?? 0) + 1;
    }
    return { folder, snapshot, copied };
  }

  /** 사진 보기 정보: 가짜 사진은 320×240 벡터 그림 하나라 조각 단계가 없다 (바탕만으로 선명하다). */
  photoView(projectId: string, runId: string, rowId: number): InspectionPhotoView {
    const row = this.get(projectId, runId).rows.find((r) => r.id === rowId);
    if (!row) throw new ApiError('not_found', '검사 사진을 찾을 수 없습니다.');
    const width = row.width ?? 320;
    const height = row.height ?? 240;
    const photoContent = `fake-${rowId}`;
    return {
      width,
      height,
      tileSize: 1024,
      maxLevel: 0,
      baseLongSide: Math.max(width, height),
      photoContent,
    };
  }

  /**
   * 사진 보기의 바탕. 서버처럼 박스 테두리는 빼고(화면이 그린다) 래스터 표시만 겹친다.
   * 가짜에서는 패치 후보의 점수 분포 대신 후보 자리를 옅게 칠한다.
   */
  viewUrl(
    projectId: string,
    runId: string,
    rowId: number,
    _part: 'base' | { level: number; col: number; row: number },
    overlay: boolean,
  ): string {
    const url = this.imageUrl(projectId, runId, rowId, false);
    const row = this.get(projectId, runId).rows.find((r) => r.id === rowId);
    const { width, height } = this.photoView(projectId, runId, rowId);
    const spots = overlay ? (row?.candidates ?? []) : [];
    const rects = spots
      .map(
        (c) =>
          `<rect x="${c.x}" y="${c.y}" width="${c.width}" height="${c.height}" fill="red" opacity=".35"/>`,
      )
      .join('');
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}"><image href="${url}" width="${width}" height="${height}" preserveAspectRatio="none"/>${rects}</svg>`;
    return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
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
export function fakePackageBlob(modelId: string, task: TaskKind, name?: string | null): Blob {
  const enc = new TextEncoder();
  if (task === 'reading') {
    const zip = buildZip([
      { name: 'recipe.json', data: enc.encode(JSON.stringify({ suspendOK: true })) },
      { name: 'predict.py', data: enc.encode('# 예제\n') },
      { name: 'Apache-2.0.txt', data: enc.encode('Apache-2.0') },
    ]);
    return new Blob([zip as BlobPart], { type: 'application/zip' });
  }
  const meta = {
    modelId,
    modelDisplayName: name ?? null,
    engine: 'GetiTune EfficientNet-B0',
    classes: task === 'kinds' ? ['나사', '너트', '와셔'] : ['양품', '불량'],
    input_size: [224, 224],
    mean: [0.485, 0.456, 0.406],
    std: [0.229, 0.224, 0.225],
    pretrained: false,
    policy: {
      threshold: 0.6,
      defectThreshold: 0.6,
      normal: task === 'kinds' ? [] : ['양품'],
      suspendOK: true,
    },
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

function uncheckedRejects(rows: InspectionRow[]) {
  const left = rows.filter((r) => !r.needsReview && r.verdict === 'NG' && r.decision === null);
  return left.length ? { count: left.length, first: left[0]!.id } : null;
}
