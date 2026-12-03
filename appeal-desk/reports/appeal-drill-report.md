# 盲改席·课堂改卷申诉演练报告

- 演练编号：`APPEAL-BLIND-SEAT-DRILL-20261203`
- 生成时间：`2026-12-03T22:01:40+00:00`
- 总判定：**全部断言通过 ✅**（24/24）

## 一、盲改席应该看到哪个版本的词条解释？

> 盲改席应看到的是举证席从该次考试‘实际装包’还原并哈希锁定的考试当时释义版本：本案为 school-appeal-gloss-2026Q4@1.0.0 中旧词号 2013‘讲究’的 FRAG-G2013-V100；它以去名匿名件 + 锁定小册页到达盲改席/外校教师。不是提交时的在线现行版，也不是维护分支 maint/gloss-2013-same-name-fix 的同名修正 1.1.0。

判定链条：原复核台从教室真实查词入口 `mojiao.native_legacy:resolve` 与背书 `END-QIANZI-BRANCH-1396`（签名验真、入口/契约哈希与背书覆盖一致）对到所用词表 `school-appeal-gloss-2026Q4@1.0.0` 与考试当天本地观察；举证席再从**实际装包 A** 还原争议词 2013 的释义片段 `FRAG-G2013-V100` 并锁哈希。维护分支 `maint/gloss-2013-same-name-fix` 的同名修正 1.1.0（同 list_id/词号/查询）发布于 2026-12-01，晚于 2026-11-28 考试，**不得用来改判**。

## 二、选定作业方式：方案一（锁定小册 + 连续匿名件号 + 外校脱网改卷）

- 版本哈希入锁，后来的同名修正 1.1.0 物理上无法进入外校改卷视野，直接落实‘不能拿后来的解释改判’；
- 脱网包 + 连续匿名件号使外校教师可在断联时照常改卷，短时断联只影响交件同步，不阻塞改卷；
- 派页/指派令牌与唯一改卷账本使中途临时回避可精确重派未改册页并审计旧件不被重复改分；
- 盲改席只消费去名件；具名身份与成绩落账集中在本馆兑现入口，职责分离可验证。

与方案二的对照：每次请求在线取现行抽取与件号：到岗变化灵活、不预先占用未签到人课时；但线路中断时本月底最后一份急申诉的抽取与改卷都要等待（见 disconnect.mode_b_contrast_probe）。

## 三、四个规定场景的核验结果

| 场景 | 处置状态 | 未改分/发联原因 | 订正实际落点 |
| --- | --- | --- | --- |
| S1 同版证据完备、无回避 | `CORRECTION_ISSUED_AND_REDEEMED` | 无；证据 `EVIDENCE_COMPLETE_SAME_VERSION`，锁定 1.0.0 `FRAG-G2013-V100` | **林知夏（STU-XG-3017）的 EXAM-XG-C3-YW-20261128-P2**，Q-07 78 → 82（题项 0→4，Δ+4），订正联 `CORR-SLIP-20261203-001` 经原教师周砚秋在本馆兑现入口兑现 |
| S2 换不含当时释义的已装包 B、无历史材料 | `NOT_GRADED_EVIDENCE_VERSION_UNRESOLVED` | 证据阻断：`SUBMITTED_PACKAGE_HAS_NO_EXAM_TIME_ELIGIBLE_FRAGMENT, ONLY_LATER_CURRENT_VERSION_PRESENT, NO_HISTORICAL_DETERMINATION_MATERIAL`；包内只有后来的 1.1.0 现值，禁止借值改分；成绩账事件数 2→2（未动） | 无订正、无订正联 |
| S3 恢复原来源 + 唯一可用教师当次回避 | `NOT_GRADED_RECUSAL_NO_ELIGIBLE_GRADER` | 闸门拦截：`GRADER_RECUSED` —— 唯一/当值教师 EXT-T-101 处于临时回避 RECUSE-S3-SOLE-GRADER-EXT-T-101：该申诉当次唯一可用教师 EXT-T-101 当天参与同一笔基础编写，临时判定回避；证据本身 `EVIDENCE_COMPLETE_SAME_VERSION`、许可/课时均通过；不发联、不耗课时（0） | 无订正 |
| S4 陌生考题 + 不同学员入口 | `CORRECTION_ISSUED_AND_REDEEMED` | 无；2018‘酝酿’锁定 1.0.0 `FRAG-G2018-V100` | **苏晚（STU-XG-3091）的 EXAM-XG-C3-YW-20261130-P1**，Q-02 85 → 89（题项 0→4，Δ+4），订正联 `CORR-SLIP-20261203-002` 经原教师陆明兑现 |

