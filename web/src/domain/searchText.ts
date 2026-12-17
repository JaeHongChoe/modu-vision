/** 검색할 때만 한글 조합과 대소문자를 맞춥니다. 저장한 이름과 번호는 그대로 둡니다. */
export const searchText = (value: string) => value.normalize('NFC').toLowerCase();
