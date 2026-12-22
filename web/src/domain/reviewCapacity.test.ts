import { expect, it } from 'vitest';
import { capacityInput } from './reviewCapacity';

it('두 칸을 함께 채우거나 함께 비운 입력만 받는다', () => {
  expect(capacityInput(' 8 ', '1,200')).toEqual({ shiftHours: 8, reviewsPerShift: 1200 });
  expect(capacityInput('', ' ')).toEqual({ shiftHours: null, reviewsPerShift: null });
  for (const [hours, reviews] of [
    ['8', ''],
    ['', '100'],
    ['0', '100'],
    ['25', '100'],
    ['8', '0'],
    ['8', '-1'],
    ['8.5', '100'],
    ['8', '1,2'],
    ['8', '1e3'],
    ['8', '1000001'],
  ] as const)
    expect(capacityInput(hours, reviews), `${hours}/${reviews}`).toBeNull();
});
