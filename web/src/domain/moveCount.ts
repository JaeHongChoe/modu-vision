import type { View } from './zoom';

/** 모든 사진 보기가 함께 쓰는 마지막 번호 */
let last = 0;

/**
 * 사람이 사진을 움직이거나 배율을 바꾼 일의 번호. 번호가 같으면 그사이 아무도 사진을 움직이지 않았다.
 * 번호는 화면 전체에서 하나씩만 쓴다: 사진 보기가 새로 열리면 앞의 어느 보기에도 없던 번호로 시작하므로,
 * 다른 보기에서 받은 번호와 우연히 같아지지 않는다.
 */
export class MoveCount {
  private now = ++last;

  get value() {
    return this.now;
  }

  /** 사람이 한 일로 보기가 from에서 to가 된다. 끝에 닿아 그대로면 움직인 것이 아니다. */
  acted(from: View | null, to: View) {
    if (from && (from.x !== to.x || from.y !== to.y || from.scale !== to.scale)) this.now = ++last;
  }
}
