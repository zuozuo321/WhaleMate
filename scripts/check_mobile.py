import json, time, urllib.request, tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from PySide6.QtWidgets import QApplication
from database.store import Store
from ui.main_window import Window

app = QApplication([])
pool = ThreadPoolExecutor(1)


def request(**data):
    def run():
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with op.open("http://127.0.0.1:38621/chat", json.dumps(data).encode(), timeout=8) as reply:
            return json.load(reply)

    future = pool.submit(run)
    while not future.done():
        app.processEvents()
        time.sleep(0.01)
    return future.result()


with tempfile.TemporaryDirectory() as tmp:
    store = Store(Path(tmp) / "test.sqlite")
    w = Window(store, "dev")
    m = w.mobile
    try:
        m.start("127.0.0.1")
        assert "error" in request(token="wrong")
        code = m.code
        token = request(code=code)["token"]
        assert "error" in request(code=code)
        for _ in range(2):
            result = request(token=token, text="我喜欢蓝莓", id="first")
        for _ in range(100):
            result = request(token=token)
            if not result["busy"]:
                break
        assert len(result["messages"]) == 2 and store.turn == 1 and store.live_facts()
        w.select(m.conversation())
        w.chat.edit.setPlainText("还记得我喜欢什么吗？")
        w.send()
        for _ in range(100):
            result = request(token=token)
            if not result["busy"]:
                break
        assert len(result["messages"]) == 4 and "蓝莓" in result["messages"][-1]["content"]
        # 第二个会话可检索同一份记忆，不能按另一个会话的消息编号下载。
        cid = store.create("第二个会话")
        mid = result["messages"][-1]["id"]
        assert "error" in request(token=token, cid=cid, download=mid)
        assert len(request(token=token, cid=cid)["chats"]) >= 2
        request(token=token, cid=cid, id="cross", text="还记得我喜欢什么吗？")
        for _ in range(100):
            other = request(token=token, cid=cid)
            if not other["busy"]:
                break
        assert "蓝莓" in other["messages"][-1]["content"]
        m.shutdown()
        m.start("127.0.0.1")
        assert request(token=token)["cid"] == cid
        assert len(request(token=token, cid=result["cid"])["messages"]) == 4
        m.pair()
        new = request(code=m.code)["token"]
        assert "error" in request(token=token)
        m.revoke()
        assert m.server is None
        print("pair, reject, sync both ways, dedup, memory, reconnect, revoke OK")
    finally:
        w.close()
        store.db.close()
        pool.shutdown()
