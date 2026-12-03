import httpx
from app.db import AsyncSessionLocal
from app.models.setting import ModelSetting


def _build_payload(url: str, title: str, content: str) -> dict:
    # 自动适配企业微信 / 钉钉 / 通用 JSON Webhook
    if "qyapi.weixin.qq.com" in url:
        return {"msgtype": "markdown", "markdown": {"content": f"### {title}\n{content}"}}
    if "oapi.dingtalk.com" in url:
        return {"msgtype": "markdown", "markdown": {"title": title, "text": f"### {title}\n{content}"}}
    return {"title": title, "content": content}


async def send_webhook_alert(title: str, content: str, override_url: str | None = None) -> tuple[bool, str]:
    target_url = (override_url or "").strip()
    if not target_url:
        async with AsyncSessionLocal() as db:
            setting = await db.get(ModelSetting, 1)
            target_url = (setting.webhook_url or "").strip() if setting else ""

    if not target_url:
        print(f"[Webhook] 未配置地址，跳过告警推送: {title}")
        return False, "未配置 Webhook 地址"

    payload = _build_payload(target_url, title, content)
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(target_url, json=payload)
            if 200 <= resp.status_code < 300:
                print(f"[Webhook] 推送成功 ({resp.status_code}): {title}")
                return True, f"推送成功 ({resp.status_code})"
            return False, f"目标返回异常状态码 {resp.status_code}"
    except Exception as e:
        print(f"[Webhook] 推送异常: {e}")
        return False, f"请求失败: {e}"