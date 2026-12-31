import { queue } from '../../messages.access';

export {
  PREPARATION_WAIT,
  notInTime,
  preparingRecords,
  waitForRecords,
} from '../../api/recordPreparation';

export function PreparingRecords({ late = false }: { late?: boolean | undefined }) {
  return (
    <p className="small muted" role="status">
      {late ? queue.notInTime : queue.preparing}
    </p>
  );
}
