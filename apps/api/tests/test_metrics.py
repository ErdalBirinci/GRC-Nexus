from unittest.mock import AsyncMock

import pytest

from app.core.metrics import increment_metrics


@pytest.mark.asyncio
async def test_increment_metrics_validates_keys_and_amounts() -> None:
    session = AsyncMock()

    with pytest.raises(ValueError, match="Unknown metric"):
        await increment_metrics(session, {"unknown_total": 1})
    with pytest.raises(ValueError, match="negative"):
        await increment_metrics(session, {"sent_total": -1})

    await increment_metrics(session, {"send_total": 0})
    session.execute.assert_not_awaited()
