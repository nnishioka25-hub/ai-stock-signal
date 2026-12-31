#!/usr/bin/env python3
"""Entry point used locally and by GitHub Actions."""
from __future__ import annotations

import argparse
import logging
import sys

from stock_signal.pipeline import run_daily


def main() -> int:
    parser = argparse.ArgumentParser(description="AI Stock Signal 2.0 daily stock analysis")
    parser.add_argument("--force", action="store_true", help="休日でも手動分析を実行する")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        report = run_daily(force=args.force)
        if report is None:
            print("休場日のため処理をスキップしました。")
            return 0
        print("HTML生成完了: index.html")
        print(f"AI評価件数: {report['summary']['evaluation_count']}/100")
        print(f"抽出銘柄数: {report['summary']['candidate_count']}/50")
        print(f"分析完了: {report['complete']}")
        return 0 if report["complete"] else 2
    except Exception as exc:
        logging.exception("分析パイプラインに失敗しました: %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
