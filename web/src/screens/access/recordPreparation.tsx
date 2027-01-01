import { notInTime } from '../../api/recordPreparation';
import { queue } from '../../messages.access';

export {
  PREPARATION_WAIT,
  notInTime,
  preparingRecords,
  waitForRecords,
} from '../../api/recordPreparation';

export function PreparingRecords({
  late = false,
  error,
}: {
  late?: boolean | undefined;
  error?: unknown;
}) {
  return (
    <p className="small muted" role="status">
      {late || notInTime(error) ? queue.notInTime : queue.preparing}
    </p>
  );
}
