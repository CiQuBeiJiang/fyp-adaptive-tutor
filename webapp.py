"""网页界面：在本机开一个小网站，用浏览器做题。

  python3 webapp.py              然后打开 http://localhost:8000
  python3 webapp.py --port 8080

只用 Python 自带的库，直接调用 tutor.py 里的流程（判题 -> BKT -> 提示 -> 防泄露 -> 选下一题），
学生记录和命令行版一样存在 students/<名字>.json。只监听本机（127.0.0.1），别的电脑连不上。
"""
import argparse
import json
import os
import re
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import grader
import store
import tutor

HERE = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(HERE, "web")
NAME_OK = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


def starter_code(spec):
    """从标准答案的 def 行生成起始代码，比如 def sum_to(n):\\n    pass"""
    path = os.path.join(spec["_folder"], "solution.py")
    sig = "def %s():" % spec["function"]
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.startswith("def %s(" % spec["function"]):
                    sig = line.rstrip()
                    break
    return sig + "\n    # write your code here\n    pass\n"


def exercise_info(name):
    if name is None:
        return None
    spec = grader.load_exercise(name)
    return {"id": name, "title": spec.get("title_en") or spec.get("title", name), "description": spec["description"],
            "function": spec["function"], "kcs": spec["kcs"], "starter": starter_code(spec),
            "examples": [{"args": t["args"], "expected": t["expected"]} for t in spec["tests"][:2]]}


def exercise_list():
    specs = [grader.load_exercise(n) for n in grader.list_exercises()]
    specs.sort(key=lambda sp: (sp.get("order", 999), sp["id"]))
    return [{"id": sp["id"], "title": sp.get("title_en") or sp.get("title", sp["id"]), "kcs": sp["kcs"]}
            for sp in specs]


def state(student_id):
    s = tutor.load_student(student_id)
    current = tutor.next_exercise(s)
    store.save(s)
    return {
        "student": student_id,
        "mastery": s["mastery"],
        "kc_names": grader.KC_NAMES,
        "threshold": tutor.CFG["mastery_threshold"],
        "passed": s["passed"],
        "attempts": s["attempts"],
        "current": exercise_info(current),
        "exercises": exercise_list(),
    }


def submit(student_id, exercise_id, code):
    if exercise_id not in grader.list_exercises():
        raise ValueError("unknown exercise")
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as f:
        f.write(code)
        path = f.name
    try:
        record = tutor.submit(student_id, exercise_id, path)
    finally:
        os.remove(path)
    return record


def choose(student_id, exercise_id):
    """学生自己选题（不按推荐）。"""
    if exercise_id not in grader.list_exercises():
        raise ValueError("unknown exercise")
    s = tutor.load_student(student_id)
    s["current"] = exercise_id
    store.save(s)


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _student(self, value):
        if not value or not NAME_OK.match(value):
            raise ValueError("name may only use letters, digits, _ and -")
        return value

    def do_GET(self):
        url = urlparse(self.path)
        try:
            if url.path in ("/", "/index.html"):
                with open(os.path.join(WEB_DIR, "index.html"), "rb") as f:
                    return self._send(200, f.read(), "text/html; charset=utf-8")
            if url.path == "/api/state":
                q = parse_qs(url.query)
                return self._send(200, state(self._student(q.get("student", [""])[0])))
            return self._send(404, {"error": "not found"})
        except ValueError as e:
            return self._send(400, {"error": str(e)})

    def do_POST(self):
        url = urlparse(self.path)
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length) or b"{}")
            sid = self._student(body.get("student"))
            if url.path == "/api/submit":
                record = submit(sid, body["exercise"], body.get("code", ""))
                return self._send(200, {"record": record, "state": state(sid)})
            if url.path == "/api/choose":
                choose(sid, body["exercise"])
                return self._send(200, {"state": state(sid)})
            if url.path == "/api/reset":
                store.reset(sid)
                return self._send(200, {"state": state(sid)})
            return self._send(404, {"error": "not found"})
        except (ValueError, KeyError) as e:
            return self._send(400, {"error": str(e)})

    def log_message(self, fmt, *args):  # 安静一点
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print("Tutor running at http://localhost:%d  (Ctrl+C to stop)" % args.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
