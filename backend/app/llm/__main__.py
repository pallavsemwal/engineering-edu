"""Try the model that is set up for a job: python -m app.llm tutor "What is torque?"

Use made-up text only, never a real student's.
"""

import argparse
import asyncio
import sys
from typing import get_args

from app.core.logs import configure_logs
from app.llm.gateway import Job, LLMError, Message, open_gateway


async def ask(job: Job, question: str) -> str:
    async with open_gateway() as gateway:
        reply = await gateway.ask(job, [Message("user", question)])
    return reply.text


def main(arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.llm")
    parser.add_argument("job", choices=get_args(Job))
    parser.add_argument("question")
    options = parser.parse_args(arguments)
    configure_logs()
    try:
        print(asyncio.run(ask(options.job, options.question)))
    except LLMError as error:
        print(f"No reply ({error.reason}). The log line above has the details.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
