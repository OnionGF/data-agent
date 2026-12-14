from qdrant_client import AsyncQdrantClient
from qdrant_client.conversions.common_types import VectorParams, PointStruct
from qdrant_client.http.models import Distance

from app.conf.app_config import app_config
from app.models.qdrant.column_info_qdrant import ColumnInfoQdrant


class ColumnQdrantRepository:
    # 定义字段存储向量集合名称
    collection_name = 'data-agent-column'

    def __init__(self, client: AsyncQdrantClient):
        self.client = client

    async def ensure_collection(self):
        """
        确保存储字段向量的集合存在
        :return:
        """
        if not await self.client.collection_exists(collection_name=self.collection_name):
            await self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config=VectorParams(size=app_config.qdrant.embedding_size,distance=Distance.COSINE)
            )


        pass

    async def upsert_embedding(self, ids:list[str], embeddings:list[list[float]], payloads:list[ColumnInfoQdrant], batch_size:int=10):
        """
        存储字段向量到qdrant
        :param ids:
        :param embeddings:
        :param payloads:
        :return:
        """
        ziped=list(zip(ids,embeddings,payloads))
        for i in range(0, len(ziped), batch_size):
            points=[
                PointStruct(
                    id=id,
                    vector=embedding,
                    payload=payload
                )
                for id, embedding,payload in ziped[i:i+batch_size]
            ]
            await self.client.upsert(
                collection_name=self.collection_name,
                points=points
            )