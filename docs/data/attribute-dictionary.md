# G02 标准属性字典

一期只允许以下 6 个标准比较键。`comparison_key` 必须与 `key` 完全相同。

| 属性键 | 展示名 | 类型 | 标准单位 | 使用规则 |
| --- | --- | --- | --- | --- |
| `memory_capacity_gb` | 显存容量 | number | GB | 区分单卡、模组、整机和聚合容量 |
| `memory_bandwidth_tb_s` | 显存带宽 | number | TB/s | 区分理论峰值、有效值与实测值 |
| `interconnect` | 互联技术 | string | 无 | 保留链路类型、数量和聚合/单链路口径 |
| `power_consumption_w` | 功耗 | number | W | 区分 TDP、TBP、典型与峰值功耗 |
| `compute_precision` | 计算精度支持 | string | 无 | 不把不同精度或稀疏条件的算力混为同一数值 |
| `software_ecosystem` | 软件生态 | string | 无 | 只陈述有来源支持的平台、框架或兼容关系 |

属性值无法可靠统一单位时，应保留原始 `value` 和 `unit`，将
`normalized_value` 设为 `null`，并在 `notes` 中说明口径。缺失属性不得写成 0。

当前具备上述完整六项属性的产品为 NVIDIA H100 SXM、NVIDIA H200 SXM 和
AMD Instinct MI300X。其他产品实体当前只提供经过来源核验的实体简介，不参与
六维数值比较，直到属性级数据补齐。
