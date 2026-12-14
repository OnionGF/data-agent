from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


class DwMysqlRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_column_types(self, table_name:str) -> dict[str, str]:
        """
        根据表名查询表中所有字段的类型
        :param table_name:
        :return:
        """
        sql = f"show columns from {table_name}"
        result = await self.session.execute(text(sql))

        return { row.Field: row.Type for row in result.fetchall()}

    async def get_column_values(self, table_name: str, column_name: str, limit: int= 10):
        """
        查询字段值
        :param table_name:
        :param column_name:
        :return:
        """
        sql = f"select distinct {column_name} from {table_name} limit {limit}"

        result = await self.session.execute(text(sql))

        return result.scalars().fetchall()
