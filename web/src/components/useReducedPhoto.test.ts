import { describe, expect, it } from 'vitest';
import { enlargedAndShowing, unseenView } from './useReducedPhoto';
import { labelEdit } from '../messages.labeledit';

const at = (
  scaleBrowserPixels: number | null,
  enlarged = false,
  originalNotSeen: Parameters<typeof unseenView>[0]['originalNotSeen'] = null,
  nothingSharper = false,
) => ({ scaleBrowserPixels, enlarged, originalNotSeen, nothingSharper });

describe('본 것으로 세지 않은 사진에 하는 말', () => {
  it('필요한 배율보다 작을 때만 줄여 본 것이다', () => {
    expect(unseenView(at(0.99), 1)).toBe('reduced');
    expect(unseenView(at(3.99, true), 4)).toBe('reduced');
    expect(unseenView(at(0.99, false, 'not-loaded'), 1)).toBe('reduced');
    for (const scale of [1, 4.56]) expect(unseenView(at(scale), 1)).not.toBe('reduced');
  });
  it('필요한 배율 이상이면 일부만 보는 것과 아직 표시하지 못한 것을 가른다', () => {
    expect(unseenView(at(1, true), 1)).toBe('partial');
    expect(unseenView(at(4.56), 1)).toBe('waiting');
    expect(unseenView(at(4.56, false, 'loading'), 1)).toBe('waiting');
  });
  it('기다려도 세지 않는 사진은 표시를 기다리라고 하지 않는다', () => {
    expect(unseenView(at(1, false, 'not-loaded'), 1)).toBe('lost');
    // 받지 못한 원본은 더 올 그림도 없다. 말은 받지 못했다는 쪽이다.
    expect(unseenView(at(1, false, 'not-loaded', true), 1)).toBe('lost');
    expect(unseenView(at(1, false, 'preview-only'), 1)).toBe('coarse');
    expect(unseenView(at(4.56, false, null, true), 1)).toBe('coarse');
    expect(enlargedAndShowing(at(4.56, true, null, true), 1)).toBe(false);
  });
  it('원본 크기를 모르면 줄여 보았다고도, 일부만 보았다고도 하지 않는다', () => {
    expect(unseenView(at(null, false, 'size-unknown'), 1)).toBe('unsized');
    expect(unseenView(at(null, true, 'size-unknown'), 1)).toBe('unsized');
  });
  it('배율로 풀 수 없는 말은 배율을 말하지 않고 한 번 더 누르는 길을 말한다', () => {
    const { originalLate, originalLost, nothingSharper, notCounted, sizeUnknown } = labelEdit;
    for (const text of [originalLate, originalLost, nothingSharper, notCounted, sizeUnknown]) {
      expect(text).not.toMatch(/%|줄여/);
      expect(text).toMatch(/그대로 불량 없음으로 확인하려면 한 번 더 누르십시오\.$/);
    }
  });
  it('확대한 배율의 사진을 기다리는 동안과, 기다려도 오지 않는 것을 가른다', () => {
    expect(enlargedAndShowing(at(1, true), 1)).toBe(true);
    expect(enlargedAndShowing(at(1, true, 'loading'), 1)).toBe(true);
    expect(enlargedAndShowing(at(1, true, 'not-loaded'), 1)).toBe(false);
    expect(enlargedAndShowing(at(0.9, true), 1)).toBe(false);
    expect(enlargedAndShowing(at(1), 1)).toBe(false);
  });
  it('줄여 본 사진의 문장은 그대로다', () => {
    expect(labelEdit.reduced('45%', '100%')).toBe(
      '사진을 45%로 줄여 보고 있습니다. 작은 불량은 보이지 않을 수 있습니다. 100%로 보십시오. 그대로 불량 없음으로 확인하려면 한 번 더 누르십시오.',
    );
    expect(labelEdit.reduced('45%', '400%')).toBe(
      '현재 배율은 45%입니다. 작은 불량을 확인하려면 400%로 보십시오. 그대로 불량 없음으로 확인하려면 한 번 더 누르십시오.',
    );
    expect(labelEdit.notShownYet).not.toMatch(/줄여|%|한 번 더/);
  });
});
