"""分品类发送调度回归测试。

在 mailer.db 的副本上跑，不碰生产库，也不会真的发信。
覆盖：三品类轮转各按自己的额度、停用品类不再入选、调低额度立即生效、门槛提高后不出队。
"""
import json
import shutil
import sqlite3
import tempfile
from pathlib import Path

import mailer

ROOT = Path(__file__).resolve().parent
FAILS = []


def check(name, cond, detail=""):
    print(("  PASS  " if cond else "  FAIL  ") + name + ((" -> " + str(detail)) if detail else ""))
    if not cond:
        FAILS.append(name)


def fresh_db():
    tmp = Path(tempfile.gettempdir()) / "mailer_cat_test.db"
    shutil.copyfile(ROOT / "data" / "mailer.db", tmp)
    conn = sqlite3.connect(tmp)
    # 清掉历史发送痕迹，让每个品类从 0 开始
    conn.execute("UPDATE queue SET status='ready', sent_at=NULL, claimed_at=NULL WHERE status='sent'")
    conn.execute("UPDATE queue SET status='ready' WHERE status='held' AND score>=80")
    conn.commit()
    conn.close()
    return tmp


def with_config(tmp_db, **overrides):
    tmp_conf = Path(tempfile.gettempdir()) / "mail_cat_test_config.json"
    base = {
        "sender_name": "Test", "company_name": "Test Co", "website": "", "whatsapp": "", "test_recipient": "",
        "auto_send": True, "auto_followup": True, "reply_monitor": True, "local_ai_enabled": False,
        "ai_model": "qwen2.5:7b", "ai_timeout_seconds": 30, "daily_limit": 50, "min_interval_minutes": 1,
        "start_hour": 0, "end_hour": 24, "minimum_score": 0, "weekdays_only": False,
        "categories": {
            "hotel_linen": {"enabled": True, "daily_limit": 4, "min_interval_minutes": 0, "minimum_score": 80},
            "window_film": {"enabled": True, "daily_limit": 4, "min_interval_minutes": 0, "minimum_score": 80},
            "industrial_boiler": {"enabled": True, "daily_limit": 3, "min_interval_minutes": 0, "minimum_score": 80},
        },
    }
    for key, value in overrides.items():
        if key == "categories":
            for cat, fields in value.items():
                base["categories"].setdefault(cat, {}).update(fields)
        else:
            base[key] = value
    tmp_conf.write_text(json.dumps(base, ensure_ascii=False), encoding="utf-8")
    mailer.DB_PATH = tmp_db
    mailer.CONFIG_PATH = tmp_conf
    mailer.GLOBAL_MIN_GAP_SECONDS = 0


def settle(queue_id):
    """模拟 Gmail 扩展回报发送成功，让下一轮能继续取件。"""
    conn = sqlite3.connect(mailer.DB_PATH)
    conn.execute("UPDATE queue SET status='sent',sent_at=? WHERE id=?",
                 (mailer.now(), queue_id))
    conn.commit()
    conn.close()


def drain(limit=40):
    picked = []
    for _ in range(limit):
        result = mailer.next_message()
        if not result.get("send"):
            picked.append(("stop", result.get("reason"), result.get("blocked")))
            break
        picked.append(result.get("category"))
        settle(result["item"]["id"])
    return picked


def main():
    print("[1] 三品类各自按额度轮转（4 / 4 / 3）")
    with_config(fresh_db())
    picked = drain(30)
    sent = [x for x in picked if isinstance(x, str)]
    tally = {c: sent.count(c) for c in ("hotel_linen", "window_film", "industrial_boiler")}
    check("酒店布草发满 4 封", tally["hotel_linen"] == 4, tally)
    check("玻璃膜发满 4 封", tally["window_film"] == 4, tally)
    check("工业锅炉发满 3 封", tally["industrial_boiler"] == 3, tally)
    check("总数 11 封后停下", len(sent) == 11, len(sent))
    check("不是一批品类发完才换下一个", len(set(sent[:3])) == 3, sent[:6])

    print("[2] 停用玻璃膜后不再入选")
    with_config(fresh_db(), categories={"window_film": {"enabled": False}})
    picked = drain(30)
    sent = [x for x in picked if isinstance(x, str)]
    check("玻璃膜一封不发", "window_film" not in sent, sent)
    check("布草仍按 4 封", sent.count("hotel_linen") == 4, sent)
    check("锅炉仍按 3 封", sent.count("industrial_boiler") == 3, sent)

    print("[3] 单品类额度改成 1 立即生效")
    with_config(fresh_db(), categories={"hotel_linen": {"daily_limit": 1}})
    picked = drain(30)
    sent = [x for x in picked if isinstance(x, str)]
    check("布草只发 1 封", sent.count("hotel_linen") == 1, sent)
    check("其余品类不受影响", sent.count("window_film") == 4 and sent.count("industrial_boiler") == 3, sent)

    print("[4] 门槛提高到 100 分后该品类出队为空")
    with_config(fresh_db(), categories={"industrial_boiler": {"minimum_score": 100}})
    picked = drain(30)
    sent = [x for x in picked if isinstance(x, str)]
    check("锅炉因门槛不出队", sent.count("industrial_boiler") == 0, sent)
    stop = [x for x in picked if isinstance(x, tuple)]
    check("停止原因带品类明细", bool(stop) and isinstance(stop[-1][2], dict), stop[-1] if stop else None)

    print("[5] 全局上限低于品类总额时以全局为准")
    with_config(fresh_db(), daily_limit=5, categories={
        "hotel_linen": {"daily_limit": 4}, "window_film": {"daily_limit": 4}, "industrial_boiler": {"daily_limit": 3}})
    picked = drain(30)
    sent = [x for x in picked if isinstance(x, str)]
    check("只发 5 封就停", len(sent) == 5, len(sent))

    print("[6] 发送总开关关闭时一封都不发")
    with_config(fresh_db(), auto_send=False)
    result = mailer.next_message()
    check("返回 auto_disabled", result.get("reason") == "auto_disabled", result)

    print()
    if FAILS:
        print("失败 %d 项：%s" % (len(FAILS), ", ".join(FAILS)))
        raise SystemExit(1)
    print("全部通过")


if __name__ == "__main__":
    main()