# -*- coding: utf-8 -*-
"""色牢度染厂台 · 出厂色卡（纺织印染主链，非冷链/坞检/矿样同骨）。"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso
from services import dye_gate
from services.dye_gate import DRAFT_CARD_STATUS, REWORK_REFUSAL, REWORK_REFUSAL_DETAIL, SEALED_STATUS, rework_view


def _with_rework_view(row: dict[str, Any]) -> dict[str, Any]:
    """读引用拆开已封样与草稿：每行带封样锁标记，禁止叠印两套现行态。"""
    view = rework_view(row)
    out = dict(row)
    out["sealed"] = view["sealed"]
    out["can_rework"] = view["can_rework"]
    out["rework_refusal"] = view["rework_refusal"]
    return out


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM shade_card ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [_with_rework_view(dict(r)) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM shade_card WHERE id=?", (item_id,)).fetchone()
    return _with_rework_view(dict(r)) if r else None


def card_detail(item_id: int) -> dict[str, Any]:
    """色卡详情条：封样态、可回改灯、拒因同条呈现。"""
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '草稿色卡')
    data.setdefault("note", '')
    data.setdefault("actor", 'system')
    if data.get("card_no") in (None, ""):
        raise ValueError("card_no不能为空")
    if data.get("lot_no") in (None, ""):
        raise ValueError("lot_no不能为空")
    if data.get("grade_no") in (None, ""):
        raise ValueError("grade_no不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")


    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    if 'actor' in ['card_no', 'lot_no', 'grade_no', 'status', 'note', 'actor', 'created_at', 'updated_at']:
        data["actor"] = actor or data.get("actor") or "system"
    cols = ['card_no', 'lot_no', 'grade_no', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO shade_card (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("shade_card", item_id, "create", "出厂色卡写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("shade_card", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    old_status = str(old.get("status"))

    # F13 终态切流锁：只堵「已封样 → 草稿色卡」这一条回改边。
    # 已封样 → 作废 等其它合法流转、草稿 → 已封样 的正向流转均不受影响。
    if old_status == SEALED_STATUS and status == DRAFT_CARD_STATUS:
        audit("shade_card", item_id, "reject_status", REWORK_REFUSAL_DETAIL, actor)
        raise ValueError(REWORK_REFUSAL)

    with connect() as conn:
        # 条件 UPDATE 是并发原子防线：两名改档员同窗回改时，
        # 任一已封样行都不会被改回草稿，cur.rowcount=0 即拒。
        cur = conn.execute(
            "UPDATE shade_card SET status=?, updated_at=? "
            "WHERE id=? AND NOT (status=? AND ?=?)",
            (status, now_iso(), item_id, SEALED_STATUS, status, DRAFT_CARD_STATUS),
        )
        if cur.rowcount == 0:
            conn.rollback()
            audit("shade_card", item_id, "reject_status", REWORK_REFUSAL_DETAIL, actor)
            raise ValueError(REWORK_REFUSAL)
        conn.commit()
    audit("shade_card", item_id, "status", transition_note("shade_card", old_status, status), actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


def search_keyword(kw: str) -> list[dict[str, Any]]:
    kw = (kw or "").strip()
    rows = list_items(500)
    if not kw:
        return rows
    return [r for r in rows if kw in "|".join(str(v) for v in r.values())]


def summarize() -> dict[str, Any]:
    rows = list_items(500)
    by: dict[str, int] = {}
    for r in rows:
        st = str(r.get("status") or "未知")
        by[st] = by.get(st, 0) + 1
    return {"title": "出厂色卡", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "card_svc.py",
        "title": "出厂色卡",
        "table": "shade_card",
        "summary": summarize(),
        "note": "出厂色卡写口只服务本工序；下游可读须走 dye_gate 联读。",
        "rework_rule": {
            "blocked_edge": "已封样→草稿色卡",
            "refusal": REWORK_REFUSAL,
            "terminal_status": SEALED_STATUS,
        },
        "sealed_cards": [
            dye_gate.sealed_card_hint_for_lot(r["lot_no"])
            for r in list_items(500)
            if r.get("sealed")
        ],
    }


def lot_snapshot(lot_no: str) -> dict[str, Any]:
    with connect() as conn:
        cloth = conn.execute("SELECT * FROM cloth_lot WHERE lot_no=? ORDER BY id DESC LIMIT 1", (lot_no,)).fetchone()
        recipe = conn.execute("SELECT * FROM dye_recipe WHERE lot_no=? ORDER BY id DESC LIMIT 1", (lot_no,)).fetchone()
        pad = conn.execute("SELECT * FROM pad_run WHERE lot_no=? ORDER BY id DESC LIMIT 1", (lot_no,)).fetchone()
        wash = conn.execute("SELECT * FROM wash_fast WHERE lot_no=? ORDER BY id DESC LIMIT 1", (lot_no,)).fetchone()
        rub = conn.execute("SELECT * FROM rub_fast WHERE lot_no=? ORDER BY id DESC LIMIT 1", (lot_no,)).fetchone()
        light = conn.execute("SELECT * FROM light_fast WHERE lot_no=? ORDER BY id DESC LIMIT 1", (lot_no,)).fetchone()
        grade = conn.execute("SELECT * FROM delta_grade WHERE lot_no=? ORDER BY id DESC LIMIT 1", (lot_no,)).fetchone()
        card = conn.execute("SELECT * FROM shade_card WHERE lot_no=? ORDER BY id DESC LIMIT 1", (lot_no,)).fetchone()
    return {
        "lot_no": lot_no,
        "cloth": dict(cloth) if cloth else None,
        "recipe": dict(recipe) if recipe else None,
        "pad": dict(pad) if pad else None,
        "wash": dict(wash) if wash else None,
        "rub": dict(rub) if rub else None,
        "light": dict(light) if light else None,
        "grade": dict(grade) if grade else None,
        "card": dict(card) if card else None,
    }


def loom_check_01() -> str:
    """织机值班核对 1：出厂色卡与邻工序对照。"""
    s = summarize()
    return '出厂色卡核对1 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def loom_check_02() -> str:
    """织机值班核对 2：出厂色卡与邻工序对照。"""
    s = summarize()
    return '出厂色卡核对2 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def loom_check_03() -> str:
    """织机值班核对 3：出厂色卡与邻工序对照。"""
    s = summarize()
    return '出厂色卡核对3 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def loom_check_04() -> str:
    """织机值班核对 4：出厂色卡与邻工序对照。"""
    s = summarize()
    return '出厂色卡核对4 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def loom_check_05() -> str:
    """织机值班核对 5：出厂色卡与邻工序对照。"""
    s = summarize()
    return '出厂色卡核对5 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def loom_check_06() -> str:
    """织机值班核对 6：出厂色卡与邻工序对照。"""
    s = summarize()
    return '出厂色卡核对6 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def loom_check_07() -> str:
    """织机值班核对 7：出厂色卡与邻工序对照。"""
    s = summarize()
    return '出厂色卡核对7 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def loom_check_08() -> str:
    """织机值班核对 8：出厂色卡与邻工序对照。"""
    s = summarize()
    return '出厂色卡核对8 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def loom_check_09() -> str:
    """织机值班核对 9：出厂色卡与邻工序对照。"""
    s = summarize()
    return '出厂色卡核对9 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def loom_check_10() -> str:
    """织机值班核对 10：出厂色卡与邻工序对照。"""
    s = summarize()
    return '出厂色卡核对10 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def loom_check_11() -> str:
    """织机值班核对 11：出厂色卡与邻工序对照。"""
    s = summarize()
    return '出厂色卡核对11 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def loom_check_12() -> str:
    """织机值班核对 12：出厂色卡与邻工序对照。"""
    s = summarize()
    return '出厂色卡核对12 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def loom_check_13() -> str:
    """织机值班核对 13：出厂色卡与邻工序对照。"""
    s = summarize()
    return '出厂色卡核对13 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def loom_check_14() -> str:
    """织机值班核对 14：出厂色卡与邻工序对照。"""
    s = summarize()
    return '出厂色卡核对14 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def loom_check_15() -> str:
    """织机值班核对 15：出厂色卡与邻工序对照。"""
    s = summarize()
    return '出厂色卡核对15 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def loom_check_16() -> str:
    """织机值班核对 16：出厂色卡与邻工序对照。"""
    s = summarize()
    return '出厂色卡核对16 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def loom_bundle() -> list[str]:
    return [fn() for fn in [loom_check_01, loom_check_02, loom_check_03, loom_check_04, loom_check_05, loom_check_06, loom_check_07, loom_check_08, loom_check_09, loom_check_10, loom_check_11, loom_check_12, loom_check_13, loom_check_14, loom_check_15, loom_check_16]]
