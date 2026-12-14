import asyncio
from typing import Optional
from langchain_huggingface import HuggingFaceEndpointEmbeddings
from huggingface_hub import AsyncInferenceClient, InferenceClient

from app.conf.app_config import app_config, EmbeddingConfig


class EmbeddingClientManager:


    def __init__(self, config: EmbeddingConfig):
        self.client:Optional[HuggingFaceEndpointEmbeddings] = None
        self.config = config

    def _get_url(self):
        return f"http://{self.config.host}:{self.config.port}"

    def init(self):
        self.client = HuggingFaceEndpointEmbeddings(
            model=self.config.model
        )
        self.client.client = InferenceClient(base_url=self._get_url())
        self.client.async_client = AsyncInferenceClient(base_url=self._get_url())


embedding_client_manager = EmbeddingClientManager(app_config.embedding)


if __name__ == "__main__":
    # 初始化对象
    embedding_client_manager.init()

    async def test():

        client = embedding_client_manager.client

        text = "你好，我爱中国"

        res = await client.aembed_query(text)

        print(res)

    asyncio.run(test())