### 订正落到谁的哪次考试（兑现入口回执）

- **S1**：林知夏（STU-XG-3017，XIAN-GE-ROOM-01）→ 考试 `EXAM-XG-C3-YW-20261128-P2`《弦歌小学三年级语文·字词与释义单元测（11月28日第2场）》题项 `Q-07`；分数 78 → 82（题项 0→4，Δ+4）；兑现人 周砚秋（T-XG-01）；回执 `REDEEM-CORR-SLIP-20261203-001`；账册 `appeal-desk/exams/EXAM-XG-C3-YW-20261128-P2.json`
- **S4**：苏晚（STU-XG-3091，XIAN-GE-ROOM-01）→ 考试 `EXAM-XG-C3-YW-20261130-P1`《弦歌小学三年级语文·陌生词义随堂测（11月30日）》题项 `Q-02`；分数 85 → 89（题项 0→4，Δ+4）；兑现人 陆明（T-XG-02）；回执 `REDEEM-CORR-SLIP-20261203-002`；账册 `appeal-desk/exams/EXAM-XG-C3-YW-20261130-P1.json`

### 尚未改分的两类原因（汇总）

- **证据版本不可还原（S2）**：提交环境 B 是另一已装包，只含维护分支同名修正 1.1.0（发布晚于考试、片段哈希与考试当天观察不一致），又未附原复核台历史认定材料；举证席给不出考试当时释义，盲改席按规则终止，`adjudication_allowed=false`。
- **回避导致无合格改卷人（S3）**：原考试来源与证据均恢复完备，但该次唯一可用教师 EXT-T-101 在盲改席独立持有的回避名单中（当天参与同一笔基础编写）；许可与课时闸门通过仍不得发订正。
- 此外批次内另有 7 件（S1 批 8 件中除 ANON-0003 外）与 1 件（S4 批 ANON-1002）匿名件经锁定 rubric 复核后维持原判（作答与锁定释义不符或原判已正确），属申诉未获支持，不是流程拦截。

## 四、临时回避：册页重派与防重复改分

- 回避教师：`EXT-T-102`（顾长卿，参与 FRAG-G2015-V100 基础编写）。
- 重派未改册页/件：`['ANON-0006']` → 备份教师 EXT-T-103，新令牌 `ASSIGN-BATCH-20261203-A-PAGE-03-EXT-T-103-R2`。
- 回避前已改旧件 ANON-0005：保留 EXT-T-102 唯一一笔改卷记录，**未被重复改分**；审计结果：
  - ANON-0005: 回避教师行 ['GRADE-BATCH-20261203-A-ANON-0005']，他人行 []，not_regraded=True
- 负向探针：回避后用 T-102 旧令牌补交 ANON-0006 被 HTTP 摄入层 403 拒绝；同一 ANON-0003 重复交件返回 `duplicate=true`，`grades.jsonl` 仍为每事件一笔。
- 批次审计：8 笔改卷 / 8 个不同匿名件，重复件 {}。

## 五、短时断联演练（真实 loopback HTTP 停服/重启）

- 断联时点：`2026-12-03T22:01:41+00:00`；停服后健康检查、`/extract/2013` 在线抽取、交件均得到 `NETWORK_UNAVAILABLE`（真实 ConnectionRefused）。
- 断联窗口约 0.353 秒；发件箱在断网时 flush 结果：network_down=True，排队 ['GRADE-BATCH-20261203-A-ANON-0007']。
- 同端口重启后重投：delivered=['GRADE-BATCH-20261203-A-ANON-0007', 'GRADE-BATCH-20261203-A-ANON-0008']，rejected=0；月底急件 ANON-0008 脱网期间已按锁定小册完成改卷，仅同步等待。
- 方案二对照：本月底最后一份急申诉在方案二下必须等线路可用才能取版本/件号并改卷；方案一锁册已在本地，改卷未中断

