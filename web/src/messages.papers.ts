/** 내려받는 문서와 파일에 적는 말 */
export const papers = {
  /** 결정 기록 파일의 종류와 기간. 받은 뒤에도 어느 기간의 기록인지 파일 이름으로 안다. */
  ledger: (span: string, search: boolean) => `${search ? '결정 기록 검색' : '결정 기록'} ${span}`,
  span: (from: string | null, to: string | null) =>
    from && to
      ? from === to
        ? from
        : `${from}~${to}`
      : from
        ? `${from}부터`
        : to
          ? `${to}까지`
          : '전체 기간',
};
