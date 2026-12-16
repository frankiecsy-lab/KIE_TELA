# -*- coding: utf-8 -*-
"""KIETELA WEBUI 啟動器:找空port、起 FastAPI、開瀏覽器。"""
import logging
import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent

HOST = "0.0.0.0"  # 綁定所有網卡,區網其他裝置也能連入(原本 127.0.0.1 僅本機)


def pick_port(preferred: int = 17871) -> int:
    for p in range(preferred, preferred + 40):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((HOST, p))
                return p
            except OSError:
                continue
    return preferred


def lan_ip() -> str:
    """取得本機區網 IP(僅用於顯示網址,不實際发包)。"""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return ""


def _quiet_win_reset_noise() -> None:
    """Windows asyncio Proactor 的已知噪音:客戶端突然斷線(關分頁/中止請求)時,
    _call_connection_lost 會拋 ConnectionResetError(10054) 並印整段 traceback。
    無害(連線已斷,沒有東西可清理),只過濾這一個簽名,其他 asyncio 錯誤照常顯示。"""
    class _OnlyResetNoise(logging.Filter):
        def filter(self, record: logging.LogRecord) -> bool:
            return "_call_connection_lost" not in record.getMessage()
    logging.getLogger("asyncio").addFilter(_OnlyResetNoise())


def main() -> None:
    _quiet_win_reset_noise()
    no_browser = ("--no-browser" in sys.argv
                  or os.environ.get("KIETELA_NO_BROWSER") == "1")
    port = pick_port()
    os.environ["KIETELA_PORT"] = str(port)
    print("=" * 56)
    print("  KIETELA WEBUI — tela 文生視頻工作台")
    print(f"  WebUI : http://127.0.0.1:{port}")
    print(f"  MCP   : http://127.0.0.1:{port}/mcp")
    ip = lan_ip()
    if ip:
        print(f"  區網  : http://{ip}:{port}  (其他裝置用這個)")
    print("  關閉此視窗即停止服務。")
    print("=" * 56)
    sys.path.insert(0, str(ROOT))
    if not no_browser:
        threading.Timer(1.2, lambda: webbrowser.open(f"http://127.0.0.1:{port}")).start()
    import uvicorn
    from app import app
    uvicorn.run(app, host=HOST, port=port, log_level="warning")


if __name__ == "__main__":
    main()