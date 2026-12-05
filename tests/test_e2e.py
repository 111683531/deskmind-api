import os
import re
from pathlib import Path
import pytest
from playwright.sync_api import expect, sync_playwright

BASE_URL = os.getenv("E2E_BASE_URL", "http://localhost:5173").rstrip("/")
HEADLESS = os.getenv("E2E_HEADLESS", "false").lower() == "true"


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch(headless=HEADLESS, slow_mo=0 if HEADLESS else 250)
        yield b
        b.close()


def login_as(page, username: str, password: str):
    page.goto(f"{BASE_URL}/login")
    page.get_by_placeholder("输入 admin 体验管理员角色").fill(username)
    page.get_by_placeholder("任意 4 位以上测试密码").fill(password)
    page.get_by_role("button", name="登录系统").click()


def test_1_login_and_rbac_guard(browser):
    """用例 1：未登录跳转 + 错密码拦截 + agent 角色 RBAC 菜单与路由隔离"""
    context = browser.new_context()
    page = context.new_page()

    # 1. 未登录访问受保护页 -> 自动跳回 /login（兼容 /tickets 和 %2Ftickets）
    page.goto(f"{BASE_URL}/tickets")
    expect(page).to_have_url(re.compile(r"/login\?redirect=(%2F|/)tickets"))

    # 2. 错密码拦截
    login_as(page, "agent", "wrong_pass_999")
    expect(page.get_by_text("账号或密码错误")).to_be_visible(timeout=5000)

    # 3. 正确登录 agent -> 菜单隐藏“模型与系统配置”，手敲 /settings 被拦回 /dashboard
    login_as(page, "agent", "agent123")
    expect(page).to_have_url(f"{BASE_URL}/dashboard", timeout=8000)
    expect(page.get_by_text("模型与系统配置")).to_have_count(0)

    page.goto(f"{BASE_URL}/settings")
    expect(page).to_have_url(f"{BASE_URL}/dashboard", timeout=5000)
    context.close()


def test_2_knowledge_upload_and_rag_chat(browser, tmp_path: Path):
    """用例 2：上传测试文档 -> 等待异步解析就绪 -> 流式 RAG 问答并命中原文引用"""
    context = browser.new_context()
    page = context.new_page()

    login_as(page, "admin", "admin123")
    expect(page).to_have_url(f"{BASE_URL}/dashboard", timeout=8000)

    page.get_by_text("企业知识库").click()
    expect(page).to_have_url(f"{BASE_URL}/knowledge")

    test_doc = tmp_path / "e2e_refund_policy.txt"
    test_doc.write_text(
        "DeskMind 自动化测试退换货政策：标准测试商品支持 15 天无理由退换货，寄回运费由平台全额承担。",
        encoding="utf-8",
    )
    page.locator('input[type="file"]').set_input_files(str(test_doc))

    doc_row = page.locator(".doc-item", has_text="e2e_refund_policy.txt").first
    expect(doc_row).to_be_visible(timeout=8000)
    expect(doc_row.get_by_text("已就绪")).to_be_visible(timeout=12000)

    page.get_by_placeholder("针对已上传文档提问，按回车发送...").fill("标准测试商品支持几天无理由退换货？")
    page.get_by_role("button", name="发送").click()
    expect(page.get_by_text("参考来源（原文引用）").last).to_be_visible(timeout=15000)
    expect(page.locator(".citation-box").last).to_contain_text("e2e_refund_policy.txt")

    # 兼容中英文确认按钮（确定 / OK）
    doc_row.get_by_role("button", name="删除").click()
    page.locator(".el-message-box__btns .el-button--primary").click()
    context.close()


def test_3_ticket_full_state_machine(browser):
    """用例 3：新建工单 -> AI 草拟 -> 人工接管(待确认) -> 确认关闭 -> 管理员清理"""
    context = browser.new_context()
    page = context.new_page()

    login_as(page, "admin", "admin123")
    expect(page).to_have_url(f"{BASE_URL}/dashboard", timeout=8000)

    page.get_by_text("智能工单").click()
    expect(page).to_have_url(f"{BASE_URL}/tickets")

    ticket_title = "E2E 自动化冒烟测试工单"
    page.get_by_role("button", name="+ 新建工单").click()
    page.get_by_placeholder("例如：知识库上传 Word 报错").fill(ticket_title)
    page.get_by_placeholder("例如：周总监").fill("Playwright 机器人")
    page.get_by_role("button", name="确认创建").click()

    row = page.locator("tr", has_text=ticket_title).first
    expect(row).to_be_visible(timeout=8000)
    expect(row.get_by_text("待处理")).to_be_visible()

    row.get_by_role("button", name="审核/接管").click()
    page.get_by_role("button", name="AI 自动草拟回复").click()
    textarea = page.locator(".el-dialog textarea")
    expect(textarea).not_to_have_value("", timeout=15000)
    page.get_by_role("button", name="人工接管并提交待确认").click()

    expect(row.get_by_text("待确认")).to_be_visible(timeout=8000)
    expect(row.get_by_text("admin")).to_be_visible()

    row.get_by_role("button", name="确认关闭").click()
    expect(row.get_by_text("已关闭")).to_be_visible(timeout=8000)

    row.get_by_role("button", name="删除").click()
    page.get_by_role("button", name="确认删除").click()
    expect(page.locator("tr", has_text=ticket_title)).to_have_count(0, timeout=8000)
    context.close()