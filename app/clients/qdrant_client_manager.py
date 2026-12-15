import asyncio
import random
import uuid
from typing import Optional

from aiohttp import payload
from qdrant_client import AsyncQdrantClient, models

from app.conf.app_config import QdrantConfig, app_config

class QdrantClientManager:
    def __init__(self, qdrant: QdrantConfig):
        self.client: Optional[AsyncQdrantClient] = None
        self.config=qdrant

    def _get_url(self):
        return f"http://{self.config.host}:{self.config.port}"

    def init(self):
        self.client = AsyncQdrantClient(
            self._get_url(),
            trust_env=False,
            check_compatibility=False,
        )

    async def close(self):
        await self.client.close()

qdrant_client_manager = QdrantClientManager(app_config.qdrant)

if __name__ == "__main__":
    qdrant_client_manager.init()

    client = qdrant_client_manager.client

    async def test():
        # 1. 检查集合是否存在，不存在则创建
        # if not await client.collection_exists("my_collection"):
        #     await client.create_collection(
        #         collection_name="my_collection",  # 集合名称（类似数据库表名）
        #         # 向量字段配置：10维向量，使用余弦相似度计算
        #         vectors_config=models.VectorParams(size=app_config.qdrant.embedding_size, distance=models.Distance.COSINE),
        #     )

        # 2. 批量插入100个10维随机向量到集合中
        # await client.upsert(
        #     collection_name="my_collection",
        #     # 列表推导式生成100个PointStruct对象（包含ID和随机向量）
        #     points=[
        #         models.PointStruct(
        #             id=uuid.uuid4(),  # 向量唯一标识ID
        #             vector=[ random.random() for _ in range(1024)],  # 生成10维随机向量
        #             payload={"color":"red", "rand_number": uuid.uuid4()}
        #         )
        #         for _ in range(10)
        #     ],
        # )

        # 3. 向量相似度检索：查找最相似的10个向量
        res = await client.query_points(
            collection_name="my_collection",  # 检索的集合名称
            query=[random.random() for _ in range(1024)],  # 10维随机查询向量（type: ignore忽略类型提示）
            limit=10,  # 返回最相似的前10个向量
            score_threshold=0.5  # 相似度得分阈值：只返回得分≥0.5的结果
        )
        # 打印检索结果中的向量点信息（包含ID、向量、得分等）
        print(res.points)

        await client.close()

    asyncio.run(test())
