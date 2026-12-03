# -*- coding: utf-8 -*-
"""F13 红测乙 · 齐套灯不得把已封样色卡涂成可回改。

假绿分属 card_svc、grade_svc、pad_svc：封样态证据必须跨三表联读，
禁止单点改一个服务就把三个红灯一起救绿。另核 HTTP 拒因与五页前端静态口径。
"""
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
sys.path.insert(0, str(BACKEND))

from db import ensure_db, connect  # noqa: E402
from seed import seed_data  # noqa: E402
from services import card_svc, grade_svc, pad_svc  # noqa: E402
from services.dye_gate import stage_matrix  # noqa: E402

LOT = "LOT-靛蓝07"
SEALED_CARD = "SC-靛蓝07"
DRAFT_LOT = "LOT-秋香03"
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
    return dict(row)


# ---------- card_svc：列表/详情读口必须带出封样锁与拒因 ----------

def test_card_list_marks_sealed_not_reworkable(lab):
    rows = card_svc.list_items()
    sealed = next(r for r in rows if r["card_no"] == SEALED_CARD)
    draft = next(r for r in rows if r["card_no"] == "SC-秋香03")
    assert sealed["can_rework"] is False
    assert sealed["rework_refusal"] == REWORK_REFUSAL
    assert draft["can_rework"] is True
    assert draft["rework_refusal"] == ""


def test_card_detail_carries_seal_lock(lab):
    sealed = _card_by_no(SEALED_CARD)
    detail = card_svc.card_detail(sealed["id"])
    assert detail["status"] == "已封样"
    assert detail["sealed"] is True
    assert detail["can_rework"] is False
    assert REWORK_REFUSAL in detail["rework_refusal"]


def test_card_page_bundle_publishes_terminal_lock(lab):
    bundle = card_svc.page_bundle()
    assert bundle["rework_rule"]["blocked_edge"] == "已封样→草稿色卡"
    assert REWORK_REFUSAL in bundle["rework_rule"]["refusal"]


# ---------- grade_svc：色差判级侧的封样旁证（跨表，不许在 card_svc 单点造假） ----------

def test_grade_bundle_flags_sealed_lot(lab):
    hint = grade_svc.sealed_card_hint(LOT)
    assert hint["lot_no"] == LOT
    assert hint["sealed"] is True
    assert hint["card_no"] == SEALED_CARD
    assert hint["can_rework"] is False

    open_hint = grade_svc.sealed_card_hint(DRAFT_LOT)
    assert open_hint["sealed"] is False
    assert open_hint["can_rework"] is True

    bundle = grade_svc.page_bundle()
    assert any(h["lot_no"] == LOT and h["sealed"] for h in bundle["sealed_cards"])


# ---------- pad_svc：轧染开车侧的封样旁证 ----------

def test_pad_bundle_flags_sealed_lot(lab):
    hint = pad_svc.sealed_card_hint(LOT)
    assert hint["sealed"] is True
    assert hint["can_rework"] is False
    bundle = pad_svc.page_bundle()
    assert any(h["lot_no"] == LOT and h["sealed"] for h in bundle["sealed_cards"])


# ---------- dye_gate：八工序矩阵出厂色卡位必须亮锁灯，不亮可回改灯 ----------

def test_stage_matrix_locks_sealed_card(lab):
    matrix = {row["stage"]: row for row in stage_matrix(LOT)}
    card_row = matrix["出厂色卡"]
    assert card_row["status"] == "已封样"
    assert card_row["sealed"] is True
    assert card_row["can_rework"] is False


# ---------- HTTP 层：写口回封样草稿必须 400 且拒因停在响应详情条 ----------

def test_http_status_endpoint_refuses_rework(lab):
    from falcon import testing
    from app_factory import create_app

    client = testing.TestClient(create_app())
    login = client.simulate_post("/api/login", json={"username": "dispatcher", "password": "dyefast"})
    assert login.status_code == 200

    sealed = _card_by_no(SEALED_CARD)
    resp = client.simulate_post(
        f"/api/cards/{sealed['id']}/status",
        json={"status": "草稿色卡"},
        headers={"Cookie": login.headers["Set-Cookie"].split(";")[0]},
    )
    assert resp.status_code == 400
    assert REWORK_REFUSAL in resp.json["detail"]

    # 读回仍为已封样
    assert _card_by_no(SEALED_CARD)["status"] == "已封样"


# ---------- 五页前端：色卡页须有封样锁/拒因/详情条；齐套灯口径不得涂绿 ----------

def test_frontend_cards_page_renders_lock_and_refusal(lab):
    html = (FRONTEND / "cards.html").read_text(encoding="utf-8")
    js = (FRONTEND / "js" / "pages" / "cards.js").read_text(encoding="utf-8")
    for token in ("card-detail-bar", "rework", "拒因"):
        assert token in html + js, token
    # 齐套灯必须以 can_rework 为据，不得把已封样硬编码成可回改
    assert "can_rework" in js


def test_five_pages_keep_chain_wording(lab):
    chain = ["cloths", "recipes", "pads", "washes", "grades", "cards"]
    for slug in chain:
        text = (FRONTEND / f"{slug}.html").read_text(encoding="utf-8")
        assert "主链" in text, slug
    # 判级页与轧染页须呈现已封样旁证（grade_svc / pad_svc 的读口落点）
    assert "sealed_cards" in (FRONTEND / "js" / "pages" / "grades.js").read_text(encoding="utf-8")
    assert "sealed_cards" in (FRONTEND / "js" / "pages" / "pads.js").read_text(encoding="utf-8")
