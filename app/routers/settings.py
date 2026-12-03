from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.security import require_roles
from app.db import get_db
from app.models.setting import ModelSetting
from app.schemas.knowledge import ModelSettingSchema

router = APIRouter(
    prefix="/api/v1/settings",
    tags=["模型配置"],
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
    )