import asyncio
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.models.ticket import Ticket


async def main():
    async with AsyncSessionLocal() as db:
        try:
            # 第 1 条：完全合法的新工单
            t1 = Ticket(
                ticket_no="TK-ROLLBACK-001",
                title="如果回滚生效，这条工单绝对不会出现在数据库里",
                customer_name="测试员",
                status="open",
                priority="high",
            )
            db.add(t1)
            await db.flush()  # 写入当前事务缓存（尚未正式提交）
            print("1. 第 1 条合法工单已写入事务缓存...")

            # 第 2 条：故意使用相同 ticket_no（违反 unique 约束，必然报错）
            t2 = Ticket(
                ticket_no="TK-ROLLBACK-001",
                title="故意重复单号触发报错",
                customer_name="测试员",
                status="open",
                priority="high",
            )
            db.add(t2)
            await db.commit()  # 提交时触发 IntegrityError
        except Exception as e:
            await db.rollback()  # 核心动作：整笔事务全部撤销
            print("2. 捕获异常并执行 rollback:", type(e).__name__)

    # 重新开启一个干净会话查库，验证第 1 条确实没有残留
    async with AsyncSessionLocal() as check_db:
        row = (
            await check_db.execute(
                select(Ticket).where(Ticket.ticket_no == "TK-ROLLBACK-001")
            )
        ).scalar_one_or_none()
        print("3. 回滚后数据库查询结果（应为 None）:", row)


if __name__ == "__main__":
    asyncio.run(main())