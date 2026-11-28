"""Virtual USDT ledger. Quotes use market data; balances and orders are simulated."""

import asyncio
import re
from contextlib import asynccontextmanager
from decimal import Decimal, ROUND_HALF_EVEN
from pathlib import Path
from typing import Literal
from uuid import UUID

import aiosqlite
import asyncpg
from pydantic import BaseModel, ConfigDict, Field

from crypto.assets import ASSETS, Symbol
from crypto.domain import epoch_ms

UNIT = Decimal('0.00000001')
ZERO = Decimal('0')
SEED_USERS = [(UUID(int=i), name) for i, name in enumerate(('Alya', 'Bima', 'Citra'), 1)]


class OrderInput(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    request_id: UUID
    user_id: UUID
    symbol: Symbol
    side: Literal['buy', 'sell']
    quantity: Decimal = Field(gt=0, le=1_000_000, max_digits=16, decimal_places=8)


class TradeError(ValueError):
    pass


def amount(value):
    return Decimal(str(value)).quantize(UNIT, rounding=ROUND_HALF_EVEN)


def settlement(balance, position, cost, quantity, price, side):
    balance, position, cost, quantity, price = map(amount, (balance, position, cost, quantity, price))
    total = amount(quantity * price)
    if quantity <= 0 or price <= 0 or total <= 0:
        raise TradeError('Nilai transaksi terlalu kecil')
    if side == 'buy':
        if balance < total:
            raise TradeError('Saldo USDT simulasi tidak cukup')
        return balance-total, position+quantity, cost+total, ZERO, total
    if side != 'sell':
        raise TradeError('Sisi transaksi tidak valid')
    if position < quantity:
        raise TradeError('Jumlah aset simulasi tidak cukup')
    allocated = cost if position == quantity else amount(cost * quantity / position)
    return balance+total, position-quantity, cost-allocated, total-allocated, total


def serial(row):
    if row is None:
        return None
    return {k: str(v) if isinstance(v, (Decimal, UUID)) else v for k, v in dict(row).items()}


async def seed_users(connection):
    for user_id, name in SEED_USERS:
        await connection.execute('INSERT INTO users(id,display_name,balance,created_at) VALUES($1,$2,$3,$4) ON CONFLICT(id) DO NOTHING',
                                 user_id, name, Decimal('10000'), epoch_ms())


class Session:
    def __init__(self, connection, sqlite=False):
        self.connection, self.sqlite = connection, sqlite

    def bind(self, sql, args):
        if not self.sqlite:
            return sql, args
        values = []
        def replace(match):
            value = args[int(match[1])-1]
            values.append(str(value) if isinstance(value, (Decimal, UUID)) else value)
            return '?'
        sql = re.sub(r'\$(\d+)', replace, sql)
        return re.sub(r'\s+FOR UPDATE(?: SKIP LOCKED)?', '', sql), values

    async def fetch(self, sql, *args):
        sql, args = self.bind(sql, args)
        if not self.sqlite:
            return await self.connection.fetch(sql, *args)
        cursor = await self.connection.execute(sql, args)
        return await cursor.fetchall()

    async def one(self, sql, *args):
        rows = await self.fetch(sql, *args)
        return rows[0] if rows else None

    async def execute(self, sql, *args):
        sql, args = self.bind(sql, args)
        return await self.connection.execute(sql, args) if self.sqlite else await self.connection.execute(sql, *args)


class TradingStore:
    def __init__(self, settings):
        self.settings, self.pool, self.db = settings, None, None
        self.sqlite = settings.app_mode == 'demo'
        self.lock = asyncio.Lock()

    async def start(self):
        if not self.sqlite:
            self.pool = await asyncpg.create_pool(self.settings.timescale_dsn, min_size=1, max_size=4, timeout=5, command_timeout=10)
            async with self.session() as session:
                await session.one('SELECT id FROM users LIMIT 1')
            return
        path = self.settings.demo_db_path + '.trading.sqlite3'
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = await aiosqlite.connect(path, isolation_level=None)
        self.db.row_factory = aiosqlite.Row
        await self.db.execute('PRAGMA foreign_keys=ON')
        await self.db.execute('CREATE TABLE IF NOT EXISTS assets(symbol TEXT PRIMARY KEY)')
        await self.db.executemany('INSERT OR IGNORE INTO assets VALUES(?)', [(s,) for s in ASSETS])
        sql = Path(__file__).resolve().parent.parent.joinpath('db/migrations/003_news_and_simulation.sql').read_text(encoding='utf-8')
        sql = sql[sql.index('CREATE TABLE'):sql.index('INSERT INTO schema_migrations')]
        sql = re.sub(r'NUMERIC\(\d+,\d+\)|\bUUID\b', 'TEXT', sql)
        for field in ('balance','quantity','total_cost','price','total_usdt'):
            sql = sql.replace(f'CHECK({field}>=0)', f'CHECK(CAST({field} AS REAL)>=0)').replace(f'CHECK({field}>0)', f'CHECK(CAST({field} AS REAL)>0)')
        await self.db.executescript(sql)
        async with self.session() as session:
            await seed_users(session)

    async def close(self):
        if self.db:
            await self.db.close()
        if self.pool:
            await asyncio.wait_for(self.pool.close(), 8)

    @asynccontextmanager
    async def session(self):
        if self.sqlite:
            async with self.lock:
                await self.db.execute('BEGIN IMMEDIATE')
                try:
                    yield Session(self.db, True)
                    await self.db.commit()
                except BaseException:
                    await self.db.rollback()
                    raise
        else:
            async with self.pool.acquire() as connection:
                async with connection.transaction():
                    yield Session(connection)

    async def health(self):
        try:
            async with self.session() as session:
                await session.one('SELECT id FROM users LIMIT 1')
            return True
        except Exception:
            return False

    async def users(self):
        async with self.session() as session:
            return [serial(r) for r in await session.fetch('SELECT id,display_name,balance,simulated FROM users ORDER BY display_name')]

    async def request(self, request_id):
        async with self.session() as session:
            return serial(await session.one('SELECT * FROM trade_requests WHERE id=$1', UUID(str(request_id))))

    @staticmethod
    def same_order(existing, order):
        if any(str(existing[k]) != str(getattr(order, k)) for k in ('user_id','symbol','side')) or amount(existing['quantity']) != order.quantity:
            raise TradeError('ID permintaan sudah digunakan untuk transaksi berbeda')

    async def create(self, order, price, quoted_at, origin='manual'):
        async with self.session() as session:
            if not await session.one('SELECT id FROM users WHERE id=$1', order.user_id):
                raise TradeError('Pengguna simulasi tidak ditemukan')
            await session.execute('''INSERT INTO trade_requests(id,user_id,symbol,side,quantity,price,quoted_at,requested_at,origin)
                VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9) ON CONFLICT(id) DO NOTHING''',
                order.request_id, order.user_id, order.symbol, order.side, order.quantity, amount(price), quoted_at, epoch_ms(), origin)
            row = serial(await session.one('SELECT * FROM trade_requests WHERE id=$1', order.request_id))
            self.same_order(row, order)
            return row

    async def publish_pending(self, producer):
        async with self.session() as session:
            # Re-publish unfinished deliveries after a crash or an independent DB restore.
            # Duplicate delivery is safe because settlement locks the request and is idempotent.
            rows = await session.fetch("SELECT * FROM trade_requests WHERE published_at IS NULL OR (status='queued' AND published_at<$1) ORDER BY requested_at LIMIT 30 FOR UPDATE SKIP LOCKED", epoch_ms()-30_000)
            for row in rows:
                payload = {key:value for key,value in serial(row).items() if key in ('user_id','symbol','side','quantity','price','quoted_at','requested_at','origin')}
                payload.update(request_id=str(row['id']),simulated=True,total_usdt=str(amount(amount(row['quantity'])*amount(row['price']))))
                await producer.send_and_wait('trades.user', payload, key=str(row['user_id']).encode())
                await session.execute('UPDATE trade_requests SET published_at=$2 WHERE id=$1', row['id'], epoch_ms())
            return len(rows)

    async def settle(self, request_id):
        async with self.session() as session:
            request = await session.one('SELECT * FROM trade_requests WHERE id=$1 FOR UPDATE', UUID(str(request_id)))
            if not request:
                raise TradeError('Permintaan transaksi tidak ditemukan')
            if request['status'] != 'queued':
                return serial(request)
            user = await session.one('SELECT balance FROM users WHERE id=$1 FOR UPDATE', request['user_id'])
            await session.execute('INSERT INTO portfolios(user_id,symbol) VALUES($1,$2) ON CONFLICT(user_id,symbol) DO NOTHING', request['user_id'], request['symbol'])
            position = await session.one('SELECT quantity,total_cost,realized_pnl FROM portfolios WHERE user_id=$1 AND symbol=$2 FOR UPDATE', request['user_id'], request['symbol'])
            try:
                balance, quantity, cost, pnl, total = settlement(user['balance'], position['quantity'], position['total_cost'], request['quantity'], request['price'], request['side'])
            except TradeError as exc:
                await session.execute("UPDATE trade_requests SET status='rejected',reason=$2,completed_at=$3 WHERE id=$1", request['id'], str(exc), epoch_ms())
            else:
                await session.execute('UPDATE users SET balance=$2 WHERE id=$1', request['user_id'], balance)
                await session.execute('UPDATE portfolios SET quantity=$3,total_cost=$4,realized_pnl=$5 WHERE user_id=$1 AND symbol=$2', request['user_id'], request['symbol'], quantity, cost, amount(position['realized_pnl'])+pnl)
                await session.execute('INSERT INTO trades(id,user_id,symbol,side,quantity,price,total_usdt,realized_pnl,executed_at) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9)', request['id'], request['user_id'], request['symbol'], request['side'], amount(request['quantity']), amount(request['price']), total, pnl, epoch_ms())
                await session.execute("UPDATE trade_requests SET status='filled',completed_at=$2 WHERE id=$1", request['id'], epoch_ms())
            return serial(await session.one('SELECT * FROM trade_requests WHERE id=$1', request['id']))

    async def portfolio(self, user_id):
        async with self.session() as session:
            user = serial(await session.one('SELECT id,display_name,balance FROM users WHERE id=$1', user_id))
            if user is None:
                raise TradeError('Pengguna simulasi tidak ditemukan')
            user['positions'] = [serial(r) for r in await session.fetch('SELECT symbol,quantity,total_cost,realized_pnl FROM portfolios WHERE user_id=$1 ORDER BY symbol', user_id)]
            return user

    async def stats(self, user_id=None, symbol=None):
        conditions, args = [], []
        for field, value in (('user_id', user_id), ('symbol', symbol)):
            if value is not None:
                args.append(value)
                conditions.append(f't.{field}=${len(args)}')
        where = ' WHERE ' + ' AND '.join(conditions) if conditions else ''
        async with self.session() as session:
            totals = serial(await session.one('SELECT count(*) AS trade_count,coalesce(sum(total_usdt),0) AS volume_usdt,coalesce(sum(realized_pnl),0) AS realized_pnl FROM trades t'+where, *args))
            trades = [serial(r) for r in await session.fetch('SELECT t.*,u.display_name FROM trades t JOIN users u ON u.id=t.user_id'+where+' ORDER BY executed_at DESC,id DESC LIMIT 50', *args)]
            leaders = [serial(r) for r in await session.fetch('SELECT u.display_name,count(*) AS trade_count,sum(total_usdt) AS volume_usdt FROM trades t JOIN users u ON u.id=t.user_id'+where+' GROUP BY u.id,u.display_name ORDER BY trade_count DESC,u.display_name LIMIT 5', *args)]
        return {**totals, 'trades': trades, 'top_traders': leaders, 'simulated': True}


async def submit_order(store, state, settings, order, origin='manual'):
    if order.symbol not in settings.enabled_symbols:
        raise TradeError('Koin belum diaktifkan')
    existing = await store.request(order.request_id)
    if existing:
        store.same_order(existing, order)
        return existing
    tick = (await state.get_latest(order.symbol)).get('binance')
    age = epoch_ms() - tick.source_timestamp if tick else None
    if age is None or not -settings.stale_threshold_ms <= age < settings.stale_threshold_ms:
        raise TradeError('Harga Binance belum segar. Tunggu koneksi harga pulih.')
    row = await store.create(order, tick.price, tick.source_timestamp, origin)
    return await store.settle(order.request_id) if settings.app_mode == 'demo' else row
