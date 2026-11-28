import asyncio
import json
import logging
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from crypto.config import Settings
from crypto.extension_worker import news_producer
from crypto.news import coindesk_items, normalize_coindesk_item, normalize_news, sentiment
from crypto.observability import JsonFormatter


def article(**overrides):
    return {'id':123,'title':'Bitcoin rally after ETF approval','description':'Adoption growth',
            'published_at':datetime.now(UTC).isoformat(),'instruments':[{'code':'BTC'}],
            'source':{'title':'Test publication','domain':'example.com'},'url':'https://example.com/story',**overrides}


def test_v2_news_currency_mapping_sentiment_and_plain_text():
    record = normalize_news(article(description='<b>Growth</b> &amp; adoption'))
    assert record['id']=='cryptopanic:123' and record['currencies']==['BTC']
    assert '<b>' not in record['content']
    assert record['sentiment']['label']=='positive'
    assert sentiment('Bitcoin hack and crash','')['label']=='negative'
    assert sentiment('Bitcoin update','')['label']=='neutral'


@pytest.mark.parametrize('change',[{'id':True},{'id':-1},{'title':''},{'url':'javascript:alert(1)'},
                                  {'url':'https://example.com/?auth_token=private'},{'published_at':'2026-11-28T10:00:00'}])
def test_invalid_and_private_news_fields_rejected(change):
    with pytest.raises((ValueError,KeyError,TypeError)):
        normalize_news(article(**change))


async def test_missing_api_key_makes_no_http_request(monkeypatch):
    producer = SimpleNamespace(start=AsyncMock(),stop=AsyncMock())
    redis = SimpleNamespace(set=AsyncMock())
    monkeypatch.setattr('crypto.extension_worker.make_producer',lambda settings:producer)
    async def stop(delay):
        raise asyncio.CancelledError
    monkeypatch.setattr('crypto.extension_worker.asyncio.sleep',stop)
    with pytest.raises(asyncio.CancelledError):
        await news_producer(Settings(_env_file=None,news_provider='cryptopanic'),SimpleNamespace(redis=redis),asyncio.Event())
    assert json.loads(redis.set.call_args.args[1])['state']=='needs_configuration'
    producer.stop.assert_awaited_once()


@pytest.mark.parametrize('http_status,expected',[(200,'ok'),(401,'auth_or_plan_error'),(403,'auth_or_plan_error'),(429,'rate_limited')])
async def test_provider_states_and_quota_scheduling(monkeypatch,http_status,expected):
    producer = SimpleNamespace(start=AsyncMock(),stop=AsyncMock(),send_and_wait=AsyncMock())
    redis = SimpleNamespace(set=AsyncMock(),get=AsyncMock(return_value=None),eval=AsyncMock(return_value=1))
    constructor = httpx.AsyncClient
    def handle(request):
        return httpx.Response(http_status,json={'results':[article()]},headers={'retry-after':'600'})
    monkeypatch.setattr('crypto.extension_worker.httpx.AsyncClient',lambda **kwargs:constructor(transport=httpx.MockTransport(handle),**kwargs))
    monkeypatch.setattr('crypto.extension_worker.make_producer',lambda settings:producer)
    sleeps = []
    async def stop(delay):
        sleeps.append(delay)
        raise asyncio.CancelledError
    monkeypatch.setattr('crypto.extension_worker.asyncio.sleep',stop)
    with pytest.raises(asyncio.CancelledError):
        await news_producer(Settings(_env_file=None,news_provider='cryptopanic',cryptopanic_auth_token='unit-test-key'),SimpleNamespace(redis=redis),asyncio.Event())
    status = json.loads(redis.set.call_args.args[1])
    assert status['state']==expected
    assert 'unit-test-key' not in json.dumps(status)
    if http_status==200:
        producer.send_and_wait.assert_awaited_once()
        assert producer.send_and_wait.call_args.args[0]=='news.crypto'
    else:
        producer.send_and_wait.assert_not_awaited()
    if http_status==429:
        assert sleeps==[600]


def test_api_key_is_redacted_in_logs():
    record = logging.LogRecord('test',logging.INFO,'test',1,'GET https://cryptopanic.com/posts/?auth_token=do-not-leak&public=true',(),None)
    assert 'do-not-leak' not in JsonFormatter().format(record)


