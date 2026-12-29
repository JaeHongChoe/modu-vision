import { useEffect } from 'react';
import { own } from '../../domain/own';
import { ApiError, type InspectionFolders } from '../../api';
import { useFolderPhotos, type InspectionInputPhotos } from '../../api/folders';
import { LinkButton } from '../../components/Button';
import { sbStart } from '../../messages.sbStart';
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
 * 서버가 시작을 거절할 것이 확실한 까닭. 폴더 검사는 한 번에 5,000장까지 받고, 실시간 검사는 장수를 제한하지 않는다.
 * 시간 안에 다 세지 못한 수는 근거가 되지 않는다: 그때는 서버가 시작할 때 판단한다.
 */
export function refusal(answer: InspectionInputPhotos | undefined, live: boolean) {
  // 열리지 않은 채 시간이 다 된 폴더는 photosMore로 구별한다
  if (answer?.unreadable) return answer.photosMore ? M.silent : M.unreadable;
  if (live || !answer) return null;
  if (answer.tooMany) return M.tooMany;
  return answer.photos === 0 && !answer.photosMore ? sbStart.emptyFolder : null;
}

/**
 * 고른 폴더를 시작 전에 확인한다. 확인하는 동안과 서버가 거절할 폴더는 시작을 막는다(hold).
 * 물어보지 못했으면 막지 않는다: 서버가 시작할 때 폴더를 다시 확인한다. live: 실시간 검사의 시작 화면.
 */
export function useInputFolder(
  projectId: string,
  folders: InspectionFolders | undefined,
  chosen: string,
  live: boolean,
  onChanged: (message: string) => void,
) {
  const asked = useFolderPhotos(projectId, chosen, own(folders?.inputMarks, chosen));
  const changed =
    asked.error instanceof ApiError && asked.error.code === 'folder_changed' ? asked.error : null;
  useEffect(() => {
    if (changed) onChanged(changed.message);
  }, [changed, onChanged]);
  const listed = folders?.inputs?.find((f) => f.name === chosen);
  const counting = asked.isFetching;
  const answer = counting ? undefined : asked.data;
  const refused = refusal(answer, live);
  return {
    chosen: chosen !== '',
    path: listed?.path ?? null,
    counting,
    answer,
    refused,
    live,
    hold: chosen !== '' && (counting || !!changed || refused !== null),
    recheck: () => void asked.refetch(),
  };
}

export type InputFolder = ReturnType<typeof useInputFolder>;

/** 줄이지 않는 경로의 끝부분. 라인과 폴더를 구별하는 이름은 끝에 있다. */
const TAIL = 24;

/** 화면 아래에 붙는 시작 막대에 가리지 않게 보인다. 시작이 거절되거나 올릴 수 없는 사진을 고른 직후에만 나타나는 안내에 쓴다. */
export const revealed = (node: HTMLElement | null) => node?.scrollIntoView({ block: 'nearest' });

/** 고른 폴더의 서버 경로. 한 줄에 두고, 길면 가운데를 줄인다. 글자는 모두 있으므로 한 번 누르면 전체 경로를 선택해 복사할 수 있다. */
export function InputFolderPath({ folder: { path } }: { folder: InputFolder }) {
  if (!path) return null;
  const chars = Array.from(path);
  let cut = Math.max(0, chars.length - TAIL);
  // 풀어 쓴 한글(NFD)의 한 글자를 나누지 않는다
  while (cut > 0 && /[\u1160-\u11ff]/.test(chars[cut]!)) cut--;
  const tail = chars.slice(cut);
  // 한글은 로마자보다 넓다. 끝부분이 들어갈 자리를 남긴다.
  const room = tail.reduce((sum, c) => sum + (c.codePointAt(0)! < 0x1100 ? 0.62 : 1.02), 0);
  return (
    <p className="folder-path-line small">
      {M.path}{' '}
      <bdi className="mono" title={path}>
        <span style={{ maxWidth: `calc(100% - ${room.toFixed(2)}em)` }}>
          {chars.slice(0, cut).join('')}
        </span>
        {tail.join('')}
      </bdi>
    </p>
  );
}

/** 시작 막대의 첫 줄: 고른 폴더에 지금 있는 사진 수, 또는 시작할 수 없는 까닭. 단추와 함께 늘 보인다. */
export function InputFolderAnswer({
  folder: { chosen, counting, answer, refused, live, recheck },
  marker = false,
}: {
  folder: InputFolder;
  marker?: boolean;
}) {
  const words = live ? M.live(marker) : M.once;
  const photos = answer?.photos;
  const known = typeof photos === 'number';
  if (!chosen) return null;
  return (
    <div className="folder-answer small">
      <div role="status">
        {counting ? (
          <p>{M.counting}</p>
        ) : refused ? (
          <p className="form-error">{refused}</p>
        ) : known ? (
          <p>
            <b>{words.photos(photos, answer?.photosMore ?? false)}</b>
          </p>
        ) : (
          <p>{words.unknown}</p>
        )}
      </div>
      {!counting && (refused || !known) && <LinkButton onClick={recheck}>{M.recheck}</LinkButton>}
    </div>
  );
}
