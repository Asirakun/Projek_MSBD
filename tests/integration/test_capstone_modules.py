import asyncio
import os
import re
from datetime import UTC, datetime
from decimal import Decimal
from urllib.parse import urlsplit,urlunsplit
from uuid import UUID,uuid4

import asyncpg
import pytest

from crypto.config import Settings,get_settings
from crypto.news import NewsStore,normalize_news
from crypto.trading import TradingStore,OrderInput
from db.setup import setup

pytestmark=pytest.mark.skipif(os.environ.get('RUN_TIMESCALE_TESTS')!='1',reason='Requires local PostgreSQL/TimescaleDB and MongoDB')


async def test_real_postgres_ledger_concurrency_replay_and_outbox():
    current=get_settings()
    name='crosstick_test_'+uuid4().hex
    dsn=urlunsplit(urlsplit(current.timescale_dsn)._replace(path='/'+name))
    settings=Settings(_env_file=None,timescale_dsn=dsn)
    admin=await asyncpg.connect(current.timescale_dsn)
    store=None
    try:
        await admin.execute(f'CREATE DATABASE "{name}"')
        await setup(settings)
        store=TradingStore(settings)
        await store.start()
        orders=[OrderInput(request_id=uuid4(),user_id=UUID(int=1),symbol='BTC',side='buy',quantity='1') for _ in range(2)]
        for order in orders:
            await store.create(order,Decimal('6000'),1)
        results=await asyncio.gather(*(store.settle(o.request_id) for o in orders))
        assert sorted(r['status'] for r in results)==['filled','rejected']
        filled=next(r for r in results if r['status']=='filled')
        await asyncio.gather(*(store.settle(filled['id']) for _ in range(8)))
        assert Decimal((await store.portfolio(UUID(int=1)))['balance'])==4000
        assert (await store.stats())['trade_count']==1
        # A rollback after the balance UPDATE cannot leave a partial debit.
        async with store.pool.acquire() as conn:
            await conn.execute("CREATE FUNCTION fail_trade() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'injected failure'; END $$")
            await conn.execute('CREATE TRIGGER fail_trade BEFORE INSERT ON trades FOR EACH ROW EXECUTE FUNCTION fail_trade()')
        extra=OrderInput(request_id=uuid4(),user_id=UUID(int=2),symbol='ETH',side='buy',quantity='1')
        await store.create(extra,100,1)
        with pytest.raises(asyncpg.RaiseError):
            await store.settle(extra.request_id)
        assert Decimal((await store.portfolio(UUID(int=2)))['balance'])==10000
        assert (await store.request(extra.request_id))['status']=='queued'
        async with store.pool.acquire() as conn:
            await conn.execute('DROP TRIGGER fail_trade ON trades')
        assert (await store.settle(extra.request_id))['status']=='filled'
    finally:
        if store: await store.close()
        if re.fullmatch(r'crosstick_test_[0-9a-f]{32}',name):
            await admin.execute(f'DROP DATABASE IF EXISTS "{name}"')
        await admin.close()


async def test_real_mongo_upsert_indexes_search_and_metadata():
    current=get_settings()
    name='crosstick_test_'+uuid4().hex
    settings=Settings(_env_file=None,mongo_uri=current.mongo_uri,mongo_database=name)
    store=NewsStore(settings)
    try:
        await store.start(initialize=True)
        doc=normalize_news({'id':777,'title':'Bitcoin rally approval fixture','description':'Integration test only',
            'published_at':datetime.now(UTC).isoformat(),'instruments':[{'code':'BTC'}],
            'source':{'title':'Test fixture','domain':'example.com'},'url':'https://example.com/test-only'})
        await store.upsert(doc,'isolated:0:1')
        await store.upsert(doc,'isolated:0:1')
        assert await store.db.news.count_documents({})==1
        assert await store.db.event_logs.count_documents({})==1
        assert await store.db.coins.count_documents({})==3
        assert len(await store.list('BTC','rally','positive'))==1
        assert len(await store.list('SOL','rally'))==0
        assert await store.db.news.index_information()
    finally:
        if re.fullmatch(r'crosstick_test_[0-9a-f]{32}',name):
            await store.client.drop_database(name)
        await store.close()
