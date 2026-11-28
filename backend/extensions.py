import json
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, StrictBool

from crypto.assets import ASSETS, Symbol
from crypto.domain import epoch_ms
from crypto.trading import TradeError, amount, submit_order, OrderInput

router = APIRouter()


def ledger(request):
    store = request.app.state.trading
    if store is None:
        raise HTTPException(503,'Penyimpanan transaksi simulasi belum tersedia')
    return store


@router.get('/api/news/status')
async def news_status(request: Request):
    market = request.app.state.market
    provider = market.settings.news_provider
    if market.settings.app_mode=='demo':
        return {'state':'local_test','provider':provider,'configured':False,'mongodb':'not_used','items_are_synthetic':False}
    raw = await market.state.redis.get('module:news')
    status = json.loads(raw) if raw else {'state':'starting','configured':False}
    if status.get('provider') != provider:
        status = {'state':'starting','provider':provider,'configured':provider=='coindesk'}
    status['last_success_age_ms'] = epoch_ms()-status['last_success_at'] if status.get('last_success_at') else None
    store = request.app.state.news
    status['mongodb'] = 'up' if store and await store.health() else 'down'
    status['worker_alive'] = bool(await market.state.redis.exists('worker:news-producer'))
    status['consumer_alive'] = bool(await market.state.redis.exists('worker:news-consumer'))
    return status


@router.get('/api/news')
async def news(request: Request, symbol: Symbol | None=None, q: str=Query('',max_length=200),
               sentiment: Literal['positive','negative','neutral'] | None=None,
               limit: int=Query(30,ge=1,le=50), offset: int=Query(0,ge=0,le=1000)):
    store = request.app.state.news
    provider = request.app.state.market.settings.news_provider
    if store is None:
        if request.app.state.market.settings.app_mode=='demo':
            return {'items':[],'provider':provider,'status':'local_test'}
        raise HTTPException(503,'MongoDB berita belum tersedia')
    return {'items':await store.list(symbol,q,sentiment,limit,offset,provider=provider),'provider':provider,'synthetic':False}


@router.get('/api/simulation/users')
async def users(request: Request):
    return {'users':await ledger(request).users(),'simulated':True,'currency':'USDT'}


@router.get('/api/simulation/portfolio/{user_id}')
async def portfolio(request: Request,user_id: UUID):
    try:
        result = await ledger(request).portfolio(user_id)
    except TradeError as exc:
        raise HTTPException(404,str(exc)) from exc
    market = request.app.state.market
    positions = {p['symbol']:p for p in result['positions']}
    equity, pnl, complete = amount(result['balance']),Decimal(0),True
    for symbol in ASSETS:
        position = positions.setdefault(symbol,{'symbol':symbol,'quantity':'0','total_cost':'0','realized_pnl':'0'})
        quantity, cost = amount(position['quantity']),amount(position['total_cost'])
        tick = (await market.state.get_latest(symbol)).get('binance')
        age = epoch_ms()-tick.source_timestamp if tick else None
        fresh = age is not None and -market.settings.stale_threshold_ms <= age < market.settings.stale_threshold_ms
        usable = age is not None and -market.settings.stale_threshold_ms <= age < 30_000
        value = amount(quantity*Decimal(str(tick.price))) if usable else Decimal(0) if not quantity else None
        position.update(average_cost=str(amount(cost/quantity)) if quantity else '0',market_price=str(tick.price) if usable else None,
                        market_value=str(value) if value is not None else None,unrealized_pnl=str(value-cost) if value is not None else None,
                        price_fresh=bool(fresh),valuation_age_ms=age)
        if value is None:
            complete = False
        else:
            equity += value
            pnl += value-cost
    return {**result,'positions':list(positions.values()),'equity':str(equity) if complete else None,
            'unrealized_pnl':str(pnl) if complete else None,'simulated':True,'price_source':'binance',
            'valuation_fresh':all(p['price_fresh'] for p in positions.values() if amount(p['quantity'])>0),
            'market_data_simulated':market.settings.simulated}


@router.post('/api/simulation/orders',status_code=202)
async def order(request: Request,payload: OrderInput,response: Response):
    market = request.app.state.market
    try:
        result = await submit_order(ledger(request),market.state,market.settings,payload)
    except TradeError as exc:
        raise HTTPException(409,str(exc)) from exc
    response.status_code = 202 if result['status']=='queued' else 200
    return {**result,'simulated':True}


@router.get('/api/simulation/orders/{request_id}')
async def read_order(request: Request,request_id: UUID):
    result = await ledger(request).request(request_id)
    if result is None:
        raise HTTPException(404,'Permintaan tidak ditemukan')
    return {**result,'simulated':True}


@router.get('/api/simulation/stats')
async def stats(request: Request,user_id: UUID | None=None,symbol: Symbol | None=None):
    return await ledger(request).stats(user_id,symbol)


@router.get('/api/simulation/control')
async def control(request: Request):
    market = request.app.state.market
    if market.settings.app_mode=='demo':
        return {'enabled':False,'local_test':True,'interval_seconds':market.settings.trade_simulation_interval_seconds}
    value = await market.state.redis.get('simulation:enabled')
    return {'enabled':value=='1' if value is not None else market.settings.trade_simulator_enabled,
            'interval_seconds':market.settings.trade_simulation_interval_seconds,'simulated':True}


class ControlUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    enabled: StrictBool


@router.put('/api/simulation/control')
async def update_control(request: Request,payload: ControlUpdate):
    market = request.app.state.market
    if market.settings.app_mode=='demo':
        raise HTTPException(409,'Generator Kafka tersedia pada stack live; transaksi manual dapat diuji di sini')
    await market.state.redis.set('simulation:enabled','1' if payload.enabled else '0')
    return await control(request)


@router.get('/health/modules')
async def module_health(request: Request):
    status = await news_status(request)
    store = request.app.state.trading
    ledger_up = await store.health() if store else False
    market = request.app.state.market
    worker_state = {}
    if market.settings.app_mode=='live':
        roles = ['news-producer','news-consumer','trade-simulator','trade-consumer']
        values = await market.state.redis.mget(['worker:'+role for role in roles])
        worker_state = {role:bool(value and epoch_ms()-int(value)<15_000) for role,value in zip(roles,values)}
    trading_ready = ledger_up and all(worker_state.get(role,False) for role in ('trade-simulator','trade-consumer'))
    age = status.get('last_success_age_ms')
    news_ready = status.get('state')=='ok' and status.get('mongodb')=='up' and status.get('consumer_alive') and status.get('worker_alive') and age is not None and 0 <= age < status.get('poll_seconds',300)*2000+60000
    core = await request.app.state.readiness.check()
    infrastructure_up = core['status']=='ready' and trading_ready and status.get('mongodb')=='up' and all(worker_state.values()) and bool(worker_state)
    return {'status':'ready' if infrastructure_up and news_ready else 'needs_configuration' if infrastructure_up and status.get('state')=='needs_configuration' else 'degraded',
            'news':status,'simulation':{'database':'up' if ledger_up else 'down','ready':trading_ready,'simulated':True},'workers':worker_state,'price_pipeline':core['status']}
