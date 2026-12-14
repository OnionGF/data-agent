# 元数据知识构建流程

本文说明 `MetaKnowledgeService` 如何读取元数据配置，并分别写入 MySQL、Qdrant 和 Elasticsearch。

## 总体流程

```text
读取 meta_config.yaml
        ↓
查询 dw 数据库，获取字段类型和示例值
        ↓
构建表和字段元数据
        ↓
Qdrant：字段名、描述、别名生成语义向量
        ↓
Elasticsearch：真实字段值生成全文索引
```

入口方法是：

```python
async def build(self, file_path: Path)
```

它会依次执行：

```python
column_infos = await self._save_table_info_to_meta_db(meta_config)
await self._save_column_info_to_qdrant(column_infos)
await self._save_value_info_to_es(column_infos, meta_config)
```

## 1. `_save_table_info_to_meta_db`

该步骤负责读取配置和数仓结构，并构建表和字段的元数据对象。

主要工作：

1. 遍历 `meta_config.yaml` 中配置的表。
2. 创建 `TableInfoMySQL`，记录表名、表类型和表描述。
3. 查询 `dw` 数据库，获取字段的真实数据类型。
4. 查询字段值，作为字段示例。
5. 创建 `ColumnInfoMySql`，记录：
   - 字段名称
   - 数据类型
   - 字段角色
   - 数据示例
   - 字段描述
   - 字段别名
   - 所属表
6. 返回字段元数据列表 `column_infos`，供后续向量索引和全文索引使用。

当前代码中，真正写入 `meta.table_info` 和 `meta.column_info` 的代码仍处于注释状态。因此该方法目前主要负责构建元数据并返回字段列表。

## 2. `_save_column_info_to_qdrant`

该步骤为字段建立语义向量索引，用于把自然语言问题匹配到数据库字段。

例如：

```text
“客户等级” → member_level
“下单金额” → order_amount
“所属地区” → region_name
```

处理过程：

1. 确保 Qdrant 集合 `data-agent-column` 存在。
2. 为每个字段生成多段待嵌入文本：
   - 字段名称
   - 字段描述
   - 每个字段别名
3. 批量调用 Embedding 服务，将文本转换为向量。
4. 将向量和字段元数据写入 Qdrant。

写入 Qdrant 的 payload 包含字段名称、类型、角色、示例、描述、别名和所属表等信息。

该步骤主要用于字段语义检索。

## 3. `_save_value_info_to_es`

该步骤为字段的真实值建立 Elasticsearch 全文索引。

例如，查询：

```text
“华东地区的订单”
```

需要识别其中的具体字段值“华东”。

处理过程：

1. 确保 Elasticsearch 索引 `data-agent-values` 存在。
2. 读取每个字段的 `sync` 配置。
3. 只处理 `sync: true` 的字段。
4. 从数仓表中查询这些字段的去重值，最多 10000 个。
5. 每个字段值生成一个 ES 文档。
6. 使用 IK 分词器写入 Elasticsearch。

写入 Elasticsearch 的文档结构示例：

```json
{
  "id": "dim_region.region_name.华东",
  "value": "华东",
  "type": "varchar(50)",
  "column_id": "dim_region.region_name",
  "column_name": "region_name",
  "table_id": "dim_region",
  "table_name": "dim_region"
}
```

该步骤主要用于字段值全文检索。

## 查询所有字段值

在 Kibana Dev Tools 中查询 `data-agent-values` 的全部数据：

```http
GET /data-agent-values/_search
{
  "size": 1000,
  "track_total_hits": true,
  "query": {
    "match_all": {}
  }
}
```

查询 `region_name` 的全部值：

```http
GET /data-agent-values/_search
{
  "size": 1000,
  "_source": ["value", "column_name"],
  "query": {
    "term": {
      "column_name": "region_name"
    }
  }
}
```

查询具体值“华东”：

```http
GET /data-agent-values/_search
{
  "size": 20,
  "query": {
    "bool": {
      "filter": [
        { "term": { "column_name": "region_name" } },
        { "match": { "value": "华东" } }
      ]
    }
  }
}
```

Elasticsearch 的 `_search` 请求默认只返回前 10 条数据，因此查看全部数据时需要设置 `size`。
