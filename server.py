"""LingSheng: local, half-duplex delivery-call prototype. Python 3.10+."""
import argparse
from contextlib import closing
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
from urllib.error import URLError
from urllib.request import Request, urlopen


WEB = Path(__file__).with_name("web")
REPLIES = {
    "locker": "可以，请放三号门柜内。",
    "keep": "请仍放柜内，柜满请稍后联系。",
    "once": "仅这一次，可以放在三号门门口。",
    "west": "仅这一次，可以放在西门。",
    "timeout": "机主暂未确认，请稍后联系。",
    "clarify": "请再说明一下您想放在哪里。",
    "stop": "这件事请联系机主本人确认。",
}
AUTO = {"放三号门柜可以吗", "放三号门柜行吗", "可以放三号门柜吗"}
CHANGE = {"柜满了改放门口行吗", "柜满了改放门口可以吗", "三号门柜满了改放三号门门口行吗",
          "三号门柜满了改放门口行吗", "柜满了改放门口"}
WEST = {"算了改放西门行吗", "算了我去西门", "门口不方便改放西门可以吗",
        "改放西门可以吗", "改放西门", "从门口改到西门", "柜满了改放西门行吗"}


class Problem(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def normalize(text):
    return re.sub(r"[，。！？、,.!?\s]", "", text).replace("3号门", "三号门")


def route_text(text):
    normalized = normalize(text)
    if normalized in AUTO:
        return "locker", "机主预设：仅允许投三号门柜"
    if normalized in CHANGE or normalized in WEST:
        return None, "地点变更，等待本人选择"
    if any(word in normalized for word in ("付款", "验证码", "收费", "转账")):
        return "stop", "超出配送授权"
    return "clarify", "意思不明确，请求复述"


class Store:
    def __init__(self, path, clock=time.time):
        self.path, self.clock = path, clock
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS calls
                (id TEXT PRIMARY KEY, owner TEXT, caller TEXT, state TEXT NOT NULL)""")

    def create(self):
        room, owner, caller = (secrets.token_urlsafe(n) for n in (12, 24, 24))
        state = {"ended": False, "turns": [], "created": self.clock()}
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO calls VALUES (?,?,?,?)", (room, digest(owner),
                       digest(caller), json.dumps(state)))
        return {"room": room, "owner": owner, "caller": caller}

    def act(self, room, token, action, data):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT owner,caller,state FROM calls WHERE id=?", (room,)).fetchone()
            key = digest(token)
            if not row or key not in row[:2]:
                raise Problem(403, "通话链接无效")
            role = "owner" if key == row[0] else "caller"
            state = json.loads(row[2])
            now = self.clock()
            turns = state["turns"]
            last = turns[-1] if turns else None
            if last and last["status"] == "pending" and now >= last["deadline"]:
                last.update(code="timeout", basis="等待超时，机主未同意", status="ready")
            if action == "state":
                pass
            elif action == "end":
                state["ended"] = True
                if last and last["status"] in ("pending", "ready", "playing"):
                    last["status"] = {"pending":"unconfirmed", "ready":"not_played",
                                      "playing":"unknown"}[last["status"]]
            elif state["ended"]:
                raise Problem(409, "通话已结束")
            elif action == "say" and role == "caller":
                text, nonce = data.get("text"), data.get("nonce")
                if not isinstance(text, str) or not 0 < len(text.strip()) <= 300:
                    raise Problem(400, "请输入 1 至 300 字")
                if not isinstance(nonce,str) or not re.fullmatch(r"[\w-]{1,80}",nonce):
                    raise Problem(400,"无效的发言编号")
                if any(t["nonce"] == nonce for t in turns):
                    pass
                elif len(turns) >= 50:
                    raise Problem(409, "本次通话已满，请结束并重新创建")
                else:
                    replaces = data.get("replaces")
                    if replaces is not None:
                        if (not last or last["id"] != replaces or
                                last["status"] not in ("pending","ready")):
                            raise Problem(409, "请求已变化，请核对最新一轮后再发送")
                        last.update(status="superseded", replaced_by=len(turns)+1)
                    elif last and last["status"] in ("ready","playing","pending"):
                        raise Problem(409, "请先处理当前一轮")
                    code, basis = route_text(text.strip())
                    turns.append(dict(id=len(turns)+1, nonce=nonce, text=text.strip(), code=code,
                                      basis=basis, status="ready" if code else "pending",
                                      place="西门" if normalize(text) in WEST else "三号门门口" if not code else None,
                                      replaces=replaces,
                                      deadline=now+30, at=now))
            elif action in ("choose","claim","played","failed"):
                if not last or data.get("id") != last["id"]:
                    raise Problem(409, "这张旧卡已失效，请核对最新请求")
                if action == "choose" and role == "owner" and last["status"] == "pending":
                    code = data.get("choice")
                    if code not in ("keep","once"):
                        raise Problem(400,"无效选择")
                    if code == "once" and last.get("place") == "西门":
                        code = "west"
                    last.update(code=code, basis="本人选择：" + ("仍放柜内" if code=="keep" else "仅此次同意"),
                                status="ready")
                elif role=="caller" and action=="claim" and last["status"]=="ready":
                    last["status"]="playing"
                elif role=="caller" and action in ("played","failed") and last["status"]=="playing":
                    last["status"]="played" if action=="played" else "unknown"
                else:
                    raise Problem(409, "当前角色或状态无法执行此操作")
            else:
                raise Problem(403, "操作不可用")
            encoded = json.dumps(state, ensure_ascii=False)
            if encoded != row[2]:
                db.execute("UPDATE calls SET state=? WHERE id=?", (encoded, room))
            return dict(state, role=role, turns=[dict(t, reply=REPLIES.get(t["code"],"")) for t in turns])


def sis_enabled():
    return all(os.environ.get(k) for k in ("SIS_REGION","SIS_PROJECT_ID","SIS_TOKEN"))


def recognize(audio):
    if not sis_enabled():
        raise Problem(503, "尚未配置云端识别，请键入来电原话")
    if not isinstance(audio,str) or not 0 < len(audio) < 1_500_000:
        raise Problem(400,"录音为空或过长")
    region, project = os.environ["SIS_REGION"], os.environ["SIS_PROJECT_ID"]
    if not re.fullmatch(r"[a-z0-9-]+",region) or not re.fullmatch(r"[a-zA-Z0-9]+",project):
        raise Problem(503,"请检查 SIS 区域和项目配置")
    payload = {"config":{"audio_format":"auto","property":"chinese_16k_general","add_punc":"yes"},
               "data":audio}
    req = Request(f"https://sis-ext.{region}.myhuaweicloud.com/v1/{project}/asr/short-audio",
                  data=json.dumps(payload).encode(), headers={"Content-Type":"application/json",
                  "X-Auth-Token":os.environ["SIS_TOKEN"]})
    try:
        with urlopen(req, timeout=15) as resp:
            result=json.load(resp)["result"]["text"]
        if not isinstance(result,str) or not result.strip():
            raise ValueError()
        return result
    except (OSError, URLError, ValueError, KeyError, TypeError):
        raise Problem(502,"识别未成功，请重录或键入原话")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, code, body, mime="application/json; charset=utf-8"):
        if not isinstance(body, bytes):
            body=json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        files={"/":("index.html","text/html; charset=utf-8"),"/app.js":("app.js","text/javascript"),
               "/style.css":("style.css","text/css")}
        files.update({f"/audio/{k}.wav":(f"audio/{k}.wav","audio/wav") for k in REPLIES})
        if self.path not in files:
            return self.send(404, {"error":"页面不存在"})
        name,mime=files[self.path]
        self.send(200,(WEB/name).read_bytes(),mime)

    def do_POST(self):
        try:
            if self.headers.get_content_type() != "application/json":
                raise Problem(415,"需要 JSON 请求")
            length=int(self.headers.get("Content-Length","0"))
            if not 0 < length <= 1_600_000:
                raise Problem(413,"请求大小不合适")
            payload=json.loads(self.rfile.read(length))
            if not isinstance(payload,dict):
                raise Problem(400,"需要 JSON 对象")
            if self.path=="/api/new":
                return self.send(201,self.server.store.create())
            match=re.fullmatch(r"/api/([\w-]+)/([a-z]+)",self.path)
            if not match:
                raise Problem(404,"接口不存在")
            room,action=match.groups()
            token=self.headers.get("Authorization","").removeprefix("Bearer ")
            if action=="recognize":
                state=self.server.store.act(room,token,"state",{})
                if state["ended"] or state["role"]!="caller":
                    raise Problem(403,"无法录音")
                return self.send(200,{"text":recognize(payload.get("audio"))})
            state=self.server.store.act(room,token,action,payload)
            self.send(200,dict(state, speech=sis_enabled()))
        except Problem as exc:
            self.send(exc.status, {"error":exc.message})
        except (ValueError, UnicodeError):
            self.send(400,{"error":"请求内容无效"})


def make_server(host,port,db):
    store = Store(db)
    httpd = ThreadingHTTPServer((host,port), Handler)
    httpd.store = store
    return httpd


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--host",default="127.0.0.1")
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--db",default=str(Path(__file__).with_name("calls.sqlite3")))
    args=parser.parse_args()
    with make_server(args.host,args.port,args.db) as server:
        print(f"聆声已启动：http://{args.host}:{server.server_port}",flush=True)
        server.serve_forever()
