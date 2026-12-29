"""只在课堂演示空间使用的虚构对话。和普通消息走同一条计算路径。"""

from app.paths import config
from core.chat import Controller

SAMPLES = [
    ("认识小林", ["我叫小林", "我喜欢咖啡", "我喜欢牛奶", "我爱好摄影"]),
    ("给新学期的计划", ["我正在学习 Python", "我打算做一个记账本", "我的目标是参加校赛"]),
    ("饮品小记", ["我不喜欢咖啡了", "我喜欢什么？"]),
    ("图书馆的下午", ["我今天看了一本海洋图鉴", "蓝鲸为什么要换气？", "我很开心"]),
    ("准备实验课", ["我有点焦虑", "我一点也不焦虑", "我看不懂这段曲线"]),
    ("社团小车实验", ["小车的左侧车轮一直打滑，我很沮丧", "我想先整理数据", "明天会下雨吗？"]),
    ("今天的调试小记", ["小车的车轮终于能正常转动了！", "我想把调试过程写进实验报告"]),
]


def seed(s, force=False):
    if not force and s.rows("SELECT 1 FROM settings WHERE name='demo_seed'"):
        return
    from services.clients import rule_reply

    s.mode = "demo"
    s.delete()
    with s.db:
        from core.points import clear

        clear(s)
        s.run("DELETE FROM review_slots")
        s.run("UPDATE space SET turn=0,shift=0,high=0,revision=revision+1")
        s.run("DELETE FROM memories")
        s.run("DELETE FROM settings")
    s.save(config("default") | config("persona"))
    c = Controller(s)
    now = s.now()
    for d, (title, series) in enumerate(SAMPLES):
        cid = s.create(title) if d else s.chats()[0]["id"]
        s.rename(cid, title)
        for j, text in enumerate(series):
            at = now - (6 - d) * 86400 - 150 + j * 40
            job = c.prepare(cid, text, at)
            job["cfg"]["frequency"] = 100 if j == 1 and d == 6 else 0
            c.finish(job, rule_reply(job), "离线规则", at + 2)
    with s.db:
        s.run("INSERT INTO settings VALUES('demo_seed','1'),('migrated_v2','1')")
