import { ApiError, useCapabilities, type TaskKind } from '../../api';
import { Button } from '../../components/Button';
import { DropZone } from '../../components/DropZone';
import { FolderIcon, LockIcon } from '../../components/icons';
import { RichText } from '../../components/RichText';
import { common, data as M, detection, segmentation } from '../../messages';
import { emptyDetection as L } from '../../messages.editor';

const TREE: Record<TaskKind, string> = {
  segmentation: segmentation.tree.join('\n'),
  anomaly: M.tree.anomaly.join('\n'),
  location: M.tree.location.join('\n'),
  kinds: M.tree.kinds.join('\n'),
  goodbad: M.tree.goodbad.join('\n'),
  reading: '',
  enhancement: '',
};

/** 비어 있는 상태: 폴더를 끌어다 놓는 큰 칸 */
export function EmptyDrop({
  task,
  onImport,
  onPick,
  onLabeled,
}: {
  task: TaskKind;
  onImport: (files?: File[]) => void;
  onPick: () => void;
  /** 검출: 박스가 있는 폴더(다른 도구의 이름표)를 가져오는 입구. 형식 이름은 누른 뒤에 보인다. */
  onLabeled?: () => void;
}) {
  const realDetection = useCapabilities().readFiles && task === 'location';
  const seg = task === 'segmentation';
  const needsPhotos = realDetection ? detection.addPhotos : M.pickFolder;
  return (
    <DropZone id="dropzone" onFiles={(f) => onImport(f)}>
      <FolderIcon big />
      <h2>{realDetection ? detection.empty : seg ? segmentation.emptyTitle : M.emptyTitle}</h2>
      {!realDetection && <p className="muted">{seg ? segmentation.emptyBody : M.emptyBody}</p>}
      {!realDetection && (
        <div className="tree" role="img" aria-label={M.treeLabel}>
          {TREE[task]}
        </div>
      )}
      <Button variant="primary" onClick={onPick}>
        {needsPhotos}
      </Button>
      {onLabeled ? (
        <div className="labeled-folder">
          <Button onClick={onLabeled}>{L.labeled}</Button>
          <p className="small muted">{L.labeledNote}</p>
        </div>
      ) : (
        realDetection && <p className="small muted">{detection.labeledFolderNote}</p>
      )}
      <span className="privacy">
        <LockIcon /> {M.privacy}
      </span>
    </DropZone>
  );
}

/** 사진을 한 장도 읽지 못했을 때 */
export function ImportError({
  error,
  onPick,
  onRetry,
}: {
  error: Error;
  onPick: () => void;
  onRetry: () => void;
}) {
  const details = error instanceof ApiError ? error.details : [];
  return (
    <div className="err" role="alert">
      <span className="x" aria-hidden="true">
        !
      </span>
      <div>
        <h2>{M.errorTitle}</h2>
        <p>
          <RichText text={error.message} />
        </p>
        {details.length > 0 && (
          <ul>
            {details.map((d) => (
              <li key={d}>
                <RichText text={d} />
              </li>
            ))}
          </ul>
        )}
        <div className="row acts">
          <Button variant="primary" onClick={onPick}>
            {M.pickOther}
          </Button>
          <Button onClick={onRetry}>{common.retry}</Button>
        </div>
      </div>
    </div>
  );
}
