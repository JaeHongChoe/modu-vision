import { ApiError, useCapabilities, type TaskKind } from '../../api';
import { Button } from '../../components/Button';
import { DropZone } from '../../components/DropZone';
import { FolderIcon, LockIcon } from '../../components/icons';
import { RichText } from '../../components/RichText';
import { common, data as M, detection, segmentation, upload } from '../../messages';
import { classBoard as K } from '../../messages.classboard';
import { emptyDetection as L } from '../../messages.editor';

import { FileRows } from './FileRows';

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
  onReadError,
  onPick,
  onPickFolder,
  onLabeled,
}: {
  task: TaskKind;
  onImport: (files?: File[]) => void;
  onReadError: () => void;
  onPick: () => void;
  /** 검출: 사진 고르기 옆의 폴더 고르기 (폴더 안의 사진을 모두 가져온다) */
  onPickFolder?: () => void;
  /** 이름표가 있는 폴더(검출·분할은 다른 도구의 박스나 영역)를 가져오는 입구. 서버의 폴더와 형식 이름은 누른 뒤에 보인다. */
  onLabeled?: () => void;
}) {
  const realDetection = useCapabilities().readFiles && task === 'location';
  const seg = task === 'segmentation';
  const [folder, folderNote] = seg
    ? [L.maskFolder, L.maskFolderNote]
    : task === 'location'
      ? [L.labeled, L.labeledNote]
      : [K.labeledFolder, K.labeledFolderNote];
  const needsPhotos = realDetection ? detection.pickPhotos : M.pickFolder;
  return (
    <DropZone id="dropzone" onFiles={onImport} onReadError={onReadError}>
      <FolderIcon big />
      <h2>{realDetection ? detection.empty : seg ? segmentation.emptyTitle : M.emptyTitle}</h2>
      {!realDetection && <p className="muted">{seg ? segmentation.emptyBody : M.emptyBody}</p>}
      {!realDetection && (
        <div className="tree" role="img" aria-label={M.treeLabel}>
          {TREE[task]}
        </div>
      )}
      <div className="row acts">
        <Button variant="primary" onClick={onPick}>
          {needsPhotos}
        </Button>
        {realDetection && onPickFolder && <Button onClick={onPickFolder}>{M.pickFolder}</Button>}
      </div>
      {onLabeled ? (
        <div className="labeled-folder">
          <Button onClick={onLabeled}>{folder}</Button>
          <p className="small muted">{folderNote}</p>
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
  onPickPhotos,
  onDismiss,
}: {
  error: Error;
  onPick: () => void;
  onRetry: () => void;
  onPickPhotos?: () => void;
  onDismiss: () => void;
}) {
  const details = error instanceof ApiError ? error.details : [];
  // 폴더 이름이 문제이면 사진은 읽을 수 있고, 같은 폴더를 다시 보내도 결과가 같다.
  const rename = error instanceof ApiError && error.code === 'label_source_name_used';
  const rows = (
    <FileRows className="upload-list" files={details} render={(line) => <RichText text={line} />} />
  );
  return (
    <div className="err" role="alert">
      <span className="x" aria-hidden="true">
        !
      </span>
      <div>
        <h2>{rename ? M.renameTitle : M.errorTitle}</h2>
        <p>
          <RichText text={error.message} />
        </p>
        {details.length > 0 && details.length <= 5 && rows}
        <div className="row acts">
          <Button variant="primary" onClick={onPick}>
            {M.pickOther}
          </Button>
          {onPickPhotos && <Button onClick={onPickPhotos}>{detection.pickPhotos}</Button>}
          {!rename && <Button onClick={onRetry}>{common.retry}</Button>}
          <Button onClick={onDismiss}>{upload.dismiss}</Button>
        </div>
        {details.length > 5 && (
          <details>
            <summary>{upload.skippedTitle(details.length)}</summary>
            {rows}
          </details>
        )}
      </div>
    </div>
  );
}
