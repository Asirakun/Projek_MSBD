import asyncio

from crypto.config import get_settings
from crypto.news import NewsStore


async def setup():
    store = NewsStore(get_settings())
    try:
        await store.start(initialize=True)
    finally:
        await store.close()


if __name__ == '__main__':
    asyncio.run(setup())
