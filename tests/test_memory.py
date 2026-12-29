import pytest

from core.chat import Controller
from core.memory import expire, extract, forget, manual, rank, tokens
from database.store import Store


@pytest.fixture
def c(tmp_path):
    store = Store(tmp_path / "test.sqlite")
    yield Controller(store)
    store.db.close()


@pytest.mark.parametrize(
    "text,category",
    list(
        zip(
            [
                "我叫小林",
                "我爱好画画",
                "我喜欢咖啡",
                "我不喜欢咖啡了",
                "我正在学习C++",
                "我今天去学校",
                "我打算学车",
                "请记住周二值日",
            ],
            [
                "基本信息",
                "兴趣爱好",
                "喜欢",
                "不喜欢",
                "学习目标",
                "近期事件",
                "长期计划",
                "明确要求",
            ],
        )
    ),
)
def test_extract(text, category):
    assert extract(text)[0]["category"] == category


@pytest.mark.parametrize(
    "text",
    [
        "请记住密码abc",
        "验证码是六个数",
        "我的身份证号码",
        "记住我的 API_key",
        "我叫13900000000",
        "不要记住我喜欢猫",
        "你知道我喜欢什么吗",
        "我喜欢咖啡吗？",
        "我不喜欢你这样说",
    ],
)
def test_skip(text):
    assert not extract(text)


def test_conflict(c):
    for t in ("我喜欢咖啡", "我喜欢牛奶", "我不喜欢咖啡了"):
        job = c.prepare(1, t)
        c.finish(job, "好的", "离线规则")
    assert [r["status"] for r in c.s.facts()] == ["有效", "有效", "已替代"]
    job = c.prepare(1, "我喜欢咖啡吗？")
    assert [r["content"] for r in job["facts"]] == ["我不喜欢咖啡了"]
    assert "我喜欢咖啡'" not in str(job["messages"])
    assert len(rank(c.s.facts(), "牛奶", 0)) == 1


def test_delete(c):
    job = c.prepare(1, "我喜欢咖啡")
    c.finish(job, "记住了咖啡", "离线规则")
    with c.s.db:
        forget(c.s, 1)
    assert not c.s.facts()
    assert "咖啡" not in str(c.prepare(1, "记得我喜欢什么吗？")["messages"])
    with pytest.raises(ValueError):
        c.prepare(1, "我喜欢咖啡", retry_id=1)


def test_rank(c):
    manual(c.s, "喜欢", "我喜欢猫", 5, 10)
    assert not rank(c.s.facts(), "", 10)
    assert not rank(c.s.facts(), "月亮", 10)
    assert rank(c.s.facts(), "猫", 10)[0]["score"] == 0.8
    assert rank(c.s.facts(), "猫", 2592010)[0]["T"] < 0.38
    assert tokens("PID32 测试") == {"pid32", "测试"}


def test_switch(c):
    c.s.save({"memory": False})
    assert not c.prepare(1, "我喜欢咖啡")["facts"]
    assert not c.s.facts()


def test_forget(c):
    c.prepare(1, "我喜欢牛奶")
    c.prepare(1, "忘记牛奶")
    assert not c.s.facts()


def test_retention(c):
    c.prepare(1, "我今天去学校", now=1)
    c.s.cfg["retention"] = "近期事件保留 30 天"
    expire(c.s, 2592010)
    assert not c.s.facts()
