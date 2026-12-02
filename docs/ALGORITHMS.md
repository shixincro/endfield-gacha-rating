# 评分算法总览

**算法总览** · [角色欧非](CHARACTER_SCORING.md) · [武器欧非](WEAPON_SCORING.md) · [规划亏损](PLANNING_LOSS.md) · [导入与账本](RECORD_FORMAT.md) · [角色仿真对照](CHARACTER_SCORE_SIMULATION.md)

六维欧非分别给出角色六星、当期 UP、限定、角色五星、六星武器和当期专武的分数。每轴有自己的参照，越接近 100 表示在该参照下越有利。工具不把六轴相加或取平均。规划亏损另以永久抽为单位展示。

| 读哪一页 | 当前实现 |
| --- | --- |
| [角色欧非](CHARACTER_SCORING.md) | 六星、UP 和限定按 120 保底区、无 120 保底区与加急分别计分，再按各轴实出有效产量合分。限定另算歪 New。五星沿用武库配额反推、冻结基准和正态校准。 |
| [武器欧非](WEAPON_SCORING.md) | 未填潜能时比较固定十池的产出率分布。填写潜能后按实得份数构造参照，用终止矩和正态近似计分。 |
| [规划亏损](PLANNING_LOSS.md) | 分别计算期望亏损、机会亏损和实际亏损。三项的参照停点与资源口径各有定义。 |
| [角色仿真对照](CHARACTER_SCORE_SIMULATION.md) | 24 种抽法、12,288 条合成账本。对照三轴总分、A/B/C 分段、尾部占比和歪 New 修正。 |
| [导入与账本](RECORD_FORMAT.md) | 看哪些数据进入评分，以及漏导、中断、补水位、补图鉴和假设保底如何处理。 |

## 怎样读分数

离散参照可能与实际结果并列。直接比较产出时，把低于实得产出的概率与一半并列概率相加，再乘 100。同产出下比较耗抽时，参照比实际花费越高的概率越大，实际得分就越高。合并分还会受到分段权重和修正项影响。

同一离散分布的中位分位理论均值为 50，分数的累计占比仍可能因并列而偏离均匀分布。实际抽法和参照停手条件不同，也会使均分偏离 50。六轴描述的是账本在指定参照下的表现，真实玩家排名需要有代表性的玩家样本。

应用先校验账本，再生成各轴的 `score`、`status` 和明细或原因。数据不足或冲突时，相关轴保留缺项。比较两份记录时，先确认有效范围、缺项和兼容参照是否一致。

## 当前模块版本

| 模块 | 版本 |
| --- | --- |
| 角色六星、UP、限定 | `character-abc-flat-v6-effective-output-weight` |
| 角色五星 | `five-flat-v1` |
| 武器输入与路由 | `weapon-potential-table-loss-v2-20261104` |
| 武器潜能模型 | `weapon-result-profile-gift-inclusive-normal-1.0` |
| 规划亏损 | `planning-three-losses-v4.0+observed-loss-quantile-v3.0+opportunity-flat-benchmark-water-v6` |
| 下个卡池建议 | `next-banner-advice-v6` |
| 识别证据与账本校验 | `card-boundary-review-v9-xiaoke-20261125` |

动态规划用浮点数递推指定规则下的概率，部分长卷积使用 FFT，部分分位计算只保留所需的概率前缀。超过计算上限时，按各轴的规则报告缺项或走兼容参照。仿真页用伪随机抽卡记录检验分布表现，日常评分按上述模块直接计算。

应用编排入口是 [`service.py`](../tools/gacha_rating_app/service.py)。网页运行方式、数据存储和构建见 [浏览器版说明](BROWSER.md)。
