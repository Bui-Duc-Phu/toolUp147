# -*- coding: utf-8 -*-
"""
Alonhadat Auto Up – Selenium + Tkinter

Chức năng:
  [Lấy link bài đăng]  chạy riêng: mở Chrome riêng của tool -> lấy toàn bộ tin đã duyệt -> lưu lại (posts.json + CSV)
  [Start Up tin]       dùng danh sách đã lưu: mỗi lượt Up ngẫu nhiên 1 tin chưa up -> nghỉ ngẫu nhiên
                       -> hết phiên (15-20 phút) ĐÓNG HẲN Chrome, nghỉ, mở lại, đăng nhập lại, up tiếp tin chưa up
                       -> chỉ chạy trong khung giờ cài đặt
  [Mở trình duyệt]     mở Chrome riêng của tool để tự đăng nhập / kiểm tra (khi đang chạy: hiện cửa sổ Chrome)
  [Ẩn trình duyệt]     giấu cửa sổ Chrome đang chạy
Chrome của tool dùng profile riêng (thư mục chrome-profile), không đụng tới Chrome người dùng.
"""
import base64
import csv
import json
import os
import queue
import random
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
from datetime import datetime, timedelta
from tkinter import filedialog, messagebox, ttk

from selenium import webdriver
from selenium.common.exceptions import (NoAlertPresentException, UnexpectedAlertPresentException,
                                        WebDriverException)
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

APP_NAME = "Alonhadat Auto Up"
APP_VERSION = "1.5.0"

# ------------------------------------------------------------------ đường dẫn
FROZEN = getattr(sys, "frozen", False)  # True khi chạy bản .exe đã cài đặt


def _data_dir():
    """Nơi lưu dữ liệu. Bản cài đặt: %LOCALAPPDATA%\\AlonhadatAutoUp (Program Files không ghi được).
    Bản chạy từ mã nguồn: cùng thư mục với file .pyw. Đổi được bằng biến môi trường AAU_DATA_DIR."""
    d = os.environ.get("AAU_DATA_DIR")
    if not d:
        d = (os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "AlonhadatAutoUp") if FROZEN
             else os.path.dirname(os.path.abspath(__file__)))
    os.makedirs(d, exist_ok=True)
    return d


APP_DIR = _data_dir()
CONFIG_FILE = os.path.join(APP_DIR, "config.json")
STATE_FILE = os.path.join(APP_DIR, "state.json")
POSTS_FILE = os.path.join(APP_DIR, "posts.json")
LINKS_FILE = os.path.join(APP_DIR, "danh-sach-tin.csv")
LOG_FILE = os.path.join(APP_DIR, "log.txt")
CAPTCHA_DIR = os.path.join(APP_DIR, "captcha")  # ảnh các captcha đã gặp
PROFILE_DIR = os.path.join(APP_DIR, "chrome-profile")  # Chrome riêng của tool

DEFAULT_MUSIC = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "nhac-captcha.wav")

SITE = "https://alonhadat.com.vn"
MANAGE_URL = SITE + "/quan-ly-ca-nhan.html"
# Mã lệnh lấy từ /publish/js/management.js và common.js của trang
URL_LIST = SITE + "/publish/handler/Handler.ashx?command=1&status=1"  # tin đã duyệt
URL_RENEW_CAPTCHA = SITE + "/publish/handler/Handler.ashx?command=22"
URL_RENEW = SITE + "/publish/handler/Handler.ashx?command=2&id={id}"
URL_LOGIN = SITE + "/handler/Handler.ashx?command=6"
URL_LOGOUT = SITE + "/handler/Handler.ashx?command=7"

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
HIDDEN_POS = (-32000, -32000)

# ------------------------------------------------------------------ cấu hình
DEFAULT_CONFIG = {
    "phone": "",
    "password": "",
    "start_time": "07:00",
    "end_time": "22:00",
    "min_delay_sec": 120,
    "max_delay_sec": 300,
    "session_min_min": 15,
    "session_max_min": 20,
    "relogin_pause_min_sec": 20,
    "relogin_pause_max_sec": 60,
    "max_ups_per_day": 0,  # 0 = không giới hạn
    "captcha_wait_min": 30,  # chờ người dùng nhập captcha tối đa bao lâu
    "captcha_music": "",  # file nhạc báo captcha, trống = nhạc có sẵn
    "loop_when_done": True,  # up hết danh sách thì xáo lại chạy vòng mới
    "hide_browser": False,  # ẩn cửa sổ Chrome khi chạy
    "logout_each_session": True,  # hết phiên: đăng xuất rồi đăng nhập lại
    "auto_relogin": True,  # bị out thì tự đăng nhập lại bằng tài khoản đã lưu
}
NUMERIC = ["min_delay_sec", "max_delay_sec", "session_min_min", "session_max_min",
           "relogin_pause_min_sec", "relogin_pause_max_sec", "max_ups_per_day",
           "captcha_wait_min"]
BOOLS = ["loop_when_done", "hide_browser", "logout_each_session", "auto_relogin"]


def normalize_config(c):
    c = dict(c or {})
    if "headless" in c and "hide_browser" not in c:  # cài đặt bản cũ
        c["hide_browser"] = c["headless"]
    if "when_done" in c and "loop_when_done" not in c:
        c["loop_when_done"] = c["when_done"] != "stop"
    out = dict(DEFAULT_CONFIG)
    out.update({k: v for k, v in c.items() if k in DEFAULT_CONFIG})
    for k in NUMERIC:
        try:
            out[k] = max(0, int(float(out[k])))
        except (TypeError, ValueError):
            out[k] = DEFAULT_CONFIG[k]
    out["min_delay_sec"] = max(30, out["min_delay_sec"])
    out["max_delay_sec"] = max(out["min_delay_sec"], out["max_delay_sec"])
    out["captcha_wait_min"] = max(1, out["captcha_wait_min"])
    out["session_min_min"] = max(1, out["session_min_min"])
    out["session_max_min"] = max(out["session_min_min"], out["session_max_min"])
    out["relogin_pause_max_sec"] = max(out["relogin_pause_min_sec"], out["relogin_pause_max_sec"])
    for k in ("start_time", "end_time"):
        v = str(out[k]).strip()
        m = re.fullmatch(r"(\d{1,2}):(\d{2})", v)
        out[k] = f"{int(m.group(1)):02d}:{m.group(2)}" if m and int(m.group(1)) < 24 and int(m.group(2)) < 60 \
            else DEFAULT_CONFIG[k]
    out["captcha_music"] = str(out["captcha_music"] or "").strip()
    out["phone"] = str(out["phone"]).strip()
    for k in BOOLS:
        out[k] = bool(out[k])
    return out


def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def to_min(hhmm):
    h, m = (int(x) for x in hhmm.split(":"))
    return h * 60 + m


def in_window_at(cfg, ts=None):
    d = datetime.fromtimestamp(ts) if ts else datetime.now()
    t = d.hour * 60 + d.minute
    s, e = to_min(cfg["start_time"]), to_min(cfg["end_time"])
    if s == e:
        return True
    return s <= t < e if s < e else (t >= s or t < e)


def next_window_start(cfg, after=None):
    now = datetime.fromtimestamp(after) if after else datetime.now()
    h, m = (int(x) for x in cfg["start_time"].split(":"))
    t = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if t <= now:
        t += timedelta(days=1)
    return t.timestamp()


def strip_tags(s):
    return re.sub(r"<[^>]+>", "", s or "").strip()


def parse_list_html(html):
    """Đọc HTML danh sách tin. Trang không đóng </tr> chuẩn nên tách theo <tr."""
    posts = []
    for row in re.split(r"<tr[\s>]", html, flags=re.I)[1:]:
        m = (re.search(r"id=[\"']id[\"'][^>]*value=[\"'](\d+)[\"']", row, re.I)
             or re.search(r"value=[\"'](\d+)[\"'][^>]*id=[\"']id[\"']", row, re.I))
        if not m:
            continue
        a = re.search(r"class=[\"']title[\"'][\s\S]*?<a[^>]*href=[\"']([^\"']+)[\"'][^>]*>([\s\S]*?)</a>", row, re.I)
        upd = re.search(r"class=[\"']updatedate[\"'][^>]*>([^<]*)<", row, re.I)
        href = a.group(1) if a else ""
        posts.append({
            "id": m.group(1),
            "title": strip_tags(a.group(2)) if a else "",
            "url": (SITE + href) if href.startswith("/") else href,
            "updated": upd.group(1).strip() if upd else "",
        })
    up = re.search(r"class=[\"']uptimes[\"'][^>]*>([\d.,]+)<", html, re.I)
    up_remaining = int(re.sub(r"[.,]", "", up.group(1))) if up else None
    return posts, up_remaining


