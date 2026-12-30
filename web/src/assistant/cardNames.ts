import { assistantLocal as L } from '../messages.assistantLocal';
import type { ApprovalItem } from './timeline';

type Row = { path: string; value: string; id?: string };

/** 실행 요청이 그 대상을 가리키는 번호. 카드에는 이름(value)을 쓰고, 번호는 대조와 기술 정보에만 쓴다. */
export const numberOf = (row: Row | undefined) => row && (row.id ?? row.value);

/** 서버가 승인 값과 함께 보낸 이름. 번호가 그 대상과 같을 때만 쓴다. */
export function cardName(item: Pick<ApprovalItem, 'writeValues'>, id: string): string | null {
  const rows = (item.writeValues as { rows?: unknown } | null | undefined)?.rows;
  if (!Array.isArray(rows)) return null;
  const row = (rows as (Row | null)[]).find((r) => r?.id === id);
  return typeof row?.value === 'string' && row.value.trim() ? row.value : null;
}

/** 모델은 서버가 확인한 이름으로만 말한다. 이름이 없으면 번호 대신 없다고 말한다. */
export const unnamedModel = (target: ApprovalItem['target']) =>
  target.modelLines?.length ? [] : [L.unnamed.model];
