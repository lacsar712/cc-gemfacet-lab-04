# -*- coding: utf-8 -*-
from __future__ import annotations
from db import connect, ensure_db, now_iso

def seed_data() -> None:
    ensure_db()
    with connect() as conn:
        if conn.execute("SELECT COUNT(*) AS c FROM stone_intake").fetchone()["c"]:
            return
        ts = now_iso()
        stones = [
            ("ST-紫晶07", "巴西紫晶洞", 12.5, "已点收", "主样"),
            ("ST-榴红12", "缅甸抹谷", 8.2, "待点收", "未点收样"),
            ("ST-海蓝03", "斯里兰卡", 6.1, "已点收", "高净样"),
            ("ST-祖母19", "哥伦比亚", 4.8, "已点收", "精琢齐套"),
            ("ST-尖晶08", "坦桑尼亚", 3.2, "待点收", "薄胚"),
            ("ST-碧玺21", "马达加斯加", 9.0, "已点收", "复称优先"),
            ("ST-RUB-04", "缅甸抹谷·红宝石", 4.18, "已点收", "RG-RUB-04 粗磨未完工·f04开琢闸夹具"),
        ]
        for row in stones:
            conn.execute(
                "INSERT INTO stone_intake(stone_no, origin, carat_raw, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                (*row, "seed", ts, ts),
            )
        plans = [
            ("PL-紫晶-A", "ST-紫晶07", "明亮式", "正式切向", "主链样"),
            ("PL-榴红-B", "ST-榴红12", "垫形", "试切", "试切样"),
            ("PL-海蓝-C", "ST-海蓝03", "椭圆", "正式切向", ""),
            ("PL-祖母-D", "ST-祖母19", "祖母绿", "正式切向", ""),
            ("PL-RUB-04", "ST-RUB-04", "枕形明亮式", "正式切向", "RG-RUB-04 切向已定档"),
        ]
        for row in plans:
            conn.execute(
                "INSERT INTO cut_plan(plan_no, stone_no, cut_style, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                (*row, "seed", ts, ts),
            )
        roughs = [
            ("RG-01", "ST-紫晶07", "PL-紫晶-A", 400.0, "粗磨完工", ""),
            ("RG-02", "ST-海蓝03", "PL-海蓝-C", 360.0, "粗磨完工", ""),
            ("RG-03", "ST-祖母19", "PL-祖母-D", 320.0, "粗磨中", ""),
            ("RG-04", "ST-榴红12", "PL-榴红-B", 280.0, "待开磨", ""),
            ("RG-RUB-04", "ST-RUB-04", "PL-RUB-04", 280.0, "粗磨中", "f04：RG-RUB-04 粗磨未完工，禁开精琢"),
        ]
        for row in roughs:
            conn.execute(
                "INSERT INTO rough_grind(rough_no, stone_no, plan_no, grit, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (*row, "seed", ts, ts),
            )
        facets = [
            ("FC-01", "ST-紫晶07", 58, "精琢齐", ""),
            ("FC-02", "ST-海蓝03", 56, "精琢齐", ""),
            ("FC-03", "ST-祖母19", 52, "精琢中", ""),
        ]
        for row in facets:
            conn.execute(
                "INSERT INTO facet_cut(facet_no, stone_no, face_count, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                (*row, "seed", ts, ts),
            )
        clarities = [
            ("CL-01", "ST-紫晶07", 92.0, "VVS", "净度已过", ""),
            ("CL-02", "ST-海蓝03", 88.0, "VS", "净度已过", ""),
            ("CL-03", "ST-祖母19", 70.0, "SI", "退琢", ""),
        ]
        for row in clarities:
            conn.execute(
                "INSERT INTO clarity_grade(clarity_no, stone_no, grade, rank, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (*row, "seed", ts, ts),
            )
        carats = [
            ("CW-01", "ST-紫晶07", 12.12, "已复称", ""),
            ("CW-02", "ST-海蓝03", 5.98, "已复称", ""),
        ]
        for row in carats:
            conn.execute(
                "INSERT INTO carat_weigh(weigh_no, stone_no, carat_final, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                (*row, "seed", ts, ts),
            )
        mounts = [
            ("MT-01", "ST-紫晶07", "六爪铂金", "已出证", ""),
            ("MT-02", "ST-海蓝03", "包镶K金", "已出证", ""),
            ("MT-03", "ST-祖母19", "夹镶", "草稿出证", ""),
        ]
        for row in mounts:
            conn.execute(
                "INSERT INTO mount_issue(mount_no, stone_no, mount_style, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                (*row, "seed", ts, ts),
            )
        certs = [
            ("CE-紫晶07", "ST-紫晶07", "MT-01", "已封存", ""),
            ("CE-海蓝03", "ST-海蓝03", "MT-02", "已封存", ""),
            ("CE-草稿09", "ST-祖母19", "MT-03", "草稿证书", ""),
        ]
        for row in certs:
            conn.execute(
                "INSERT INTO cert_seal(cert_no, stone_no, mount_no, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                (*row, "seed", ts, ts),
            )
        conn.commit()
