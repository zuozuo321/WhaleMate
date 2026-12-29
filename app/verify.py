"""仅 --verify 使用一次性数据库。退出码 0 代表验证通过。"""

from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import Qt, QTimer

from app.paths import ROOT
from database.store import Store
from ui.main_window import Window


def verify(app):
    import httpx
    from openai import OpenAI

    # 完全在进程内模拟响应，验证冻结后的 SDK 懒加载依赖。
    payload = {
        "id": "local",
        "model": "mock",
        "created": 0,
        "object": "chat.completion",
        "choices": [
            {"index": 0, "message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}
        ],
    }
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=payload))
    with OpenAI(
        api_key="mock",
        base_url="https://example.invalid/v1",
        http_client=httpx.Client(transport=transport),
    ) as sdk:
        response = sdk.chat.completions.create(
            model="mock", messages=[dict(role="user", content="ok")]
        )
        if response.choices[0].message.content != "ok":
            return 5
    with TemporaryDirectory() as directory:
        s = Store(Path(directory) / "qa.sqlite")
        w = Window(s, "demo")
        w.setAttribute(Qt.WA_DontShowOnScreen)
        w.show()
        for i in (1, 2, 3, 4, 5, 0):
            w.go(i)
            app.processEvents()
        w.music.catalog.render()
        if not w.music.catalog.demo or w.music.catalog.search.isEnabled():
            return 9
        from core import review

        snap = review.snapshot(s)
        if not review.commit(s, snap, review.analyze(snap, seed=7)):
            return 6
        if not s.rows("SELECT id FROM points WHERE kind='假设' AND trust='待确认'"):
            return 7
        w.timeline.advance(60, 100)
        from core.retrieval import retrieve

        check_pack = retrieve(s, w.cid, "还记得当初打滑的是哪侧车轮吗？", s.now(), 2**62, "回忆")
        if "左侧" not in check_pack["archived"]:
            return 8
        w.chat.edit.setPlainText("我喜欢草莓")
        w.send()

        def check():
            ok = (
                not w.job
                and len(s.events(0)) == 21
                and len(s.chats()) == 7
                and s.history(w.cid)[-1]["kind"] == "离线规则"
                and s.facts()[0]["content"] == "我喜欢草莓"
                and len(list((ROOT / "assets/stickers").glob("*"))) == 10
                and OpenAI is not None
            )
            app.exit(0 if ok else 4)

        QTimer.singleShot(2200, check)
        code = app.exec()
        w.close()
        s.db.close()
        return code
