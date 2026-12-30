import { QueryClient, QueryObserver } from '@tanstack/react-query';
import { expect, it } from 'vitest';
import { dropRoutingForecast, routingForecastKey } from './routingForecast';

it('다시 평가한 뒤에는 설정 번호가 그대로여도 앞의 예상량을 버리고 새 답을 기다린다 (V4)', async () => {
  const cache = new QueryClient();
  const key = routingForecastKey('p', 'm');
  const other = routingForecastKey('q', 'm');
  let finish!: (answer: string) => void;
  cache.setQueryData(key, '앞의 답');
  cache.setQueryData(other, '다른 프로젝트');
  cache.setQueryData(['results', 'p'], '결과');
  const observer = new QueryObserver(cache, {
    queryKey: key,
    queryFn: () => new Promise<string>((resolve) => (finish = resolve)),
    staleTime: Infinity,
  });
  const stop = observer.subscribe(() => {});
  dropRoutingForecast(cache, 'p');
  expect(observer.getCurrentResult()).toMatchObject({ data: undefined, isFetching: true });
  // 뒤따르는 결과의 재조회가 같은 물음을 두 번 보내지 않는다
  void cache.invalidateQueries({ queryKey: ['results', 'p'] });
  expect(observer.getCurrentResult().data).toBeUndefined();
  finish('새 답');
  await expect.poll(() => observer.getCurrentResult().data).toBe('새 답');
  expect(cache.getQueryData(other)).toBe('다른 프로젝트');
  expect(cache.getQueryData(['results', 'p'])).toBe('결과');
  stop();
});
