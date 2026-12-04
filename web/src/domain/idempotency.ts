/**
 * 가져오기 요청 하나(드롭 한 번)를 가리키는 키. 서버는 영문자·숫자·`. _ : -` 1~128자를 받는다.
 * 같은 요청을 다시 보낼 때는 같은 키를 써야 사진이 두 번 들어가지 않는다.
 */
export const newIdempotencyKey = (): string => `imp-${crypto.randomUUID()}`;
