"""News ingestion and transactional-outbox workers for the capstone extensions."""

import argparse
import asyncio
import json
import logging
import random
from datetime import UTC, datetime
from decimal import Decimal, ROUND_DOWN
from uuid import UUID, uuid4

import httpx

from crypto.config import get_settings
from crypto.domain import epoch_ms
from crypto.kafka import consume, make_producer
from crypto.news import COINDESK_RSS_URL, NewsStore, coindesk_items, news_fingerprint, normalize_coindesk_item, normalize_news
from crypto.observability import configure_logging
from crypto.state import RedisState
from crypto.trading import OrderInput, TradingStore, TradeError, UNIT, submit_order
from crypto.worker import run_until_stopped

log = logging.getLogger('extensions')


async def news_producer(settings, state, ready):
    producer = make_producer(settings)
    try:
        await producer.start()
        ready.set()
        previous = {}
        crypto_panic = settings.news_provider == 'cryptopanic'
        token = settings.cryptopanic_auth_token.get_secret_value().strip() if crypto_panic else ''
        url = COINDESK_RSS_URL
        params = None
        if crypto_panic:
            url = f'https://cryptopanic.com/api/{settings.cryptopanic_plan}/v2/posts/'
            params = {'auth_token':token,'public':'true','currencies':','.join(settings.enabled_symbols),'kind':'news'}
        while True:
            now = epoch_ms()
            status = {**previous, 'provider':settings.news_provider, 'configured':not crypto_panic or bool(token),
                      'poll_seconds':settings.news_poll_seconds}
            status.pop('error_type', None)
            status.pop('http_status', None)
            if crypto_panic:
                status.update(plan=settings.cryptopanic_plan, monthly_limit=settings.cryptopanic_monthly_limit)
            if crypto_panic and not token:
                status.update(state='needs_configuration', next_poll_at=None)
                await state.redis.set('module:news',json.dumps(status))
                await asyncio.sleep(30)
                continue
            used = 0
            if crypto_panic:
                month = datetime.now(UTC).strftime('%Y-%m')
                counter = f'news:requests:{month}'
                used = await state.redis.eval('''
                local n=tonumber(redis.call('GET',KEYS[1]) or '0')
                if n>=tonumber(ARGV[1]) then return -1 end
                redis.call('INCR',KEYS[1]);redis.call('EXPIRE',KEYS[1],3456000)
                return n+1
                ''',1,counter,settings.cryptopanic_monthly_limit)
                status['requests_this_month'] = max(0,used)
            delay = settings.news_poll_seconds
            status['last_attempt_at'] = now
            if used < 0:
                status.update(state='quota_exhausted', requests_this_month=settings.cryptopanic_monthly_limit)
                delay = 3600
            else:
                try:
                    async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
                        async with client.stream('GET',url,params=params) as response:
                            if crypto_panic and response.status_code in (401,403):
                                status.update(state='auth_or_plan_error', http_status=response.status_code)
                                delay = max(900,delay)
                            elif response.status_code == 429:
                                retry = response.headers.get('retry-after','')
                                delay = max(delay,min(86400,int(retry))) if retry.isdigit() else max(delay,900)
                                status.update(state='rate_limited', http_status=429)
                            else:
                                response.raise_for_status()
                                body = bytearray()
                                async for chunk in response.aiter_bytes():
                                    body.extend(chunk)
                                    if len(body)>2_000_000:
                                        raise ValueError('News response exceeds the configured size bound')
                                if crypto_panic:
                                    payload = json.loads(body)
                                    if not isinstance(payload,dict) or not isinstance(payload.get('results'),list):
                                        raise ValueError('News response has no results array')
                                    items = payload['results'][:100]
                                    normalize = normalize_news
                                else:
                                    items = coindesk_items(body)
                                    normalize = normalize_coindesk_item
                                published, invalid = 0, 0
                                for raw in items:
                                    try:
                                        document = normalize(raw,settings.news_retention_days)
                                    except (ValueError,KeyError,TypeError,AttributeError,OverflowError):
                                        invalid += 1
                                        continue
                                    fingerprint = news_fingerprint(document)
                                    key = 'news:published:'+document['id']
                                    if await state.redis.get(key)==fingerprint:
                                        continue
                                    await producer.send_and_wait('news.crypto',document,key=document['id'].encode())
                                    await state.redis.set(key,fingerprint,ex=604800)
                                    published += 1
                                if items and invalid==len(items):
                                    raise ValueError('All news items failed schema validation')
                                status.update(state='ok',last_success_at=epoch_ms(),published_last_poll=published,
                                              invalid_last_poll=invalid,http_status=response.status_code)
                except (httpx.HTTPError,ValueError,TypeError) as exc:
                    # Never log URLs/exception strings: query authentication can contain the key.
                    status.update(state='provider_error',error_type=type(exc).__name__)
            status['next_poll_at'] = epoch_ms()+delay*1000
            previous = status
            await state.redis.set('module:news',json.dumps(status))
            await asyncio.sleep(delay)
    finally:
        await producer.stop()


