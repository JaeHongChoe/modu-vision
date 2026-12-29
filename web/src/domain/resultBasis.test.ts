import {expect,it} from 'vitest';
import {resultBasis} from './resultBasis';

it('회차 선택과 결과를 잰 사진, 자동 합격의 저장 평가 기준을 구별한다',()=>{
 expect(resultBasis({split:'test',total:1024,classification:true},true)).toBe('보관할 학습 회차는 검증 사진으로 골랐으며, 시험 사진 1,024장에서 잰 결과는 자동 합격의 저장 평가 기준을 충족합니다.');
 expect(resultBasis({split:'val',total:24},true)).toContain('검증 사진 24장에서 잰 결과는 자동 합격 근거로 쓰지 않습니다');
 expect(resultBasis({split:'test',total:12},false)).toContain('근거로 쓰지 않습니다');
 expect(resultBasis({split:'test'})).toContain('장수 미기록');
 expect(resultBasis({})).toBeNull();
});
