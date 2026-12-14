# 元数据知识构建流程

本文说明 `MetaKnowledgeService` 如何读取元数据配置，并分别写入 MySQL、Qdrant 和 Elasticsearch。

## 四个存储分别负责什么

| 存储 | 保存的内容 | 解决的问题 |
|---|---|---|
| MySQL `dw` | 订单、客户、商品、地区等业务数据 | 保存真实业务数据 |
| MySQL `meta` | 表、字段的类型、角色、描述、别名等信息 | 描述数据库结构 |
| Qdrant | 字段名称、描述、别名对应的语义向量 | 判断问题在说哪个字段 |
| Elasticsearch | 字段的真实值及所属表、列 | 判断问题提到了哪个具体数据值 |

例如用户提问：

```text
帮我查华东地区的成交额
```

系统需要完成两种识别：

1. Qdrant 根据语义向量识别：

```text
成交额 → fact_order.order_amount
```

2. Elasticsearch 根据全文索引识别：

```text
华东 → dim_region.region_name
```

因此，Qdrant 用来理解字段含义，Elasticsearch 用来查找数据值。当前项目中的 Elasticsearch 不做向量检索。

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

## 元数据从哪里来

元数据并不是完全从 `dw` 自动生成的，而是由数仓技术信息和业务配置共同组成。

以 `dim_region` 为例：

| 元数据内容 | 来源 |
|---|---|
| 表名、字段名 | `meta_config.yaml` 配置，并对应 `dw` 中的表 |
| 字段类型，如 `varchar(50)` | 从 `dw.dim_region` 查询获得 |
| 字段示例值，如“华东” | 从 `dw.dim_region` 去重查询获得 |
| 表描述、字段描述、字段角色 | `meta_config.yaml` 中配置 |
| 字段别名 | `meta_config.yaml` 中配置 |
| 是否将字段值写入 ES | `meta_config.yaml` 中的 `sync` |

`dw` 提供技术事实，配置文件补充业务含义，`meta` 用于保存整理后的数据库目录。

当前代码不会自动发现 `dw` 中的所有表，而是只处理 `meta_config.yaml` 中配置的表。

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

## 为什么只用 name、description、alias 生成向量

需要区分“用于生成向量的文本”和“保存到 payload 的信息”。

每个字段会根据以下三类文字各生成向量点：

```text
字段名称 name
字段描述 description
每个字段别名 alias
```

例如 `region_name` 会生成：

```text
region_name
订单所属的大区名称，如华东、华南等。
地区
区域
大区
```

这三类文字直接表达字段的业务语义，最接近用户的自然语言表达。

其他信息不生成向量，但会完整保留在 payload 中：

- `type`：属于技术类型，不表达业务语义。
- `role`：更适合作为结构化过滤条件。
- `table_id`：用于定位字段所属的表。
- `examples`：属于实际数据值，适合在 Elasticsearch 中检索。
- `alias`、`description` 等也会保留在 payload 中，便于召回后继续使用。

每个向量点都会携带相同的完整字段 payload，因此向量检索命中后不会丢失字段信息。

## 向量转换发生在哪里

Qdrant repository 只负责保存向量，向量转换在 Service 中完成：

```text
MetaKnowledgeService._save_column_info_to_qdrant
    ↓
embedding_client.aembed_documents(batch)
    ↓
本地 TEI 模型服务执行推理
    ↓
返回 1024 维向量
    ↓
ColumnQdrantRepository.upsert_embedding
    ↓
写入 Qdrant
```

关键调用位于 `MetaKnowledgeService._save_column_info_to_qdrant`：

```python
batch_embeddings = await self.embedding_client.aembed_documents(
    batch_embedding_texts
)
```

实际模型计算由本地 Text Embeddings Inference 服务完成，配置为：

```text
模型：BAAI/bge-large-zh-v1.5
地址：http://127.0.0.1:8081
```

Repository 收到的是已经生成的 `embeddings`，它只构造 `PointStruct(vector=embedding)` 并调用 Qdrant 写入。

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

## `column_infos` 数据结构

`column_infos` 是一个 `list[ColumnInfoMySql]`。每个元素描述一个数据库字段。

