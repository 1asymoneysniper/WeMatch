# 变异测试（Mutation Testing）

> 覆盖率只回答「这行有没有被执行」，变异测试回答「这行**写错了**测试抓不抓得到」。

mutmut 会自动对程式码做小幅修改（`<` 改成 `<=`、`and` 改成 `or`、删掉一个参数…），
每个修改后的版本称为一个**变异体（mutant）**，再对它跑测试：

| 结果 | 意义 |
|------|------|
| 🎉 killed | 有测试失败 → 测试抓得到这个错误 |
| 🙁 survived | 测试全过 → 这种错误目前不会被发现 |
| 🫥 no tests | 没有任何测试执行到这段程式码 |

存活者不一定都是缺口：只改 log 文字这类与原码语意等价的变异体，需要人工判读后略过。

## 执行方式

前置需求：

- PostgreSQL + PostGIS、Redis（`docker compose up -d`），且资料库使用者可 `CREATE DATABASE`
- `pip install -r requirements-dev.txt`（含 `mutmut>=3.8`）
- `backend/.env` 已设定 `TEST_DATABASE_URL`

```bash
cd backend

# 全部目标模组（约数小时，不建议放进 CI）
mutmut run --max-children 4

# 只跑特定模组 / 函式（支援 fnmatch 万用字元）
mutmut run "app.services.login_limiter.*"

mutmut results            # 列出存活者
mutmut show <mutant 名称>  # 显示该变异体的 diff
mutmut browse             # 互动式浏览
```

结果存在 `backend/mutants/`（已加入 `.gitignore`），重新执行会跳过已有结果的变异体。
**修改测试或 `only_mutate` 之后请删除 `mutants/`**，否则新加入的模组不会产生变异体。

### API 路由模组

mutmut 会跳过有装饰器的函式，所以 `api/` 模组预设不会产生变异体。
`scripts/mutmut_unwrap_routes.py` 会建立一份 backend 副本，把路由改写成「定义后再注册」：

```bash
cd backend
python scripts/mutmut_unwrap_routes.py /tmp/wematch-api app/api/safety.py app/api/messages.py
cd /tmp/wematch-api && mutmut run --max-children 4
```

## 设定

`backend/pyproject.toml` 的 `[tool.mutmut]`：

| 设定 | 说明 |
|------|------|
| `only_mutate` | 目标模组 |
| `process_isolation = "forkserver"` | 每个 pytest session 都从干净行程 fork，避免单例的 Redis 连线绑在已关闭的 event loop |
| `pytest_add_cli_args` | 载入 `tests/mutmut_isolation.py`：每个 worker 使用独立的测试库 `<測試庫>_mm<slot>` 与 Redis db |
| `pytest_add_cli_args_test_selection` | 整个 `tests/`，排除 `test_rate_limit.py`（slowapi 在 import 时就绑定 Redis db 0，无法隔离） |

需要隔离是因为 mutmut 以多个 worker 平行跑测试，而本专案的测试共用同一个测试库与 Redis，
平行执行会互相删表、杀连线，把变异体误判为 killed。

**检查结果是否可信**：只改 log 文字的变异体不可能被测试抓到，若结果是 killed，代表有测试在随机失败。

## 写测试时要避开的模式

以下测试在覆盖率报告上都算「有测到」，但程式写错也不会失败：

- **没有断言**，或断言包在 `if` 里（`if len(results) > 0: assert ...`）
- **弱断言**：`"***" in 結果`、`"無效" in message`
- **`except Exception: pytest.skip`**：`AssertionError` 也被吞成 skip
- **离边界太远**：25 小时测不出 24 小时的期限、整数分数测不出四舍五入
- **授权只用「完全没有资料的人」测**：要用「自己也有其他配对」的情境
- **时间逻辑没有冻结时间**：要模拟非 UTC 主机，否则 `now()` 与 `now(UTC)` 的错误看不出来
- **不清除的共享状态**：Redis 计数、class 属性
