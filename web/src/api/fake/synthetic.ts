import { searchText } from '../../domain/searchText';
import { ApiError, type Dataset, type Project } from '../types';
import { friendlyMessage } from '../errors';
import { SOURCE_PAGE_SIZE, type SyntheticApi, type SynthesisRecord } from '../synthetic';
import { countsOf, type SynthesisSettings } from '../../domain/synthesis';
import { encodePng, pngDataUrl } from './png';

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

interface Deps {
  speedUp: number;
  source(projectId: string): { project: Project; dataset: Dataset };
  /** 모델이 학습할 때 쓴 결함 생성 설정 (없으면 쓰지 않은 모델) */
  synthesisOf(projectId: string, modelId: string): SynthesisSettings | null;
}

interface GoodPhoto {
  id: string;
  file: string;
}

/** 확인한 양품: 분류는 정상 이름표, 검출은 박스 없이 확인한 사진, 분할은 결함 없이 확인한 사진 */
function goodPhotos(dataset: Dataset, project: Project): GoodPhoto[] {
  if (dataset.kind === 'classification') {
    const normal = project.normalLabel;
    const label = dataset.labels.find((l) => l.name === normal);
    return (label?.photoIds ?? [])
      .map((id) => dataset.photos[id])
      .filter((p): p is NonNullable<typeof p> => Boolean(p))
      .map((p) => ({ id: p.id, file: p.file }));
  }
  if (dataset.kind === 'detection')
    return dataset.photos
      .filter((p) => {
        const a = dataset.annotations[p.id];
        return a?.reviewed && a.boxes.length === 0;
      })
      .map((p) => ({ id: p.id, file: p.file }));
  return dataset.photos
    .filter((p) => {
      const m = dataset.masks[p.id];
      return m?.reviewed && m.classes.length === 0;
    })
    .map((p) => ({ id: p.id, file: p.file }));
}

const W = 240;
const H = 160;

/** 합성 미리보기(가짜): 양품 판 위에 시드로 정한 자리에 긁힘 하나. SYNTHETIC 표시 상자와 마스크를 같이 만든다. */
function images(seed: number) {
  const x0 = 40 + (seed % 7) * 18;
  const y0 = 50 + (seed % 5) * 12;
  const plate = new Uint8Array(W * H * 4);
  const mask = new Uint8Array(W * H * 4);
  const preview = new Uint8Array(W * H * 4);
  for (let y = 0; y < H; y++)
    for (let x = 0; x < W; x++) {
      const i = (y * W + x) * 4;
      const inScratch = x >= x0 && x < x0 + 64 && Math.abs(y - (y0 + (x - x0) * 0.25)) < 2;
      const base = 168 + ((x * 7 + y * 3) % 12);
      const v = inScratch ? 70 : base;
      for (const buf of [plate, preview]) {
        buf[i] = v;
        buf[i + 1] = v;
        buf[i + 2] = v + 6;
        buf[i + 3] = 255;
      }
      const m = inScratch ? 255 : 0;
      mask[i] = mask[i + 1] = mask[i + 2] = m;
      mask[i + 3] = 255;
      // SYNTHETIC 표시: 왼쪽 위 검은 상자
      if (x < 82 && y < 19) {
        preview[i] = preview[i + 1] = preview[i + 2] = x % 9 < 5 && y > 6 && y < 13 ? 235 : 0;
      }
    }
  const url = (px: Uint8Array) => pngDataUrl(encodePng(W, H, 4, px));
  return { preview: url(preview), mask: url(mask), image: url(plate) };
}

export function createFakeSynthetic(deps: Deps): SyntheticApi {
  let n = 0;
  return {
    async syntheticSources(id, name, offset) {
      const { project, dataset } = deps.source(id);
      const good = goodPhotos(dataset, project);
      const query = searchText(name.trim());
      const matches = good
        .filter((p) => searchText(p.file).includes(query))
        .map((p) => ({ ...p, available: !p.id.startsWith('held-') }))
        .sort((a, b) => Number(b.available) - Number(a.available));
      return {
        good: good.length,
        available: matches.filter((p) => p.available).length,
        matched: matches.length,
        normalRequired: dataset.kind === 'classification' && !project.normalLabel,
        items: matches.slice(offset, offset + SOURCE_PAGE_SIZE),
      };
    },
    async createSyntheticPreview(_projectId, request) {
      await sleep(250 / deps.speedUp);
      if (request.photoId.startsWith('held-'))
        throw new ApiError('held_out_photo', friendlyMessage('held_out_photo', ''));
      if (request.photoId.startsWith('defect-'))
        throw new ApiError('good_photo_required', friendlyMessage('good_photo_required', ''));
      n += 1;
      const img = images(request.seed);
      return {
        id: `fake-synthetic-${n}`,
        synthetic: true,
        sourcePhotoId: request.photoId,
        pasted: request.options.mode === 'mixed' && Boolean(request.options.pasteFraction),
        previewUrl: img.preview,
        maskUrl: img.mask,
        imageUrl: img.image,
        seed: request.seed,
      };
    },
    async getSynthesisRecord(projectId, modelId): Promise<SynthesisRecord> {
      await sleep(60 / deps.speedUp);
      const synthesis = deps.synthesisOf(projectId, modelId);
      if (!synthesis) return { synthesis: null, counts: null };
      const only = synthesis.mode !== 'mixed';
      return {
        synthesis,
        counts: countsOf({
          goodPhotos: 124,
          realDefectPhotos: only ? 0 : 40,
          syntheticDefects: Math.round(124 * (synthesis.syntheticPerGood ?? 1) * 12),
          pastedDefects: only ? 0 : 752,
        }),
      };
    },
  };
}
