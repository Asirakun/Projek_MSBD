import asyncio
from decimal import Decimal
from uuid import UUID, uuid4
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from crypto.config import Settings
from crypto.trading import OrderInput, TradingStore, TradeError, settlement, submit_order
from crypto.demo import synthetic_raw
from crypto.domain import epoch_ms, normalize_event


@pytest.fixture
async def store(tmp_path):
    result = TradingStore(Settings(_env_file=None,app_mode='demo',demo_db_path=str(tmp_path/'ledger.sqlite')))
    await result.start()
    yield result
    await result.close()


def test_weighted_cost_partial_sales_and_complete_close():
    balance, quantity, cost, pnl, _ = settlement(10000,0,0,2,100,'buy')
    balance, quantity, cost, pnl, _ = settlement(balance,quantity,cost,1,130,'buy')
    assert (balance,quantity,cost)==(Decimal(9670),Decimal(3),Decimal(330))
    balance, quantity, cost, pnl, _ = settlement(balance,quantity,cost,1,150,'sell')
    assert (balance,quantity,cost,pnl)==(Decimal(9820),Decimal(2),Decimal(220),Decimal(40))
    balance, quantity, cost, pnl, _ = settlement(balance,quantity,cost,2,50,'sell')
    assert (balance,quantity,cost,pnl)==(Decimal(9920),Decimal(0),Decimal(0),Decimal(-120))


async def test_concurrent_buys_never_overdraw_and_replay_cannot_charge_twice(store):
    orders = [OrderInput(request_id=uuid4(),user_id=UUID(int=1),symbol='BTC',side='buy',quantity='1') for _ in range(2)]
    for order in orders:
        await store.create(order,6000,1)
    results = await asyncio.gather(*(store.settle(order.request_id) for order in orders))
    assert sorted(r['status'] for r in results)==['filled','rejected']
    filled = next(r for r in results if r['status']=='filled')
    await asyncio.gather(*(store.settle(filled['id']) for _ in range(10)))
    portfolio = await store.portfolio(UUID(int=1))
    assert Decimal(portfolio['balance'])==4000
    assert Decimal(portfolio['positions'][0]['quantity'])==1
    assert (await store.stats())['trade_count']==1


async def test_database_failure_rolls_back_balance_position_and_order(store):
    order = OrderInput(request_id=uuid4(),user_id=UUID(int=1),symbol='BTC',side='buy',quantity='1')
    await store.create(order,100,1)
    await store.db.execute("CREATE TRIGGER reject_trade BEFORE INSERT ON trades BEGIN SELECT RAISE(FAIL,'injected failure'); END")
    with pytest.raises(Exception,match='injected failure'):
        await store.settle(order.request_id)
    assert Decimal((await store.portfolio(order.user_id))['balance'])==10000
    assert (await store.request(order.request_id))['status']=='queued'
    await store.db.execute('DROP TRIGGER reject_trade')
    assert (await store.settle(order.request_id))['status']=='filled'
    assert Decimal((await store.portfolio(order.user_id))['balance'])==9900


async def test_outbox_waits_for_broker_ack_and_sends_complete_event(store):
    order = OrderInput(request_id=uuid4(),user_id=UUID(int=1),symbol='BTC',side='buy',quantity='0.01')
    await store.create(order,100,epoch_ms())
    broken = SimpleNamespace(send_and_wait=AsyncMock(side_effect=ConnectionError('broker unavailable')))
    with pytest.raises(ConnectionError):
        await store.publish_pending(broken)
    assert (await store.request(order.request_id))['published_at'] is None
    producer = SimpleNamespace(send_and_wait=AsyncMock())
    assert await store.publish_pending(producer)==1
    assert await store.publish_pending(producer)==0
    event = producer.send_and_wait.call_args.args[1]
    assert event['request_id']==str(order.request_id) and event['symbol']=='BTC'
    assert Decimal(event['total_usdt'])==1 and event['simulated'] is True
    async with store.session() as session:
        await session.execute('UPDATE trade_requests SET published_at=$2 WHERE id=$1',order.request_id,epoch_ms()-40_000)
    assert await store.publish_pending(producer)==1
    await store.settle(order.request_id)
    await store.settle(order.request_id)
    assert (await store.stats())['trade_count']==1


async def test_stale_market_cannot_create_an_order(store):
    stamp = epoch_ms()-5000
    tick = normalize_event('binance',synthetic_raw('binance',stamp))
    state = SimpleNamespace(get_latest=AsyncMock(return_value={'binance':tick}))
    order = OrderInput(request_id=uuid4(),user_id=UUID(int=1),symbol='BTC',side='buy',quantity='0.001')
    with pytest.raises(TradeError,match='segar'):
        await submit_order(store,state,store.settings,order)
    assert await store.request(order.request_id) is None


def market_ready(client):
    with client.websocket_connect('/ws/prices') as socket:
        for _ in range(40):
            if socket.receive_json()['comparison']['status']=='fresh':
                return
    raise AssertionError('No market quote')


def test_api_uses_server_quote_and_idempotency(client):
    market_ready(client)
    body = {'request_id':str(uuid4()),'user_id':str(UUID(int=1)),'symbol':'BTC','side':'buy','quantity':'0.001'}
    response = client.post('/api/simulation/orders',json=body)
    assert response.status_code==200 and response.json()['status']=='filled'
    assert response.json()['simulated'] is True
    portfolio = client.get('/api/simulation/portfolio/'+body['user_id']).json()
    again = client.post('/api/simulation/orders',json=body)
    assert again.json()['id']==response.json()['id']
    assert client.get('/api/simulation/portfolio/'+body['user_id']).json()['balance']==portfolio['balance']
    assert client.post('/api/simulation/orders',json={**body,'quantity':'0.002'}).status_code==409
    assert client.post('/api/simulation/orders',json={**body,'price':1}).status_code==422


@pytest.mark.parametrize('quantity',['0','-1','0.000000001','1000001','NaN','Infinity'])
def test_bad_quantities_rejected(client,quantity):
    body = {'request_id':str(uuid4()),'user_id':str(UUID(int=1)),'symbol':'BTC','side':'buy','quantity':quantity}
    assert client.post('/api/simulation/orders',json=body).status_code==422


def test_news_without_credentials_and_new_deep_links(client):
    assert client.get('/api/news').json()['items']==[]
    assert client.get('/api/news/status').json()['state']=='local_test'
    for path in ('/news','/simulation'):
        assert client.get(path).status_code==200
    assert client.get('/api/simulation/portfolio/'+str(uuid4())).status_code==404


def test_portfolio_exposes_indicative_price_age_without_allowing_stale_orders(client):
    market_ready(client)
    body = {'request_id':str(uuid4()),'user_id':str(UUID(int=1)),'symbol':'BTC','side':'buy','quantity':'0.001'}
    assert client.post('/api/simulation/orders',json=body).json()['status']=='filled'
    market = client.app.state.market
    tick = normalize_event('binance',synthetic_raw('binance',epoch_ms()-2000))
    # Only replace the read adapter for this request; the ledger remains real SQLite.
    async def old_quote(symbol):
        return {'binance':tick} if symbol=='BTC' else {}
    market.state.get_latest = old_quote
    result = client.get('/api/simulation/portfolio/'+body['user_id']).json()
    assert result['equity'] is not None and result['valuation_fresh'] is False
    assert result['positions'][0]['valuation_age_ms']>=2000
    assert client.post('/api/simulation/orders',json={**body,'request_id':str(uuid4())}).status_code==409
