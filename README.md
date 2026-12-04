# 榆荫合奏教室

周老师发布练习谱和声部配置，学员用琴台试奏，老师按原触键查阅起音、普通松键及踏板解除。谱版、动作和回放可以在服务重开后查回。服务记录实际发声指令的提交账，不接音频设备。

使用 Python 3.11 标准库。在控制台物化的项目根目录执行完整回归。

```sh
python3 -B check_project.py
```

直接运行样例会创建临时目录和两份 SQLite 库，启动两个真实环回 HTTP 端点，通过它们完成排练、两种迟到踏板次序与结课，并输出逐任次实播结果。

```sh
python3 -B rehearsal_demo.py
```

也可在两个终端分别运行服务。请为两个进程指定不同的库文件。

```sh
python3 -B -m session.http --db console.sqlite3 --port 8041 --sound-url http://127.0.0.1:8042
python3 -B -m sound.http --db sound.sqlite3 --port 8042 --console-url http://127.0.0.1:8041
```

## 琴台与教师端

下表列出 HTTP 方法与 JSON 请求字段。GET 字段使用查询参数，POST 字段在 JSON 对象中。标识和名称使用非空字符串。

| 方法和路径 | 字段 | 成功结果 |
| --- | --- | --- |
| `POST /drafts` | `draft_id`, `rows` | 保存并返回原始稿行 |
| `GET /drafts` | `draft_id` | 原始稿行 |
| `POST /publish` | `draft_id`, `revision_id`, 可选 `rows` | 发行固定谱版并返回 `mapping` |
| `GET /revisions` | `revision_id` | 固定谱版、稿号与映射 |
| `POST /ready` | `console_id`, `revision_id` | 记录该琴台装载的固定版 |
| `POST /start` | `round_id`, `console_id`, `revision_id` | 练习固定绑定与状态 |
| `GET /bindings` | `round_id` | 固定绑定、状态和谱版映射 |
| `POST /action` | `round_id`, `action_id`, `kind`, 键动作另带 `key` | 琴台受理结果；松键返回被松开的原触键号 |
| `GET /deliveries` | `round_id`, `action_id` | 可原样转交的已提交交接消息 |
| `POST /dispatch` | `round_id`, `action_id` | 读取并投递该原动作，再返回发声端回执 |
| `POST /close` | `round_id`, `close_id` | 结课件 |
| `GET /reviews` | `close_id` | 原号结课件 |

`sample_score.json` 可直接提交给 `/publish`。每行含 `key`、`pitch` 和 `part`，音高是 0 至 127 的整数半音编号。布尔、小数、空值、空键位及缺失字段均拒绝。同版键位不得重复，即使重复行内容相同。不同键位可以映射到同一音高。未带 `rows` 的发行使用已存草稿。已发行的版号可用同一稿号和同一编译映射复领，不能覆盖。首次合法发行所带的原行也保存为当前草稿。重新初始化只补建表及索引，保留教师编辑和既有版。

`kind` 为 `press`、`release`、`pedal_down` 或 `pedal_up`。触键号是同轮原按下动作号。物理状态不容许已按键再次按下、松开未按键、连踩或空抬。已有动作同参重试在关轮后也可读取。受理与送达是两个步骤，普通演奏可在每次受理后调用 `/dispatch`，或暂缓送达后按指定次序补送。

## 发声端

| 方法和路径 | 字段 | 成功结果 |
| --- | --- | --- |
| `POST /deliver` | `round_id`, `delivery` | 同轮原动作的当前发声回执 |
| `GET /query` | `round_id`, 可选 `action_id` | 一致的整轮声账，或原动作回执及相关任次的声账 |

`delivery` 使用琴台原样导出的消息。此环回接口供可信琴台交接。声端核对目标轮次、固定版、琴台与原号载荷。以琴台受理先后解释踩踏和松键，以发声端 `event_no` 解释实际事件顺序。按下与松键可乱序到达。若已松键且缺少该任次所需证据，回执与声音显示 `pending`，仍保留原起音。松键先于原按下到达显示 `waiting_press`。抬踏板先到且未核对踩踏则显示 `waiting_capture`。凭排除依据已可确认的声音独立结束。抬踏板只结束该次捕获并已松手的声音；仍按住的键以后以 `key_release` 结束。一个提交有多条结束时按原实播起音序追加。实播结束原因是 `key_release` 或 `pedal_up`。

整轮快照含 `receipts`、`voices` 和 `events`。关账同时核对原受理前缀和发声快照。`unfinished_round` 返回未交接、待核及在响的标识，原轮继续受理，结课号暂时无成品。用同一结课号补办后可反复读回。结课时间线保持实播顺序，声部摘要包含配置的零计数声部和各结束原因计数。

错误响应含 `error` 与 `message`，必要时附 `details`。`400` 表示请求形状错误，`404` 表示未知记录，`409` 表示状态、同号异参、归属或结课冲突，`422` 表示无效的谱或键位，`503` 表示对端暂不可用。对端掉线时可重投原动作或重办结课。两端各自提交，每次合法重投保留已发生的起止序。