async def news_consumer(settings, state, ready):
    store, producer = NewsStore(settings), make_producer(settings)
    try:
        await store.start(initialize=True)
        await producer.start()
        ready.set()
        async def handle(payload, record):
            await store.upsert(payload,f'{record.topic}:{record.partition}:{record.offset}')
            await state.redis.set('module:news:last_stored_at',epoch_ms())
        await consume(settings,'news',['news.crypto'],handle,producer)
    finally:
        await producer.stop()
        await store.close()


async def trade_simulator(settings, state, ready):
    store, producer = TradingStore(settings), make_producer(settings)
    next_generated = 0
    try:
        await store.start()
        await producer.start()
        await state.redis.set('simulation:enabled','1' if settings.trade_simulator_enabled else '0',nx=True)
        ready.set()
        while True:
            if await state.redis.get('simulation:enabled')=='1' and epoch_ms()>=next_generated:
                user = random.choice(await store.users())
                symbol = random.choice(settings.enabled_symbols)
                tick = (await state.get_latest(symbol)).get('binance')
                if tick and -settings.stale_threshold_ms <= epoch_ms()-tick.source_timestamp < settings.stale_threshold_ms:
                    portfolio = await store.portfolio(UUID(user['id']))
                    held = next((Decimal(p['quantity']) for p in portfolio['positions'] if p['symbol']==symbol),Decimal(0))
                    side = 'sell' if held>0 and (random.random()<.45 or Decimal(user['balance'])<25) else 'buy'
                    quantity = min(held,Decimal(25)/Decimal(str(tick.price))) if side=='sell' else min(Decimal(25),Decimal(user['balance'])/2)/Decimal(str(tick.price))
                    quantity = quantity.quantize(UNIT,rounding=ROUND_DOWN)
                    if quantity>0:
                        try:
                            await submit_order(store,state,settings,OrderInput(request_id=uuid4(),user_id=user['id'],symbol=symbol,side=side,quantity=quantity),'generator')
                        except TradeError:
                            pass
                next_generated = epoch_ms()+settings.trade_simulation_interval_seconds*1000
            # The outbox is flushed even when automatic simulation is paused.
            await store.publish_pending(producer)
            await asyncio.sleep(.5)
    finally:
        await producer.stop()
        await store.close()


async def trade_consumer(settings, state, ready):
    store, producer = TradingStore(settings), make_producer(settings)
    try:
        await store.start()
        await producer.start()
        ready.set()
        async def handle(payload, record):
            await store.settle(UUID(payload['request_id']))
            await state.redis.set('module:trades:last_stored_at',epoch_ms())
        await consume(settings,'trades',['trades.user'],handle,producer)
    finally:
        await producer.stop()
        await store.close()


WORKERS = {'news-producer':news_producer,'news-consumer':news_consumer,
           'trade-simulator':trade_simulator,'trade-consumer':trade_consumer}


async def run(component):
    settings = get_settings()
    configure_logging(settings.log_level)
    delay = 1
    while True:
        state = RedisState(settings.redis_url,settings.discrepancy_threshold)
        heartbeat = None
        ready = asyncio.Event()
        try:
            await state.start()
            async def pulse():
                await ready.wait()
                while True:
                    try:
                        await state.redis.set('worker:'+component,epoch_ms(),ex=15)
                    except Exception:
                        log.warning('%s heartbeat unavailable',component)
                    await asyncio.sleep(3)
            heartbeat = asyncio.create_task(pulse())
            await WORKERS[component](settings,state,ready)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning('%s unavailable (%s); retry in %ss',component,type(exc).__name__,delay)
            await asyncio.sleep(delay)
            delay = min(10,delay*2)
        finally:
            if heartbeat:
                heartbeat.cancel()
                await asyncio.gather(heartbeat,return_exceptions=True)
            await state.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('component',choices=WORKERS)
    try:
        asyncio.run(run_until_stopped(parser.parse_args().component,runner=run))
    except KeyboardInterrupt:
        pass
