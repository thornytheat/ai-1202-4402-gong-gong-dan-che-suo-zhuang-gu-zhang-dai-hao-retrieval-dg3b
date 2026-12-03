> 本地环境准备见 [RUNNING.md](RUNNING.md)。当前执行环境不提供 Docker，不要先尝试 `docker compose`。

# 公共单车锁桩故障代号检索

车桩巡检员提交公共单车锁桩报修报码，服务返回带代号与设备型式的巡检条目。每条建议带有效版本、检索来源和观测状态。控制器代次只能由经核验的向下兼容条目扩展。

## 本地运行

```sh
export PYTHONPATH=src
python3 -m bikedock demo
python3 -m bikedock demo --dirty
python3 -m bikedock demo --shift
python3 -m unittest
pytest -q
```

`demo --dirty` 使用独立的临时库，先查询登记册，再签发含错误行的增量、变更限制与观测值，最后展示变化前后的结果与拒绝原因。

`demo --shift` 演示当班派修卡全流程：先对“已确认卡死桩 / 网关低读数与手持高读数相撞桩 / 缺实测默认延时桩”签发带名额与采信依据的卡；再提交测量冲正（保留原观测与冲正缘由）和晚到实测；随后用新请求编号查新卡（撤回读数不再入卡），并把首张卡按原文回读比对。

## 查询与发布

```sh
python3 -m bikedock seed
python3 -m bikedock maintenance '咬锁报警' --request-id local-example
python3 -m bikedock versions
python3 -m bikedock serve --seed
```

`--input` 可以读取由 `working_register.json` 的 `query` 对象另存的请求。`load` 接收登记、签发、恢复、词典、限制、观测和冲正 JSON（`load reversals reversal.json`）。每次 `maintenance` 响应都带 `dispatch_card`：可直接据此派修的当班卡，含名额占用、风险分级、碰撞采信依据；`python3 -m bikedock card <request_id>` 或 `GET /api/maintenance/dispatch-card?request_id=…` 可在后续版本变化后原样回读已发卡。

## Compose

```sh
docker compose up --build -d
curl -fsS http://127.0.0.1:18201/healthz
curl -fsS http://127.0.0.1:18201/routes
docker compose exec app python3 -m bikedock demo --dirty
docker compose exec app python3 -m unittest
docker compose down
```

使用 `POST /api/maintenance` 提交查询（响应含 `dispatch_card` 派修卡），`GET /api/maintenance/receipt?request_id=…` 回读判断，`GET /api/maintenance/dispatch-card?request_id=…` 原样回读已签发派修卡，`POST /api/maintenance/feedback` 记反馈。变更接口（含 `POST /api/admin/reversals` 测量冲正）需要 `SEARCH_OPERATOR_KEY`。通过 `SEARCH_READER_KEYS` 配置可读取授权条目的身份。两项均由环境注入。查询与管理的字段字典见 [接口与运行数据](docs/SPEC.md)。
