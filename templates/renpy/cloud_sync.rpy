# Cloud Save Sync (WebDAV / Jianguoyun) for PC & Android
# Pure Python stdlib (urllib + zipfile + base64) - works in Ren'Py 8 on PC and Android.

default persistent.cloud_webdav_url = "https://dav.jianguoyun.com/dav/gal2android/saves.zip"
default persistent.cloud_username = ""
default persistent.cloud_password = ""
default persistent.cloud_last_sync = "未同步"

init python:
    import base64
    import io
    import os
    import time
    import urllib.error
    import urllib.request
    import zipfile

    cloud_sync_status = "就绪（支持坚果云等标准 WebDAV）"

    def _webdav_auth_header(username, password):
        token = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
        return f"Basic {token}"

    def pack_saves_to_zip(savedir):
        buf = io.BytesIO()
        count = 0
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            if os.path.isdir(savedir):
                for fname in sorted(os.listdir(savedir)):
                    if fname.endswith(".save") or fname == "persistent":
                        fpath = os.path.join(savedir, fname)
                        if os.path.isfile(fpath):
                            zf.write(fpath, arcname=fname)
                            count += 1
        return buf.getvalue(), count

    def unpack_zip_to_saves(zip_bytes, savedir):
        os.makedirs(savedir, exist_ok=True)
        restored = 0
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            for info in zf.infolist():
                name = os.path.basename(info.filename)
                if not name or not (name.endswith(".save") or name == "persistent"):
                    continue
                target = os.path.join(savedir, name)
                with zf.open(info, "r") as src, open(target, "wb") as dst:
                    dst.write(src.read())
                restored += 1
        return restored

    def _ensure_webdav_parent(url, auth_header):
        parent = url.rsplit("/", 1)[0] + "/"
        req = urllib.request.Request(parent, method="MKCOL")
        req.add_header("Authorization", auth_header)
        try:
            urllib.request.urlopen(req, timeout=10)
        except urllib.error.HTTPError as e:
            if e.code not in (200, 201, 301, 405, 409):
                raise

    def cloud_upload_saves(savedir=None, url=None, username=None, password=None):
        global cloud_sync_status
        savedir = savedir or config.savedir
        url = (url if url is not None else persistent.cloud_webdav_url).strip()
        username = (username if username is not None else persistent.cloud_username).strip()
        password = password if password is not None else persistent.cloud_password

        if not url or not username or not password:
            cloud_sync_status = "请先填写 WebDAV 地址、账号和应用密码"
            return False

        try:
            payload, count = pack_saves_to_zip(savedir)
            if count == 0:
                cloud_sync_status = "本地暂无存档可上传"
                return False
            auth = _webdav_auth_header(username, password)
            _ensure_webdav_parent(url, auth)
            req = urllib.request.Request(url, data=payload, method="PUT")
            req.add_header("Authorization", auth)
            req.add_header("Content-Type", "application/zip")
            with urllib.request.urlopen(req, timeout=15) as resp:
                if resp.status not in (200, 201, 204):
                    cloud_sync_status = f"上传失败：HTTP {resp.status}"
                    return False
            ts = time.strftime("%Y-%m-%d %H:%M:%S")
            persistent.cloud_last_sync = f"上传成功 ({ts}, {count} 个文件)"
            cloud_sync_status = persistent.cloud_last_sync
            return True
        except Exception as exc:
            cloud_sync_status = f"上传异常：{exc}"
            return False

    def cloud_download_saves(savedir=None, url=None, username=None, password=None):
        global cloud_sync_status
        savedir = savedir or config.savedir
        url = (url if url is not None else persistent.cloud_webdav_url).strip()
        username = (username if username is not None else persistent.cloud_username).strip()
        password = password if password is not None else persistent.cloud_password

        if not url or not username or not password:
            cloud_sync_status = "请先填写 WebDAV 地址、账号和应用密码"
            return False

        try:
            auth = _webdav_auth_header(username, password)
            req = urllib.request.Request(url, method="GET")
            req.add_header("Authorization", auth)
            with urllib.request.urlopen(req, timeout=15) as resp:
                zip_bytes = resp.read()
            restored = unpack_zip_to_saves(zip_bytes, savedir)
            if "renpy" in globals() and hasattr(renpy, "loadsave"):
                renpy.loadsave.scan_saved_games()
            ts = time.strftime("%Y-%m-%d %H:%M:%S")
            persistent.cloud_last_sync = f"下载成功 ({ts}, {restored} 个文件)"
            cloud_sync_status = persistent.cloud_last_sync
            return True
        except Exception as exc:
            cloud_sync_status = f"下载异常：{exc}"
            return False


screen cloud_sync_screen():
    tag menu
    modal True
    key "K_AC_BACK" action Return()
    add Solid("#0f141e")
    frame:
        xalign 0.5
        yalign 0.5
        padding (36, 28)
        vbox:
            spacing 16
            text "云存档同步 (WebDAV)" size 30 color "#ffffff"
            text "支持 PC 与 Android 双向同步（推荐坚果云 WebDAV，请使用应用专用密码）。" size 20
            text "状态：[cloud_sync_status]" size 20 color "#ffd166"
            text "最近同步：[persistent.cloud_last_sync]" size 18 color "#a8dadc"

            hbox:
                spacing 12
                text "WebDAV 地址：" yalign 0.5
                input value FieldInputValue(persistent, "cloud_webdav_url") length 120

            hbox:
                spacing 12
                text "账号 / 邮箱：" yalign 0.5
                input value FieldInputValue(persistent, "cloud_username") length 64

            hbox:
                spacing 12
                text "应用密码：" yalign 0.5
                input value FieldInputValue(persistent, "cloud_password") length 64 mask "*"

            hbox:
                spacing 24
                textbutton "上传本地存档到云端" action Function(cloud_upload_saves)
                textbutton "从云端下载覆盖本地" action Function(cloud_download_saves)
                textbutton "返回" action Return()
