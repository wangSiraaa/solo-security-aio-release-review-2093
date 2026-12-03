# 维护分支修正移植与复核台

这是一个完全虚构、离线运行的校词软件演练场。它用真实 Git 分支、可解压交付包、虚构教室、本地模拟接收柜和签名背书，回答一个问题：

> 主线已审过的修正，维护分支能沿用哪一张发布背书？

答案不是“同名补丁即可沿用”，而是：

1. **只有背书明确覆盖、且实际调用入口的模块/词表/契约哈希完全一致的对象，才能沿用原背书。**
2. 原生重写即使本地输出相同，也不能照签主线背书；必须按该分支的真实入口、依赖和观察行为重验，并签发只覆盖该分支/提交的声明。
3. 原样封存主线组件和词表时，原背书只覆盖哈希一致的原样部分；旧词号兼容层、打包组合和教室行为必须单独复核。兼容层或词表一改版，组合背书须重审。
4. 来源真实只证明包的来历，不证明目标教室所需词表仍在、离线零外传或承诺覆盖完整。

## 一条命令重建全部演练

```sh
python3 -m reviewdesk.cli demo
```

该命令会：

- 从 `main` 创建两个真实维护分支及同名修正/合并记录：
  - `maint/qianzi-native`：千字社，原生实现 + 四位旧词号；
  - `maint/bihe-sealed-component`：碧荷社，原样封存主线 resolver/词表 + 旧词号边界；
  - `trial/swapped-called-impl`：反向演练分支，补丁/合并名相同，但实际入口是未背书的 `mojiao.other_native:resolve`。
- 记录实际入口、函数/模块哈希、全部 `mojiao/**/*.py` 哈希、词表 `list_id/version/hash`、调用方契约和观察行为到哈希链账本 `review-desk/ledger.jsonl`。
- 签发 Ed25519 虚构发布背书到 `review-desk/endorsements/`。
- 构建并签名学校包 `dist/qianzi-school-1.0.0.tar.gz`，安装到 `classrooms/xian-ge-room-01/`。
- 独立把新版词表 `school-promised-modern-2.2.0.json` 加入已安装教室。
- 启动又断开模拟接收柜，完成旧词号离线验收。
- 演练三个反向案例：偷换实际入口、恢复实现后撤走目标词表、本地答案正确但兼容层外传待查词。
- 输出机器报告 `review-desk/reports/final-report.json` 和人读报告 `review-desk/reports/final-report.md`。

学校实际安装的是千字社包；碧荷社路线也会生成 `dist/bihe-sealed-review-1.0.0.tar.gz`，供复核“原样组件背书可继承到哪一个哈希边界”。

## 复核者怎么用发到手里的包

```sh
tar -xzf dist/qianzi-school-1.0.0.tar.gz -C /tmp/review
cd /tmp/review/qianzi-school-1.0.0

python3 verify.py --human
./ww lookup 1001 --human
./ww lookup 1002 --human
```

`verify.py` 会校验：

- `MANIFEST.json` 的 Ed25519 签名；
- 清单内全部文件哈希；
- 包内背书签名。

独立词表更新后，在已安装教室可看到：

```sh
cd classrooms/xian-ge-room-01
./ww wordlists
./ww lookup 1001 --human       # 旧承诺词号仍离线可用
./ww lookup 1004 --human       # 2.2.0 新增且带旧词号
./ww lookup W-NEW-017 --mode old-id
# status=contract_error：新版专用号不在旧词号调用契约内
```

## 查询模拟接收柜

```sh
# 查询登记在内的所有柜
python3 -m reviewdesk.cli cabinet query --all

# 只查某个词是否曾被任何柜收到；有命中时配合 --exit-code-on-hit 返回 1
python3 -m reviewdesk.cli cabinet query --all --word 1002 --exit-code-on-hit

# 直接查询单个柜文件
python3 -m reviewdesk.cli cabinet query --state review-desk/cabinets/leaky-drill.jsonl

# 手动启动一个 HTTP 接收柜
python3 -m reviewdesk.cli cabinet serve \
  --state review-desk/cabinets/manual.jsonl \
  --cabinet-id manual \
  --port 8765
```

## 关键背书

- `END-MAIN-1396`：主线已审 resolver + 指定 2.1.0 词表/契约。
- `CARRY-BIHE-VERBATIM-1396`：仅确认碧荷分支中哈希一致的原样组件/词表可继承主线背书。
- `END-BIHE-COMPOSITION-1396`：只覆盖碧荷分支指定提交上的旧词号边界与组合；`compat_oldid.py`、契约或词表哈希变化即须重审。
- `END-QIANZI-BRANCH-1396`：只覆盖千字社原生分支指定提交、旧词号契约和记录的依赖树；不覆盖其他分支，也不自动覆盖未来词表内容。
- `DELIVERY-XIANGE-1396`：弦歌小学教室的离线覆盖/零接收柜事件验收收据。

## 课堂改卷申诉·盲改席演练（appealdesk）

在复核台/词表演练之上新增了一层"课堂改卷申诉"流程，回答：

> 盲改席拿到一张异议单，应该看到哪个版本的词条解释？

