import { ApiError } from '../types';
import { friendlyMessage } from '../errors';
import { cleanRule, satisfies } from '../../domain/reading';
import type {
  ReadingProposal,
  ReaderRecord,
  ReaderRegion,
  ReadingApi,
  ReadingBox,
  ReadingPhoto,
  ReadingPrediction,
  RegionCalibration,
  RegionDraftState,
  Transcript,
  TuneJob,
} from '../reading';

interface Deps {
  speedUp: number;
  /** 문자 읽기 엔진을 설치하지 않은 서버 (409 engine_unavailable) */
  engineMissing: boolean;
  trainingMissing: boolean;
  /** 가짜 어댑터의 모델 번호를 프로젝트 기록에 더한다 */
  activate(projectId: string, modelId: string): void;
}

const W = 320;
const H = 120;
const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));
const fail = (code: string, message = '') => new ApiError(code, friendlyMessage(code, message));

/** 합성 사진: 흰 바탕에 로트 번호 두 줄 (모두 시험이 만든 값) */
function photoSvg(text: string): string {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}"><rect width="${W}" height="${H}" fill="#e9e6df"/><text x="20" y="58" font-family="monospace" font-size="38" fill="#222">${text}</text><text x="20" y="100" font-family="monospace" font-size="20" fill="#555">LOT 12</text></svg>`;
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

export const truthOf = (index: number) => `KA-${String(387600 + index)}`;

interface Model {
  record: ReaderRecord;
  createdAt: number;
  transcripts: Map<string, Transcript>;
}