以 `dim_region` 为例，列表中的对象类似：

```python
column_infos = [
    ColumnInfoMySql(
        id="dim_region.region_id",
        name="region_id",
        type="varchar(20)",
        role="primary_key",
        examples=["R001", "R002", "R003", "R004", "R005", "R006"],
        description="地区唯一标识。",
        alias=["地区ID", "区域ID"],
        table_id="dim_region"
    ),
    ColumnInfoMySql(
        id="dim_region.province",
        name="province",
        type="varchar(50)",
        role="dimension",
        examples=["广东省", "浙江省", "四川省", "北京市", "上海市", "湖北省"],
        description="订单所属的省份名称。",
        alias=["省份", "省", "所在省份"],
        table_id="dim_region"
    ),
    ColumnInfoMySql(
        id="dim_region.region_name",
        name="region_name",
        type="varchar(50)",
        role="dimension",
        examples=["华南", "华东", "西南", "华北", "华中"],
        description="订单所属的大区名称，如华东、华南等。",
        alias=["地区", "区域", "大区"],
        table_id="dim_region"
    )
]
```

这个列表会用于 Qdrant 向量构建。字段的 `name`、`description` 和 `alias` 会被转换为向量，完整对象会作为 payload。

## `value_infos` 数据结构

`value_infos` 是一个 `list[ValueInfoEs]`。`ValueInfoEs` 是 `TypedDict`，运行时每个元素就是普通字典。

一个字段值生成一个字典，并且只处理配置中 `sync: true` 的字段：

```python
value_infos = [
    {
        "id": "dim_region.province.广东省",
        "value": "广东省",
        "type": "varchar(50)",
        "column_id": "dim_region.province",
        "column_name": "province",
        "table_id": "dim_region",
        "table_name": "dim_region"
    },
    {
        "id": "dim_region.region_name.华东",
        "value": "华东",
        "type": "varchar(50)",
        "column_id": "dim_region.region_name",
        "column_name": "region_name",
        "table_id": "dim_region",
        "table_name": "dim_region"
    },
    {
        "id": "dim_region.country.中国",
        "value": "中国",
        "type": "varchar(50)",
        "column_id": "dim_region.country",
        "column_name": "country",
        "table_id": "dim_region",
        "table_name": "dim_region"
    }
]
```

`region_id` 的 `sync` 为 `false`，因此不会为 `R001`、`R002` 等值生成 `value_infos`。

两者的区别：

```text
column_infos：一个字段一条记录，用于建立字段语义索引
value_infos：一个字段值一条记录，用于建立字段值全文索引
```

## 在 Qdrant 中查看数据

字段语义向量写入的集合名是：

```text
data-agent-column
```

查看集合状态：

```bash
curl http://127.0.0.1:6333/collections/data-agent-column
```

查看 Point 和 payload：

```bash
curl -X POST http://127.0.0.1:6333/collections/data-agent-column/points/scroll \
  -H 'Content-Type: application/json' \
  -d '{
    "limit": 10,
    "with_payload": true,
    "with_vector": false
  }'
```

设置 `"with_vector": true` 可以查看实际的 1024 维向量。

需要注意：`indexed_vectors_count` 表示已经加入 HNSW 索引的向量数量，不等同于 `points_count`。当前数据量低于默认的 `10000` 索引阈值时，可能出现：

```text
points_count: 490
indexed_vectors_count: 0
```

这表示向量已经存储，只是尚未构建 HNSW 图索引；数据仍可通过精确扫描完成检索。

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

## 完整智能问数流程

当前仓库主要实现知识库构建。后续完整问答流程可以按照以下方式衔接：

```text
用户问题
    ↓
Qdrant：召回相关字段
Elasticsearch：召回相关字段值
MySQL meta：读取表、字段和示例信息
    ↓
把相关表结构、字段和值交给大模型
    ↓
生成 SQL
    ↓
在 MySQL dw 中执行 SQL
    ↓
返回查询结果
```

这样只需要把与问题最相关的表和字段交给大模型，不需要一次提供整个数仓结构，可以降低上下文长度并提高生成 SQL 的准确性。
