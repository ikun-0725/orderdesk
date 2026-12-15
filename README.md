# 折页 OrderDesk

折页是一个采购订单变更审核台。工作人员录入来信后，系统生成变更建议并展示原文依据；审核员确认后更新订单，同时记录处理事件。

![审核工作台](assets/review-desk.png)

## 界面预览

| 审核工作台 | 订单台账 |
| --- | --- |
| ![审核工作台](assets/review-laptop.png) | ![订单台账](assets/order-ledger.png) |

移动端布局：![移动端审核工作台](assets/review-mobile.png)

## 功能

- 录入并查看订单变更来信
- 根据来信生成订单数量或交期的变更建议
- 对照原文查看建议依据，并支持人工修改、确认或驳回
- 在确认时检查订单版本，处理并发变更
- 通过数据库事务保存订单更新、审核决定和事件记录
- 后台任务支持重复投递去重、租约恢复和失败重试

## 技术栈

- 前端：Vue 3、Pinia、Vite
- 后端：Python、FastAPI、SQLAlchemy、Alembic
- 数据库：PostgreSQL
- 运行环境：Docker Compose
- 验证：pytest、Playwright

## 本地运行

需要安装 Docker Desktop，并启用 Docker Compose。

```powershell
docker compose up -d --build --wait
```

打开工作台：<http://127.0.0.1:8310/>

打开 API 文档：<http://127.0.0.1:8310/api/docs>

停止服务：

```powershell
docker compose down
```

默认配置使用本地规则，不需要模型密钥。首次启动会创建虚构订单和示例来信。运行后端测试与迁移检查：

```powershell
./scripts/check.ps1
```

运行浏览器端到端场景还需要 Node.js、npm 和本机 Chrome：

```powershell
./scripts/check.ps1 -Browser
```

## 主要流程

后台提取任务与审核 API 分开运行。任务使用数据库状态和租约管理重试；审批时重新检查请求状态、订单版本和提取轮次，避免过期建议覆盖较新的订单状态。

## 当前范围

示例订单和来信均为虚构数据，来信通过页面录入。项目尚未接入真实邮箱、ERP、库存或支付系统，也没有真实用户和业务指标。默认使用本地规则；远端模型适配器只通过本地模拟接口验证，尚未进行真实模型评测。默认演示身份仅供本机体验，不是生产环境的认证与授权方案。
