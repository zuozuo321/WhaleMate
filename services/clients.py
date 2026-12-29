"""两个客户端都产出文本片段。仅在在线模式延迟加载 SDK。"""

import random
from threading import Event

from services.credentials import valid


class ServiceError(Exception):
    """仅允许预定义的提示显示在界面。"""


def online(cfg: dict, messages: list, key: str, stop: Event):
    if not valid(cfg["url"]) or not key:
        raise ServiceError("请检查 API 地址，并在设置中填写密钥。")
    import httpx
    from openai import (
        APIConnectionError,
        APIStatusError,
        APITimeoutError,
        AuthenticationError,
        OpenAI,
    )

    client = httpx.Client(follow_redirects=False, timeout=cfg["timeout"])
    try:
        with OpenAI(
            api_key=key,
            base_url=cfg["url"],
            timeout=cfg["timeout"],
            max_retries=1,
            http_client=client,
        ) as api:
            if stop.is_set():
                return
            extra = {}
            if (
                cfg["url"].rstrip("/")
                in ("https://api.deepseek.com", "https://api.deepseek.com/v1")
                and cfg["model"] == "deepseek-flash"
            ):
                extra["extra_body"] = {"thinking": {"type": "disabled"}}
            result = api.chat.completions.create(
                **extra,
                model=cfg["model"],
                temperature=cfg["temperature"],
                max_tokens=cfg["tokens"],
                stream=cfg["stream"],
                messages=messages,
            )
            if cfg["stream"]:
                for chunk in result:
                    if stop.is_set():
                        return
                    if chunk.choices and chunk.choices[0].delta.content:
                        yield chunk.choices[0].delta.content
            else:
                yield result.choices[0].message.content or ""
    except AuthenticationError:
        raise ServiceError("认证失败，请检查密钥和服务地址。") from None
    except APITimeoutError:
        raise ServiceError("请求超时，请稍后重试。") from None
    except APIConnectionError:
        raise ServiceError("无法连接服务，请检查网络和 API 地址。") from None
    except APIStatusError as e:
        raise ServiceError(f"服务返回 HTTP {e.status_code}，请检查模型名及额度。") from None
    finally:
        client.close()


