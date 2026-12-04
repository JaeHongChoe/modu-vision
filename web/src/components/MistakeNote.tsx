import { mistake as MK } from '../messages.review';

/** 틀린 사진 한 장의 이유 한 문장과 바로 할 일. 분류 결과의 오판정 카드와 같은 형식이다. */
export function MistakeNote({ why, next }: { why: string; next: string }) {
  return (
    <>
      <p className="why">{why}</p>
      <p className="why next">
        <b>{MK.nextLabel}</b> {next}
      </p>
    </>
  );
}
