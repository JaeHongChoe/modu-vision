import type { ApprovalItem } from './timeline';
import type { WriteValue } from './approvalPreview';
import { numberOf } from './cardNames';

export type CardPhoto = { id: string; name: string; label: string };

export function cardPhotos(item: ApprovalItem, values: WriteValue[]): CardPhoto[] | null {
  const raw = item.target.cardPhotos;
  if (!Array.isArray(raw) || !raw.length) return null;
  const field = ['send_candidate', 'freeze_holdout'].includes(item.tool);
  const idPattern = field ? /^[a-f0-9]{32}(-[1-9]\d*)?$/ : /^[\w-]+$/;
  const ids = new Set<string>();
  for (const row of raw) {
    if (
      !row ||
      typeof row.id !== 'string' ||
      !idPattern.test(row.id) ||
      ids.has(row.id) ||
      typeof row.name !== 'string' ||
      !row.name.trim() ||
      typeof row.label !== 'string' ||
      !row.label.trim()
    )
      return null;
    ids.add(row.id);
  }
  const explicit = values.filter(({ path }) =>
    field
      ? /^body\.decisionId(s\[\d+\])?$/.test(path)
      : /^body\.(selection\.)?ids\[\d+\]$/.test(path),
  );
  if (
    (field || explicit.length) &&
    (explicit.length !== ids.size || !explicit.every((row) => ids.delete(numberOf(row)!)))
  )
    return null;
  return raw;
}

export function cardPhotoUrl(project: string, tool: string, id: string) {
  const base = '/api/v2/projects/' + encodeURIComponent(project);
  if (tool === 'freeze_holdout' || tool === 'send_candidate') {
    const [jid, pid] = id.split('-');
    return pid
      ? base + '/inspections/' + jid + '/photos/' + pid + '/image?size=512'
      : base + '/line-decisions/' + id + '/photo';
  }
  return base + '/photos/' + (tool === 'restore_photos' ? 'excluded/' : '') + id + '/thumbnail';
}
