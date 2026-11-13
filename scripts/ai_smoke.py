import asyncio

from app.ai.client import get_llm_client


async def main() -> None:
    reply = await get_llm_client().complete(
        system='Reply with JSON only, like {"name": "...", "mood": "..."}',
        user="Maria is happy today",
        temperature=0,
    )
    print(reply)


asyncio.run(main())