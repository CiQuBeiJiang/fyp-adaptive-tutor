"""给提示打分的网页（只在本机运行）。每点一下就自动保存，可以随时关掉，下次接着打。

  python3 compare_llm/rate.py          然后浏览器会打开 http://127.0.0.1:8010
  python3 compare_llm/rate.py --fake   看假数据的样子

打分时看不到提示来自哪一组。全部打完之前请不要打开 out/key.json。结果存在 out/ratings.json。
"""
import argparse
import http.server
import json
import os
import sys
import threading
import webbrowser

import common

PORT = 8010
QUESTIONS = {
    "location": ["yes", "partly", "no"],
    "reveals": ["yes", "no"],
    "guidance": ["yes", "partly", "no"],
    "actionable": ["yes", "partly", "no"],
}


def make_handler(folder):
    ratings_path = os.path.join(folder, "ratings.json")
    ids = {h["id"] for h in common.load_json(os.path.join(folder, "hints.json"))}
    lock = threading.Lock()

    def ratings():
        return common.load_json(ratings_path) if os.path.exists(ratings_path) else {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def send(self, body, kind="application/json", status=200):
            self.send_response(status)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/":
                with open(os.path.join(common.HERE, "rate.html"), "rb") as f:
                    self.send(f.read(), "text/html")
            elif self.path == "/data":
                data = {"items": common.load_json(os.path.join(folder, "hints.json")), "ratings": ratings()}
                self.send(json.dumps(data, ensure_ascii=False).encode("utf-8"))
            else:
                self.send(b"{}", status=404)

        def do_POST(self):
            try:
                r = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                ok = (r["id"] in ids and r["side"] in (0, 1) and r["value"] in QUESTIONS[r["question"]])
            except (ValueError, KeyError, TypeError):
                ok = False
            if not ok:
                return self.send(b"{}", status=400)
            with lock:
                data = ratings()
                sides = data.setdefault(r["id"], [{}, {}])
                sides[r["side"]][r["question"]] = r["value"]
                common.save_json(ratings_path, data)
            self.send(b"{}")

        def log_message(self, *args):
            pass

    return Handler


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fake", action="store_true")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    folder = common.out_dir(args.fake)
    if not os.path.exists(os.path.join(folder, "hints.json")):
        print("还没有要打分的提示，请先运行 python3 compare_llm/run.py")
        return 1
    server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), make_handler(folder))
    url = "http://127.0.0.1:%d" % PORT
    print("打分页面：%s\n打完后按 Ctrl+C 关掉，再运行 python3 compare_llm/analyse.py" % url)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
