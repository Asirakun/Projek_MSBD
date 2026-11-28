"""Append new settings without replacing existing credentials or the CryptoPanic key."""

import re
import secrets
from pathlib import Path
from urllib.parse import quote

from dotenv import dotenv_values


def prepare(path=Path('.env')):
    content = path.read_text(encoding='utf-8-sig')
    original = content
    values = dotenv_values(path)
    defaults = {'MONGO_USER':'crypto','MONGO_DATABASE':'crosstick','CRYPTOPANIC_AUTH_TOKEN':'',
                'CRYPTOPANIC_PLAN':'developer','CRYPTOPANIC_MONTHLY_LIMIT':'900','NEWS_POLL_SECONDS':'300',
                'NEWS_RETENTION_DAYS':'30','TRADE_SIMULATOR_ENABLED':'true','TRADE_SIMULATION_INTERVAL_SECONDS':'5'}
    def put(key,value,replace=False):
        nonlocal content
        if key not in values:
            content = content.rstrip()+'\n'+key+'='+value+'\n'
        elif replace:
            content = re.sub(r'(?m)^\s*'+re.escape(key)+r'\s*=.*$',key+'='+value,content)
        values[key] = value
    for key,value in defaults.items():
        if key not in values:
            put(key,value)
    password = values.get('MONGO_PASSWORD')
    if not password or password=='change_me_mongo':
        password = secrets.token_hex(32)
        put('MONGO_PASSWORD',password,replace=True)
    uri = values.get('MONGO_URI')
    if not uri or 'change_me_mongo' in uri:
        uri = f"mongodb://{quote(values['MONGO_USER'],safe='')}:{quote(password,safe='')}@localhost:27017/{values['MONGO_DATABASE']}?authSource=admin"
        put('MONGO_URI',uri,replace=True)
    if content != original:
        path.write_text(content,encoding='utf-8')
    print('Extension settings prepared; existing database credentials and API key preserved.')


if __name__ == '__main__':
    prepare()
