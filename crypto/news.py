"""CryptoPanic v2 normalization and MongoDB persistence; no synthetic news fallback."""

import hashlib
import re
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from html import unescape
from urllib.parse import parse_qsl, urlsplit

from pymongo import AsyncMongoClient, DESCENDING, TEXT

from crypto.assets import ASSETS, asset_payloads

COINDESK_RSS_URL = 'https://www.coindesk.com/arc/outboundfeeds/rss'


def clean_text(value, limit):
    return unescape(re.sub(r'<[^>]*>', ' ', str(value or ''))).strip()[:limit]


def public_url(value):
    value = str(value or '')[:2048]
    url = urlsplit(value)
    if url.scheme not in ('http','https') or not url.hostname or url.username or url.password:
        return ''
    if any(k.lower() in ('auth_token','token','api_key') for k, _ in parse_qsl(url.query)):
        return ''
    return value


def sentiment(title, content):
    words = set(re.findall(r'[a-z]+', (title+' '+content).lower()))
    positive = len(words & {'surge','rally','gain','gains','bullish','approval','adoption','rise','record','growth','rebound','upgrade'})
    negative = len(words & {'crash','hack','hacked','loss','losses','bearish','ban','plunge','fraud','lawsuit','decline','dump'})
    score = round((positive-negative)/(positive+negative), 3) if positive+negative else 0
    return {'label': 'positive' if score>0 else 'negative' if score<0 else 'neutral',
            'score': score, 'method': 'keyword_v1', 'positive_hits': positive, 'negative_hits': negative}


def normalize_news(raw, retention_days=30, *, provider='cryptopanic'):
    external_id = raw.get('id')
    if provider == 'cryptopanic':
        if isinstance(external_id, bool) or not isinstance(external_id, int) or external_id <= 0:
            raise ValueError('News id must be a positive integer')
    elif provider != 'coindesk':
        raise ValueError('Unsupported news provider')
    title = clean_text(raw.get('title'), 500)
    if not title:
        raise ValueError('News title is required')
    published = datetime.fromisoformat(str(raw['published_at']).replace('Z','+00:00'))
    if published.tzinfo is None or published > datetime.now(UTC)+timedelta(days=1):
        raise ValueError('News publication time must be a valid UTC-aware timestamp')
    published = published.astimezone(UTC)
    source = raw.get('source') or {}
    if not isinstance(source, dict):
        raise ValueError('News source must be an object')
    instruments = raw.get('instruments') or raw.get('currencies') or []
    currencies = {str(i.get('code','')).upper() for i in instruments if isinstance(i,dict)} & ASSETS.keys()
    if not currencies:
        for symbol, asset in ASSETS.items():
            if re.search(r'\b('+re.escape(symbol)+'|'+re.escape(asset.name)+r')\b', title, re.I):
                currencies.add(symbol)
    content = clean_text(raw.get('description') or (raw.get('content') or {}).get('clean'), 1000)
    link = public_url(raw.get('original_url')) or public_url(raw.get('url'))
    if not link:
        raise ValueError('News requires a public HTTP(S) link')
    if provider == 'coindesk':
        url = urlsplit(link)
        if url.scheme != 'https' or url.netloc not in ('coindesk.com', 'www.coindesk.com') or not url.path.strip('/'):
            raise ValueError('Expected a CoinDesk article URL')
        link = 'https://www.coindesk.com' + url.path.rstrip('/')
        external_id = hashlib.sha256(link.encode()).hexdigest()
        source = {'title':'CoinDesk', 'domain':'coindesk.com'}
        content = ''
    return {'id': f'{provider}:{external_id}', 'provider':provider, 'title':title, 'content':content,
            'source':{'title':clean_text(source.get('title'),120) or 'CryptoPanic', 'domain':clean_text(source.get('domain'),200)},
            'url':link, 'published_at':published.isoformat(), 'currencies':sorted(currencies),
            'tags':[clean_text(raw.get('kind','news'),40)], 'sentiment':sentiment(title,content),
            'expires_at':(published+timedelta(days=retention_days)).isoformat()}


