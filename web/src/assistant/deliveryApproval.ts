import { receiverAddress } from '../domain/webhook';
import { readableText, unsafeNameBreak } from '../domain/readableText';
import { line } from '../messages.line';
import { assistantLocal as L } from '../messages.assistantLocal';
import type { ApprovalItem } from './timeline';

function keyNumber(value: unknown): value is string {
  return typeof value === 'string' && /^[0-9a-f]{32}$/.test(value);
}

export function revokedKey(result: Record<string, unknown> | undefined): string | null {
  return result?.revoked === true && keyNumber(result.id) ? result.id : null;
}

export function keyChange({ target, recoverable }: ApprovalItem): string[] | null {
  const { projectName, kid, lineKey } = target;
  if (
    typeof projectName !== 'string' ||
    !projectName.trim() ||
    !keyNumber(kid) ||
    recoverable !== false ||
    !lineKey ||
    lineKey.revoked !== false ||
    typeof lineKey.monitor !== 'boolean' ||
    (lineKey.name !== null &&
      (typeof lineKey.name !== 'string' ||
        !readableText(lineKey.name) ||
        unsafeNameBreak(lineKey.name)))
  )
    return null;
  return [
    L.lineKey.name(lineKey.name ?? line.keys.unnamed),
    L.lineKey.number(kid),
    lineKey.monitor ? line.keys.monitored : line.keys.unmonitored,
    L.lineKey.check,
    line.keys.revokeBody,
  ];
}

export function webhookChange(target: ApprovalItem['target']): string[] | null {
  const previous = receiverAddress(target.previousUrl);
  const next = receiverAddress(target.url);
  const n = target.pendingCount;
  const failed = target.failedCount;
  if (
    !previous ||
    (!next && target.url !== null) ||
    typeof n !== 'number' ||
    !Number.isSafeInteger(n) ||
    n < 0 ||
    typeof failed !== 'number' ||
    !Number.isSafeInteger(failed) ||
    failed < 0
  )
    return null;
  const W = L.webhook;
  return [
    W.current(previous),
    next ? W.next(next) : W.disable,
    W.pending(n, failed),
    next ? W.preserve : W.remove,
    W.discard,
    next ? W.redirect : W.hold,
  ];
}
