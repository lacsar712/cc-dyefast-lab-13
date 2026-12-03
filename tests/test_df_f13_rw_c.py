# -*- coding: utf-8 -*-
"""F13 争用红测丙 · 两名改档员同时回改同一已封样色卡号，禁止双成。

SQLite 单文件库的并发放大：两个线程同读「已封样」旧态后各自 UPDATE，
旧实现没有终态守卫，两次回写都会成功，叠出两套现行态。
守卫后必须 0 成功、色卡仍已封样、现行态直方图不漂移。
"""
from pathlib import Path
import sys
import threading

import pytest

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from db import ensure_db, connect, table_status_histogram  # noqa: E402
from seed import seed_data  # noqa: E402
from services import card_svc  # noqa: E402

LOT = "LOT-靛蓝07"
SEALED_CARD = "SC-靛蓝07"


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


def _concurrent_rework(card_id: int, actors: tuple[str, str]) -> list[Exception | None]:
    barrier = threading.Barrier(2)
    results: list[Exception | None] = [None, None]

    def worker(idx: int, actor: str) -> None:
        barrier.wait()  # 两线程在同一刻发起，尽量压扁读-写窗口
        try:
            card_svc.update_status(card_id, "草稿色卡", actor)
        except Exception as exc:  # noqa: BLE001 - 争用断言需要全部异常面
            results[idx] = exc

    threads = [
        threading.Thread(target=worker, args=(0, actors[0])),
        threading.Thread(target=worker, args=(1, actors[1])),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


def test_two_clerks_cannot_both_unseal(lab):
    sealed = _card_by_no(SEALED_CARD)
    before = table_status_histogram("shade_card")

    results = _concurrent_rework(sealed["id"], ("改档员甲", "改档员乙"))

    successes = [r for r in results if r is None]
    assert successes == [], "两名改档员回改同一已封样色卡，必须 0 成功"
    assert all("已封样" in str(r) for r in results if r is not None)

    after_row = _card_by_no(SEALED_CARD)
    assert after_row["status"] == "已封样"
    after_hist = table_status_histogram("shade_card")
    assert after_hist.get("草稿色卡", 0) == before.get("草稿色卡", 0)
    assert after_hist.get("已封样", 0) == before.get("已封样", 0)


def test_no_duplicate_current_state_row(lab):
    sealed = _card_by_no(SEALED_CARD)
    _concurrent_rework(sealed["id"], ("改档员甲", "改档员乙"))

    with connect() as conn:
        total = conn.execute(
            "SELECT COUNT(*) AS c FROM shade_card WHERE card_no=?", (SEALED_CARD,)
        ).fetchone()["c"]
        statuses = [
            dict(r)["status"]
            for r in conn.execute(
                "SELECT status FROM shade_card WHERE card_no=?", (SEALED_CARD,)
            ).fetchall()
        ]
    assert total == 1, "同一色卡号不得叠出两套现行态记录"
    assert statuses == ["已封样"]


def test_standalone_race_script_exists_and_passes(lab):
    # 双路回改脚本已写死：scripts/race_df_unseal_13.py，可独立执行并以退出码报红/绿
    script = ROOT / "scripts" / "race_df_unseal_13.py"
    assert script.exists()
    import subprocess

    proc = subprocess.run(
        [sys.executable, str(script), "--data-dir", str(lab)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "双成=0" in proc.stdout
