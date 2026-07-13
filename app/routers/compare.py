from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.constants import BENCHMARK_SYMBOL
from app.database import get_db
from app.routers.deps import load_prices, require_prices, resolve_meta
from app.schemas import ApiResponse, CompareResult
from app.services import analytics, cache

# Registered BEFORE the etfs router so /etfs/compare wins over /etfs/{symbol}
router = APIRouter(prefix="/etfs", tags=["compare"])


async def _compare_handler(
    symbols: str = Query(..., description="Comma-separated, e.g. VOO,SPY,QQQ"),
    db: AsyncSession = Depends(get_db),
):
    requested = [s.strip().upper() for s in symbols.split(",") if s.strip()]
    # Deduplicate while preserving order
    seen = set()
    unique = []
    for s in requested:
        if s not in seen:
            seen.add(s)
            unique.append(s)
    requested = unique

    if not 2 <= len(requested) <= 4:
        raise HTTPException(
            status_code=422, detail="Provide between 2 and 4 distinct symbols to compare."
        )

    cache_key = f"tw:v1:compare:{','.join(sorted(requested))}"
    cached = await cache.get_json(cache_key)
    if cached is not None:
        return ApiResponse(data=cached)

    benchmark = await load_prices(db, BENCHMARK_SYMBOL)

    entries = []
    all_prices_for_corr = []
    for symbol in requested:
        meta = resolve_meta(symbol)
        prices = (
            benchmark
            if meta.symbol == BENCHMARK_SYMBOL and benchmark
            else await load_prices(db, meta.symbol)
        )
        require_prices(prices, meta.symbol)
        all_prices_for_corr.append(prices)
        snapshot = analytics.compute_snapshot(meta, prices)
        entries.append(
            {
                "symbol": meta.symbol,
                "name": meta.name,
                "issuer": meta.issuer,
                "category": meta.category,
                "price": snapshot["price"],
                "change_percent": snapshot["change_percent"],
                "expense_ratio": meta.expense_ratio,
                "risk_level": meta.risk_level,
                "dividend_yield": meta.dividend_yield,
                "aum": meta.aum_usd,
                "performance_stats": analytics.compute_performance_stats(prices),
                "risk_metrics": analytics.compute_risk_metrics(
                    prices, benchmark, is_benchmark=meta.symbol == BENCHMARK_SYMBOL
                ),
            }
        )

    # Compute correlation matrix across compared ETFs
    correlation_matrix = analytics.compute_correlation_matrix(all_prices_for_corr)

    result = {
        "entries": entries,
        "correlation_matrix": correlation_matrix,
    }

    await cache.set_json(cache_key, result)
    return ApiResponse(data=result)


@router.get("/compare", response_model=ApiResponse[CompareResult])
async def compare_etfs(
    symbols: str = Query(..., description="Comma-separated, e.g. VOO,SPY,QQQ"),
    db: AsyncSession = Depends(get_db),
):
    return await _compare_handler(symbols=symbols, db=db)