export function createFakeReading(deps: Deps): ReadingApi & {
  addSamples(projectId: string): number;
} {
  const photos = new Map<string, ReadingPhoto[]>();
  const models = new Map<string, Map<string, Model>>();
  const active = new Map<string, string>();
  const tunes = new Map<
    string,
    { job: TuneJob; started: number; parent: string; projectId: string }
  >();
  let seq = 0;
  const regionDrafts = new Map<string, RegionDraftState>();
  let draftRevisions = 0;

  const photosOf = (p: string) => photos.get(p) ?? [];
  const modelsOf = (p: string) => {
    const m = models.get(p) ?? new Map<string, Model>();
    models.set(p, m);
    return m;
  };
  const model = (p: string, id: string) => {
    const m = modelsOf(p).get(id);
    if (!m) throw fail('not_found');
    return m;
  };
  const requireEngine = () => {
    if (deps.engineMissing) throw fail('ocr_engine_unavailable');
  };

  function read(rec: ReaderRecord, name: string): ReadingPrediction {
    const match = /(\d{3,})/.exec(name);
    const base = match ? Number(match[1]) : 0;
    const weak = name.includes('weak');
    const broken = name.includes('broken');
    if (broken) return { verdict: 'REVIEW', readings: [], reason: 'region_count_changed' };
    const readings = rec.regions.map((region, i) => {
      const text = i === 0 ? truthOf(base) : 'LOT 12';
      const scores = [...text].map((_, k) => (weak && i === 0 && k === 4 ? 0.62 : 0.99));
      const confidence = Math.min(...scores);
      const ok = satisfies(text, region.rule);
      const verdict =
        region.threshold !== null && confidence > region.threshold && ok !== null
          ? ok
            ? ('OK' as const)
            : confidence > 0.95
              ? ('NG' as const)
              : ('REVIEW' as const)
          : ('REVIEW' as const);
      const box = region.box ?? ([20, i === 0 ? 20 : 70, 300, i === 0 ? 62 : 100] as ReadingBox);
      return { text, characterConfidence: scores, confidence, box, verdict };
    });
    const vs = new Set(readings.map((r) => r.verdict));
    return {
      verdict: vs.has('NG') ? 'NG' : vs.size === 1 && vs.has('OK') ? 'OK' : 'REVIEW',
      readings,
      reason: null,
    };
  }

  return {
    addSamples(projectId) {
      const list = photosOf(projectId);
      const start = list.length;
      const added = Array.from({ length: 8 }, (_, i): ReadingPhoto => {
        const n = start + i;
        const id = `ph${String(n + 1).padStart(3, '0')}`.padEnd(12, '0');
        const url = photoSvg(truthOf(n));
        return {
          id,
          name: `lot-${String(n).padStart(3, '0')}.png`,
          thumbnailUrl: url,
          originalUrl: url,
          width: W,
          height: H,
        };
      });
      photos.set(projectId, [...list, ...added]);
      return added.length;
    },
    async listPhotos(projectId) {
      return [...photosOf(projectId)];
    },
    async getProposals(projectId, photoId) {
      await sleep(150 / deps.speedUp);
      requireEngine();
      const index = photosOf(projectId).findIndex((p) => p.id === photoId);
      if (index < 0) throw fail('not_found');
      const make = (text: string, box: ReadingBox, c: number): ReadingProposal => ({
        text,
        characterConfidence: [...text].map(() => c),
        confidence: c,
        box,
        verdict: 'REVIEW',
      });
      return {
        photoId,
        proposals: [
          make(truthOf(index), [20, 20, 300, 62], 0.97),
          make('LOT 12', [20, 70, 200, 100], 0.91),
        ],
      };
    },
    async createReader(projectId, body) {
      await sleep(250 / deps.speedUp);
      requireEngine();
      const reference = photosOf(projectId).find((p) => p.id === body.referencePhotoId);
      if (!reference) throw fail('not_found');
      for (const r of body.regions) {
        const b = r.box;
        if (
          body.automatic
            ? b
            : !b ||
              !(0 <= b[0] && b[0] < b[2] && b[2] <= W && 0 <= b[1] && b[1] < b[3] && b[3] <= H)
        )
          throw fail('invalid_region');
      }
      const ids = new Set<string>();
      const rows = body.calibration ?? [];
      if (body.transcriptModelId && rows.length) throw fail('invalid_calibration');
      for (const c of rows) {
        if (ids.has(c.photoId) || c.texts.length !== body.regions.length || c.texts.some((t) => !t))
          throw fail('invalid_calibration');
        ids.add(c.photoId);
      }
      let fit = Math.floor(rows.length / 2);
      let audit = rows.length - fit;
      if (body.transcriptModelId) {
        const prev = model(projectId, body.transcriptModelId);
        const accepted = [...prev.transcripts.values()].filter((t) => t.accepted).length;
        fit = Math.floor(accepted / 2);
        audit = accepted - fit;
      }
      // 독립 확인에 충분한 정답이 있을 때만 자동 판정을 켠다 (실제 서버는 규칙 종류별로 1건 또는 29건)
      const calibration: RegionCalibration[] = body.regions.map((r) => {
        const rule = cleanRule(r.rule ?? {});
        const required = rule.allowed || rule.length || !Object.keys(rule).length ? 29 : 1;
        const enabled = fit >= 2 && audit >= required;
        return {
          fit,
          audit,
          candidate: enabled ? 0.9 : null,
          minimum: Object.keys(rule).length ? 0.65 : 0.98,
          correctlyReadViolations: 0,
          requiredAuditPasses: required,
          auditPassed: audit,
          auditWrong: 0,
          enabled,
        };
      });
      const regions: ReaderRegion[] = body.regions.map((r, i) => ({
        box: (r.box as ReadingBox | null | undefined) ?? null,
        rule: cleanRule(r.rule ?? {}),
        threshold: calibration[i]?.enabled ? 0.9 : null,
      }));
      seq += 1;
      const id = `job_ocr_${seq}`.padEnd(40, '0');
      const record: ReaderRecord = {
        modelId: id,
        detector: body.detector ?? 'mobile',
        recognizer: body.recognizer ?? 'mobile',
        enhanced: body.enhanced ?? true,
        automatic: body.automatic ?? false,
        size: [W, H],
        regions,
        threshold: regions.every((r) => r.threshold !== null) ? 0.9 : null,
        calibration,
        calibrationPhotos: [...ids],
        referencePhotoId: body.referencePhotoId,
      };
      const transcripts = new Map<string, Transcript>(
        rows.map(({ photoId, texts }) => [
          photoId,
          { revision: 1, draft: texts, accepted: null, trainingTexts: texts },
        ]),
      );
      modelsOf(projectId).set(id, { record, createdAt: seq, transcripts });
      if (!active.has(projectId)) {
        active.set(projectId, id);
        deps.activate(projectId, id);
      }
      return record;
    },
    async getCatalogue() {
      return {
        models: [
          {
            id: 'korean_PP-OCRv5_mobile_rec',
            engineAvailable: !deps.engineMissing,
            trainable: !deps.trainingMissing,
            typicalUse: '한글·영문·숫자',
            detectors: { mobile: !deps.engineMissing, server: false },
          },
          {
            id: 'PP-OCRv5_server_rec',
            engineAvailable: false,
            trainable: false,
            typicalUse: '영문·중문·일문·숫자',
            detectors: { mobile: false, server: false },
          },
        ],
      };
    },
    async listReaders(projectId) {
      return {
        items: [...modelsOf(projectId).entries()]
          .sort((a, b) => b[1].createdAt - a[1].createdAt)
          .map(([id, m]) => ({ id, name: null, createdAt: m.createdAt })),
        activeModelId: active.get(projectId) ?? null,
      };
    },
    async getReader(projectId, modelId) {
      return model(projectId, modelId).record;
    },
    async setActiveReader(projectId, modelId) {
      model(projectId, modelId);
      active.set(projectId, modelId);
      deps.activate(projectId, modelId);
    },
    async readPhoto(projectId, modelId, file) {
      await sleep(200 / deps.speedUp);
      requireEngine();
      return read(model(projectId, modelId).record, file.name);
    },
    async getTranscript(projectId, modelId, photoId) {
      return (
        model(projectId, modelId).transcripts.get(photoId) ?? {
          revision: 0,
          draft: null,
          accepted: null,
        }
      );
    },
    async saveTranscript(projectId, modelId, photoId, texts, revision) {
      const m = model(projectId, modelId);
      const cur = m.transcripts.get(photoId) ?? { revision: 0, draft: null, accepted: null };
      if (cur.revision !== revision) throw fail('revision_conflict');
      if (texts.length !== m.record.regions.length || texts.some((t) => !t || t.length > 256))
        throw fail('invalid_transcript');
      const next = { ...cur, revision: revision + 1, draft: texts };
      m.transcripts.set(photoId, next);
      return next;
    },
    async acceptTranscript(projectId, modelId, photoId, revision) {
      const m = model(projectId, modelId);
      const cur = m.transcripts.get(photoId);
      if (!cur || cur.revision !== revision || cur.draft === null) throw fail('revision_conflict');
      const next = { ...cur, revision: revision + 1, accepted: cur.draft, draft: null };
      m.transcripts.set(photoId, next);
      return next;
    },
    async importTranscripts(projectId, modelId, csv) {
      const m = model(projectId, modelId);
      const lines = (csv.charCodeAt(0) === 0xfeff ? csv.slice(1) : csv).trim().split(/\r?\n/);
      if (lines[0] !== 'photoId,region,text,revision') throw fail('invalid_csv');
      const count = m.record.regions.length;
      const grouped = new Map<string, Map<number, [string, number]>>();
      for (const line of lines.slice(1)) {
        const [pid, region, text, rev] = line.split(',');
        const idx = Number(region) - 1;
        if (
          !pid ||
          !text ||
          !Number.isInteger(idx) ||
          idx < 0 ||
          idx >= count ||
          !Number.isInteger(Number(rev))
        )
          throw fail('invalid_csv');
        const rows = grouped.get(pid) ?? new Map<number, [string, number]>();
        if (rows.has(idx)) throw fail('invalid_csv');
        rows.set(idx, [text, Number(rev)]);
        grouped.set(pid, rows);
      }
      if (grouped.size === 0 || [...grouped.values()].some((r) => r.size !== count))
        throw fail('invalid_csv');
      for (const [pid, rows] of grouped) {
        const cur = m.transcripts.get(pid) ?? { revision: 0, draft: null, accepted: null };
        if ([...rows.values()].some(([, rev]) => rev !== cur.revision))
          throw fail('revision_conflict');
        m.transcripts.set(pid, {
          ...cur,
          revision: cur.revision + 1,
          draft: [...Array(count).keys()].map((i) => (rows.get(i) as [string, number])[0]),
        });
      }
      return { draftPhotos: grouped.size };
    },
    async startTune(projectId, modelId, epochs) {
      requireEngine();
      if (deps.trainingMissing) throw fail('ocr_engine_unavailable');
      const parent = model(projectId, modelId);
      if (parent.record.automatic || parent.record.recognizer !== 'mobile' || parent.record.parent)
        throw fail('unsupported_reader');
      seq += 1;
      const id = `job_ocr_${seq}`.padEnd(40, '0');
      const job: TuneJob = { id, state: 'queued', error: null };
      tunes.set(id, { job, started: Date.now(), parent: modelId, projectId });
      void (async () => {
        await sleep(300 / deps.speedUp);
        if (job.state === 'stopping') return void (job.state = 'stopped');
        job.state = 'running';
        await sleep((200 * epochs) / deps.speedUp);
        if ((job.state as string) === 'stopping') return void (job.state = 'stopped');
        const accepted = [...parent.transcripts.values()].filter((t) => t.accepted).length;
        const regions = parent.record.regions.length;
        const crops = Math.max(1, Math.floor(accepted / 5)) * regions;
        const exact = Math.floor(crops * 0.7);
        const child: ReaderRecord = {
          ...parent.record,
          modelId: id,
          parent: modelId,
          splitDigest: 'fake-split-digest',
          metrics: {
            before: {
              all: {
                crops,
                characters: 90,
                edits: 3,
                exact,
                characterAccuracy: 0.9667,
                wholeStringAccuracy: crops ? exact / crops : 0,
              },
            },
            after: {
              all: {
                crops,
                characters: 90,
                edits: 0,
                exact: crops,
                characterAccuracy: 1,
                wholeStringAccuracy: 1,
              },
            },
          },
        };
        modelsOf(projectId).set(id, { record: child, createdAt: ++seq, transcripts: new Map() });
        job.state = 'done';
      })();
      return { ...job };
    },
    async getTune(_p, jobId) {
      const t = tunes.get(jobId);
      if (!t) throw fail('not_found');
      return { ...t.job };
    },
    async cancelTune(_p, jobId) {
      const t = tunes.get(jobId);
      if (!t) throw fail('not_found');
      if (!['queued', 'running'].includes(t.job.state)) throw fail('job_finished');
      t.job.state = 'stopping';
      return { ...t.job };
    },
    // 서버처럼 사람마다 프로젝트에 하나 (가짜에는 사람이 하나뿐이다)
    async getRegionDraft(projectId) {
      const d = regionDrafts.get(projectId);
      return d
        ? { ...d, draft: structuredClone(d.draft) }
        : { revision: null, draft: null, expiresAt: null };
    },
    async putRegionDraft(projectId, revision, draft) {
      const d = regionDrafts.get(projectId);
      if ((d?.revision ?? null) !== revision) throw fail('revision_conflict');
      const saved = {
        revision: `r${++draftRevisions}`,
        draft: structuredClone(draft),
        expiresAt: new Date(Date.now() + 30 * 86_400_000).toISOString(),
      };
      regionDrafts.set(projectId, saved);
      return { ...saved, draft: structuredClone(saved.draft) };
    },
    async compareReaders(projectId, ids) {
      if (new Set(ids).size !== ids.length) throw fail('invalid_models');
      const recs = ids.map((id) => model(projectId, id).record);
      const children = recs.filter((r) => r.splitDigest);
      if (!children.length) throw fail('different_split');
      return {
        splitDigest: 'fake-split-digest',
        models: recs.map((r) => {
          const row =
            r.metrics?.after?.all ??
            children.find((c) => c.parent === r.modelId)?.metrics?.before?.all;
          if (!row) throw fail('different_split');
          return { modelId: r.modelId, ...row };
        }),
      };
    },
  };
}
