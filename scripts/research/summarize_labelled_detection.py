"""Render aggregate holdout measurements. Missing runs remain visible."""
import argparse
import json
from pathlib import Path
from statistics import median


def spread(pairs, percent=True):
    values = [a/b*(100 if percent else 1) for a,b in pairs if b]
    if not values:
        return '—'
    if len(values) == 1:
        return f'{values[0]:.2f}'
    return f'{median(values):.2f} ({min(values):.2f}–{max(values):.2f})'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('runs', type=Path)
    args = parser.parse_args()
    summary, details = [], []
    for budget in ('50','100','300','1000','all'):
        for family, name in [('product','YOLOX-Tiny'),('nano','RF-DETR Nano'),('tiled','RF-DETR Nano 타일')]:
            tests = []
            for seed in (41,42,43):
                file = args.runs/f'{family}-{seed}-{budget}'/'scores.json'
                if file.is_file():
                    tests.append(json.loads(file.read_text(encoding='utf-8'))['test'])
            cells = [name, '전체' if budget == 'all' else budget, f'{len(tests)}/3']
            for numerator, denominator in [('flagged_defect','defect'),('matched','objects'),('false_boxes','photos'),
                                           ('passed_empty','empty'),('location_hit','defect')]:
                cells.append(spread([(t['counts'].get(numerator,0),t['counts'][denominator]) for t in tests],
                                    percent=numerator!='false_boxes'))
            summary.append(cells)
            for key in ('by_class','by_short_edge_px'):
                labels = sorted({k for t in tests for k in t[key]})
                for k in labels:
                    pairs = [(t[key][k]['found'],t[key][k]['total']) for t in tests]
                    if len({den for _,den in pairs})!=1:
                        raise ValueError('Holdout denominators changed across seeds')
                    details.append([name,budget,'클래스' if key=='by_class' else '짧은 변(px)',k,
                                    str(pairs[0][1]),spread(pairs)])
    for header, rows in [
        (['검출기','학습 사진','완료 시드','불량 검토율(%)','상자 재현율(%)','사진당 오검','빈 사진 통과율(%)','위치 적중률(%)'],summary),
        (['검출기','학습 사진','구분','항목','시험 상자','재현율(%)'],details)
    ]:
        print('| '+' | '.join(header)+' |')
        print('|'+'---|'*len(header))
        for row in rows:
            print('| '+' | '.join(row)+' |')
        print()


if __name__=='__main__':
    main()
