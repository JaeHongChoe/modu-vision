import type * as Library from '@tanstack/react-query';
import { beforeAll, vi } from 'vitest';
import { trackReads } from './api/readOrder';
import { setSiteZone } from './domain/siteTime';

// 화면은 서버의 응답에서 현장 시간대를 듣는다. 응답이 없는 단위 시험은 여기서 정한다.
setSiteZone('Asia/Seoul');

// 제품은 저장소를 만들자마자 조회의 시작을 적기 시작한다 (main.tsx). 시험이 만드는 저장소도 첫 알림부터 그렇게 한다.
// 조회 도구는 불러올 때 창이 있는지 보므로, 창을 만드는 시험 파일보다 먼저 불러오지 않는다.
beforeAll(async () => {
  const { QueryCache } = await vi.importActual<typeof Library>('@tanstack/react-query');
  const { notify } = QueryCache.prototype;
  QueryCache.prototype.notify = function (event) {
    trackReads(this);
    notify.call(this, event);
  };
});
