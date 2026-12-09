# 跨会议来源核对

| 来源 | 能核验的内容 | 本轮用途 |
| --- | --- | --- |
| NeurIPS 2026 主会 | 12 月 7 日官方会议程序共 9,275 项活动，按主会论文的 OpenReview ID 去重后有 7,895 篇，含 113 Oral、291 Spotlight、7,491 Poster。与另一份主会名单比对，5,679 个档位相同，1 个冲突，2,215 个在对照库无记录。 | 公开全部分档及冲突。当前匿名投稿接口返回 HTTP 403，提示需要验证。另一份名单只给当前论文链接，缺少带日期的投稿版本和讨论前分数。该届 AUC 留空。[官方程序](https://neurips.cc/static/virtual/data/neurips-2026-orals-posters.json) · [当年审稿手册](https://neurips.cc/Conferences/2026/MainTrackHandbook) · [逐项指纹](../../../data/peer_editions/neurips-2026/manifest.json) · [离线官方栏目快照](neurips-2026/program-provenance.json) |
| NeurIPS 2021 主会 | Re² 归档里可对应 55 Oral、257 Spotlight、1,978 Poster。取每档 40 个登记位置，用匿名初稿和答辩前的独立审稿分，106 篇引言通过输入核对。 | 三档分别比，再对三组档对平均。旧论文有被读者认出的可能，逐条保存识别弃权。[固定源版本](https://huggingface.co/datasets/Daoze/ReviewRebuttal/tree/0171bacee24a9d405792a32231dabcdb3788b365) · [样本和来源统计](../../../data/peer_editions/neurips-2021/manifest.json) |
| TMLR | 初审后的讨论是流程的一部分。全部初评交齐两周后，审稿人才可以交综合推荐，认证也在后续形成。 | 保留为潜在的录用或认证任务。本轮缺少口径相同的早期综合评分锚点。[TMLR 审稿指南](https://www.jmlr.org/tmlr/reviewer-guide.html) |

ICLR 2026 的评语个案来自早期评语公开的次日。官方在 2025 年 11 月 11 日开放讨论，保存评语文字的快照为 11 月 12 日。这个时间点足以区分早期评语与放榜后评语；个别评语在首日内是否已经修订，需要单条版本历史才能判断。用于人类 AUC 的早期分数始终沿用原基准的独立固定快照。[官方时间线](https://iclr.cc/Conferences/2026/AuthorGuide) · [早期评语版本](https://huggingface.co/datasets/davidheineman/iclr-2026/tree/4722a68aee23c0cf5b3543760bbea5cee4b09ffa) · [早期分数来源](../../peer_tier_benchmark/early_provenance.json)
