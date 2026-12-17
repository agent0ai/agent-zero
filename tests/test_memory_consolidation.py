import asyncio

import pytest

from plugins._memory.helpers import memory_consolidation as consolidation


@pytest.mark.asyncio
async def test_a_consolidation_that_times_out_stores_the_memory_as_it_came(monkeypatch):
    stored = []

    class Db:
        async def insert_text(self, text, metadata):
            stored.append((text, metadata))
            return "id1"

    async def get(_agent):
        return Db()

    async def slow(*_args, **_kwargs):
        await asyncio.sleep(5)

    monkeypatch.setattr(consolidation.Memory, "get", staticmethod(get))
    consolidator = consolidation.MemoryConsolidator(
        agent=None, config=consolidation.ConsolidationConfig(processing_timeout_seconds=0.01))
    monkeypatch.setattr(consolidator, "_process_memory_with_consolidation", slow)

    result = await consolidator.process_new_memory("the fact", "fragments", {"area": "fragments"})

    assert stored == [("the fact", {"area": "fragments"})]
    assert result == {"success": False, "memory_ids": ["id1"]}
