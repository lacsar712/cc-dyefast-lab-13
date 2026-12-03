# -*- coding: utf-8 -*-
"""双路回改脚本（已写死）· race_df_unseal_13

两名改档员对同一已封样色卡号（LOT-靛蓝07 / SC-靛蓝07）同时发起「回改草稿」。
退出码 0 = 双成=0（终态锁生效）；非 0 = 仍有回写穿透（红）。

用法：
    python scripts/race_df_unseal_13.py --data-dir <空目录>
"""
from __future__ import annotations

import argparse
import os
import sys
import threading
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

TARGET_CARD = "SC-靛蓝07"
TARGET_STATUS = "草稿色卡"
ACTORS = ("改档员甲", "改档员乙")


def main() -> int:
    parser = argparse.ArgumentParser(description="F13 已封样双路回改争用脚本")
    parser.add_argument("--data-dir", required=True, help="独立 SQLite 数据目录（建议空目录）")
    args = parser.parse_args()

    os.environ["DYEFAST_DATA"] = str(Path(args.data_dir).resolve())

    from db import connect, ensure_db, table_status_histogram  # noqa: E402
    from seed import seed_data  # noqa: E402
    from services import card_svc  # noqa: E402

    ensure_db()
    seed_data()

    with connect() as conn:
        row = conn.execute(
            "SELECT id, status FROM shade_card WHERE card_no=?", (TARGET_CARD,)
        ).fetchone()
    if row is None:
        print(f"红：夹具缺 {TARGET_CARD}", flush=True)
        return 2
    card_id = int(row["id"])
    if row["status"] != "已封样":
        print(f"红：{TARGET_CARD} 起始态不是已封样，实为 {row['status']}", flush=True)
        return 2

    before = table_status_histogram("shade_card")
    barrier = threading.Barrier(2)
    outcomes: list[dict[str, str | None]] = [
        {"actor": ACTORS[0], "error": None},
        {"actor": ACTORS[1], "error": None},
    ]

    def worker(idx: int) -> None:
        barrier.wait()
        try:
            card_svc.update_status(card_id, TARGET_STATUS, ACTORS[idx])
        except Exception as exc:  # noqa: BLE001
            outcomes[idx]["error"] = str(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    with connect() as conn:
        final = dict(conn.execute(
            "SELECT status FROM shade_card WHERE card_no=?", (TARGET_CARD,)
        ).fetchone())
    after = table_status_histogram("shade_card")

    double_success = sum(1 for o in outcomes if o["error"] is None)
    for o in outcomes:
        verdict = "成功" if o["error"] is None else f"拒：{o['error']}"
        print(f"{o['actor']} -> {verdict}", flush=True)
    print(f"双成={double_success} 终态={final['status']} 直方图 {before} -> {after}", flush=True)

    if double_success != 0 or final["status"] != "已封样" or before != after:
        print("红：已封样被回改草稿或现行态叠立", flush=True)
        return 1
    print("绿：已封样终态锁挡住双路回改，无双套现行态", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
