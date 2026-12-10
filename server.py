#!/usr/bin/env python3
import hmac, json, os, re, shutil, subprocess, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parent
TOKEN=os.environ.get("YT_ACCESS_KEY","")
if not re.fullmatch(r"[A-Za-z0-9_-]{24,128}",TOKEN):
    raise RuntimeError("Set YT_ACCESS_KEY.")
MAX_BYTES=150*1024*1024
SLOTS=threading.BoundedSemaphore(1)

def download_video(vid,quality,folder):
    cmd=[sys.executable,"-m","yt_dlp","--ignore-config","--no-playlist","--no-progress",
         "--socket-timeout","20","--retries","1","--fragment-retries","1",
         "--match-filter","!is_live & !is_upcoming","--max-filesize","120M",
         "-f","bv[ext=mp4][vcodec^=avc1]+ba[ext=m4a]/b[ext=mp4][vcodec^=avc1]/bv[ext=mp4][vcodec^=avc1]",
         "-S",f"res:{quality}","--merge-output-format","mp4","--remux-video","mp4",
         "-o",str(folder/"video.%(ext)s"),"--",f"https://www.youtube.com/watch?v={vid}"]
    try:
        result=subprocess.run(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,text=True,
                              encoding="utf-8",errors="replace",timeout=180)
    except subprocess.TimeoutExpired:
        raise RuntimeError("영상 처리 시간 제한을 넘겼습니다. 짧은 영상이나 낮은 화질로 시도하세요.")
    path=folder/"video.mp4"
    if result.returncode or not path.is_file():
        print("yt-dlp:",(result.stderr or "")[-1800:],file=sys.stderr,flush=True)
        raise RuntimeError("유튜브 영상을 가져오지 못했습니다. 공개 영상도 유튜브 서버의 접근 제한으로 실패할 수 있습니다.")
    if not 0<path.stat().st_size<=MAX_BYTES:
        raise RuntimeError("영상 용량 제한을 넘겼습니다. 낮은 화질로 시도하세요.")
    return path

class Handler(BaseHTTPRequestHandler):
    def json_reply(self,code,obj):
        body=json.dumps(obj,ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        route=urlsplit(self.path).path
        if route=="/health":
            self.json_reply(200,{"ok":True}); return
        if route not in ("/","/frame-extractor.html"):
            self.json_reply(404,{"error":"페이지 없음"}); return
        body=(ROOT/"frame-extractor.html").read_bytes()
        self.send_response(200)
        self.send_header("Content-Type","text/html; charset=utf-8")
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.send_header("Referrer-Policy","no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if urlsplit(self.path).path!="/api/youtube/video":
            self.json_reply(404,{"error":"지원하지 않는 요청"}); return
        if not hmac.compare_digest(self.headers.get("X-YT-Key","").encode(),TOKEN.encode()):
            self.json_reply(403,{"error":"접속 키가 올바르지 않습니다."}); return
        try:
            size=int(self.headers.get("Content-Length","0"))
            if not 0<size<=2048: raise ValueError()
            data=json.loads(self.rfile.read(size))
            vid,quality=data["id"],data["quality"]
            if not isinstance(vid,str) or not re.fullmatch(r"[A-Za-z0-9_-]{11}",vid) or type(quality) is not int or quality not in (360,720,1080):
                raise ValueError()
        except (ValueError,KeyError,TypeError,UnicodeError):
            self.json_reply(400,{"error":"잘못된 유튜브 주소 또는 화질입니다."}); return
        if not SLOTS.acquire(blocking=False):
            self.json_reply(429,{"error":"다른 영상 처리 중입니다."}); return
        try:
            with tempfile.TemporaryDirectory(prefix="frame-youtube-") as tmp:
                try:
                    path=download_video(vid,quality,Path(tmp))
                except RuntimeError as e:
                    self.json_reply(502,{"error":str(e)}); return
                except Exception as e:
                    print(repr(e),file=sys.stderr,flush=True)
                    self.json_reply(500,{"error":"영상 처리 서버 오류"}); return
                self.send_response(200)
                self.send_header("Content-Type","video/mp4")
                self.send_header("Content-Length",str(path.stat().st_size))
                self.send_header("Cache-Control","no-store")
                self.end_headers()
                with path.open("rb") as f:
                    shutil.copyfileobj(f,self.wfile,256*1024)
        except (BrokenPipeError,ConnectionResetError):
            pass
        finally:
            SLOTS.release()

if __name__=="__main__":
    with ThreadingHTTPServer(("0.0.0.0",int(os.environ.get("PORT","10000"))),Handler) as server:
        print("Server ready",flush=True)
        server.serve_forever()
