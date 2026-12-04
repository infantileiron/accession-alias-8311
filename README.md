# 青箧标本室·馆藏异名调阅

六人馆藏组按研究人员手写旧签名调阅压制标本。馆员需核对属种改名、地区俗名和外借状态，调阅受理前可演练新字典并查看逐条改写。

## 本地运行

运行环境为 Python 3.11.2。只使用标准库，SQLite 以 WAL 模式保存状态。

```sh
python3 -m app seed
python3 -m app demo
python3 -m app deltas --limit 4
python3 -m app --actor demo-viewer --role viewer search examples/query.json
python3 -m app --actor demo-viewer --role viewer search examples/dirty-query.json
python3 -m app operate examples/operation.json --key sample-operation
python3 -m unittest
```

正常样例首条结果为 `AC-104`。异常样例结果为空或需澄清。

## 业务流程

- 08:40 从 accession_ledger.tsv 导入可供调阅的馆藏记录。
- 09:10 使用旧签名 leaf rush 查看规范词、命中词和馆藏号。
- 09:20 核对俗名 river cane 指向的两个受理组，等待进一步限定。
- 10:00 录入当日异名，先跑馆藏号、国外分盒和受限标本等查询样例。
- 10:10 发布字典前核对预检是否有效，改动后必须以新修订重新预检。
- 10:20 把候选馆藏号、限制和规范词回填调阅单，受限标本保留说明。

## HTTP 服务

设置三个不同的 CATALOG_*_TOKEN 后运行 `python3 -m app serve --seed`。使用 Docker 时，也可运行 `docker compose up --build`。默认绑定同机的 8000 端口。

可用接口见 [HTTP 字段](docs/http.md)，上线与回滚规则见 [变更发布](docs/releases.md)。
