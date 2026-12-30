import { queue } from '../../messages.access';

export { PREPARATION_WAIT, preparingRecords, waitForRecords } from '../../api/recordPreparation';

export function PreparingRecords() {
  return (
    <p className="small muted" role="status">
      {queue.preparing}
    </p>
  );
}
