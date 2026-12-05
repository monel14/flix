import asyncio
import time
import pytest
import cache as module
from services.catalog_resilience import load_catalog, degraded
from services.api_catalog import CatalogError

@pytest.fixture(autouse=True)
def isolated(tmp_path,monkeypatch):
    monkeypatch.setattr(module,'DB_PATH',tmp_path/'db')
    degraded.set(False)

def test_fresh_and_refresh():
    async def run():
        module.cache.set('x',{'items':[]},60)
        def fail(): raise AssertionError()
        assert await load_catalog('x',60,fail)=={'items':[]}
        module.cache.set('y',[1],-1)
        assert await load_catalog('y',60,lambda:[2])==[2]
    asyncio.run(run())

def test_stale_bounded(monkeypatch):
    async def run():
        module.cache.set('x',[1],-1)
        before=module.cache.get_stale('x')['updated_at']
        def fail():raise CatalogError(502)
        for _ in range(2):assert await load_catalog('x',60,fail)==[1]
        assert module.cache.get_stale('x')['updated_at']==before
        assert degraded.get()
        monkeypatch.setenv('CATALOG_STALE_MAX_SECONDS','0')
        with pytest.raises(CatalogError):await load_catalog('x',60,fail)
    asyncio.run(run())

def test_not_found_and_no_cache():
    async def run():
        module.cache.set('x',[1],-1)
        def missing():raise CatalogError(404)
        with pytest.raises(CatalogError):await load_catalog('x',60,missing)
        def fail():raise CatalogError(502)
        with pytest.raises(CatalogError):await load_catalog('none',60,fail)
        assert await load_catalog('x',60,lambda:[])==[]
    asyncio.run(run())

def test_singleflight():
    async def run():
        calls=0
        async def load():
            nonlocal calls
            calls+=1
            await asyncio.sleep(.15)
            return [3]
        assert await asyncio.gather(*(load_catalog('x',60,load) for _ in range(5)))==[[3]]*5
        assert calls==1
    asyncio.run(run())

def test_fallback_does_not_release_other_mem_lock(monkeypatch):
    import services.catalog_resilience as cr
    monkeypatch.setattr(cr, 'fcntl', None)
    cr._mem_locks.clear()
    async def run():
        module.cache.set('stale-key', ['old'], -1)
        entered = asyncio.Event()
        release_holder = asyncio.Event()
        async def slow_loader():
            entered.set()
            await release_holder.wait()
            return ['new']
        holder = asyncio.create_task(load_catalog('stale-key', 60, slow_loader))
        await entered.wait()
        lock = cr._mem_locks['stale-key']
        assert lock.locked()
        assert await load_catalog('stale-key', 60, slow_loader) == ['old']
        assert lock.locked()
        release_holder.set()
        assert await holder == ['new']
        assert not lock.locked()
    asyncio.run(run())
