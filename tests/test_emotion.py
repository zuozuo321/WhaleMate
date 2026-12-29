import pytest

from core.emotion import BASE, analyze, recover, step

CASES = {
    "困扰": [
        "我不高兴",
        "今天调 PID 调得烦死了",
        "我很难过",
        "我有点累",
        "考试没通过",
        "作业让我焦虑",
        "我不开心",
        "太伤心了",
        "特别紧张",
        "今天并不顺利",
        "虽然开心，但我也很担心",
        "我讨厌堵车",
        "我的程序失败了",
        "没成功",
    ],
    "中性": [
        "我一点也不焦虑",
        "我没有难过",
        "我不喜欢咖啡了",
        "今天星期三",
        "你好",
        "我并非生气",
        "你喜欢游泳吗？",
        "我没生气",
        "我不是很累",
        "我不讨厌数学",
        "我不紧张",
        "我喜欢什么？",
        "我一点也不烦",
        "",
    ],
    "积极": [
        "我今天很开心",
        "我不是不高兴",
        "终于调通了！",
        "超级兴奋！！",
        "不难过了，反而很高兴",
        "我喜欢咖啡",
        "没有不开心",
        "我非常满意",
        "好耶",
        "我不累，今天很顺利",
    ],
    "不满": ["我不喜欢你这样说", "我讨厌你这样", "你的回答让我不满意", "你说错了", "别这样"],
    "疑惑": ["我不明白", "我看不懂", "好奇", "有些困惑"],
}


@pytest.mark.parametrize("text,expected", [(t, k) for k, values in CASES.items() for t in values])
def test_feeling(text, expected):
    assert analyze(text)["feeling"] == expected


def test_strength():
    assert analyze("非常开心！")["power"] > analyze("有点开心")["power"]
    assert analyze("为什么")["question"]


def test_time():
    s = {}
    for i in range(200):
        s = step(s, "非常开心！！", i)["after"]
    assert all(0 <= s[k] <= 100 for k in BASE)
    later = recover(s, 2000000)
    assert later["mood_value"] == 60 and later["familiarity"] == s["familiarity"]
    assert step(s, "我难过", 201)["after"]["current_mood"] == "CARING"
