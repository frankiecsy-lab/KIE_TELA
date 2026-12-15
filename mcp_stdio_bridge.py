# -*- coding: utf-8 -*-
"""
KIETELA MCP stdio bridge
========================
把只支援 stdio 的 MCP 客戶端(Claude Desktop 等)連到執行中的 KIETELA /mcp 端點。
協定:stdin 逐行讀 JSON-RPC 2.0 訊息 → POST 到 KIETELA → 有 id 的回應寫回 stdout。

用法(客戶端設定):
  {
    "mcpServers": {
      "kietela": {
        "command": "python",
        "args": ["D:\\tela\\KietelaWebUI\\mcp_stdio_bridge.py",
                 "--url", "http://127.0.0.1:17871/mcp"]
      }
    }
  }
"""
import json
import os
import sys
import urllib.request


def main() -> int:
    url = "http://127.0.0.1:17871/mcp"
    if "--url" in sys.argv:
        idx = sys.argv.index("--url")
        if idx + 1 < len(sys.argv):
            url = sys.argv[idx + 1]
    url = os.environ.get("KIETELA_MCP_URL", url)

    def send_error(rid, message: str) -> None:
        try:
            sys.stdout.write(json.dumps(
                {"jsonrpc": "2.0", "id": rid,
                 "error": {"code": -32603, "message": message}}) + "\n")
            sys.stdout.flush()
        except Exception:
            pass

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            body = json.loads(line)
        except Exception:
            continue
        rid = body.get("id") if isinstance(body, dict) else None
        try:
            data = json.dumps(body).encode("utf-8")
            req = urllib.request.Request(
                url, data=data,
                headers={"Content-Type": "application/json",
                         "Accept": "application/json, text/event-stream"})
            with urllib.request.urlopen(req, timeout=900) as resp:
                if resp.status == 202:
                    continue  # notification
                payload = resp.read().decode("utf-8")
            msg = json.loads(payload)
            items = msg if isinstance(msg, list) else [msg]
            outs = [m for m in items if isinstance(m, dict) and "id" in m]
            if outs:
                sys.stdout.write(json.dumps(
                    outs[0] if len(outs) == 1 and not isinstance(msg, list) else msg,
                    ensure_ascii=False) + "\n")
                sys.stdout.flush()
        except Exception as exc:
            send_error(rid, f"kietela bridge error: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())