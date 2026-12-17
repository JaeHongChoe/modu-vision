/** 브라우저에서 파일·폴더를 얻는 방법 두 가지: 고르기 창, 끌어놓기. 폴더 안의 파일은 상대경로를 달고 나온다. */

/** 파일에 폴더 안의 상대경로를 단다 (input webkitdirectory가 주는 값과 같은 속성). */
function withRelativePath(file: File, path: string): File {
  Object.defineProperty(file, 'webkitRelativePath', { value: path, configurable: true });
  return file;
}

const entryFile = (e: FileSystemFileEntry) => new Promise<File>((ok, no) => e.file(ok, no));

async function readAll(reader: FileSystemDirectoryReader): Promise<FileSystemEntry[]> {
  const all: FileSystemEntry[] = [];
  for (;;) {
    const batch = await new Promise<FileSystemEntry[]>((ok, no) => reader.readEntries(ok, no));
    if (batch.length === 0) return all;
    all.push(...batch);
  }
}

async function walk(entry: FileSystemEntry, parent: string): Promise<File[]> {
  if (entry.isFile) {
    const file = await entryFile(entry as FileSystemFileEntry);
    return [parent ? withRelativePath(file, `${parent}${entry.name}`) : file];
  }
  if (!entry.isDirectory) return [];
  const children = await readAll((entry as FileSystemDirectoryEntry).createReader());
  const nested = await Promise.all(children.map((c) => walk(c, `${parent}${entry.name}/`)));
  return nested.flat();
}

/**
 * 끌어다 놓은 것에서 파일을 모은다. 폴더는 안쪽까지 읽는다.
 * DataTransfer는 이벤트가 끝나면 비워지므로, 항목은 반드시 동기적으로 먼저 잡아야 한다.
 */
export function collectDropped(dt: DataTransfer): Promise<File[]> {
  const plain = Array.from(dt.files);
  const entries = Array.from(dt.items ?? [])
    .filter((i) => i.kind === 'file')
    .map((i) => (typeof i.webkitGetAsEntry === 'function' ? i.webkitGetAsEntry() : null));
  if (entries.length === 0 || entries.some((e) => e === null)) return Promise.resolve(plain);
  return Promise.all((entries as FileSystemEntry[]).map((e) => walk(e, ''))).then((a) => a.flat());
}

/** 파일 고르기 창을 연다. 취소하면 빈 목록. 반드시 사용자가 누른 직후에 불러야 한다. */
export function pickFiles({
  directory,
  multiple = true,
  onEmpty,
  accept = 'image/*',
}: {
  directory: boolean;
  multiple?: boolean;
  /** 취소와 달리 실제 선택한 폴더가 비어 있을 때만 알린다. */
  onEmpty?: () => void;
  accept?: string;
}): Promise<File[]> {
  return new Promise((resolve) => {
    const input = document.createElement('input');
    input.type = 'file';
    input.multiple = multiple;
    if (directory) input.webkitdirectory = true;
    else input.accept = accept;
    input.addEventListener('change', () => {
      const files = Array.from(input.files ?? []);
      if (!files.length) onEmpty?.();
      resolve(files);
    });
    input.addEventListener('cancel', () => resolve([]));
    input.click();
  });
}
