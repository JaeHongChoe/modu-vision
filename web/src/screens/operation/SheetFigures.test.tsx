import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { StaticRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { ApiError, ApiProvider, type Api, type Project } from '../../api';
import type { SheetFigures } from '../../api/evaluationSheets';
import {
  deletedGood,
  duration,
  evaluation as M,
  holdAction,
  holdText,
  limits,
  photoGroups,
  share,
  targetPercent,
  threshold,
  upperPercent,
} from '../../messages.evaluation';
import { EvaluationSheets } from './EvaluationSheets';
import { SheetConclusion, SheetDetails } from './SheetFigures';

const at = '2026-12-19T10:00:00Z';
function sheet(changes: Partial<SheetFigures> = {}): SheetFigures {
  return {
    basis: {
      modelId: 'job_abcdef123',
      modelName: '분류 경량형',
      modelNumber: 'abcdef',
      modelCreatedAt: at,
      criterion: {
        version: '0123456789ab',
        passThreshold: 0.998,
        rejectThreshold: null,
        normalLabel: 'OK',
        regionRevision: null,
      },
      fixedAt: at,
      fixedBy: 'designation',
    },
    selection: {
      kind: 'all',
      firstDay: null,
      lastDay: null,
      start: at,
      end: at,
      timeZone: 'Asia/Seoul',
      records: 5,
      skipped: 0,
      outsideRecords: 0,
      outsideUnconfirmed: 0,
      photoSet: 'f'.repeat(64),
    },
    inputsVerified: true,
    statement: null,
    photos: {
      total: 5,
      defect: 5,
      good: 0,
      unconfirmed: 0,
      conflicting: 0,
      unjudged: 0,
      undetermined: 0,
      training: 0,
      before_fixed: 0,
      repeated: 0,
      ineligible: 0,
      linked: 0,
      missed_part: 0,
      opposed: 0,
      unidentified: 0,
    },
    misses: {
      defectiveParts: 5,
      missedParts: 0,
      defectivePhotos: 5,
      missedPhotos: 0,
      numberedParts: 5,
      unnumberedPhotos: 0,
      allParts: 5,
      unnumberedCounted: false,
      elsewhere: 0,
    },
    newness: { knownPhotos: 40, knownWithPixels: 38, compared: 4, notCompared: 1, copies: 0 },
    evidence: { upper95: 0.6501, target: 0.05, requiredParts: 97, additionalParts: 92, met: false },
    load: {
      records: 5,
      sent: 5,
      waiting: 0,
      reviewRate: 1,
      capacity: { shiftHours: null, reviewsPerShift: null },
      peakShift: null,
      peakStart: null,
      observedHours: 2,
    },
    reviewTime: { reviewed: 5, measured: 0, seconds: null, medianSeconds: null },
    holds: [{ code: 'insufficient_defects', count: 92 }, { code: 'limit_unset' }],
    conclusion: 'hold',
    ...changes,
  };
}
const html = (value: SheetFigures, stored = false) =>
  renderToStaticMarkup(
    <StaticRouter location="/">
      <SheetConclusion projectId="p" sheet={value} stored={stored} />
      <SheetDetails sheet={value} />
    </StaticRouter>,
  );
const text = (value: SheetFigures, stored = false) => html(value, stored).replace(/<[^>]+>/g, ' ');

describe('품목 평가표의 결론', () => {
  it('불량 5개를 모두 찾아도 확대 가능으로 읽히지 않고 필요한 수와 상한을 함께 보인다', () => {
    const view = text(sheet());
    expect(view).toContain('확대 보류');
    expect(view).not.toContain('확대 가능');
    expect(view).toContain('불량 부품 92개를 더 확인하고 하나도 놓치지 않아야 합니다.');
    expect(view).toContain('불량 부품 5개 중 합격 후보 · 놓칠 수 있는 비율의 상한 65.1%');
    expect(view).toContain('불량 부품 97개가 필요합니다.');
  });

  it('측정하지 않은 값은 0으로 적지 않는다', () => {
    const view = text(sheet());
    expect(view).toContain('사람이 확인한 재검 기록 5건 중 0건의 측정값');
    expect(view).toContain('미측정');
    expect(view).not.toContain('0초');
    expect(view).toContain('한도를 정하지 않아 계산하지 않음');
    const base = sheet();
    const empty = text(
      sheet({
        misses: { ...base.misses, defectiveParts: 0, defectivePhotos: 0 },
        evidence: { ...base.evidence, upper95: null },
        photos: { ...base.photos, total: 0, defect: 0 },
        load: { ...base.load, records: 0, sent: 0, reviewRate: null, observedHours: null },
        holds: [{ code: 'no_photos' }],
      }),
    );
    expect(empty).toMatch(/놓친 불량 부품\s+미측정/);
    expect(empty).toMatch(/사람 확인 전 사진\s+미측정/);
    expect(empty).toContain('상한 계산 불가');
  });

  it('보류 사유마다 다음에 할 일이 있고 저장한 평가표에서는 사유만 보인다', () => {
    const codes = Object.keys(holdAction) as (keyof typeof holdAction)[];
    const all = sheet({ holds: codes.map((code) => ({ code, count: 3 })) });
    const live = html(all);
    const stored = html(all, true);
    for (const hold of all.holds) {
      expect(holdText(hold, all)).toBeTruthy();
      expect(live).toContain(holdAction[hold.code].text);
      expect(stored).not.toContain(holdAction[hold.code].text);
    }
    expect(live).toContain('href="#sheet-limit"');
    expect(live).toContain('href="/p/p/operate"');
    expect(live).toContain('href="/p/p/operate/inspect"');
  });

  it('확대 가능에는 보증이 아니라는 문장을 함께 보인다', () => {
    const view = text(sheet({ conclusion: 'expandable', holds: [] }));
    expect(view).toContain('확대 가능');
    expect(view).toContain('보증이 아닙니다.');
  });

  it('기간 밖의 검사와 확인 전 건수를 숨기지 않는다', () => {
    const base = sheet();
    const view = text(
      sheet({ selection: { ...base.selection, outsideRecords: 1200, outsideUnconfirmed: 7 } }),
    );
    // 같은 문장을 문서의 첫 쪽이 쓴다(test_papers_first_page_2026_12_24.py).
    expect(view).toContain(
      '고른 기간 밖에 같은 모델과 기준의 검사 기록 1,200건이 있습니다(사람 확인 전 7건).',
    );
  });
});

describe('품목 평가표 독립 교차 검토', () => {
  it('놓친 불량 비율 목표 4.96%를 5%로 완화하여 표시하지 않는다', () => {
    expect(text(sheet({ evidence: { ...sheet().evidence, target: 0.0496 } }))).toContain(
      '목표 4.96%',
    );
  });

  // 재조회가 거절된 뒤에도 쿼리 캐시에는 직전 성공 결과가 남는다.
  async function renderCached(stored: boolean, refused: boolean) {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const project = { id: 'p', name: '평가' } as Project;
    const api = { evaluationSheets: {}, site: {} } as Api;
    const entry = {
      id: 's',
      number: 'EVS-1234567890',
      createdAt: at,
      createdBy: 'lead',
      missedParts: 0,
      defectiveParts: 5,
      conclusion: 'hold',
    };
    const key = ['evaluationSheets', 'p', ...(stored ? ['sheet', 's'] : ['list'])];
    client.setQueryData(
      key,
      stored
        ? { ...sheet(), ...entry }
        : {
            items: [entry],
            capacity: sheet().load.capacity,
            unnumberedParts: { onePhotoPerPart: false },
            canManage: false,
            unavailable: 'no_model',
          },
    );
    if (refused) {
      await client
        .fetchQuery({
          queryKey: key,
          queryFn: async () => {
            throw new ApiError('blind_second_check', '두 사람 확인이 끝나면 조회할 수 있습니다.');
          },
        })
        .catch(() => undefined);
    }
    const result = renderToStaticMarkup(
      <QueryClientProvider client={client}>
        <ApiProvider api={api}>
          <StaticRouter location="/">
            <EvaluationSheets project={project} sheetId={stored ? 's' : undefined} />
          </StaticRouter>
        </ApiProvider>
      </QueryClientProvider>,
    );
    client.clear();
    return result;
  }

  for (const stored of [false, true]) {
    const view = stored ? '저장한 평가표' : '목록';
    it(`조회할 수 있는 ${view}에서는 결론이 보인다`, async () => {
      expect(await renderCached(stored, false)).toContain('확대 보류');
    });
    it(`재조회가 거절되면 ${view}의 이전 결론을 숨긴다`, async () => {
      expect(await renderCached(stored, true)).not.toContain('확대 보류');
    });
  }
});

describe('부품 번호가 없는 불량 사진과 한계', () => {
  const loose = (counted: boolean) => {
    const base = sheet();
    return sheet({
      misses: {
        ...base.misses,
        defectiveParts: counted ? 9 : 5,
        unnumberedPhotos: 4,
        allParts: 9,
        unnumberedCounted: counted,
      },
    });
  };

  it('번호 없는 사진을 뺀 수와 넣은 수를 언제나 함께 보인다', () => {
    const both =
      '부품 번호로 확인한 불량 부품 5개 · 번호가 없는 불량 사진 4장까지 한 개씩 세면 9개.';
    expect(text(loose(false))).toContain(`${both} 번호가 없는 사진은 근거로 세지 않았습니다.`);
    expect(text(loose(true))).toContain(`${both} 번호가 없는 사진도 근거로 셌습니다.`);
    expect(text(sheet())).not.toContain('한 개씩 세면');
  });

  it('프로젝트의 확인을 누가 언제 했는지, 확인이 없으면 없다고 적는다', () => {
    const view = (statement: SheetFigures['statement']) =>
      renderToStaticMarkup(
        <SheetDetails
          sheet={{ ...loose(Boolean(statement)), statement }}
          person={(name) => `담당 ${name}`}
        />,
      );
    expect(view({ by: 'lead', at })).toContain(
      '부품 하나에 한 장씩 찍은 사진임을 확인함 · 담당 lead · 2026-12-19',
    );
    expect(view(null)).toContain('확인 없음');
  });

  it('화면과 서명하는 보고서에 같은 한계를 적는다', () => {
    const python = readFileSync(
      resolve(import.meta.dirname, '../../../../backend/api/v2/report_evaluation.py'),
      'utf8',
    )
      // 여러 줄로 나눈 문자열을 잇고, 끼워 넣는 수는 자리만 남긴다.
      .replace(/"\s*\n\s*f?"/g, '')
      .replace(/\{[^{}]*\}/g, '#');
    const full = sheet();
    full.misses.unanswered = 3;
    full.selection.lineRecords = 5;
    full.restores = [
      { id: 'unreadable', backupAt: null, restoredAt: null, confirmedBy: null, confirmedAt: null },
    ];
    // 라인 기록 수를 세지 않은 이전 평가표에도 라인의 한계를 적는다.
    expect(limits(full)).toHaveLength(limits(sheet()).length + 2);
    const none = sheet();
    none.selection.lineRecords = 0;
    expect(limits(none)).toHaveLength(limits(sheet()).length - 1);
    for (const value of [sheet(), loose(false), loose(true), full])
      for (const line of limits(value)) {
        expect(text(value)).toContain(line);
        const [known, unseen] = line.split(/(?= 사진 \d+장은 화소)/);
        expect(python).toContain(known!.replace(/\d+/g, '#'));
        if (unseen) expect(python).toContain(unseen.replace(/\d+/g, '#'));
      }
  });
});

describe('백업에서 복원한 뒤의 평가표', () => {
  const restore = {
    id: at,
    backupAt: '2026-12-18T10:00:00Z',
    restoredAt: at,
    confirmedBy: null,
    confirmedAt: null,
  } as const;
  const screen = (canManage: boolean, confirmed = false) => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const entry = {
      id: 's',
      number: 'EVS-1234567890',
      createdAt: at,
      createdBy: 'lead',
      missedParts: 0,
      defectiveParts: 97,
      conclusion: 'expandable',
      outdated: 'restore',
    };
    client.setQueryData(['evaluationSheets', 'p', 'list'], {
      items: [entry],
      capacity: sheet().load.capacity,
      unnumberedParts: { onePhotoPerPart: false, by: 'lead', at, beforeRestore: true },
      canManage,
      restore: confirmed ? { ...restore, confirmedBy: 'lead', confirmedAt: at } : restore,
      unavailable: null,
    });
    const result = renderToStaticMarkup(
      <QueryClientProvider client={client}>
        <ApiProvider api={{ evaluationSheets: {}, site: {} } as Api}>
          <StaticRouter location="/">
            <EvaluationSheets project={{ id: 'p', name: '평가' } as Project} />
          </StaticRouter>
        </ApiProvider>
      </QueryClientProvider>,
    );
    client.clear();
    return result;
  };

  it('복원 전의 평가표와 확인은 지금의 결론으로 보이지 않는다', () => {
    const view = screen(true);
    expect(view).toContain('복원 전 작성');
    expect(view).toContain('당시 결론 확대 가능');
    expect(view).toContain('백업에서 복원하기 전에 한 확인은 이어지지 않습니다.');
    expect(view).toContain('id="sheet-restore"');
    expect(view).toMatch(/data-testid="sheet-restore-now"[^>]*>확인 전/);
  });

  it('담당자만 복원한 상태를 확인하고, 확인한 뒤에는 누가 언제 했는지 남는다', () => {
    expect(screen(true)).toContain(M.restoreAgree);
    expect(screen(false)).not.toContain(M.restoreAgree);
    const done = screen(true, true);
    expect(done).not.toContain(M.restoreAgree);
    expect(done).toMatch(/data-testid="sheet-restore-now"[^>]*>확인함 · lead · 2026-12-19/);
  });

  it('저장한 평가표는 지금의 결론이 아닌 이유와 자료의 빈 시간을 적는다', () => {
    const value = sheet({ conclusion: 'expandable', holds: [], restores: [{ ...restore }] });
    const view = renderToStaticMarkup(
      <StaticRouter location="/">
        <SheetConclusion projectId="p" sheet={value} stored outdated="rules" />
        <SheetDetails sheet={value} />
      </StaticRouter>,
    );
    expect(view).toContain('이전 집계 방법으로 만든 평가표입니다.');
    expect(view).toContain(
      '백업 시각부터 복원 시각까지의 판정은 이 자료에 없습니다(백업 2026-12-18',
    );
  });
});

