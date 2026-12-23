import type { InspectionFolders } from '../../api';
import { useFolderPhotos } from '../../api/folders';
import { Button } from '../../components/Button';
import { folderFacts as M } from '../../messages.folders';

/** 고를 수 있는 입력 폴더. 학습 사진을 가져온 폴더는 그렇게 표시하고 맨 뒤에 둔다 (고를 수는 있다). */
export function inputOptions(folders: InspectionFolders | undefined) {
  const training = new Set(folders?.inputs?.filter((f) => f.training).map((f) => f.name));
  const names = folders?.input ?? [];
  return [
    ...names.filter((name) => !training.has(name)).map((name) => ({ name, label: name })),
    ...names
      .filter((name) => training.has(name))
      .map((name) => ({ name, label: M.training(name) })),
  ];
}

/**
 * 고른 폴더를 시작 전에 확인한다. 확인하는 동안과 열 수 없는 폴더는 시작을 막는다(hold).
 * 물어보지 못했으면 막지 않는다: 서버가 시작할 때 폴더를 다시 확인한다.
 */
export function useInputFolder(
  projectId: string,
  folders: InspectionFolders | undefined,
  chosen: string,
) {
  const asked = useFolderPhotos(projectId, chosen);
  const listed = folders?.inputs?.find((f) => f.name === chosen);
  const counting = asked.isFetching;
  const answer = counting ? undefined : asked.data;
  return {
    path: listed?.path ?? null,
    label: inputOptions(folders).find((f) => f.name === chosen)?.label ?? chosen,
    counting,
    answer,
    hold: chosen !== '' && (counting || Boolean(answer?.unreadable)),
    recheck: () => void asked.refetch(),
  };
}

export type InputFolder = ReturnType<typeof useInputFolder>;

/** 고른 폴더의 경로와 지금 있는 사진 수. live: 이미 있는 사진도 검사하는 실시간 검사의 시작 화면. */
export function InputFolderFacts({
  folder: { path, counting, answer, recheck },
  live = false,
  marker = false,
}: {
  folder: InputFolder;
  live?: boolean;
  marker?: boolean;
}) {
  const words = live ? M.live(marker) : M.once;
  const photos = answer?.photos;
  const known = typeof photos === 'number';
  return (
    <div className="folder-facts small">
      {path && (
        <p>
          {M.path} <bdi className="mono">{path}</bdi>
        </p>
      )}
      <div role="status">
        {counting ? (
          <p>{M.counting}</p>
        ) : answer?.unreadable ? (
          <p className="form-error">{M.unreadable}</p>
        ) : known ? (
          <p>
            <b>{words.photos(photos, answer?.photosMore ?? false)}</b>
          </p>
        ) : (
          <p>{words.unknown}</p>
        )}
      </div>
      {!counting && !known && (
        <div>
          <Button size="sm" onClick={recheck}>
            {M.recheck}
          </Button>
        </div>
      )}
    </div>
  );
}
