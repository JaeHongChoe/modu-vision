"""Summarize the aggregate-only JSONL emitted by benchmark_smartlabel.py."""

import json
import sys
from collections import defaultdict
from statistics import mean, median

groups = defaultdict(list)
embeddings = defaultdict(list)
for line in open(sys.argv[1], encoding="utf-8"):
    row = json.loads(line)
    if "scores" not in row:
        tile = "tileEmbeddingMs" in row
        embeddings[row["cohort"], tile].append(
            row.get("tileEmbeddingMs", row.get("embeddingMs"))
        )
        continue
    bucket = next((n for n in (16, 64, 256) if row["span"] < n), None)
    groups[row["cohort"], row["tile"], bucket].append(row["scores"])

for key, values in sorted(embeddings.items()):
    print("embedding", key, len(values), round(median(values), 1))

print(
    "|자료·범위|긴 변(px)|개수|클릭 평균 IoU|클릭 ≥.5 / ≥.7 (%)|상자 평균 IoU|상자 ≥.5 / ≥.7 (%)|5회 이내 ≥.7 (%)|도달 클릭 중앙값|클릭 ms 중앙값|"
)
print("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|")
for key in sorted(groups, key=lambda k: (k[0], k[1], k[2] or 999)):
    cohort, tile, bucket = key
    values = groups[key]
    stats = []
    for index in (1, 0):
        scores = [row[index][0] for row in values]
        stats.extend(
            [
                f"{mean(scores):.3f}",
                " / ".join(
                    f"{100 * mean(v >= t for v in scores):.1f}" for t in (0.5, 0.7)
                ),
            ]
        )
    hits = [len(row) - 1 for row in values if row[-1][0] >= 0.7]
    title = {"qc115": "45MP", "ceramic": "세라믹", "robot": "로봇 상자"}[cohort] + (
        " 타일" if tile else " 전체"
    )
    print(
        "|"
        + "|".join(
            map(
                str,
                [
                    title,
                    {16: "<16", 64: "16–<64", 256: "64–<256", None: "≥256"}[bucket],
                    len(values),
                    *stats,
                    f"{100 * len(hits) / len(values):.1f}",
                    median(hits) if hits else "—",
                    round(median(row[1][1] for row in values), 1),
                ],
            )
        )
        + "|"
    )