def find_chrome():
    cands = [
        os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), r"Google\Chrome\Application\chrome.exe"),
        os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), r"Google\Chrome\Application\chrome.exe"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Google\Chrome\Application\chrome.exe"),
    ]
    try:
        import winreg
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe") as k:
                    cands.insert(0, winreg.QueryValue(k, None))
            except OSError:
                pass
    except ImportError:
        pass
    return next((p for p in cands if p and os.path.isfile(p)), None)


# Gửi request từ bên trong trang (dùng cookie đăng nhập của Chrome, giống thao tác bấm nút trên trang)
JS_POST = r"""
const url = arguments[0], body = arguments[1], cb = arguments[arguments.length - 1];
const headers = {'X-Requested-With': 'XMLHttpRequest'};
if (body) headers['Content-Type'] = 'application/x-www-form-urlencoded; charset=UTF-8';
fetch(url, {method: 'POST', credentials: 'include', headers,
            body: body ? new URLSearchParams(body).toString() : undefined})
  .then(r => r.text().then(t => cb({ok: r.ok, status: r.status, text: t})))
  .catch(e => cb({ok: false, status: 0, text: String(e)}));
"""


# Hiện ô nhập captcha có sẵn của trang (giống khi bấm "Up tính phí"), KHÔNG gửi lệnh up.
# Người dùng tự nhập mã; nút "Xác thực" do chính trang xử lý. Trả về: none | shown | hidden
JS_CAPTCHA_BOX = r"""
const open = arguments[0];
let box = document.querySelector('.list-property .captcha-box[data-aau]');
if (open) {
  box = box || document.querySelector('.list-property tr .captcha-box');
  if (!box) return 'none';
  box.setAttribute('data-aau', '1');
  box.innerHTML = "<div style='font-weight:bold;color:blue;'>Chỉ nhập chữ, số không bị gạch</div>"
    + "<img class='captchagenerator' src='/CaptchaGenerator.ashx?t=" + Math.floor(Math.random() * 100000)
    + "' align='center'/><input type='text' class='captcha' maxlength='5'>"
    + "<input type='button' value='Xác thực' class='btncaptcha' />";
  box.style.display = 'block';
  box.style.outline = '4px solid red';
  const input = box.querySelector('.captcha');
  input.addEventListener('keydown', e => {
    if (e.key === 'Enter') { e.preventDefault(); box.querySelector('.btncaptcha').click(); }
  });
  box.scrollIntoView({block: 'center'});
  input.focus();
}
if (!box) return 'none';
return getComputedStyle(box).display === 'none' ? 'hidden' : 'shown';
"""


# Trang Quản lý mở ra mục thông báo trước: gọi hàm có sẵn của trang để mở danh sách "Tin đã duyệt"
JS_OPEN_LIST = "if (typeof BackToListProperty === 'function') BackToListProperty();"
JS_CAPTCHA_SRC = """const i = document.querySelector('.captcha-box[data-aau] .captchagenerator');
return i && i.complete && i.naturalWidth ? i.src : null;"""
# Điền mã do NGƯỜI DÙNG gõ trong tool vào ô của trang rồi bấm Xác thực
JS_CAPTCHA_SUBMIT = """const b = document.querySelector('.captcha-box[data-aau]');
b.querySelector('.captcha').value = arguments[0];
setTimeout(() => b.querySelector('.btncaptcha').click(), 0);"""


class Music:
    """Phát lặp 1 file nhạc (mp3/wav) bằng Windows MCI. Chỉ gọi từ luồng giao diện."""
    playing = False

    @staticmethod
    def _mci(cmd):
        import ctypes
        return ctypes.windll.winmm.mciSendStringW(cmd, None, 0, None)

    @classmethod
    def play(cls, path):
        """Trả về True nếu phát đúng file yêu cầu; file hỏng/mất thì phát nhạc có sẵn và trả về False."""
        cls.stop()
        for p in ([path] if path else []) + [DEFAULT_MUSIC]:
            if os.path.isfile(p) and cls._mci(f'open "{p}" type mpegvideo alias aaumusic') == 0:
                if cls._mci("play aaumusic repeat") == 0:
                    cls.playing = True
                    return p == (path or DEFAULT_MUSIC)
                cls._mci("close aaumusic")
        return False

    @classmethod
    def stop(cls):
        if cls.playing:
            cls._mci("stop aaumusic")
            cls._mci("close aaumusic")
            cls.playing = False


class StopRequested(Exception):
    pass


def load_posts():
    data = load_json(POSTS_FILE, {})
    return data if isinstance(data, dict) else {}


