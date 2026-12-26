/** 검색할 때만 한글 조합과 대소문자를 맞춥니다. 저장한 이름과 번호는 그대로 둡니다. */
export const searchText = (value: string) => value.normalize('NFC').toLowerCase();

/** 두 이름표 이름이 같은가. 서버의 store.label_key와 같은 기준이며, 이름표 이름은 모두 이것으로 비교합니다. */
export const sameLabel = (a: string, b: string) => searchText(a.trim()) === searchText(b.trim());