def rule_reply(job: dict) -> str:
    text = job["text"]
    a = job["analysis"]
    hits = job["facts"]
    state = job["state"]["current_mood"]
    if job.get("notice"):
        return job["notice"]
    import re

    from core import retrieval as r

    pack = job.get("pack", {})
    from core.sound import song_question
    if song_question(text):
        if job.get("song"):
            return "本次聊天里，" + job["song"]
        return "这次聊天里还没有我的翻唱播放记录。"
    if job.get("mode") == "回忆":
        if pack.get("trace"):
            return "根据之前的描述，" + pack["trace"]
        if not hits:
            return "现有记录不足以确认这件事。还记得大概时间或对象吗？"
        if r.ASK_SIDE.search(text):
            side = r.DIRECTION.search(hits[0]["content"])
            if side:
                detail = hits[0]["content"]
                wheel = re.search(r"(?:左侧|右侧|左边|右边)(?:的)?(车轮|轮子|轮胎)", detail)
                if wheel and re.search(r"(?:一直|又|总是)?打滑", detail) and not re.search("不打滑|没打滑", detail):
                    return f"{side[0]}的{wheel[1]}呀。你说那边老是打滑。"
                return "记录中提到的是" + side[0] + "。"
        return (
            "我能查到的描述是，"
            + "；".join(h["content"].replace("我", "你", 1) for h in hits[:3])
            + "。"
        )
    if hits and r.ASK_SIDE.search(text):
        side = r.DIRECTION.search(hits[0]["content"])
        if side:
            return "按目前的记录，是" + side[0] + "。"
    if job.get("saved"):
        return "记下了，" + job["saved"].replace("我", "你", 1) + "。可以在记忆中心核对。"
    if re.search("整理.{0,5}数据", text):
        return "把每次只改了哪个参数也记上吧，这样回头能一眼看出区别。"
    if "实验报告" in text:
        return "把实验现象、做过的改动和验证结果分开写，前后对照会很清楚。"
    if "定积分" in text and a["question"]:
        if any(re.search("先举例|先给例子", h["content"]) for h in hits):
            return "先举个例子，从 0 到 2 对 x 积分。原函数是 x²/2，代入上限得 2，代入下限得 0，差为 2。"
        return "先求原函数 F(x)，再用上限的函数值减去下限的函数值，也就是 F(b) − F(a)。比如从 0 到 2 对 x 积分，结果是 2。"
    if hits and hits[0]["kind"] in ("经历", "原话", "概括"):
        prior = hits[0]["content"]
        things = r.entities(prior)
        obj = things[0] if things else hits[0]["topic"]
        side = r.DIRECTION.search(prior)
        if r.REPEAT.search(text) and r.phase(text) == "遇阻":
            candidate = next(
                (h["content"] for h in hits if r.DIRECTION.search(h["content"])), prior
            )
            direction = r.DIRECTION.search(candidate)
            return (
                "上次提到了"
                + ((direction[0] + "的") if direction else "")
                + obj
                + "。这次也是那里，还是有别的现象？"
            )
        if r.phase(text) == "进展":
            if "打滑" in prior and "跑直线" in text:
                return "跑直啦！这下值得拍两下鱼鳍。是哪一步起了作用？"
            return "上次提到的" + obj + "终于有进展了！这次是哪一步起了作用？"
    if job["state"].get("attention", 0) > 0.25 and hits and r.phase(text) == "遇阻":
        return "这件事还挺费心的。现在最想先理清哪一步？"
    if a["intent"] == "回忆" or (hits and a["question"]):
        if hits:
            return (
                "小本上写着，"
                + "；".join(r["content"].replace("我", "你", 1) for r in hits[:3])
                + "。"
            )
        return "小本里没查到这件事，我就不乱猜啦。"
    examples = re.findall(r"^问：([^\n]+)\n答：([^\n]+)", job["cfg"]["example"], re.M)
    if state != "CARING":
        for question, answer in examples:
            if text.strip("。？！?! ") == question.strip("。？！?! ") or (
                "游泳" in text and "游泳" in question
            ):
                return answer
    if "蓝色大肥鱼" in job["cfg"]["name"]:
        if any(word in text for word in ("长什么样", "你的样子", "发张自拍")):
            return "设定里我有蓝紫到浅蓝的波浪长发、蓝瞳和一根呆毛。蓝白裙配鲸鱼围裙，身后还有一条鲸尾呀。"
        if text.strip("。？！?! ") in ("大肥鱼", "小鲸鱼", "鲸鱼娘"):
            return "嗯？你叫我？"
    if "游泳" in text:
        return "理论课满分，实践课得等程序员给我装个泳池。"
    if "晚安" in text or "再见" in text:
        return "好呀，今天就聊到这儿。"
    if "你好" in text or "你是谁" in text:
        return "你好呀，我是" + job["cfg"]["name"] + "，也可以叫我小鲸鱼呀。"
    if state == "CAUTIOUS":
        return "收到，我换个说法。刚才那样讲让你不舒服了。"
    if state == "CARING":
        if "打滑" in text and any(w in text for w in ("轮", "车")):
            return "反复调试确实磨人。是刚起步就打滑，还是转弯的时候？"
        if "pid" in text.lower():
            return "同一个参数来回改，确实磨人。先看一个现象吧，曲线是一直振荡，还是反应太慢？"
        return random.choice(
            [
                "听起来今天挺难熬的。你想先讲讲哪一段？",
                "这事确实挺消耗精力。可以先歇一歇，再挑最小的一件事处理。",
            ]
        )
    if job.get("saved"):
        return "记下了，" + job["saved"].replace("我", "你", 1) + "。可以在记忆中心核对。"
    if "稳了" in text or "调通" in text:
        return "漂亮！把调整前后的曲线放在一起，正好能写进实验报告。"
    if state in ("EXCITED", "HAPPY"):
        return random.choice(
            [
                "这下值得拍两下鱼鳍！哪一刻最有成就感？",
                "好消息收到了！这件事里最让你开心的是哪部分？",
            ]
        )
    if a["question"]:
        return "这个问题超出了离线小本的范围。先拆成已知条件和想弄清的部分，可能会更容易。"
    if state == "CONFUSED":
        return "是哪一步卡住了？可以拿一个最小的例子试试。"
    if state == "TIRED":
        return "先让脑袋喘口气吧。剩下的事可以拆小一点。"
    previous = job.get("previous", "")
    if previous and any(x in text for x in ("刚才", "上句", "继续", "然后")):
        return "上一句你说「" + previous[:36] + "」。接着发生了什么？"
    return random.choice(
        [
            "你提到「" + text[:22] + "」，这件事里你最在意什么？",
            "我听着呢。能讲讲其中一个小细节吗？",
            "如果给今天取个标题，你会选哪几个字？",
        ]
    )


def offline(job, stop):
    reply = rule_reply(job)
    step = 2 if job["cfg"]["stream"] else len(reply)
    for start in range(0, len(reply), step):
        if stop.wait(0.04):
            return
        yield reply[start : start + step]