def export_links_csv(posts):
    with open(LINKS_FILE, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ma_tin", "tieu_de", "link", "lan_up_cuoi"])
        for p in posts.values():
            w.writerow([p["id"], p.get("title", ""), p.get("url", ""), p.get("last_up", "")])


# ------------------------------------------------------------------ worker
class Worker(threading.Thread):
    """mode='up': chạy Up tin.  mode='fetch': chỉ lấy link bài đăng rồi dừng."""

    def __init__(self, cfg, mode, log, status):
        super().__init__(daemon=True)
        self.cfg, self.mode, self.log, self.status = cfg, mode, log, status
        self.stop_event = threading.Event()
        self.cmds = queue.Queue()  # lệnh từ giao diện: show / hide trình duyệt
        self.driver = None
        self.hidden = cfg["hide_browser"]
        self.session_ends = 0
        self.posts = load_posts()
        self.queue = []
        self.fail_streak = 0
        self.captcha_code = None  # mã người dùng gõ trong tool, chờ điền vào trang
        self.up_remaining = None
        self.waiting_logged = False
        self.wait_since = 0
        self.state = load_json(STATE_FILE, {})
        self.state.setdefault("done_round", [])
        self.state.setdefault("ups_today", {"date": "", "count": 0})
        self.state.setdefault("round", 1)

    # ---------- tiện ích
    def stop(self):
        self.stop_event.set()

    def send(self, cmd):
        self.cmds.put(cmd)

    def handle_cmds(self):
        while True:
            try:
                cmd = self.cmds.get_nowait()
            except queue.Empty:
                return
            if cmd == "show":
                self.show_browser()
            elif cmd == "hide":
                self.hide_browser()
            elif cmd.startswith("captcha:"):
                self.captcha_code = cmd[8:]

    def sleep(self, sec):
        end = time.time() + sec
        while True:
            self.handle_cmds()
            left = end - time.time()
            if left <= 0:
                return
            if self.stop_event.wait(min(0.3, left)):
                raise StopRequested()

    def save_state(self):
        if self.up_remaining is not None:
            self.state["up_remaining"] = self.up_remaining
        save_json(STATE_FILE, self.state)

    def save_posts(self):
        save_json(POSTS_FILE, self.posts)
        try:
            export_links_csv(self.posts)
        except OSError as e:
            self.log(f"Không ghi được {LINKS_FILE}: {e}")

    def push(self, **kw):
        base = {"queue": len(self.queue), "total": len(self.posts),
                "today": self.state["ups_today"]["count"], "remaining": self.up_remaining,
                "session_ends": self.session_ends}
        base.update(kw)
        self.status(base)

    # ---------- trình duyệt
    def open_browser(self):
        os.makedirs(PROFILE_DIR, exist_ok=True)
        opts = webdriver.ChromeOptions()
        opts.add_argument(f"--user-data-dir={PROFILE_DIR}")
        opts.add_argument("--profile-directory=Default")
        opts.unhandled_prompt_behavior = "ignore"  # để người dùng đọc được thông báo của trang (vd sai captcha)
        opts.add_argument("--no-first-run")
        opts.add_argument("--no-default-browser-check")
        opts.add_argument("--hide-crash-restore-bubble")
        opts.add_argument("--lang=vi-VN")
        opts.add_argument("--disable-blink-features=AutomationControlled")
        opts.add_experimental_option("excludeSwitches", ["enable-automation"])
        opts.add_experimental_option("useAutomationExtension", False)
        if self.hidden:
            opts.add_argument(f"--window-position={HIDDEN_POS[0]},{HIDDEN_POS[1]}")
            opts.add_argument("--window-size=1366,900")
        else:  # Chrome nhớ vị trí cửa sổ ẩn lần trước -> luôn đặt lại vào màn hình
            opts.add_argument("--window-position=0,0")
            opts.add_argument("--start-maximized")
        self.log("Mở Chrome của tool" + (" (ẩn)" if self.hidden else ""))
        service = Service(creation_flags=NO_WINDOW)  # không bật cửa sổ console của chromedriver
        try:
            self.driver = webdriver.Chrome(options=opts, service=service)
        except WebDriverException as e:
            if "user data directory is already in use" in str(e) or "DevToolsActivePort" in str(e):
                raise RuntimeError("Chrome của tool đang được mở ở cửa sổ khác. Hãy đóng cửa sổ Chrome đó rồi chạy lại.")
            raise
        self.driver.set_script_timeout(60)
        self.driver.set_page_load_timeout(60)
        self.push(browser="hidden" if self.hidden else "shown")

    def show_browser(self):
        self.hidden = False
        if self.driver:
            try:
                self.driver.set_window_rect(x=0, y=0)
                self.driver.minimize_window()  # thu nhỏ rồi mở lại để Windows đưa Chrome lên trên cùng
                self.driver.maximize_window()
                self.driver.execute_cdp_cmd("Page.bringToFront", {})
            except WebDriverException:
                pass
        self.push(browser="shown")

    def hide_browser(self):
        self.hidden = True
        if self.driver:
            try:
                self.driver.set_window_rect(x=HIDDEN_POS[0], y=HIDDEN_POS[1], width=1366, height=900)
            except WebDriverException:
                pass
        self.push(browser="hidden")

    def close_browser(self):
        if self.driver:
            try:
                self.driver.quit()
            except Exception:
                pass
            self.driver = None
            self.log("Đã đóng Chrome")
            self.push(browser="closed")

    def dismiss_alert(self):
        try:
            a = self.driver.switch_to.alert
            text = a.text
            a.accept()
            return text
        except NoAlertPresentException:
            return None

    def post(self, url, body=None):
        self.handle_cmds()
        return self.driver.execute_async_script(JS_POST, url, body)

    # ---------- đăng nhập
    def is_logged_in(self):
        r = self.post(URL_LIST, {"page": "1", "rowshow": "20"})
        posts, up = parse_list_html(r.get("text", ""))
        if up is not None:
            self.up_remaining = up
        return len(posts) > 0

    def logout(self):
        try:
            self.driver.get(URL_LOGOUT)
            self.sleep(random.uniform(1, 2))
            self.log("Đã đăng xuất")
        except WebDriverException as e:
            self.log(f"Đăng xuất lỗi: {type(e).__name__}")

    def type_login(self):
        d = self.driver
        try:
            phone = WebDriverWait(d, 15).until(EC.visibility_of_element_located((By.CSS_SELECTOR, ".login-form #phone")))
            pw = d.find_element(By.CSS_SELECTOR, ".login-form #password")
            for el, val in ((phone, self.cfg["phone"]), (pw, self.cfg["password"])):
                el.clear()
                for ch in val:
                    el.send_keys(ch)
                    time.sleep(random.uniform(0.05, 0.18))
                self.sleep(random.uniform(0.3, 0.8))
            remember = d.find_element(By.CSS_SELECTOR, ".login-form #remember")
            if not remember.is_selected():
                remember.click()
            self.sleep(random.uniform(0.4, 1.0))
            d.find_element(By.CSS_SELECTOR, ".login-form span.login").click()
        except Exception as e:
            # Dự phòng: gửi thẳng request đăng nhập như hàm Login() của trang
            self.log(f"Không thao tác được form ({type(e).__name__}), đăng nhập trực tiếp")
            r = self.post(URL_LOGIN, {"phone": self.cfg["phone"], "password": self.cfg["password"], "remember": "on"})
            if not r.get("text", "").startswith("1"):
                raise RuntimeError("Đăng nhập thất bại: " + strip_tags(r.get("text", ""))[:200])
        for _ in range(20):
            self.sleep(1)
            alert = self.dismiss_alert()
            if alert:
                raise RuntimeError("Đăng nhập thất bại: " + alert)
            try:
                msg = d.find_element(By.CSS_SELECTOR, ".login-form .message").text.strip()
            except Exception:
                msg = ""
            if msg and "thành công" not in msg.lower():
                raise RuntimeError("Đăng nhập thất bại: " + msg)
            try:
                if self.is_logged_in():
                    return
            except WebDriverException:
                pass  # trang đang tải lại
        raise RuntimeError("Đăng nhập thất bại (không vào được trang quản lý)")

    def wait_manual_login(self):
        """Không có tài khoản lưu sẵn: hiện Chrome để người dùng tự đăng nhập."""
        was_hidden = self.hidden
        self.show_browser()
        self.log("CHƯA ĐĂNG NHẬP – hãy đăng nhập alonhadat trong cửa sổ Chrome của tool (chờ tối đa 10 phút)")
        now = time.time()
        self.push(phase="Chờ đăng nhập tay", wait=("Chờ bạn đăng nhập trong Chrome – còn", now, now + 600))
        for _ in range(120):
            self.sleep(5)
            try:
                if self.is_logged_in():
                    self.log("Đã đăng nhập")
                    if was_hidden:
                        self.hide_browser()
                    return
            except WebDriverException:
                pass
        raise RuntimeError("Quá 10 phút chưa đăng nhập")

    def ensure_login(self):
        self.push(phase="Đang đăng nhập", wait=("Đang kiểm tra đăng nhập…", 0, 0))
        self.driver.get(MANAGE_URL)
        self.sleep(random.uniform(1.5, 3))
        if self.is_logged_in():
            self.log("Đang đăng nhập sẵn")
            return
        if self.cfg["phone"] and self.cfg["password"] and self.cfg["auto_relogin"]:
            self.type_login()
            self.driver.get(MANAGE_URL)
            self.sleep(random.uniform(1.5, 3))
            self.log("Đăng nhập thành công")
        else:
            self.wait_manual_login()

    # ---------- lấy link bài đăng
    def fetch_posts(self):
        self.push(phase="Đang lấy link", wait=("Đang lấy link bài đăng…", 0, 0))
        found, up_remaining = {}, None
        for page in range(1, 51):
            r = self.post(URL_LIST, {"id": "", "demand": "", "propertytype": "", "ward": "",
                                     "createdate": "", "page": str(page), "rowshow": "200"})
            items, up = parse_list_html(r.get("text", ""))
            if up is not None:
                up_remaining = up
            added = 0
            for p in items:
                if p["id"] not in found:
                    found[p["id"]] = p
                    added += 1
            if not added:
                break
            self.sleep(random.uniform(0.8, 2.0))
        if not found:
            raise RuntimeError("Không lấy được tin nào (chưa đăng nhập hoặc tài khoản chưa có tin đã duyệt)")
        # Giữ "lần up cuối" của các tin đã có
        for pid, p in found.items():
            old = self.posts.get(pid, {})
            p["last_up"] = old.get("last_up", "")
            p["last_result"] = old.get("last_result", "")
        removed = len(set(self.posts) - set(found))
        self.posts = found
        if up_remaining is not None:
            self.up_remaining = up_remaining
        self.save_posts()
        self.save_state()
        self.log(f"Lấy được {len(found)} link bài đăng" + (f" ({removed} tin cũ không còn)" if removed else "")
                 + (f"; lượt Up còn: {self.up_remaining:,}".replace(",", ".") if self.up_remaining is not None else ""))
        self.push(posts=self.posts, done=list(self.state["done_round"]))

    # ---------- up tin
    def build_queue(self):
        done = set(self.state["done_round"])
        self.queue = [pid for pid in self.posts if pid not in done]
        random.shuffle(self.queue)

    def up_one(self, pid):
        c = self.post(URL_RENEW_CAPTCHA)
        ct = c.get("text", "")
        if ct.split(";")[0] == "1":
            return "captcha", ""
        if not re.match(r"^\d;", ct):
            return "logged_out", ""
        r = self.post(URL_RENEW.format(id=pid))
        text = r.get("text", "")
        parts = text.split(";", 1)
        typ, data = parts[0], strip_tags(parts[1] if len(parts) > 1 else "")
        if typ in ("1", "2"):
            if typ == "2" and self.up_remaining is not None:
                self.up_remaining -= 1
            return "ok", data
        if not re.match(r"^\d", text):
            return "logged_out", ""
        msg = data or strip_tags(text) or f"HTTP {r.get('status')}"
        if re.search(r"hết|không đủ", msg, re.I):
            return "out", msg
        return "fail", msg

    def save_captcha(self, b64):
        """Lưu hình captcha vào thư mục captcha, tên file theo ngày giờ. Lỗi ghi file không làm dừng tool."""
        name = datetime.now().strftime("captcha_%Y-%m-%d_%H-%M-%S.png")
        try:
            os.makedirs(CAPTCHA_DIR, exist_ok=True)
            with open(os.path.join(CAPTCHA_DIR, name), "wb") as f:
                f.write(base64.b64decode(b64))
            self.log(f"Đã lưu ảnh captcha: captcha\\{name}")
        except OSError as e:
            self.log(f"Không lưu được ảnh captcha: {e}")

    def wait_captcha(self):
        """Tạm dừng và nhờ người dùng nhập captcha: hiện hình mã phóng to trong tool để họ gõ
        (hoặc gõ thẳng trong Chrome). Nhập đúng thì tự chạy tiếp."""
        start = time.time()
        end = start + self.cfg["captcha_wait_min"] * 60
        self.log("CẦN NHẬP CAPTCHA – nhìn hình mã trong cửa sổ báo, gõ mã rồi bấm Enter, tool sẽ tự chạy tiếp")
        self.push(phase="Chờ nhập captcha", captcha=True, wait=("Chờ bạn nhập captcha – còn", start, end))
        self.captcha_code, sent, src, misses = None, False, None, 0
        try:
            self.driver.get(MANAGE_URL)
            while time.time() < end:
                self.sleep(0.5)
                try:
                    st = self.driver.execute_script(JS_CAPTCHA_BOX, False)
                    if st == "none":  # chưa mở danh sách tin, hoặc người dùng chuyển trang
                        if self.driver.execute_script(JS_CAPTCHA_BOX, True) == "none":
                            if misses % 10 == 0:
                                self.driver.execute_script(JS_OPEN_LIST)
                            misses += 1
                            if misses % 40 == 0:
                                self.driver.get(MANAGE_URL)
                        continue
                    if st == "shown":
                        new = self.driver.execute_script(JS_CAPTCHA_SRC)
                        if new and new != src:
                            img = self.driver.find_element(By.CSS_SELECTOR, ".captcha-box[data-aau] .captchagenerator")
                            b64 = img.screenshot_as_base64
                            self.push(captcha_img=b64)
                            self.save_captcha(b64)
                            src = new
                        if self.captcha_code:
                            code, self.captcha_code, sent = self.captcha_code, None, True
                            self.driver.execute_script(JS_CAPTCHA_SUBMIT, code)
                        continue
                    r = self.post(URL_RENEW_CAPTCHA).get("text", "")  # ô đã ẩn: trang báo nhập đúng
                    if r.split(";")[0] == "1":
                        self.driver.execute_script(JS_CAPTCHA_BOX, True)
                        continue
                except UnexpectedAlertPresentException:
                    # Mã gửi từ tool: đọc thông báo của trang đưa lên tool. Gõ trong Chrome: để người dùng tự bấm OK
                    if sent:
                        msg = self.dismiss_alert()
                        if msg:
                            sent = False
                            self.push(captcha_msg=msg)
                    continue
                except WebDriverException:
                    if self.driver.window_handles:  # trang đang tải lại
                        continue
                    raise
                waited = time.time() - start
                if self.session_ends:
                    self.session_ends += waited  # không tính thời gian chờ captcha vào phiên
                self.log(f"Đã qua captcha sau {int(waited)}s – chạy tiếp")
                return
        finally:
            self.push(captcha=False)
        raise RuntimeError(f"Quá {self.cfg['captcha_wait_min']} phút chưa nhập captcha")

    def new_session(self, relogin):
        if relogin:
            if self.cfg["logout_each_session"] and self.cfg["phone"] and self.cfg["password"]:
                self.logout()
            self.close_browser()
            pause = random.randint(self.cfg["relogin_pause_min_sec"], self.cfg["relogin_pause_max_sec"])
            self.log(f"Hết phiên – nghỉ {pause}s rồi mở Chrome đăng nhập lại")
            now = time.time()
            self.session_ends = 0
            self.push(phase="Nghỉ giữa phiên", wait=("Mở lại Chrome & đăng nhập sau", now, now + pause))
            self.sleep(pause)
        self.push(phase="Đang mở Chrome", wait=("Đang mở Chrome…", 0, 0))
        self.open_browser()
        self.ensure_login()
        minutes = random.uniform(self.cfg["session_min_min"], self.cfg["session_max_min"])
        self.session_ends = time.time() + minutes * 60
        self.log(f"Bắt đầu phiên mới (~{minutes:.1f} phút, đến {datetime.fromtimestamp(self.session_ends):%H:%M:%S})")
        if not self.posts:
            self.log("Chưa có danh sách link – tự lấy link bài đăng lần đầu")
            self.fetch_posts()
        if not self.queue:
            self.build_queue()
        self.push()

    def run(self):
        self.log("== LẤY LINK BÀI ĐĂNG ==" if self.mode == "fetch" else "== BẮT ĐẦU UP TIN ==")
        error = None
        try:
            if self.mode == "fetch":
                self.push(phase="Đang mở Chrome", wait=("Đang mở Chrome…", 0, 0))
                self.open_browser()
                self.ensure_login()
                self.fetch_posts()
            else:
                self.build_queue()
                self.push(posts=self.posts, done=list(self.state["done_round"]))
                while not self.stop_event.is_set():
                    self.loop_once()
        except StopRequested:
            pass
        except Exception as e:
            error = str(e).splitlines()[0][:300] if str(e) else type(e).__name__
            self.log(f"DỪNG do lỗi: {error}")
        finally:
            self.close_browser()
            self.save_state()
            self.log("== ĐÃ DỪNG ==" if self.mode == "up" else "== XONG ==")
            self.status({"phase": "Lỗi – đã dừng" if error else ("Đã lấy xong link" if self.mode == "fetch" else "Đã dừng"),
                         "stopped": True, "error": error, "mode": self.mode,
                         "today": self.state["ups_today"]["count"], "remaining": self.up_remaining})

    def loop_once(self):
        cfg = self.cfg
        today = datetime.now().strftime("%Y-%m-%d")
        if self.state["ups_today"]["date"] != today:
            self.state["ups_today"] = {"date": today, "count": 0}

        # Ngoài khung giờ / đủ giới hạn ngày -> đóng Chrome và chờ
        reason = None
        if not in_window_at(cfg):
            reason = f"Ngoài khung giờ {cfg['start_time']}–{cfg['end_time']}"
        elif cfg["max_ups_per_day"] and self.state["ups_today"]["count"] >= cfg["max_ups_per_day"]:
            reason = f"Đã đủ {cfg['max_ups_per_day']} lượt up hôm nay"
        if reason:
            if not in_window_at(cfg):
                resume = next_window_start(cfg)
            else:
                midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp() + 86400
                resume = midnight if in_window_at(cfg, midnight) else next_window_start(cfg, midnight)
            if not self.waiting_logged:
                self.log(reason + f" – tạm chờ đến {datetime.fromtimestamp(resume):%H:%M %d/%m}")
                self.waiting_logged = True
                self.wait_since = time.time()
            self.close_browser()
            self.session_ends = 0
            self.push(phase="Chờ khung giờ" if not in_window_at(cfg) else "Chờ sang ngày mới",
                      wait=("Bắt đầu chạy lại sau", self.wait_since, resume))
            self.sleep(min(60, max(1, resume - time.time())))
            return
        self.waiting_logged = False

        # Phiên đăng nhập
        if not self.driver:
            self.new_session(relogin=False)
        elif time.time() >= self.session_ends:
            self.new_session(relogin=True)

        # Hết danh sách
        if not self.queue:
            if not cfg["loop_when_done"]:
                self.log("Đã up hết danh sách. Dừng.")
                raise StopRequested()
            self.state["round"] += 1
            self.state["done_round"] = []
            self.save_state()
            self.build_queue()
            self.log(f"Đã up hết danh sách – bắt đầu vòng {self.state['round']}")
            self.push(posts=self.posts, done=[])
            if not self.queue:
                raise RuntimeError("Danh sách bài đăng trống – bấm 'Lấy link bài đăng' trước")

        pid = self.queue.pop(0)
        post = self.posts.get(pid, {})
        self.push(phase="Đang up", current=pid, wait=(f"Đang up tin {pid}…", 0, 0))
        result, data = self.up_one(pid)
        if result == "logged_out":
            self.log("Bị out khỏi tài khoản – đăng nhập lại")
            self.ensure_login()
            result, data = self.up_one(pid)
            if result == "logged_out":
                raise RuntimeError("Không đăng nhập lại được")

        if result == "captcha":
            self.queue.insert(0, pid)
            self.wait_captcha()
            return
        if result == "out":
            raise RuntimeError("Hết lượt Up / không đủ: " + data)
        now_s = datetime.now().strftime("%H:%M:%S %d/%m")
        if result == "ok":
            self.fail_streak = 0
            self.state["done_round"].append(pid)
            self.state["ups_today"]["count"] += 1
            self.save_state()
            if pid in self.posts:
                self.posts[pid]["last_up"] = now_s
                self.posts[pid]["last_result"] = "ok"
                self.save_posts()
            self.log(f"UP OK: {pid} – {post.get('title', '')[:60]}" + (f" ({data})" if data else ""))
            self.push(post={"id": pid, "last_up": now_s, "state": "ok"})
        else:
            self.fail_streak += 1
            self.state["done_round"].append(pid)  # bỏ qua tin lỗi trong vòng này
            self.save_state()
            if pid in self.posts:
                self.posts[pid]["last_result"] = "Lỗi: " + data
                self.save_posts()
            self.log(f"UP LỖI: {pid} – {data}")
            self.push(post={"id": pid, "state": "Lỗi: " + data})
            if self.fail_streak >= 2:
                # Không gửi request liên tục khi lỗi (trang khóa tài khoản dùng tool spam)
                raise RuntimeError("Lỗi 2 lần liên tiếp – dừng để an toàn")

        delay = random.randint(cfg["min_delay_sec"], cfg["max_delay_sec"])
        nxt = time.time() + delay
        self.log(f"Nghỉ {delay}s (lần up tiếp lúc {datetime.fromtimestamp(nxt):%H:%M:%S}). Còn {len(self.queue)} tin chưa up.")
        self.push(phase="Đang chạy", current=None,
                  wait=(f"Up tin tiếp theo ({len(self.queue)} tin còn lại) sau", time.time(), nxt))
        self.sleep(delay)


# ------------------------------------------------------------------ giao diện
C = {
    "bg": "#cfe8f5", "panel": "#e3f2fa", "white": "#ffffff", "border": "#9ccbe4", "text": "#1b2733",
    "muted": "#55697a", "btn": "#2196f3", "btn_h": "#1976d2", "btn_dis": "#9bb9cf",
    "green": "#22a35a", "green_h": "#1b8a4b", "red": "#e53935", "red_h": "#c62828", "orange": "#ef8f00",
    "title": "#0d4f8b", "log_bg": "#10202f", "log_fg": "#cfe3f0",
}
FONT = "Segoe UI"


class Btn(tk.Button):
    def __init__(self, parent, text, command, bg=C["btn"], hover=C["btn_h"], width=None, **kw):
        super().__init__(parent, text=text, command=command, bg=bg, fg="white", activebackground=hover,
                         activeforeground="white", disabledforeground="#eef4f8", relief="flat", bd=0, cursor="hand2",
                         font=(FONT, 10, "bold"), padx=14, pady=7, highlightthickness=0, **kw)
        if width:
            self.config(width=width)
        self._bg, self._hover = bg, hover
        self.bind("<Enter>", lambda e: self["state"] == "normal" and self.config(bg=self._hover))
        self.bind("<Leave>", lambda e: self.config(bg=self._bg if self["state"] == "normal" else C["btn_dis"]))

    def enable(self, on):
        self.config(state="normal" if on else "disabled", bg=self._bg if on else C["btn_dis"],
                    cursor="hand2" if on else "arrow")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"{APP_NAME} --- Version {APP_VERSION} --- Up tin tự động alonhadat.com.vn")
        self.configure(bg=C["bg"])
        self.ui = max(1.0, float(self.tk.call("tk", "scaling")) / 1.333)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = min(int(1240 * self.ui), sw - 40), min(int(760 * self.ui), sh - int(110 * self.ui))
        self.geometry(f"{w}x{h}+{(sw - w) // 2}+{max(0, (sh - h) // 2 - int(30 * self.ui))}")
        self.minsize(int(1000 * self.ui), int(600 * self.ui))
        self.worker = None
        self.manual_chrome = None
        self.msgs = queue.Queue()
        self.vars = {}
        self.wait = None
        self.session_ends = 0
        self.browser_state = "closed"
        self.posts = load_posts()
        st = load_json(STATE_FILE, {})
        self.done = set(st.get("done_round", []))
        self.cfg = normalize_config(load_json(CONFIG_FILE, {}))
        self.captcha_win = None
        self.setup_style()
        self.build()
        self.fill(self.cfg)
        self.refresh_table()
        today = st.get("ups_today", {})
        self.st_vars["today"].set(str(today.get("count", 0)) if today.get("date") == datetime.now().strftime("%Y-%m-%d") else "0")
        if st.get("up_remaining") is not None:
            self.st_vars["remaining"].set(f"{st['up_remaining']:,}".replace(",", "."))
        self.update_buttons()
        self.after(200, self.pump)
        self.after(500, self.tick)
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    # ---------- giao diện
    def setup_style(self):
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure("TEntry", fieldbackground="white", bordercolor=C["border"], lightcolor=C["border"],
                     darkcolor=C["border"], padding=(4, 2))
        st.map("TEntry", bordercolor=[("focus", C["btn"])], lightcolor=[("focus", C["btn"])])
        st.configure("TCheckbutton", background=C["bg"], foreground=C["text"], font=(FONT, 10),
                     indicatorbackground="white", indicatorforeground=C["btn_h"])
        st.map("TCheckbutton", background=[("active", C["bg"])])
        st.configure("Treeview", background="white", fieldbackground="white", foreground=C["text"],
                     rowheight=int(24 * self.ui), font=(FONT, 9), bordercolor=C["border"])
        st.configure("Treeview.Heading", background="#e6eef4", foreground=C["text"], font=(FONT, 9, "bold"),
                     relief="flat", bordercolor=C["border"])
        st.map("Treeview", background=[("selected", "#bfe0f6")], foreground=[("selected", C["text"])])
        st.configure("CD.Horizontal.TProgressbar", troughcolor="#d7e6ef", background=C["green"],
                     bordercolor="#d7e6ef", lightcolor=C["green"], darkcolor=C["green"], thickness=int(7 * self.ui))

    def lbl(self, parent, text, bold=False, muted=False, bg=None):
        return tk.Label(parent, text=text, bg=bg or C["bg"], fg=C["muted"] if muted else C["text"],
                        font=(FONT, 10, "bold" if bold else "normal"))

    def ent(self, parent, key, width=6, show=""):
        v = self.vars.setdefault(key, tk.StringVar())
        return ttk.Entry(parent, textvariable=v, width=width, show=show, font=(FONT, 10),
                         justify="center" if width <= 6 else "left")

    def field(self, parent, label, k1, k2=None, unit="", width=6, show=""):
        f = tk.Frame(parent, bg=C["bg"])
        f.pack(side="left", padx=(0, 22))
        self.lbl(f, label).pack(side="left", padx=(0, 6))
        self.ent(f, k1, width, show).pack(side="left")
        if k2:
            self.lbl(f, "đến", muted=True).pack(side="left", padx=5)
            self.ent(f, k2, width).pack(side="left")
        if unit:
            self.lbl(f, unit, muted=True).pack(side="left", padx=(5, 0))
        return f

    def build(self):
        root = tk.Frame(self, bg=C["bg"])
        root.pack(fill="both", expand=True, padx=12, pady=10)

        # ---- hàng nút
        bar = tk.Frame(root, bg=C["bg"])
        bar.pack(fill="x")
        self.b_fetch = Btn(bar, "Lấy link bài đăng", self.fetch_links)
        self.b_start = Btn(bar, "▶  Start Up tin", self.start, bg=C["green"], hover=C["green_h"])
        self.b_stop = Btn(bar, "■  Stop", self.stop_worker, bg=C["red"], hover=C["red_h"])
        self.b_open = Btn(bar, "Mở trình duyệt", self.open_browser)
        self.b_hide = Btn(bar, "Ẩn trình duyệt", self.hide_browser)
        self.b_reset = Btn(bar, "Reset vòng", self.reset_round)
        self.b_save = Btn(bar, "Lưu cài đặt", self.save)
        self.b_dir = Btn(bar, "Mở thư mục", lambda: os.startfile(APP_DIR))
        for b in (self.b_fetch, self.b_start, self.b_stop, self.b_open, self.b_hide, self.b_reset, self.b_save, self.b_dir):
            b.pack(side="left", padx=(0, 8))

        # ---- cài đặt
        r1 = tk.Frame(root, bg=C["bg"])
        r1.pack(fill="x", pady=(12, 0))
        self.field(r1, "Tài khoản / SĐT", "phone", width=16)
        pwf = self.field(r1, "Mật khẩu", "password", width=14, show="•")
        self.pw_entry = pwf.winfo_children()[1]
        eye = tk.Label(pwf, text="👁", bg=C["bg"], fg=C["muted"], cursor="hand2", font=(FONT, 10))
        eye.pack(side="left", padx=(4, 0))
        eye.bind("<Button-1>", lambda e: self.pw_entry.config(show="" if self.pw_entry.cget("show") else "•"))
        self.field(r1, "Thời gian chạy từ", "start_time", "end_time")
        self.field(r1, "Giới hạn up/ngày", "max_ups_per_day", unit="(0 = không giới hạn)")

        r2 = tk.Frame(root, bg=C["bg"])
        r2.pack(fill="x", pady=(8, 0))
        self.field(r2, "Up tin cách nhau", "min_delay_sec", "max_delay_sec", "giây")
        self.field(r2, "Đăng nhập lại sau", "session_min_min", "session_max_min", "phút")
        self.field(r2, "Nghỉ trước khi mở lại Chrome", "relogin_pause_min_sec", "relogin_pause_max_sec", "giây")
        self.field(r2, "Chờ captcha", "captcha_wait_min", unit="phút")

        r3 = tk.Frame(root, bg=C["bg"])
        r3.pack(fill="x", pady=(8, 0))
        for k, t in [("hide_browser", "Ẩn trình duyệt khi chạy"),
                     ("logout_each_session", "Đăng xuất & đăng nhập lại mỗi phiên"),
                     ("auto_relogin", "Relogin nếu bị out"),
                     ("loop_when_done", "Up hết danh sách thì chạy vòng mới")]:
            self.vars[k] = tk.BooleanVar()
            ttk.Checkbutton(r3, text=t, variable=self.vars[k]).pack(side="left", padx=(0, 22))

        self.vars["captcha_music"] = tk.StringVar()
        self.b_music = Btn(r3, "♪ Thử nhạc", self.test_music)
        self.b_music.pack(side="left", padx=(0, 6))
        Btn(r3, "Chọn nhạc…", self.choose_music).pack(side="left")
        for b in r3.winfo_children()[-2:]:
            b.config(pady=2, padx=10, font=(FONT, 9, "bold"))

        # ---- thanh trạng thái + đếm ngược
        sbar = tk.Frame(root, bg=C["panel"], highlightbackground=C["border"], highlightthickness=1)
        sbar.pack(fill="x", pady=(12, 0))
        self.st_vars = {}
        for k, t in [("phase", "Trạng thái"), ("queue", "Chưa up / tổng"), ("today", "Đã up hôm nay"),
                     ("remaining", "Lượt Up còn"), ("session", "Đăng nhập lại sau")]:
            f = tk.Frame(sbar, bg=C["panel"])
            f.pack(side="left", padx=(14, 10), pady=6)
            v = tk.StringVar(value="Sẵn sàng" if k == "phase" else "-")
            tk.Label(f, text=t, bg=C["panel"], fg=C["muted"], font=(FONT, 8)).pack(anchor="w")
            tk.Label(f, textvariable=v, bg=C["panel"], fg=C["title"], font=(FONT, 12, "bold")).pack(anchor="w")
            self.st_vars[k] = v
        cd = tk.Frame(sbar, bg=C["panel"])
        cd.pack(side="right", fill="x", expand=True, padx=14, pady=6)
        top = tk.Frame(cd, bg=C["panel"])
        top.pack(fill="x")
        self.cd_time = tk.Label(top, text="", bg=C["panel"], fg=C["green"], font=("Consolas", 18, "bold"))
        self.cd_time.pack(side="right")
        self.cd_label = tk.Label(top, text="Chưa chạy", bg=C["panel"], fg=C["text"], font=(FONT, 10), anchor="e")
        self.cd_label.pack(side="right", padx=(0, 10))
        self.cd_bar = ttk.Progressbar(cd, style="CD.Horizontal.TProgressbar", mode="determinate", maximum=1000)
        self.cd_bar.pack(fill="x", pady=(4, 0))

        # ---- bảng bài đăng + nhật ký
        pane = tk.PanedWindow(root, orient="horizontal", bg=C["bg"], sashwidth=6, bd=0)
        pane.pack(fill="both", expand=True, pady=(12, 0))

        left = tk.Frame(pane, bg=C["white"], highlightbackground=C["border"], highlightthickness=1)
        self.tbl_title = tk.Label(left, text="Danh sách bài đăng", bg=C["white"], fg=C["title"], font=(FONT, 10, "bold"),
                                  anchor="w")
        self.tbl_title.pack(fill="x", padx=8, pady=(6, 2))
        cols = ("stt", "id", "title", "last_up", "state", "url")
        tf = tk.Frame(left, bg=C["white"])
        tf.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(tf, columns=cols, show="headings", selectmode="browse")
        for c, t, w, anchor in [("stt", "STT", 45, "center"), ("id", "Mã tin", 80, "center"),
                                ("title", "Tiêu đề", 330, "w"), ("last_up", "Lần up cuối", 120, "center"),
                                ("state", "Trạng thái", 120, "center"), ("url", "Link bài đăng", 300, "w")]:
            self.tree.heading(c, text=t)
            self.tree.column(c, width=int(w * self.ui), anchor=anchor, stretch=c in ("title", "url"))
        ys = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        ys.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.tree.tag_configure("ok", foreground=C["green"])
        self.tree.tag_configure("err", foreground=C["red"])
        self.tree.tag_configure("cur", background="#fff3c4")
        self.tree.bind("<Double-1>", self.open_selected)
        tk.Label(left, text="Nhấp đúp 1 dòng để mở bài đăng trên trình duyệt", bg=C["white"], fg=C["muted"],
                 font=(FONT, 8)).pack(anchor="w", padx=8, pady=(2, 4))
        pane.add(left, stretch="always", minsize=int(500 * self.ui))

        right = tk.Frame(pane, bg=C["log_bg"])
        tk.Label(right, text="NHẬT KÝ", bg=C["log_bg"], fg="#7f9db3", font=(FONT, 9, "bold")).pack(anchor="w", padx=10, pady=(6, 0))
        self.logbox = tk.Text(right, font=("Consolas", 9), bg=C["log_bg"], fg=C["log_fg"], relief="flat", wrap="word",
                              padx=8, pady=4, state="disabled", borderwidth=0)
        ls = ttk.Scrollbar(right, orient="vertical", command=self.logbox.yview)
        self.logbox.configure(yscrollcommand=ls.set)
        ls.pack(side="right", fill="y")
        self.logbox.pack(fill="both", expand=True)
        for tag, color in [("ok", "#5ee08f"), ("err", "#ff7b7b"), ("head", "#6cb8ff"), ("time", "#5d7a90")]:
            self.logbox.tag_configure(tag, foreground=color)
        pane.add(right, stretch="always", minsize=int(300 * self.ui), width=int(400 * self.ui))

    # ---------- bảng
    def refresh_table(self, current=None):
        self.tree.delete(*self.tree.get_children())
        for i, p in enumerate(self.posts.values(), 1):
            self.tree.insert("", "end", iid=p["id"], values=self.row_values(i, p), tags=self.row_tags(p))
        self.update_table_title()

    def row_values(self, i, p):
        res = p.get("last_result", "")
        if p["id"] not in self.done:
            state = "Chưa up"
        else:
            state = res if res.startswith("Lỗi") else "Đã up vòng này"
        return (i, p["id"], p.get("title", ""), p.get("last_up", ""), state, p.get("url", ""))

    def row_tags(self, p):
        if p["id"] in self.done:
            return ("err",) if p.get("last_result", "").startswith("Lỗi") else ("ok",)
        return ()

    def update_table_title(self):
        n, d = len(self.posts), len([x for x in self.done if x in self.posts])
        self.tbl_title.config(text=f"Danh sách bài đăng: {n} tin  ·  đã up vòng này: {d}  ·  chưa up: {n - d}"
                              if n else "Danh sách bài đăng: chưa có – bấm \"Lấy link bài đăng\"")
        self.st_vars["queue"].set(f"{n - d} / {n}" if n else "-")

    def update_post_row(self, info):
        pid = info["id"]
        p = self.posts.get(pid)
        if not p:
            return
        if "last_up" in info:
            p["last_up"] = info["last_up"]
        p["last_result"] = "ok" if info.get("state") == "ok" else info.get("state", "")
        self.done.add(pid)
        if self.tree.exists(pid):
            idx = self.tree.index(pid) + 1
            self.tree.item(pid, values=self.row_values(idx, p), tags=self.row_tags(p))
        self.update_table_title()

    def highlight(self, pid):
        for iid in self.tree.tag_has("cur"):
            self.tree.item(iid, tags=self.row_tags(self.posts.get(iid, {"id": iid})))
        if pid and self.tree.exists(pid):
            self.tree.item(pid, tags=("cur",))
            self.tree.see(pid)

    def open_selected(self, _e=None):
        sel = self.tree.selection()
        if sel:
            url = self.posts.get(sel[0], {}).get("url")
            if url:
                webbrowser.open(url)

    # ---------- cài đặt
    def fill(self, cfg):
        for k, v in self.vars.items():
            v.set(cfg[k] if isinstance(v, tk.BooleanVar) else str(cfg[k]))

    def read(self):
        return normalize_config({k: v.get() for k, v in self.vars.items()})

    def save(self, quiet=False):
        self.cfg = self.read()
        save_json(CONFIG_FILE, self.cfg)
        self.fill(self.cfg)
        if not quiet:
            self.log("Đã lưu cài đặt")

    def reset_round(self):
        if self.busy():
            messagebox.showinfo("Reset vòng", "Hãy Stop trước khi reset vòng.")
            return
        st = load_json(STATE_FILE, {})
        st["done_round"] = []
        save_json(STATE_FILE, st)
        self.done = set()
        self.refresh_table()
        self.log("Đã reset vòng: tất cả tin coi như chưa up")

    # ---------- trình duyệt
    def busy(self):
        return bool(self.worker and self.worker.is_alive())

    def manual_chrome_alive(self):
        return bool(self.manual_chrome and self.manual_chrome.poll() is None)

    def close_manual_chrome(self):
        """Chrome mở tay (nút Mở trình duyệt) phải đóng trước khi tool điều khiển cùng profile."""
        if not self.manual_chrome_alive():
            return True
        if not messagebox.askyesno("Đóng trình duyệt", "Cửa sổ Chrome của tool đang mở (để đăng nhập tay).\n"
                                                       "Đóng nó để tool bắt đầu chạy?"):
            return False
        subprocess.run(["taskkill", "/PID", str(self.manual_chrome.pid), "/T"], creationflags=NO_WINDOW,
                       capture_output=True)
        for _ in range(20):
            if self.manual_chrome.poll() is not None:
                break
            time.sleep(0.25)
        if self.manual_chrome.poll() is None:
            subprocess.run(["taskkill", "/PID", str(self.manual_chrome.pid), "/T", "/F"], creationflags=NO_WINDOW,
                           capture_output=True)
        time.sleep(1)
        self.manual_chrome = None
        return True

    def open_browser(self):
        if self.busy():
            self.worker.send("show")
            return
        if self.manual_chrome_alive():
            messagebox.showinfo("Mở trình duyệt", "Cửa sổ Chrome của tool đang mở rồi.")
            return
        chrome = find_chrome()
        if not chrome:
            messagebox.showerror("Không thấy Chrome", "Máy chưa cài Google Chrome.")
            return
        os.makedirs(PROFILE_DIR, exist_ok=True)
        self.manual_chrome = subprocess.Popen([chrome, f"--user-data-dir={PROFILE_DIR}", "--profile-directory=Default",
                                               "--no-first-run", "--no-default-browser-check",
                                               "--window-position=0,0", "--start-maximized",
                                               "--hide-crash-restore-bubble", MANAGE_URL])
        self.log("Đã mở Chrome của tool – đăng nhập alonhadat (tick \"Duy trì đăng nhập\") rồi đóng cửa sổ Chrome đó")
        self.update_buttons()

    def hide_browser(self):
        if self.busy():
            if self.browser_state == "hidden":
                self.worker.send("show")
            else:
                self.worker.send("hide")

    # ---------- chạy / dừng
    def run_worker(self, mode):
        if self.busy():
            return
        self.save(quiet=True)
        if mode == "up" and not self.posts:
            if not messagebox.askyesno("Chưa có danh sách", "Chưa có danh sách link bài đăng.\n"
                                                            "Tool sẽ tự lấy link lần đầu rồi up. Tiếp tục?"):
                return
        if not self.close_manual_chrome():
            return
        self.worker = Worker(dict(self.cfg), mode, self.log, lambda s: self.msgs.put(("status", s)))
        self.worker.start()
        self.update_buttons()

    def fetch_links(self):
        self.run_worker("fetch")

    def start(self):
        self.run_worker("up")

    def stop_worker(self):
        if self.busy():
            self.log("Đang dừng... (đóng Chrome)")
            self.worker.stop()
            self.b_stop.enable(False)
            self.st_vars["phase"].set("Đang dừng…")

    def update_buttons(self):
        busy = self.busy()
        self.b_fetch.enable(not busy)
        self.b_start.enable(not busy)
        self.b_stop.enable(busy)
        self.b_reset.enable(not busy)
        self.b_hide.enable(busy and self.browser_state in ("shown", "hidden"))
        self.b_hide.config(text="Hiện trình duyệt" if self.browser_state == "hidden" else "Ẩn trình duyệt")
        self.b_open.config(text="Hiện trình duyệt" if busy else "Mở trình duyệt")
        self.b_open.enable(not self.manual_chrome_alive() or busy)

    def on_close(self):
        if self.busy():
            if not messagebox.askyesno("Thoát", "Tool đang chạy. Dừng và thoát?"):
                return
            self.worker.stop()
            self.worker.join(timeout=15)
        Music.stop()
        self.destroy()

    # ---------- log / trạng thái (thread-safe qua queue)
    def log(self, msg):
        line = f"[{datetime.now():%H:%M:%S %d/%m}] {msg}"
        self.msgs.put(("log", line))
        try:
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass

    def pump(self):
        try:
            while True:
                kind, data = self.msgs.get_nowait()
                if kind == "log":
                    self.append_log(data)
                else:
                    self.set_status(data)
        except queue.Empty:
            pass
        if self.manual_chrome and not self.manual_chrome_alive():
            self.manual_chrome = None
            self.update_buttons()
        self.after(200, self.pump)

    def append_log(self, line):
        ts, _, msg = line.partition("] ")
        tag = ("ok" if msg.startswith("UP OK") or msg.startswith("Lấy được") else
               "err" if ("LỖI" in msg or "DỪNG do" in msg or "CAPTCHA" in msg or "thất bại" in msg or "CHƯA ĐĂNG NHẬP" in msg) else
               "head" if msg.startswith("==") else None)
        self.logbox.config(state="normal")
        self.logbox.insert("end", ts + "] ", "time")
        self.logbox.insert("end", msg + "\n", tag)
        if int(self.logbox.index("end-1c").split(".")[0]) > 3000:
            self.logbox.delete("1.0", "1000.0")
        self.logbox.see("end")
        self.logbox.config(state="disabled")

    def set_status(self, s):
        if "phase" in s:
            self.st_vars["phase"].set(s["phase"])
        if "today" in s:
            lim = self.cfg["max_ups_per_day"]
            self.st_vars["today"].set(f"{s['today']}" + (f" / {lim}" if lim else ""))
        if s.get("remaining") is not None:
            self.st_vars["remaining"].set(f"{s['remaining']:,}".replace(",", "."))
        if "session_ends" in s:
            self.session_ends = s["session_ends"] or 0
            if not self.session_ends:
                self.st_vars["session"].set("-")
        if s.get("wait"):
            self.wait = s["wait"]
        if "posts" in s:
            self.posts = dict(s["posts"])
            self.done = set(s.get("done", []))
            self.refresh_table()
        if s.get("post"):
            self.update_post_row(s["post"])
        if "current" in s:
            self.highlight(s["current"])
        if "browser" in s:
            self.browser_state = s["browser"]
            self.update_buttons()
        if "captcha" in s:
            self.show_captcha_alert() if s["captcha"] else self.close_captcha_alert()
        if s.get("captcha_img"):
            self.show_captcha_image(s["captcha_img"])
        if s.get("captcha_msg") and self.captcha_win is not None:
            self.captcha_note.config(text=s["captcha_msg"] + " – nhập lại mã mới", fg=C["red"])
        if s.get("stopped"):
            self.close_captcha_alert()
            self.session_ends = 0
            self.st_vars["session"].set("-")
            self.highlight(None)
            self.clear_wait("Đã lấy xong link bài đăng" if s.get("mode") == "fetch" and not s.get("error") else "Đã dừng")
            self.browser_state = "closed"
            self.update_buttons()
            if s.get("error"):
                messagebox.showerror("Tool đã dừng", s["error"])

    # ---------- báo captcha
    def show_captcha_alert(self):
        self.close_captcha_alert()
        w = self.captcha_win = tk.Toplevel(self, bg=C["white"], highlightbackground=C["red"], highlightthickness=3)
        w.title("Cần nhập captcha")
        w.attributes("-topmost", True)
        w.resizable(False, False)
        tk.Label(w, text="Alonhadat đang hỏi captcha", bg=C["white"], fg=C["red"],
                 font=(FONT, 13, "bold")).pack(padx=20, pady=(14, 4))
        self.captcha_pic = tk.Label(w, text="Đang lấy hình mã…", bg=C["white"], fg=C["muted"], font=(FONT, 11))
        self.captcha_pic.pack(padx=20, pady=8)
        tk.Label(w, text="Gõ các ký tự trong hình, bỏ qua ký tự bị gạch:", bg=C["white"], fg=C["text"],
                 font=(FONT, 10)).pack(padx=20)
        row = tk.Frame(w, bg=C["white"])
        row.pack(pady=8)
        self.captcha_entry = tk.Entry(row, width=8, font=("Consolas", 22, "bold"), justify="center", bg="#ffffaa",
                                      relief="solid", bd=2)
        self.captcha_entry.pack(side="left", padx=(0, 8))
        self.captcha_entry.bind("<Return>", self.send_captcha)
        self.b_captcha = Btn(row, "Xác nhận", self.send_captcha, bg=C["green"], hover=C["green_h"])
        self.b_captcha.pack(side="left")
        self.b_captcha.enable(False)
        self.captcha_note = tk.Label(w, text="Nhập đúng thì tool tự chạy tiếp", bg=C["white"], fg=C["muted"],
                                     font=(FONT, 9))
        self.captcha_note.pack(padx=20)
        row2 = tk.Frame(w, bg=C["white"])
        row2.pack(pady=(8, 14))
        Btn(row2, "Tắt nhạc", self.stop_music, bg=C["red"], hover=C["red_h"]).pack(side="left", padx=(0, 8))
        Btn(row2, "Hiện Chrome", self.raise_chrome_for_captcha).pack(side="left")
        self.place_captcha_win()
        self.play_music()

    def place_captcha_win(self):
        w = self.captcha_win
        w.update_idletasks()
        w.geometry(f"+{self.winfo_screenwidth() - w.winfo_reqwidth() - 30}"
                   f"+{self.winfo_screenheight() - w.winfo_reqheight() - int(110 * self.ui)}")

    def show_captcha_image(self, b64):
        if self.captcha_win is None:
            return
        self.captcha_photo = tk.PhotoImage(data=b64).zoom(3)  # giữ tham chiếu để ảnh không bị xóa
        self.captcha_pic.config(image=self.captcha_photo)
        self.captcha_entry.delete(0, "end")
        self.b_captcha.enable(True)
        self.place_captcha_win()
        self.captcha_win.lift()
        self.captcha_entry.focus_force()

    def send_captcha(self, _e=None):
        code = self.captcha_entry.get().strip()
        if code and self.busy() and self.b_captcha["state"] == "normal":
            self.b_captcha.enable(False)  # chờ trang trả lời; có hình mới thì mở lại
            self.captcha_note.config(text="Đang gửi mã…", fg=C["muted"])
            self.worker.send("captcha:" + code)

    def raise_chrome_for_captcha(self):
        self.lower()
        if self.busy():
            self.worker.send("show")

    def play_music(self):
        ok = Music.play(self.vars["captcha_music"].get())
        if not Music.playing:
            self.bell()
            self.log("LỖI: không phát được nhạc báo captcha")
        elif not ok:
            self.log("LỖI: không mở được file nhạc đã chọn – dùng nhạc có sẵn")
        self.update_music_button()

    def stop_music(self):
        Music.stop()
        self.update_music_button()

    def update_music_button(self):
        self.b_music.config(text="■ Tắt nhạc" if Music.playing else "♪ Thử nhạc")

    def test_music(self):
        self.stop_music() if Music.playing else self.play_music()

    def choose_music(self):
        path = filedialog.askopenfilename(title="Chọn nhạc báo captcha (bấm Hủy để giữ nguyên)",
                                          filetypes=[("Nhạc", "*.mp3 *.wav"), ("Tất cả", "*.*")])
        if path:
            self.vars["captcha_music"].set(os.path.normpath(path))
            self.save(quiet=True)
            self.log("Nhạc báo captcha: " + os.path.basename(path))
            self.play_music()

    def close_captcha_alert(self):
        if self.captcha_win is not None:
            self.captcha_win.destroy()
            self.captcha_win = None
            self.stop_music()

    @staticmethod
    def fmt_left(sec):
        sec = max(0, int(round(sec)))
        h, r = divmod(sec, 3600)
        m, s_ = divmod(r, 60)
        return f"{h}:{m:02d}:{s_:02d}" if h else f"{m:02d}:{s_:02d}"

    def tick(self):
        now = time.time()
        w = self.wait
        if w:
            label, start, end = w
            self.cd_label.config(text=label)
            if end:
                left = end - now
                self.cd_time.config(text=self.fmt_left(left), fg=C["orange"] if left <= 10 else C["green"])
                if str(self.cd_bar["mode"]) != "determinate":
                    self.cd_bar.stop()
                    self.cd_bar.config(mode="determinate")
                self.cd_bar["value"] = min(1000, max(0, (now - start) / max(1, end - start) * 1000))
            else:
                self.cd_time.config(text="⋯", fg=C["btn"])
                if str(self.cd_bar["mode"]) != "indeterminate":
                    self.cd_bar.config(mode="indeterminate")
                    self.cd_bar.start(15)
        if self.session_ends:
            self.st_vars["session"].set(self.fmt_left(self.session_ends - now))
        self.after(500, self.tick)

    def clear_wait(self, text="Chưa chạy"):
        self.wait = None
        self.cd_bar.stop()
        self.cd_bar.config(mode="determinate")
        self.cd_bar["value"] = 0
        self.cd_label.config(text=text)
        self.cd_time.config(text="")


def enable_dpi_awareness():
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


if __name__ == "__main__":
    enable_dpi_awareness()
    app = App()
    if "--start" in sys.argv:  # tự Start Up tin khi mở (dùng cho Task Scheduler / shortcut)
        app.after(800, app.start)
    elif "--fetch" in sys.argv:  # tự Lấy link bài đăng khi mở
        app.after(800, app.fetch_links)
    app.mainloop()
