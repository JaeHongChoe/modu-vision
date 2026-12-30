import type { SmartTools } from '../smart';
import type { SmartProposal } from '../generated';
import { encodePng, pngDataUrl } from './png';
import { ApiError } from '../types';

export function fakeSmart(
  state: (p: string, f: string) => { width: number; height: number; revision: number },
  accept: (p: string, f: string, s: SmartProposal, label: string) => Promise<void>,
): SmartTools {
  const pending = new Map<string, SmartProposal>();
  return {
    async read(p, f) {
      return pending.get(p + '/' + f) ?? null;
    },
    async prompt(p, f, body) {
      const key = p + '/' + f;
      const { width, height, revision } = state(p, f);
      const previous = pending.get(key);
      if (body.refine && previous?.revision !== revision)
        throw new ApiError('revision_conflict', '사진을 다시 여십시오.');
      const pt = body.positive?.[0] ?? body.negative?.[0] ?? [0, 0];
      let [x, y, right, bottom] = body.box ?? [pt[0] - 5, pt[1] - 5, pt[0] + 6, pt[1] + 6];
      if (body.refine && previous) {
        const [l, t, w, h] = previous.tightBox;
        [x, y, right, bottom] = body.negative?.length
          ? [l + 1, t + 1, l + w, t + h]
          : [
              Math.min(l, pt[0]),
              Math.min(t, pt[1]),
              Math.max(l + w, pt[0] + 1),
              Math.max(t + h, pt[1] + 1),
            ];
      }
      x = Math.max(0, Math.min(width - 1, Math.round(x)));
      y = Math.max(0, Math.min(height - 1, Math.round(y)));
      right = Math.max(x + 1, Math.min(width, Math.round(right)));
      bottom = Math.max(y + 1, Math.min(height, Math.round(bottom)));
      const pixels = new Uint8Array(width * height);
      for (let row = y; row < bottom; row++) pixels.fill(255, row * width + x, row * width + right);
      const corners: [number, number][] = [
        [x, y],
        [right, y],
        [right, bottom],
        [x, bottom],
      ];
      const proposal: SmartProposal = {
        id: crypto.randomUUID(),
        revision,
        digest: key,
        score: 0.8,
        polygons: [corners],
        rotatedBox: corners,
        tightBox: [x, y, right - x, bottom - y],
        replaces: [],
        maskPng: pngDataUrl(encodePng(width, height, 1, pixels)).split(',')[1]!,
      };
      pending.set(key, proposal);
      return proposal;
    },
    async decide(p, f, id, body) {
      const key = p + '/' + f,
        s = pending.get(key);
      if (!s || s.id !== id) throw new ApiError('not_found', '제안을 다시 여십시오.');
      const { revision } = state(p, f);
      if (body.action === 'accept') {
        if (revision !== s.revision)
          throw new ApiError('revision_conflict', '사진을 다시 여십시오.');
        await accept(p, f, s, body.label!);
      }
      pending.delete(key);
      return { revision: revision + Number(body.action === 'accept') };
    },
  };
}
