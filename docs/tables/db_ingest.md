| Method | Rows | Time (s) | Throughput (rows/s) |
|---|---|---|---|
| COPY | 10000 | 0.04 | 280720 |
| to_sql (multi-row INSERT) | 10000 | 0.62 | 16238 |
| to_sql (executemany) | 10000 | 0.23 | 42601 |
| COPY | 100000 | 0.22 | 451710 |
| to_sql (multi-row INSERT) | 100000 | 4.95 | 20221 |
| to_sql (executemany) | 100000 | 1.39 | 72180 |
| COPY | 1000000 | 2.13 | 470514 |
| to_sql (multi-row INSERT) | 1000000 | 41.07 | 24350 |