describe('평가표의 수 표기', () => {
  it('놓친 불량은 사진과 기록으로, 찾아낸 불량은 부품으로 적고 세지 않은 값은 0으로 적지 않는다', () => {
    const base = sheet();
    const value = sheet({
      misses: {
        ...base.misses,
        defectiveParts: 7,
        missedParts: 2,
        missedPhotos: 2,
        elsewhere: 1,
        missedRecords: 5,
      },
    });
    expect(text(value)).toContain('놓친 불량 사진 3장(판정 기록 5건) · 찾아낸 불량 부품 5개.');
    expect(text(base)).toContain('놓친 불량 사진 0장(판정 기록 수는 기록 없음)');
    expect(text(base)).toMatch(/현재 기준으로 다시 판정하지 못한 불량\s+기록 없음/);
  });

  it('목표는 입력한 자릿수 그대로 적는다', () => {
    for (const [value, shown] of [
      [0.05, '5%'],
      [0.0496, '4.96%'],
      [0.001, '0.1%'],
      [0.00055, '0.055%'],
    ] as const)
      expect(targetPercent(value)).toBe(shown);
  });

  it('상한은 올리고, 작은 비율과 큰 비율을 0%나 100%로 적지 않는다', () => {
    expect(upperPercent(0.05)).toBe('5.0%');
    expect(upperPercent(0.05001)).toBe('5.1%');
    expect(share(1, 10_000)).toBe('0.1% 미만');
    expect(share(9_999, 10_000)).toBe('99.9% 초과');
    expect(share(0, 0)).toBe('미측정');
    expect(share(0, 10)).toBe('0.0%');
    expect(threshold(0.98)).toBe('98%');
    expect(threshold(1.25, true)).toBe('1.25');
    expect(threshold(0.9999999999)).toBe('99.99999999%');
    expect(threshold(null)).toBe('없음');
  });

  // 같은 목록이 backend/tests/test_papers_first_page_2026_12_24.py에 있다. 화면과 보고서가 같은 값으로 올린다.
  it.each([
    [0, '0초'],
    [0.04, '0초'],
    [0.05, '0.1초'],
    [0.25, '0.3초'],
    [4.5, '4.5초'],
    [59.94, '59.9초'],
    [59.95, '1분 0초'],
    [60.5, '1분 1초'],
    [62.5, '1분 3초'],
    [63.5, '1분 4초'],
    [3599.4, '59분 59초'],
    [3599.5, '1시간 0분'],
    [3725, '1시간 2분'],
    [null, '미측정'],
  ])('시간 %s초는 반올림하여 %s로 적는다', (seconds, text) => {
    expect(duration(seconds)).toBe(text);
  });

  it.each([
    [0, '0시간'],
    [0.25, '0.3시간'],
    [0.35, '0.4시간'],
    [2, '2시간'],
    [8.04, '8시간'],
    [1234.56, '1,234.6시간'],
    [null, '미측정'],
  ])('시간 폭 %s은 %s로 적는다', (hours, text) => {
    expect(M.hours(hours)).toBe(text);
  });

  it('사진과 검사 기록을 따로 센다', () => {
    const base = sheet();
    const twice = sheet({
      photos: { ...base.photos, total: 30 },
      selection: { ...base.selection, records: 54 },
      load: { ...base.load, waiting: 32 },
    });
    const view = renderToStaticMarkup(
      <StaticRouter location="/">
        <SheetConclusion projectId="p" sheet={twice} />
      </StaticRouter>,
    );
    expect(view).toContain('서로 다른 사진 30장 중 · 검사 기록 54건 중 확인 대기 32건');
  });

  it('양품 가운데 삭제한 검사에만 기록이 있는 사진의 수를 알린다', () => {
    const base = sheet();
    const deleted = sheet({ photos: { ...base.photos, good: 20, goodInDeletedRuns: 7 } });
    const view = renderToStaticMarkup(<SheetDetails sheet={deleted} />);
    expect(view).toContain(
      '양품으로 확인 20장 가운데 7장은 삭제한 검사에만 기록이 있어 검사 화면에서 다시 열 수 없습니다.',
    );
    expect(deletedGood(base.photos)).toBe('');
  });

  it('보고서와 같은 보류 사유·사진 구분 이름을 쓴다', () => {
    const python = readFileSync(
      resolve(import.meta.dirname, '../../../../backend/api/v2/report_evaluation.py'),
      'utf8',
    );
    for (const [, name, note] of photoGroups) {
      expect(python).toContain(`"${name}"`);
      expect(python).toContain(`"${note}"`);
    }
    for (const word of Object.values(M.conclusion)) expect(python).toContain(`"${word}"`);
    for (const code of [
      'no_photos',
      'inputs_unverified',
      'safety_stop',
      'limit_unset',
      'restore_unconfirmed',
    ] as const)
      expect(python).toContain(holdText({ code }, sheet()));
  });
});