## 六、外校真正可见内容（审计结论）

- 外校脱网包数量：4；整体审计 `ok=True`。
  - `BATCH-20261203-A/EXT-T-101`：14 个文本文件，禁用命中 0，MANIFEST 自洽=True，ok=True
  - `BATCH-20261203-A/EXT-T-102`：9 个文本文件，禁用命中 0，MANIFEST 自洽=True，ok=True
  - `BATCH-20261203-A/EXT-T-103`：13 个文本文件，禁用命中 0，MANIFEST 自洽=True，ok=True
  - `BATCH-20261203-B/EXT-T-103`：9 个文本文件，禁用命中 0，MANIFEST 自洽=True，ok=True
- 可见内容仅限：锁定的 1.0.0 释义片段（带 fragment 哈希、senses、rubric 依据）、连续匿名件号、题面/选项/匿名作答、判分表模板与签章锁。
- 不可见：学员姓名/学号、学校、考试编号、原教师、原分数、申诉号、case_key、订正联，以及 1.1.0 同名修正的版本号/分支/片段。样例见 `appeal-desk/exports/external-view-ANON-0003.md` 与 `external-view-ANON-1001.md`。

## 七、课时、账本与复现

- 课时：周期上限 20 份，本次消耗 10（批次 A 8 + 批次 B 2）；S3 被拦截不消耗，其独立席位状态仍为 0/20。
- 申诉哈希链：`{'ok': True, 'records': 12, 'head': '62b75ba31375b9fdc2ffc53e6f11e86fb4b9300e3920a6c7c9704e03e5bc45c9'}`；报告 JSON：`appeal-desk/reports/appeal-drill-report.json`。

```sh
python3 -m appealdesk.cli all        # 重建素材并跑完整演练
python3 -m appealdesk.cli verify      # 从磁盘复核账本/签章/审计/报告断言
python3 -m appealdesk.cli external-view --anon ANON-0003
python3 -m unittest tests.test_blind_seat -v
```

## 八、断言清单

- [x] S1 证据完备：2013 锁定为考试当时 1.0.0/FRAG-G2013-V100
- [x] 装包 A 含全部 5 个可开放 1.0.0 片段
- [x] 交件成功 ANON-0001
- [x] 交件成功 ANON-0002
- [x] 交件成功 ANON-0003
- [x] 交件成功 ANON-0004
- [x] 交件成功 ANON-0005
- [x] 回避教师旧令牌补交被拒（403 ASSIGNMENT_INVALID/RECUSED）
- [x] 同一匿名件重复交件被幂等去重
- [x] 重派件 ANON-0006 由 T-103 新令牌成功摄入
- [x] 断联期间交件/在线抽取均不可用且发件箱排队
- [x] 恢复后发件箱全部投递且无重复
- [x] 批次 A 审计：8 件各一笔、无重复、rubric 全一致、旧件未被重改
- [x] 课时闸门：批次 A 8 份复核消耗后余额正确（20→12）
- [x] S1 订正联签章有效
- [x] S1 真订正落到林知夏 STU-XG-3017 的 EXAM-...20261128-P2，78→82
- [x] S1 订正联重复兑现被拒
- [x] S2 换包且无历史材料：版本不可还原，拒绝借 1.1.0 现值改分，成绩账无新增
- [x] S3 证据/许可/课时均通过，但唯一可用教师回避 → 不得发订正、不耗课时
- [x] S4 陌生考题 2018 锁定 1.0.0/FRAG-G2018-V100
- [x] S4 批次 B 审计通过（陌生考题入口）
- [x] S4 不同学员苏晚的陌生考题订正落到 EXAM-...20261130-P1，85→89
- [x] 外校包审计：所有包仅含锁定 1.0.0 片段与匿名件，无具名/后来版本泄漏
- [x] 申诉哈希链完整
