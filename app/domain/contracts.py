PROFILE = {
    "title": "青箧标本室·馆藏异名调阅",
    "summary": "六人馆藏组按研究人员手写旧签名调阅压制标本。馆员需核对属种改名、地区俗名和外借状态，调阅受理前可演练新字典并查看逐条改写。",
    "direction": "查询理解与同义词灰度",
    "object": "压制植物标本调阅单",
    "outcome": "含馆藏号、借阅限制和改写出处的调阅候选",
    "workflow": [
        "08:40 从 accession_ledger.tsv 导入可供调阅的馆藏记录。",
        "09:10 使用旧签名 leaf rush 查看规范词、命中词和馆藏号。",
        "09:20 核对俗名 river cane 指向的两个受理组，等待进一步限定。",
        "10:00 录入当日异名，先跑馆藏号、国外分盒和受限标本等查询样例。",
        "10:10 发布字典前核对预检是否有效，改动后必须以新修订重新预检。",
        "10:20 把候选馆藏号、限制和规范词回填调阅单，受限标本保留说明。",
    ],
}

RECORDS = [
    {"id": "AC-104", "taxon": "Juncus effusus", "common": ["soft rush"], "shelf": "B12", "origin": "east",
     "tags": ["marsh", "voucher"], "status": "available"},
    {"id": "AC-118", "taxon": "Juncus articulatus", "common": ["jointed rush"], "shelf": "B14", "origin": "north",
     "tags": ["marsh", "voucher"], "status": "available"},
    {"id": "AC-201", "taxon": "Arundinaria gigantea", "common": ["giant cane"], "shelf": "A08", "origin": "east",
     "tags": ["river", "duplicate"], "status": "available"},
    {"id": "AC-222", "taxon": "Arundo donax", "common": ["giant reed"], "shelf": "A11", "origin": "south",
     "tags": ["river", "public scan"], "status": "image_only"},
    {"id": "AC-247", "taxon": "Phragmites australis", "common": ["common reed"], "shelf": "A12", "origin": "south",
     "tags": ["marsh", "voucher"], "status": "restricted"},
]

POLICY = {
    "revision": "winter-01",
    "aliases": {
        "leaf rush": ["juncus effusus"],
        "river cane": ["arundinaria gigantea", "arundo donax"],
        "reed vial": ["phragmites australis"],
    },
    "checks": [
        {"text": "leaf rush", "expected_id": "AC-104"},
        {"text": "AC-118", "expected_id": "AC-118"},
        {"text": "river cane", "expected_id": None},
    ],
}
OTHER_POLICY = {
    "revision": "winter-02",
    "aliases": {**POLICY["aliases"], "ink reed": ["arundo donax"]},
    "checks": [*POLICY["checks"], {"text": "ink reed", "expected_id": "AC-222"}],
}
DEMOS = [
    ({"text": "leaf rush", "mode": "room"}, "AC-104"),
    ({"text": "river cane", "origin": "south", "mode": "scan"}, "AC-222"),
    ({"text": "river cane"}, None),
    ({"text": "AC-118"}, "AC-118"),
    ({"text": "restricted", "origin": "outer"}, None),
]
COMMANDS = {
    "preview_dictionary": "对拟上线的字典跑样例检查，返回每条命中与预检签名。",
    "publish_dictionary": "核对当前库存和字典的预检签名，原子更新异名策略。",
    "set_access": "修改一个馆藏件的调阅限制，已发布的异名继续可查。",
}
