import type {
  ProposalResult,
  ReaderCatalogue,
  ReaderComparison,
  ReaderRecord,
  ReadingApi,
  ReadingModel,
  ReadingPhoto,
  ReadingPrediction,
  RegionDraftState,
  Transcript,
  TuneJob,
} from '../reading';
import type { Http } from './client';
import { predictUpload } from './predictUpload';

const base = (projectId: string) => `/projects/${encodeURIComponent(projectId)}`;
const enc = encodeURIComponent;

interface ServerPhoto {
  id: string;
  name: string;
  thumbnailUrl?: string;
  originalUrl?: string;
  width?: number;
  height?: number;
}

/** 서버가 엔진마다 다른 code(ocr_engine_unavailable 등)를 주므로 code를 바꾸지 않는다. */
export function createHttpReading(http: Http): ReadingApi {
  return inner(http);
}

function inner(http: Http): ReadingApi {
  const model = (p: string, m: string) => `${base(p)}/models/${enc(m)}`;
  const transcript = (p: string, m: string, ph: string) =>
    `${model(p, m)}/photos/${enc(ph)}/transcript`;
  return {
    async listPhotos(projectId) {
      const out: ReadingPhoto[] = [];
      let cursor: string | null = null;
      do {
        const q: string = cursor ? `&cursor=${enc(cursor)}` : '';
        const page: { items: ServerPhoto[]; nextCursor?: string | null } = await http.get(
          `${base(projectId)}/photos?limit=500${q}`,
        );
        for (const p of page.items)
          out.push({
            id: p.id,
            name: p.name,
            thumbnailUrl: http.url(p.thumbnailUrl?.replace(/^\/api\/v2/, '') ?? ''),
            originalUrl: http.url(
              (p.originalUrl ?? `/api/v2${base(projectId)}/photos/${p.id}/original`).replace(
                /^\/api\/v2/,
                '',
              ),
            ),
            width: p.width ?? 0,
            height: p.height ?? 0,
          });
        cursor = page.nextCursor ?? null;
      } while (cursor);
      return out;
    },
    getProposals: (p, photoId, detector, recognizer) =>
      http.get<ProposalResult>(
        `${base(p)}/photos/${enc(photoId)}/ocr-proposals?detector=${detector}&recognizer=${recognizer}`,
      ),
    createReader: (p, body) =>
      http.create<ReaderRecord>('리더 만들기가', `${base(p)}/ocr/readers`, body),
    getCatalogue: (p) => http.get<ReaderCatalogue>(`${base(p)}/training/catalogue`),
    listReaders: (p) =>
      http.get<{ items: ReadingModel[]; activeModelId: string | null }>(`${base(p)}/models`),
    getReader: (p, m) => http.get<ReaderRecord>(`${model(p, m)}/results`),
    async setActiveReader(p, m) {
      await http.json(`${model(p, m)}/active`, { method: 'PUT' });
    },
    readPhoto(p, m, file) {
      return predictUpload<ReadingPrediction>(http, model(p, m), file);
    },
    getTranscript: (p, m, ph) => http.get<Transcript>(transcript(p, m, ph)),
    saveTranscript: (p, m, ph, texts, revision) =>
      http.json<Transcript>(transcript(p, m, ph), {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ texts, revision }),
      }),
    acceptTranscript: (p, m, ph, revision) =>
      http.post<Transcript>(`${transcript(p, m, ph)}/accept`, { revision }),
    importTranscripts: (p, m, csv) =>
      http.post<{ draftPhotos: number }>(`${model(p, m)}/ocr/transcripts/import`, { csv }),
    startTune: (p, m, epochs) =>
      http.create<TuneJob>('문자 읽기 학습이', `${model(p, m)}/ocr/fine-tune`, { epochs }),
    getTune: (p, jobId) => http.get<TuneJob>(`${base(p)}/jobs/${enc(jobId)}`),
    cancelTune: (p, jobId) => http.post<TuneJob>(`${base(p)}/jobs/${enc(jobId)}/cancel`),
    compareReaders: (p, models) =>
      http.create<ReaderComparison>('모델 비교가', `${base(p)}/models/compare`, { models }),
    getRegionDraft: (p) => http.get<RegionDraftState>(`${base(p)}/ocr/region-draft`),
    putRegionDraft: (p, revision, draft) =>
      http.json<RegionDraftState>(`${base(p)}/ocr/region-draft`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ revision, draft }),
      }),
  };
}
