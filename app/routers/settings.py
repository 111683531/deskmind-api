from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.security import require_roles
from app.core.webhook import send_webhook_alert
from app.db import get_db
from app.models.setting import ModelSetting
from app.schemas.knowledge import ModelSettingSchema

router = APIRouter(
    prefix="/api/v1/settings",
    tags=["模型与告警配置"],
    dependencies=[Depends(require_roles("admin"))],
)


@router.get("/model", response_model=ModelSettingSchema)
async def get_model_setting(db: AsyncSession = Depends(get_db)):
    row = await db.get(ModelSetting, 1)
    if not row:
        return ModelSettingSchema()
    return ModelSettingSchema(
        provider=row.provider,  # type: ignore[arg-type]
        baseUrl=row.base_url,
        modelName=row.model_name,
        apiKey="******" if row.api_key else "",
        temperature=row.temperature,
        webhookUrl=row.webhook_url or "",
    )


@router.put("/model", response_model=ModelSettingSchema)
async def update_model_setting(payload: ModelSettingSchema, db: AsyncSession = Depends(get_db)):
    row = await db.get(ModelSetting, 1)
    if not row:
        row = ModelSetting(id=1)
        db.add(row)

    row.provider = payload.provider
    row.base_url = payload.baseUrl.strip()
    row.model_name = payload.modelName.strip()
    row.temperature = payload.temperature
    row.webhook_url = (payload.webhookUrl or "").strip()
    if payload.apiKey is not None and payload.apiKey != "******":
        row.api_key = payload.apiKey.strip()

    await db.commit()
    await db.refresh(row)
    return ModelSettingSchema(
        provider=row.provider,  # type: ignore[arg-type]
        baseUrl=row.base_url,
        modelName=row.model_name,
        apiKey="******" if row.api_key else "",
        temperature=row.temperature,
        webhookUrl=row.webhook_url or "",
    )


@router.post("/webhook-test")
async def test_webhook():
    ok, msg = await send_webhook_alert(
        "DeskMind 告警通道测试",
        "如果您在群里看到这条消息，说明企业工单 Webhook 告警已配置成功！",
    )
    return {"ok": ok, "message": msg}