# 墨污 · 古董钢笔笔囊出墨斑迹凝集排检

墨岸修复台接收同批九支钢笔，登记笔囊年代和墨液来源。旧手工做法按颜色分组，可能把不同年代笔囊混洗、仍有敞口旧墨上架，也容易把一次失败的快洗误记为已交接。系统保存实物序号与封袋，把斑迹分组与材料兼容规则合并，监督逐位置复测后释放工作台。演示数据均为合成数据。

| 角色 | 能力 |
|---|---|
| operator | 录笔、光学斑、旧墨封条，运行聚类，编排水洗架并登记复测 |
| admin | 审计与独立交接签发 |
| viewer | 查接修、模型分组和架位证据 |

## 一班剧本

1. 09:00 查看 `INKBANK-B4` 接修记录与古式 `BENCH-V` 架位。
2. 09:08 按台架传感器抄 `INKLOG-01.csv` 和 `INKLOG-02.csv`，两点墨密约 0.35、0.32。
3. 09:15 核查旧墨封袋。未封的 `PEN-05` 需要隔离处理。
4. 09:20 估计两组墨斑，较窄渗透组有多个年代和墨源。
5. 09:25 按实际兼容性只编同年代同墨源的 `SPOT-01`、`SPOT-02` 至古式架。
6. 09:34 架位一编号样卡仍有 0.16 的墨密，登记复洗。
7. 09:42 两孔量到 0.03、0.04 且均通过，主管独立签交接。
8. 09:45 签发释放古式工作台，接下一批。

## 运行

```sh
cp .env.example .env
docker compose config --quiet
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
```

用 `docker compose port gateway 80` 找网关，`GET /health` 健康检查，`GET /openapi.json` 为契约。 `POST /auth/login` 接收 `username`、`password`。后续带 Bearer Token。默认账号 `admin`、`operator`、`viewer`，依次使用 `admin-wangxu-demo`、`operator-wangxu-demo`、`viewer-wangxu-demo`。

`GET /repair-intake` 查实物和封袋，`POST /blot-cluster-jobs` 计算待排组，`GET /jobs/{id}` 查任务。通过 `/rinse-batches` 指定样斑和台架，用 `/rinse-batches/{code}/members/{speckle}/specimens` 复验，主管在 `/rinse-batches/{code}/handoff` 签交接。`GET /sampling-ledgers` 与 `/sampling-ledgers/{ledger_no}` 查取样册、在册余样及每次取样的配额取舍。

| 组件 | 职责 |
|---|---|
| Python 3.12 / FastAPI | 接修、隔离、编排和验收 |
| NumPy / scikit-learn | 周期色角、标准缩放、Ward 聚类 |
| PostgreSQL | 封袋、笔囊、实物和交接 |
| Redis | worker 心跳 |
| Nginx | API 网关 |
| Docker Compose | 五服务部署和健康检查 |

`.env.example` 保存三端口、数据库和令牌配置。初次自动 seed 可覆盖 `DEMO_ADMIN_PASSWORD`、`DEMO_OPERATOR_PASSWORD`、`DEMO_VIEWER_PASSWORD`，`SEED_DEMO=false` 禁用。进入 `backend/` 安装 `requirements.txt`，配置 `DATABASE_URL`、`REDIS_URL`、`JWT_SECRET`、`PROJECT_ID` 后启动 `uvicorn main:app` 和 `python -m core.queue_worker`。

## 分组

墨密、色角正余弦、渗透宽度和轮廓长标准化后，使用 Ward 凝聚聚类拟合待洗样斑。按组内中位渗透宽度赋稳定编号，记录训练 SHA-256 及最后合并距离。至少需要六件与足够差异；聚类只是编架条件。年代、墨类、封袋、台架容量独立检验。复测以原斑四分之一和 0.08 两者中较严的阈值判定。

## 取样册轮选

待分组的墨斑先登记入取样册（`sampling_ledgers`），再由拟合任务按制度轮选，规则集中在 `domain/sampling_allocation.py` 与 `domain/sampling_ledgers.py`：

- 每次拟合从册中余样取满 300 斑，不足 300 就全取（仍受墨类保底约束）。
- 各寄修批（`owner_lot`）入选占比与余样占比之差不超过 5 个百分点，按最大余数法分配整数席次。
- 每种墨类（`ink_family`）至少留一支不入选；占比低于 10% 的稀有墨类保留半数（向上取整），分余席时同时兼顾批次配额与稀有墨类留样。
- 每次取样把各批配额、实际入选、占比偏差与全部取舍写入 `fitting_draws.decision`，作业结果可查。
- 同一册用过的斑不再取；一把事务级顾问锁串行化取样，两班同时提交也错开取样、互不重叠。
- 拟合失败后在独立事务恢复该批样的轮选资格（条目置 `restored`、取样记录置 `restored`），任务标记失败，可重新提交。
- 一册开始取样后只出不进，新收笔的墨斑登记进下一册；在册余样少到不足六件拟合时，整册余样转入下一册并封存旧册，转册独立提交、不因随后失败而回滚。

`backend/domain/` 含接修、聚类、兼容和复测，`backend/migrations/` 定义实物状态。 `Era`、`InkFamily`、`WashResult` 定义于 `domain/contracts.py` 与迁移 010/030。MIT License，见 [LICENSE](LICENSE)。
