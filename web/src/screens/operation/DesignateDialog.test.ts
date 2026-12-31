import { expect, it } from 'vitest';
import { laterResultsTold } from './DesignateDialog';

const found = (missed: number, misclassifiedDefects: number | null = null) => ({
  split: 'test' as const,
  missed,
  ...(misclassifiedDefects == null ? {} : { misclassifiedDefects }),
});

it('다른 기록의 놓친 불량은 표에 보인 수를 넘을 때만 표 밖에서 따로 말한다', () => {
  expect(laterResultsTold({ comparison: found(1) }, [{ missed: 1 }])).toBe(true);
  expect(laterResultsTold({ evaluation: found(1), comparison: found(1) }, [{ missed: 2 }])).toBe(
    true,
  );
  expect(laterResultsTold({ comparison: found(2) }, [{ missed: 1 }])).toBe(false);
  expect(laterResultsTold({ evaluation: found(3), comparison: found(1) }, [{ missed: 1 }])).toBe(
    false,
  );
  // 표에 놓침이 없거나 아직 재지 못했으면 되풀이가 아니다
  expect(laterResultsTold({ comparison: found(1) }, [{ missed: 0 }])).toBe(false);
  expect(laterResultsTold({ comparison: found(1) }, [])).toBe(false);
  // 놓침이 아니라 오분류를 말하는 기록은 표의 놓친 수로 대신하지 않는다
  expect(laterResultsTold({ comparison: found(0, 1) }, [{ missed: 2 }])).toBe(false);
});
