# 单声道示范接奏

## 开轮与投递

琴台先沿原入口发行并装载固定谱版。试用轮的 `POST /start` 请求示例为 `{"round_id":"trial","console_id":"desk","revision_id":"score-1","solo_demo":{"low_key":"C4","demo_key":"E4"}}`。`solo_demo` 省略时沿用普通轮。两个键必须来自该固定版的不同声部。试用选择与开轮绑定固定，同轮号改参按原接口返回 409。

沿 `/action` 受理原 `press` 和 `release`，沿 `/dispatch` 投递；也可按原 `/deliveries` 和 `/deliver` 转交。琴台先受理首个低音按键，随后受理唯一一次示范按键。示范键按住期间低音可松开和重按。示范键松开后只可松开尚按住的低音。示范先到时可以等首低音按键，示范松键先到时可以等示范起音，原号可继续投递。试用轮的迟到低音按键不得插到示范声段里。低音松键先送达时，迟到的原按键不能补起已失格的低音。

## 查声与结课

试用轮在发声端 `GET /query?round_id=trial` 返回整轮实播 `events`、`solo_policy` 和 `resume_status`。查单个原动作仍可带 `action_id`。`solo_policy` 的 `original` 表示续原，`current` 表示随手，服务统一采用其中一种。`resume_status` 的 `before_release` 表示示范尚未实际结束，`pending` 表示示范已结束而合格低音仍缺原按键，`played` 表示已经接奏，`skipped` 表示本次接奏已结清且未出声。

边沿沿用原 `event_no`、`kind`、`touch_id`、`key`、`pitch`、`part`、`action_id` 和 `reason`，另带 `segment_no`。同一原触键首段为 1，接回同一触键的续段为 2，同键另一次触键从自己的 1 开始。一次声段的开始与结束使用相同段号。`action_id` 是该边沿所凭的原动作号。示范按键是截声的出处，截声原因是 `demo_cut`。接奏依据是示范松键，所以即使后补的低音按键让接奏得以实办，接奏起音仍列原示范松键号。实际低音松键结束实响时，原因沿用 `key_release`。

试用轮用 `/close` 核齐原动作、待核结果和实响后签件。未核齐按原接口返回 409。同一结课号在条件齐备后可补办。签件 `timeline` 保存实播边沿原序，`unheard_touches` 列终局未出声的原触键号。`GET /reviews` 按原结课号复领。

## 请求场景

用样例谱的 C4 作低音、E4 作示范。琴台受理 L 按下、H 按下、RH 松开 H、RL 松开 L。按原顺序投递时，可听顺序为 L 首响、L 截声、H 起音、H 结束、L 续响、L 结束。若先投递 RL 再投 RH，H 结束后应保持静音。

若琴台把低音松键 R1 和同键新按 L2 插在 H 与 RH 之间，则最后的 RL 松开 L2。声端先收 L、H、RH，两种口径均须结束 H。续原保持静音。随手在 L2 尚未交接时显示待核。补交 L2 且未交 RL 时只响 L2，R1 的迟报不结束 L2。若 RL 已先交，补到 L2 仍保持静音。待原动作都已交接、声音都已结束，再查签件是否保留同次示范的实际边沿与未响任次。

## 运行

`.pointwise-runtime.json` 登记 API 启动、原样例和原回归。启动后访问琴台的 `/health` 可得到就绪状态及发声服务地址。也可按 README 分别启动两个原服务。`python3 -B solo_scenarios.py baseline` 复演初始树的普通轮与试用入口缺口。实现试用后，`python3 -B solo_scenarios.py feature` 经两个环回服务核对上述场景、同库重开及结课复领，断言失败时进程返回非零。