答案是：**举证席从该次考试的实际装包还原、并与原复核台真实查词入口/背书/本地观察交叉对上的"考试当时释义版本"**（本演练为 `school-appeal-gloss-2026Q4@1.0.0` 词号 2013「讲究」的 `FRAG-G2013-V100`）；维护分支上的同名修正 `1.1.0`（同 list_id/词号/查询，2026-12-01 发布）即使可验也不得回溯改判。

作业方式选定**方案一：申诉批临时锁定解释小册 + 预贴连续匿名件号 + 外校教师脱网改卷**（版本哈希入锁，后来的同名修正物理上不入外校包；中途回避可重派册页并防重复改分；短时断联只影响交件同步）。

一条命令重建并核验（含全部单元测试）：

```sh
bash scripts/run_appeal_drill.sh
# 或分步：
python3 -m appealdesk.cli all        # 生成 A/B 两个已装包、考卷/身份库/回避名单/课时，跑四场景+回避+断联
python3 -m appealdesk.cli verify     # 从磁盘复核哈希链、订正联签名、兑现落账、外校脱敏审计
python3 -m appealdesk.cli external-view --anon ANON-0003
```

规定的四个场景与实测结论（机器报告 `appeal-desk/reports/appeal-drill-report.json`，人读报告 `appeal-desk/reports/appeal-drill-report.md`，24 条断言全过）：

1. **S1 同版证据完备、教师无回避**：8 个连续匿名件批次中 ANON-0003（林知夏，`STU-XG-3017`，考试 `EXAM-XG-C3-YW-20261128-P2`，Q-07 作答 B 合于锁定 1.0.0 义项②）改判 +4，签发 `CORR-SLIP-20261203-001`，经原教师周砚秋（`T-XG-01`）在本馆兑现入口验签、按 `case_key` 查回具名身份后落账 **78→82**；重复兑现被拒。
2. **S2 只把考试环境换成不含当时释义的另一已装包 B**（仅含同名修正 1.1.0）且不给历史认定材料：举证席判定 `EVIDENCE_UNRESOLVED_VERSION`（`NO_EXAM_TIME_ELIGIBLE_FRAGMENT`/`ONLY_LATER_CURRENT_VERSION_PRESENT`/`NO_HISTORICAL_DETERMINATION_MATERIAL`），不发联、成绩账零新增——不借现值改原分。
3. **S3 恢复原考试来源，只加入唯一可用教师 EXT-T-101 当次回避**：证据/许可/课时全过，闸门 `GRADER_RECUSED` 拦截，不发订正、不耗课时。
4. **S4 陌生考题（2018「酝酿」）与不同学员入口**：苏晚（`STU-XG-3091`）的 `EXAM-XG-C3-YW-20261130-P1` Q-02 改判 +4，`CORR-SLIP-20261203-002` 经原教师陆明兑现落账 **85→89**。

同批还验证了：EXT-T-102（参与 FRAG-G2015 基础编写）中途临时回避 → PAGE-03 未改件 ANON-0006 重派 EXT-T-103（R2 令牌），回避前旧件 ANON-0005 保留唯一改分记录不被重改；回避教师旧令牌补交被 403、重复件幂等去重；真实 loopback HTTP 停服模拟短时断联，发件箱排队 ANON-0007/ANON-0008（含月底急件），同端口重启后幂等投递成功；4 个外校脱网包经脱敏审计 0 命中（无姓名/学号/考试号/原教师/申诉号/订正联/case_key/1.1.0 痕迹）。

关键产物目录：`appealdesk/`（编排与机制代码，`tests/test_blind_seat.py` 为 12 个端到端/闸门测试）、`appeal-desk/cases/S1..S4/`（证据包、匿名件、锁册、改卷账、订正联、兑现回执）、`appeal-desk/external-packets/`（外校教师实际脱网包）、`appeal-desk/exports/`（可见性审计与样例视图）、`appeal-desk/exams/`（成绩账）、`appeal-desk/vault/`（具名身份库与兑现台账，仅兑现入口可读）、`appeal-desk/ledger.jsonl`（申诉哈希链）。

## 目录

```text
mojiao/                     主线新版运行时与已审 resolver
wordlists/                  初始本地词表（旧表 + 新版 2.1.0）
updates/                    交付后才独立发布的新版词表 2.2.0
contracts/                  调用方约定
lab/overlays/               两个维护分支和反向演练的覆盖件
scripts/bootstrap_branches.py
reviewdesk/                 复核台、账本、签名、探针、模拟柜和编排
bundle-assets/              随包发布的 ww 与 verify.py
classrooms/                 demo 后生成的虚构教室安装
dist/                       demo 后生成的交付包
review-desk/                账本、背书、报告、柜状态和公钥
appealdesk/                 盲改席申诉演练：举证/匿名/锁册/闸门/订正联/兑现/断联同步
appeal-desk/                申诉演练产物：装包 A/B、四场景案件、外校包、成绩账、身份库与报告
tests/test_blind_seat.py    盲改席端到端与闸门测试
```

私钥 `review-desk/publisher-ed25519.key.pem` 仅为本地演练生成，已被 `.gitignore` 忽略；这不是真实发布 CA。
