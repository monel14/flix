"""Bounded stale fallback and host-wide single-flight for catalogue cache only."""
import asyncio
import hashlib
import inspect
import logging
import os
import time
from contextvars import ContextVar
from pathlib import Path
try:
    import fcntl
except ImportError:
    fcntl = None  # Windows dev fallback; Linux hosts use flock.
from cache import cache

log = logging.getLogger(__name__)
degraded = ContextVar('catalog_degraded', default=False)
_mem_locks: dict[str, asyncio.Lock] = {}

def max_age():
    return max(0, min(604800, int(os.getenv('CATALOG_STALE_MAX_SECONDS', '86400'))))

def eligible(entry):
    return entry is not None and entry.get('data') is not None and time.time()-entry['updated_at'] <= max_age()

def fallback(entry):
    if eligible(entry):
        degraded.set(True)
        log.warning('Catalogue served from bounded stale cache')
        return entry['data']
    raise TimeoutError('Catalogue refresh unavailable')

async def load_catalog(key, ttl, loader):
    entry=cache.get_stale(key)
    if entry and entry['expires'] > time.time(): return entry['data']
    # flock coordinates Passenger processes on this host. No cross-host guarantee.
    folder=Path(__file__).resolve().parent.parent/'tmp'/'catalog-locks'
    folder.mkdir(parents=True, exist_ok=True)
    lock = None
    mem_lock = None
    mem_acquired = False
    try:
        if fcntl is not None:
            lock=open(folder/(hashlib.sha256(key.encode()).hexdigest()+'.lock'),'a')
            deadline=time.monotonic()+22
            while True:
                try:
                    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if eligible(entry): return fallback(entry)
                    if time.monotonic()>=deadline: raise TimeoutError('Catalogue refresh busy')
                    await asyncio.sleep(.1)
        else:
            mem_lock=_mem_locks.setdefault(key, asyncio.Lock())
            deadline=time.monotonic()+22
            while mem_lock.locked():
                if eligible(entry): return fallback(entry)
                if time.monotonic()>=deadline: raise TimeoutError('Catalogue refresh busy')
                await asyncio.sleep(.1)
            await mem_lock.acquire()
            mem_acquired = True
        current=cache.get_stale(key)
        if current and current['expires']>time.time(): return current['data']
        try:
            data=loader()
            if inspect.isawaitable(data): data=await asyncio.wait_for(data,20)
        except Exception as exc:
            # Only temporary upstream errors; never stale for 4xx/not-found/programming errors.
            status=getattr(exc,'status',None)
            temporary=isinstance(exc,(TimeoutError,asyncio.TimeoutError)) or status in (502,503,504) or type(exc).__name__ in {'CoflixFetchError','VoirdramaFetchError','VoiranimeFetchError','FrenchstreamFetchError'}
            if temporary and eligible(current): return fallback(current)
            raise
        cache.set(key,data,ttl)
        return data
    finally:
        if lock is not None:
            lock.close()  # Releases lock on success, error and cancellation.
        if mem_acquired:
            mem_lock.release()
