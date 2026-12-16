# CO 观测摘录

数据作者 Saverio De Vito（2008）。Air Quality，UCI Machine Learning Repository。DOI 10.24432/C59K5F。许可 CC BY 4.0。

官方数据说明 https://archive.ics.uci.edu/dataset/360/air+quality
公开 CSV 镜像 https://gist.github.com/JulesBelveze/e9997b9b0b68101029b461baf698bd72
许可 https://creativecommons.org/licenses/by/4.0/

提取镜像中 2004-03-10 18:00 至 2004-03-17 17:00 的连续 168 条小时记录，保留原始观测顺序、原时间和 CO(GT) 数值。时间转换为 ISO 格式，未推定时区。CO(GT) 为参考仪器测量的每小时平均 CO 浓度，单位 mg/m³。官方说明定义缺测编码为 -200。摘录不插补或过滤这些编码。

本项目的研究纪要、聚合配置和错误场景为演示而构造。
