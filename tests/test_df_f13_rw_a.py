# -*- coding: utf-8 -*-
"""F13 红测甲 · 已封样色卡禁回改草稿（card_svc 写口）。

复现 LOT-靛蓝07：SC-靛蓝07 已是「已封样」，却被回写成「草稿色卡」。
本测只认一条边——已封样 → 草稿色卡 必须拒；已封样 → 作废 等其它合法流转不得误伤。
"""
from pathlib import Path
import sys

import pytest

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from db import ensure_db, connect, table_status_histogram  # noqa: E402
from seed import seed_data  # noqa: E402
from services import card_svc  # noqa: E402

LOT = "LOT-靛蓝07"
SEALED_CARD = "SC-靛蓝07"
REWORK_REFUSAL = "已封样色卡禁止回改草稿"


@pytest.fixture()
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv("DYEFAST_DATA", str(tmp_path))
    ensure_db()
    seed_data()
    return tmp_path


def _card_by_no(card_no: str) -> dict:
    with connect() as conn:
        row = conn.execute("SELECT * FROM shade_card WHERE card_no=?", (card_no,)).fetchone()
    assert row is not None, card_no
    return dict(row)


def test_sealed_card_refuses_draft_rewrite(lab):
    sealed = _card_by_no(SEALED_CARD)
    assert sealed["status"] == "已封样"

    with pytest.raises(ValueError) as exc:
        card_svc.update_status(sealed["id"], "草稿色卡", "改档员甲")
    assert REWORK_REFUSAL in str(exc.value)


def test_sealed_card_stays_sealed_after_refusal(lab):
    sealed = _card_by_no(SEALED_CARD)
    before_updated = sealed["updated_at"]

    with pytest.raises(ValueError):
        card_svc.update_status(sealed["id"], "草稿色卡", "改档员甲")

    after = _card_by_no(SEALED_CARD)
    # 色卡保持已封样，且行未被 UPDATE 触碰（updated_at 不变）
    assert after["status"] == "已封样"
    assert after["updated_at"] == before_updated


def test_current_histogram_does_not_grow_draft(lab):
    before = table_status_histogram("shade_card")
    sealed = _card_by_no(SEALED_CARD)

    with pytest.raises(ValueError):
        card_svc.update_status(sealed["id"], "草稿色卡", "改档员甲")

    after = table_status_histogram("shade_card")
    # 对外现行态不得叠出第二套：草稿计数不上涨，已封样计数不掉
    assert after.get("草稿色卡", 0) == before.get("草稿色卡", 0)
    assert after.get("已封样", 0) == before.get("已封样", 0)


def test_refusal_reason_lands_in_audit(lab):
    sealed = _card_by_no(SEALED_CARD)
    with pytest.raises(ValueError):
        card_svc.update_status(sealed["id"], "草稿色卡", "改档员甲")

    with connect() as conn:
        rows = conn.execute(
            "SELECT action, detail FROM audit_trail WHERE entity='shade_card' AND entity_id=? ORDER BY id DESC",
            (sealed["id"],),
        ).fetchall()
    joined = " | ".join(f"{r['action']}:{r['detail']}" for r in rows)
    assert REWORK_REFUSAL in joined


def test_only_sealed_to_draft_edge_is_blocked(lab):
    # 只堵已封样回改草稿这一条边；已封样 → 作废 仍属合法终态流转
    probe = card_svc.create_item(
        {"card_no": "SC-F13A-PROBE", "lot_no": LOT, "grade_no": "DG-01", "status": "草稿色卡"},
        "tester",
    )
    sealed_probe = card_svc.update_status(probe["id"], "已封样", "tester")
    assert sealed_probe["status"] == "已封样"

    voided = card_svc.update_status(probe["id"], "作废", "tester")
    assert voided["status"] == "作废"

    # 草稿色卡本身仍可正常封样（正向流转不受影响）
    draft = card_svc.create_item(
        {"card_no": "SC-F13A-DRAFT", "lot_no": LOT, "grade_no": "DG-01", "status": "草稿色卡"},
        "tester",
    )
    assert card_svc.update_status(draft["id"], "已封样", "tester")["status"] == "已封样"
