"""Report real extension state; missing provider credentials are never counted as live news."""

import argparse
import asyncio
import json

import httpx

from crypto.config import get_settings
from crypto.news import NewsStore


async def verify(base_url='http://127.0.0.1:8000',require_news=False):
    store = NewsStore(get_settings())
    report = {'all_modules_verified':False,'news_live_verified':False,'required_checks_passed':False}
    try:
        async with httpx.AsyncClient(base_url=base_url,timeout=15) as client:
            response = await client.get('/health/modules')
            response.raise_for_status()
            report['modules'] = response.json()
            provider = report['modules']['news']['provider']
            await store.start()
            report['mongodb'] = {'coins':await store.db.coins.count_documents({}),
                                 'news':await store.db.news.count_documents({}),
                                 'active_provider_news':await store.db.news.count_documents({'provider':provider}),
                                 'event_logs':await store.db.event_logs.count_documents({}),
                                 'news_indexes':list((await store.db.news.index_information()).keys())}
            response = await client.get('/api/simulation/stats')
            response.raise_for_status()
            report['simulation_trade_count'] = response.json()['trade_count']
            report['news_live_verified'] = report['modules']['status']=='ready' and report['mongodb']['active_provider_news']>0
            modules = report['modules']
            base_passed = (modules['price_pipeline']=='ready' and modules['simulation']['ready']
                           and modules['news']['mongodb']=='up' and all(modules['workers'].values())
                           and report['mongodb']['coins']==3)
            report['all_modules_verified'] = bool(base_passed and report['news_live_verified'])
            report['required_checks_passed'] = bool(base_passed and (not require_news or report['news_live_verified']))
    except Exception as exc:
        report['error_type'] = type(exc).__name__
    finally:
        await store.close()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url',default='http://127.0.0.1:8000')
    parser.add_argument('--require-news',action='store_true')
    args = parser.parse_args()
    report = asyncio.run(verify(args.base_url,args.require_news))
    print(json.dumps(report,indent=2))
    return 0 if report['required_checks_passed'] else 1


if __name__=='__main__':
    raise SystemExit(main())
