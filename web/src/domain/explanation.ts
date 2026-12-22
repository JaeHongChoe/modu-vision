/**
 * 사람이 켜 둔 "모델이 본 곳"을 이어서 보일 사진인가. 켜지 않았으면 어느 사진에서도 보이지 않는다.
 *
 * 양품이라는 답의 지도는 놓친 불량이 있는 곳을 거의 가리키지 않으므로, 그 사진에서 직접 켤 때만 보인다.
 * 양품으로 답했는지 알 수 없는 사진도 같다. 종류 분류에는 양품이 없으므로 켠 상태를 잇지만,
 * 저장할 때 양품으로 답한 사진은 그 뒤에 종류 분류로 바꾸어도 잇지 않는다.
 */
export function mapStartsOn(
  answer: string | null | undefined,
  /** 이 사진에 적용한 양품 이름표와 지금의 양품 이름표. 하나라도 같으면 양품이라는 답이다. */
  normalLabels: readonly (string | null | undefined)[],
  sorting: boolean,
  /** 서버가 모델의 이름표로 확인한 값. 이름표를 바꾼 뒤에도 맞다. */
  answeredGood?: boolean | null,
): boolean {
  if (answeredGood) return false;
  if (sorting) return true;
  const same = (v: string) => v.trim().toLowerCase();
  const normal = normalLabels.filter((v): v is string => Boolean(v?.trim())).map(same);
  if (!answer || normal.includes(same(answer))) return false;
  return answeredGood === false || normal.length > 0;
}