@pytest.mark.parametrize('used,expected', [(1,'provider_error'),(-1,'quota_exhausted')])
async def test_invalid_provider_root_and_exhausted_budget_do_not_trigger_rapid_retries(monkeypatch,used,expected):
    producer = SimpleNamespace(start=AsyncMock(),stop=AsyncMock())
    redis = SimpleNamespace(set=AsyncMock(),eval=AsyncMock(return_value=used))
    constructor, calls = httpx.AsyncClient, []
    def handle(request):
        calls.append(request)
        return httpx.Response(200,json=[])
    monkeypatch.setattr('crypto.extension_worker.httpx.AsyncClient',lambda **kwargs:constructor(transport=httpx.MockTransport(handle),**kwargs))
    monkeypatch.setattr('crypto.extension_worker.make_producer',lambda settings:producer)
    sleeps = []
    async def stop(delay):
        sleeps.append(delay)
        raise asyncio.CancelledError
    monkeypatch.setattr('crypto.extension_worker.asyncio.sleep',stop)
    with pytest.raises(asyncio.CancelledError):
        await news_producer(Settings(_env_file=None,news_provider='cryptopanic',cryptopanic_auth_token='unit-test-key'),SimpleNamespace(redis=redis),asyncio.Event())
    assert json.loads(redis.set.call_args.args[1])['state']==expected
    assert len(calls)==(1 if used>0 else 0)
    assert sleeps==([300] if used>0 else [3600])


async def test_full_module_health_requires_recent_news_live_workers_and_ready_price_pipeline():
    from backend.extensions import module_health
    from crypto.domain import epoch_ms
    status = {'state':'ok','provider':'coindesk','configured':True,'last_success_at':epoch_ms(),'poll_seconds':300}
    redis = SimpleNamespace(get=AsyncMock(side_effect=lambda key:json.dumps(status)),
        exists=AsyncMock(return_value=True),mget=AsyncMock(side_effect=lambda keys:[str(epoch_ms())]*len(keys)))
    readiness = SimpleNamespace(check=AsyncMock(return_value={'status':'ready'}))
    app = SimpleNamespace(state=SimpleNamespace(market=SimpleNamespace(settings=Settings(_env_file=None),state=SimpleNamespace(redis=redis)),
        news=SimpleNamespace(health=AsyncMock(return_value=True)),trading=SimpleNamespace(health=AsyncMock(return_value=True)),readiness=readiness))
    request = SimpleNamespace(app=app)
    assert (await module_health(request))['status']=='ready'
    status['last_success_at']=epoch_ms()-700_000
    assert (await module_health(request))['status']=='degraded'
    status['last_success_at']=epoch_ms()
    redis.mget.side_effect=lambda keys:[None if 'consumer' in key else str(epoch_ms()) for key in keys]
    assert (await module_health(request))['status']=='degraded'
    redis.mget.side_effect=lambda keys:[str(epoch_ms())]*len(keys)
    readiness.check.return_value={'status':'degraded'}
    assert (await module_health(request))['status']=='degraded'
    readiness.check.return_value={'status':'ready'}
    status.update(state='needs_configuration',configured=False)
    assert (await module_health(request))['status']=='needs_configuration'


def test_coindesk_rss_retains_headline_and_canonical_article_link():
    body = b'''<rss version="2.0"><channel><item>
      <title>Bitcoin and Solana rally</title>
      <link>https://www.coindesk.com/markets/bitcoin-solana/?utm_source=rss</link>
      <pubDate>Sat, 1 Jan 2022 14:00:00 +0000</pubDate>
      <description>Publisher body</description>
    </item></channel></rss>'''
    item, = coindesk_items(body)
    document = normalize_coindesk_item(item, 30)
    assert document['provider'] == 'coindesk'
    assert document['url'] == 'https://www.coindesk.com/markets/bitcoin-solana'
    assert document['currencies'] == ['BTC', 'SOL']
    assert document['source']['title'] == 'CoinDesk'
    assert document['content'] == ''
    assert document['sentiment']['label'] == 'positive'
    with pytest.raises(ValueError):
        coindesk_items(b'<!DOCTYPE rss [<!ENTITY x "unexpected">]><rss/>')
