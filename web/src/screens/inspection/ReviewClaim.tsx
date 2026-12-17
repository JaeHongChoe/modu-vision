import { Pill } from '../../components/Tag';
import { inspection as M } from '../../messages';

export function ReviewClaim({ owner }: { owner?: 'mine' | 'other' }) {
  if (!owner) return null;
  return (
    <Pill
      tone={owner === 'other' ? 'warn' : undefined}
      title={owner === 'other' ? M.claimedByOther : M.mineHint}
    >
      {owner === 'other' ? M.claimOther : M.claimMine}
    </Pill>
  );
}