def coindesk_items(body):
    # This feed uses UTF-8. Reject XML declarations that can define custom entities.
    xml = body.decode('utf-8-sig')
    if re.search(r'<!\s*(?:DOCTYPE|ENTITY)\b', xml, re.I):
        raise ValueError('Unexpected XML document type')
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise ValueError('Invalid CoinDesk RSS') from exc
    channel = root.find('channel') if root.tag == 'rss' else None
    if channel is None:
        raise ValueError('Missing RSS channel')
    return channel.findall('item')[:100]


def normalize_coindesk_item(item, retention_days):
    published = parsedate_to_datetime(item.findtext('pubDate') or '')
    return normalize_news({
        'title': item.findtext('title'),
        'url': item.findtext('link'),
        'published_at': published.isoformat(),
        'instruments': [{'code': category.text or ''} for category in item.findall('category')],
    }, retention_days, provider='coindesk')


class NewsStore:
    def __init__(self, settings):
        self.settings = settings
        self.client = AsyncMongoClient(settings.mongo_uri, serverSelectionTimeoutMS=2500,
                                       connectTimeoutMS=2500, socketTimeoutMS=4000, maxPoolSize=5,
                                       tz_aware=True, retryWrites=False)
        self.db = self.client[settings.mongo_database]

    async def start(self, initialize=False):
        await self.client.admin.command('ping')
        if initialize:
            await self.db.news.create_index([('published_at',DESCENDING)])
            await self.db.news.create_index([('currencies',1),('published_at',DESCENDING)])
            await self.db.news.create_index([('source.domain',1),('published_at',DESCENDING)])
            await self.db.news.create_index([('title',TEXT),('content',TEXT)], default_language='english')
            await self.db.news.create_index('expires_at', expireAfterSeconds=0)
            await self.db.event_logs.create_index('expires_at', expireAfterSeconds=0)
            for asset in asset_payloads():
                await self.db.coins.update_one({'_id':asset['symbol']},{'$set':asset},upsert=True)

    async def close(self):
        await self.client.close()

    async def health(self):
        try:
            await self.client.admin.command('ping')
            return True
        except Exception:
            return False

    async def upsert(self, payload, event_key):
        # Validate Kafka input again: only known fields are persisted, never credentials.
        if not isinstance(payload,dict):
            raise ValueError('Invalid news document')
        identifier = str(payload.get('id',''))
        provider, _, external_id = identifier.partition(':')
        raw = {'id':int(external_id) if provider == 'cryptopanic' else None, 'title':payload['title'],
               'description':payload.get('content',''), 'published_at':payload['published_at'],
               'source':payload['source'], 'url':payload['url'],
               'instruments':[{'code':code} for code in payload.get('currencies',[])]}
        document = normalize_news(raw, self.settings.news_retention_days, provider=provider)
        if document['id'] != identifier or payload.get('provider', provider) != provider:
            raise ValueError('News identifier does not match the article')
        for field in ('published_at','expires_at'):
            document[field] = datetime.fromisoformat(document[field])
        now = datetime.now(UTC)
        await self.db.news.update_one({'_id':document['id']},{'$set':{**document,'updated_at':now},'$setOnInsert':{'first_seen_at':now}},upsert=True)
        await self.db.event_logs.update_one({'_id':event_key},{'$setOnInsert':{
            'event_type':'news.persisted','news_id':document['id'],'created_at':now,
            'expires_at':now+timedelta(days=7)}},upsert=True)

    async def list(self, symbol=None, search='', label=None, limit=30, offset=0, *, provider=None):
        query = {'provider':provider} if provider else {}
        if symbol:
            query['$or'] = [{'currencies':symbol},{'currencies':{'$size':0}}]
        if search.strip():
            query['$text'] = {'$search':search.strip()}
        if label:
            query['sentiment.label'] = label
        cursor = self.db.news.find(query, {'_id':0,'expires_at':0}).sort([('published_at',-1),('id',-1)]).skip(offset).limit(limit).max_time_ms(2500)
        rows = await cursor.to_list(length=limit)
        return [{k:v.isoformat() if isinstance(v,datetime) else v for k,v in row.items()} for row in rows]


def news_fingerprint(document):
    import json
    return hashlib.sha256(json.dumps(document,sort_keys=True,separators=(',',':')).encode()).hexdigest()
